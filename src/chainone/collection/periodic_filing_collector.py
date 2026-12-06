"""정기공시(사업보고서) 목록(list.json) 수집.

최초·정정 보고서를 모두 포함(last_reprt_at=N)하여 기업별로 전 페이지를 수집한다.
원천 응답은 페이지 단위 JSON으로 보존하며, 유효 캐시가 있는 페이지는 API를 호출하지 않는다.
공시목록은 접수일·보고서명·정정 여부의 근거이며 과거 재무 금액을 복원하지 않는다.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from chainone.collection.company_collector import (
    replace_with_retry,
    validate_corp_code,
)
from chainone.collection.opendart_client import (
    OpenDartClient,
    OpenDartError,
    OpenDartFatalError,
    OpenDartLimitError,
)

ENDPOINT = "list.json"

QUERY_KEYS = (
    "bgn_de",
    "end_de",
    "pblntf_ty",
    "pblntf_detail_ty",
    "last_reprt_at",
    "page_count",
)

COLLECTION_STATUSES = (
    "SUCCESS",       # 전 페이지 수집, 건수·페이지 정합
    "NO_DATA",       # 013 응답
    "INCONSISTENT",  # 페이지 간 total_count/total_page 불일치, 건수 불일치, 접수번호 중복
    "ERROR",         # 요청 실패(재시도 후)
)

RESULT_COLUMNS = [
    "corp_code",
    "collection_status",
    "total_count",
    "total_page",
    "rows_collected",
    "pages_from_cache",
    "pages_fetched",
    "error",
]


def build_request(corp_code: str, query: dict, page_no: int) -> dict:

    return {
        "endpoint": ENDPOINT,
        "corp_code": corp_code,
        **{key: str(query[key]) for key in QUERY_KEYS},
        "page_no": str(page_no),
    }


def is_valid_page(payload: dict, request: dict) -> bool:

    try:
        response = payload["response"]

        if payload["request"] != request or not isinstance(payload["collected_at"], str):
            return False

        if response.get("status") == "013":
            return request["page_no"] == "1"

        return (
            response.get("status") == "000"
            and isinstance(response.get("list"), list)
            and str(response.get("page_no")) == request["page_no"]
            and int(response["total_page"]) >= 1
            and int(response["total_count"]) >= 0
        )

    except (KeyError, TypeError, ValueError, AttributeError):
        return False


class PeriodicFilingCollector:

    def __init__(
        self,
        client: OpenDartClient,
        raw_dir: str | Path,
        query: dict,
    ):
        self.client = client
        self.raw_dir = Path(raw_dir)
        self.query = query
        self.raw_dir.mkdir(parents=True, exist_ok=True)

    def page_path(self, corp_code: str, page_no: int) -> Path:
        return self.raw_dir / validate_corp_code(corp_code) / f"page_{page_no:03d}.json"

    def load_page(self, corp_code: str, page_no: int) -> dict | None:

        path = self.page_path(corp_code, page_no)

        if not path.exists():
            return None

        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

        request = build_request(corp_code, self.query, page_no)

        return payload if is_valid_page(payload, request) else None

    def write_page(self, corp_code: str, page_no: int, payload: dict) -> None:

        path = self.page_path(corp_code, page_no)
        path.parent.mkdir(parents=True, exist_ok=True)

        if path.exists():
            archive = path.parent / "history"
            archive.mkdir(exist_ok=True)
            stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%f")
            (archive / f"{path.stem}_{stamp}.json").write_bytes(path.read_bytes())

        temp_path = path.with_suffix(".tmp")
        temp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        replace_with_retry(temp_path, path)

    def fetch_page(self, corp_code: str, page_no: int, refresh: bool) -> tuple[dict, bool]:

        cached = None if refresh else self.load_page(corp_code, page_no)

        if cached is not None:
            return cached, True

        response = self.client.get_disclosure_list(
            corp_code=corp_code,
            bgn_de=str(self.query["bgn_de"]),
            end_de=str(self.query["end_de"]),
            pblntf_ty=str(self.query["pblntf_ty"]),
            pblntf_detail_ty=str(self.query["pblntf_detail_ty"]),
            last_reprt_at=str(self.query["last_reprt_at"]),
            page_no=page_no,
            page_count=int(self.query["page_count"]),
        )

        payload = {
            "request": build_request(corp_code, self.query, page_no),
            "collected_at": datetime.now(UTC).isoformat(),
            "response": response,
        }

        if not is_valid_page(payload, payload["request"]):
            raise OpenDartError("공시목록 페이지 응답 구조 오류")

        self.write_page(corp_code, page_no, payload)

        return payload, False

    def collect(self, corp_code: str, refresh: bool = False) -> dict:

        validate_corp_code(corp_code)

        result = dict.fromkeys(RESULT_COLUMNS)
        result.update({"corp_code": corp_code, "pages_from_cache": 0, "pages_fetched": 0})

        def record(cached: bool) -> None:
            key = "pages_from_cache" if cached else "pages_fetched"
            result[key] += 1

        try:
            first, cached = self.fetch_page(corp_code, 1, refresh)
            record(cached)

            response = first["response"]

            if response["status"] == "013":
                result.update({"collection_status": "NO_DATA", "total_count": 0,
                               "total_page": 0, "rows_collected": 0})
                return result

            total_count = int(response["total_count"])
            total_page = int(response["total_page"])
            pages = [first]

            for page_no in range(2, total_page + 1):
                payload, cached = self.fetch_page(corp_code, page_no, refresh)
                record(cached)
                pages.append(payload)

        except (OpenDartLimitError, OpenDartFatalError):
            raise

        except OpenDartError as exc:
            result.update({"collection_status": "ERROR", "error": str(exc)})
            return result

        receipts = [row.get("rcept_no") for page in pages for row in page["response"]["list"]]

        issues = []

        if any(
            int(page["response"]["total_count"]) != total_count
            or int(page["response"]["total_page"]) != total_page
            for page in pages
        ):
            issues.append("page totals differ")

        if len(receipts) != total_count:
            issues.append(f"rows {len(receipts)} != total_count {total_count}")

        if len(set(receipts)) != len(receipts):
            issues.append("duplicate rcept_no")

        result.update({
            "collection_status": "INCONSISTENT" if issues else "SUCCESS",
            "total_count": total_count,
            "total_page": total_page,
            "rows_collected": len(receipts),
            "error": "; ".join(issues) or None,
        })

        return result
