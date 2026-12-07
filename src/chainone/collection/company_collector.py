"""기업개황(company.json) 수집 및 현재 결산월(acc_mt) 검증.

acc_mt는 수집 시점의 기업개황 기준 '현재' 결산월이다. 과거 사업연도의
결산월로 간주하지 않으며, 결측·비정상 값을 12월로 대체하지 않는다.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from datetime import UTC, datetime
from pathlib import Path

from chainone.collection.opendart_client import (
    OpenDartClient,
    OpenDartError,
    OpenDartFatalError,
    OpenDartLimitError,
)

ENDPOINT = "company.json"

COLLECTION_STATUSES = (
    "SUCCESS",           # 000 응답, 요청 기업코드와 응답 기업코드 일치
    "NO_DATA",           # 013 응답
    "INVALID_RESPONSE",  # 000 응답이나 기업코드 불일치 등 구조 오류
    "ERROR",             # 요청 실패(재시도 후)
)

ACC_MT_STATUSES = (
    "VALID",           # 01~12 두 자리
    "MISSING",         # 키 없음, NULL, 공백
    "INVALID_FORMAT",  # 두 자리 숫자가 아님
    "OUT_OF_RANGE",    # 두 자리 숫자이나 01~12 범위 밖
    "NOT_AVAILABLE",   # SUCCESS 응답이 아니어서 판정 불가
)

FISCAL_MONTH_SCOPE = "CURRENT_COMPANY_PROFILE"
HISTORICAL_FISCAL_MONTH_STATUS = "UNVERIFIED"

RESULT_COLUMNS = [
    "corp_code",
    "collection_status",
    "api_status",
    "api_message",
    "response_corp_code",
    "corp_code_match",
    "corp_name",
    "acc_mt_raw",
    "acc_mt",
    "acc_mt_status",
    "fiscal_month_scope",
    "historical_fiscal_month_status",
    "source_path",
    "source_sha256",
    "collected_at",
    "from_cache",
    "error",
]

CORP_CODE_PATTERN = re.compile(r"\d{8}")


def replace_with_retry(
    source: Path,
    target: Path,
    attempts: int = 10,
    delay: float = 0.2,
) -> None:
    """원자적 교체. Windows에서 다른 프로세스(백신·인덱서)의 일시 잠금 시 재시도한다."""

    for attempt in range(attempts):
        try:
            source.replace(target)
            return
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(delay * (attempt + 1))


class CompanySourceError(ValueError):
    """캐시 또는 응답 구조 오류."""


def validate_corp_code(corp_code: str) -> str:

    if not isinstance(corp_code, str) or not CORP_CODE_PATTERN.fullmatch(corp_code):
        raise ValueError("기업코드는 8자리 숫자 문자열이어야 합니다.")

    return corp_code


def validate_acc_mt(value) -> tuple[str | None, str]:
    """acc_mt 원천값 검증. 유효한 경우에만 'MM'을 반환한다(보정 없음)."""

    if value is None:
        return None, "MISSING"

    if not isinstance(value, str):
        return None, "INVALID_FORMAT"

    if value.strip() == "":
        return None, "MISSING"

    if not re.fullmatch(r"\d{2}", value):
        return None, "INVALID_FORMAT"

    if not 1 <= int(value) <= 12:
        return None, "OUT_OF_RANGE"

    return value, "VALID"


def is_valid_cached_payload(payload: dict, corp_code: str) -> bool:

    try:
        request = payload["request"]
        response = payload["response"]

        return (
            request["endpoint"] == ENDPOINT
            and request["corp_code"] == corp_code
            and isinstance(payload["collected_at"], str)
            and response.get("status") in {"000", "013"}
        )

    except (KeyError, TypeError, AttributeError):
        return False


def summarize_payload(
    corp_code: str,
    payload: dict,
    source_path: Path,
    source_sha256: str,
    from_cache: bool,
) -> dict:

    response = payload["response"]
    status = response.get("status")

    result = dict.fromkeys(RESULT_COLUMNS)
    result.update({
        "corp_code": corp_code,
        "api_status": status,
        "api_message": response.get("message"),
        "fiscal_month_scope": FISCAL_MONTH_SCOPE,
        "historical_fiscal_month_status": HISTORICAL_FISCAL_MONTH_STATUS,
        "source_path": source_path.as_posix(),  # raw_dir 기준 상대 경로
        "source_sha256": source_sha256,
        "collected_at": payload["collected_at"],
        "from_cache": from_cache,
        "acc_mt_status": "NOT_AVAILABLE",
    })

    if status == "013":
        result["collection_status"] = "NO_DATA"
        return result

    response_corp = response.get("corp_code")
    result["response_corp_code"] = response_corp
    result["corp_code_match"] = response_corp == corp_code
    result["corp_name"] = response.get("corp_name")
    result["acc_mt_raw"] = response.get("acc_mt")

    if not result["corp_code_match"]:
        result["collection_status"] = "INVALID_RESPONSE"
        result["error"] = "response corp_code mismatch"
        return result

    result["collection_status"] = "SUCCESS"
    result["acc_mt"], result["acc_mt_status"] = validate_acc_mt(response.get("acc_mt"))

    return result


def error_result(corp_code: str, error: str) -> dict:

    result = dict.fromkeys(RESULT_COLUMNS)
    result.update({
        "corp_code": corp_code,
        "collection_status": "ERROR",
        "acc_mt_status": "NOT_AVAILABLE",
        "fiscal_month_scope": FISCAL_MONTH_SCOPE,
        "historical_fiscal_month_status": HISTORICAL_FISCAL_MONTH_STATUS,
        "from_cache": False,
        "error": error,
    })

    return result


class CompanyCollector:
    """기업별 1회 조회. 유효 캐시가 있으면 API를 호출하지 않는다(재개·중복 방지)."""

    def __init__(
        self,
        client: OpenDartClient,
        raw_dir: str | Path,
    ):
        self.client = client
        self.raw_dir = Path(raw_dir)
        self.raw_dir.mkdir(parents=True, exist_ok=True)

    def cache_path(self, corp_code: str) -> Path:
        return self.raw_dir / f"{validate_corp_code(corp_code)}.json"

    def load_cache(self, corp_code: str) -> tuple[dict, bytes] | None:

        path = self.cache_path(corp_code)

        if not path.exists():
            return None

        try:
            raw = path.read_bytes()
            payload = json.loads(raw.decode("utf-8"))
        except (OSError, ValueError):
            return None

        if not is_valid_cached_payload(payload, corp_code):
            return None

        return payload, raw

    def write_payload(self, corp_code: str, payload: dict) -> bytes:

        path = self.cache_path(corp_code)

        # 기존 응답은 덮어쓰기 전에 history로 보존
        if path.exists():
            archive_dir = self.raw_dir / "history"
            archive_dir.mkdir(exist_ok=True)
            stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%f")
            (archive_dir / f"{corp_code}_{stamp}.json").write_bytes(path.read_bytes())

        raw = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        temp_path = path.with_suffix(".tmp")
        temp_path.write_bytes(raw)
        replace_with_retry(temp_path, path)

        return raw

    def collect(self, corp_code: str, refresh: bool = False) -> dict:

        validate_corp_code(corp_code)
        path = self.cache_path(corp_code)
        relative = path.relative_to(self.raw_dir)

        cached = None if refresh else self.load_cache(corp_code)

        if cached is not None:
            payload, raw = cached
            return summarize_payload(
                corp_code, payload, relative, hashlib.sha256(raw).hexdigest(), True
            )

        try:
            response = self.client.get_company(corp_code)
        except (OpenDartLimitError, OpenDartFatalError):
            # 제한 초과·설정 오류는 상위에서 수집을 중단한다.
            raise
        except OpenDartError as exc:
            return error_result(corp_code, str(exc))

        payload = {
            "request": {"endpoint": ENDPOINT, "corp_code": corp_code},
            "collected_at": datetime.now(UTC).isoformat(),
            "response": response,
        }

        raw = self.write_payload(corp_code, payload)

        return summarize_payload(
            corp_code, payload, relative, hashlib.sha256(raw).hexdigest(), False
        )
