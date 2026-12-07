"""재무제표 원본파일(fnlttXbrl.xml) 수집.

접수번호별 zip 원문과 메타 JSON을 보존한다. 유효 캐시(메타·zip 해시 일치)가 있으면
API를 호출하지 않는다. 013/014 응답도 메타로 기록해 재호출하지 않는다.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import zipfile
from datetime import UTC, datetime
from pathlib import Path

from chainone.collection.company_collector import replace_with_retry
from chainone.collection.opendart_client import (
    OpenDartClient,
    OpenDartError,
    OpenDartFatalError,
    OpenDartLimitError,
)

ENDPOINT = "fnlttXbrl.xml"

COLLECTION_STATUSES = (
    "SUCCESS",      # zip 수신·무결성 확인
    "NO_DATA",      # 013
    "NO_FILE",      # 014
    "INVALID_ZIP",  # zip 손상
    "ERROR",        # 요청 실패(재시도 후)
)

RESULT_COLUMNS = [
    "rcept_no",
    "reprt_code",
    "collection_status",
    "api_status",
    "zip_sha256",
    "zip_size",
    "member_count",
    "collected_at",
    "from_cache",
    "error",
]


def validate_rcept_no(rcept_no: str) -> str:

    if not isinstance(rcept_no, str) or not re.fullmatch(r"\d{14}", rcept_no):
        raise ValueError("접수번호는 14자리 숫자 문자열이어야 합니다.")

    return rcept_no


def zip_members(content: bytes) -> list[str]:
    """zip 무결성 확인 후 구성 파일명 목록. 손상 시 ValueError."""

    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            if archive.testzip() is not None:
                raise ValueError("zip CRC 오류")
            return archive.namelist()
    except zipfile.BadZipFile as exc:
        raise ValueError("zip 형식 오류") from exc


class XbrlCollector:

    def __init__(self, client: OpenDartClient, raw_dir: str | Path, reprt_code: str = "11011"):
        self.client = client
        self.raw_dir = Path(raw_dir)
        self.reprt_code = reprt_code
        self.raw_dir.mkdir(parents=True, exist_ok=True)

    def stem(self, rcept_no: str) -> str:
        return f"{validate_rcept_no(rcept_no)}_{self.reprt_code}"

    def meta_path(self, rcept_no: str) -> Path:
        return self.raw_dir / f"{self.stem(rcept_no)}.json"

    def zip_path(self, rcept_no: str) -> Path:
        return self.raw_dir / f"{self.stem(rcept_no)}.zip"

    def request(self, rcept_no: str) -> dict:
        return {"endpoint": ENDPOINT, "rcept_no": rcept_no, "reprt_code": self.reprt_code}

    def load_cache(self, rcept_no: str) -> dict | None:

        path = self.meta_path(rcept_no)

        if not path.exists():
            return None

        try:
            meta = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

        if meta.get("request") != self.request(rcept_no) or not meta.get("collected_at"):
            return None

        status = meta.get("api_status")

        if status in {"013", "014"}:
            return meta

        if status != "000":
            return None

        zip_path = self.zip_path(rcept_no)

        if not zip_path.exists():
            return None

        if hashlib.sha256(zip_path.read_bytes()).hexdigest() != meta.get("zip_sha256"):
            return None

        return meta

    def archive(self, path: Path) -> None:

        if path.exists():
            history = self.raw_dir / "history"
            history.mkdir(exist_ok=True)
            stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%f")
            (history / f"{path.stem}_{stamp}{path.suffix}").write_bytes(path.read_bytes())

    def write_atomic(self, path: Path, data: bytes) -> None:

        self.archive(path)
        temp_path = path.with_suffix(path.suffix + ".tmp")
        temp_path.write_bytes(data)
        replace_with_retry(temp_path, path)

    def result(self, rcept_no: str, meta: dict, from_cache: bool) -> dict:

        status = meta["api_status"]
        collection = {"000": "SUCCESS", "013": "NO_DATA", "014": "NO_FILE"}[status]

        return {
            "rcept_no": rcept_no,
            "reprt_code": self.reprt_code,
            "collection_status": collection,
            "api_status": status,
            "zip_sha256": meta.get("zip_sha256"),
            "zip_size": meta.get("zip_size"),
            "member_count": len(meta.get("members") or []) or None,
            "collected_at": meta["collected_at"],
            "from_cache": from_cache,
            "error": None,
        }

    def collect(self, rcept_no: str, refresh: bool = False) -> dict:

        validate_rcept_no(rcept_no)
        cached = None if refresh else self.load_cache(rcept_no)

        if cached is not None:
            return self.result(rcept_no, cached, True)

        def failure(status: str, error: str) -> dict:
            return {**dict.fromkeys(RESULT_COLUMNS), "rcept_no": rcept_no,
                    "reprt_code": self.reprt_code, "collection_status": status,
                    "from_cache": False, "error": error}

        try:
            response = self.client.get_xbrl(rcept_no, self.reprt_code)
        except (OpenDartLimitError, OpenDartFatalError):
            raise
        except OpenDartError as exc:
            return failure("ERROR", str(exc))

        meta = {
            "request": self.request(rcept_no),
            "collected_at": datetime.now(UTC).isoformat(),
            "api_status": response["status"],
            "api_message": response.get("message"),
        }

        if response["status"] == "000":
            content = response["content"]

            try:
                members = zip_members(content)
            except ValueError as exc:
                return failure("INVALID_ZIP", str(exc))

            meta.update({"zip_sha256": hashlib.sha256(content).hexdigest(),
                         "zip_size": len(content), "members": members})
            self.write_atomic(self.zip_path(rcept_no), content)

        self.write_atomic(
            self.meta_path(rcept_no),
            json.dumps(meta, ensure_ascii=False, indent=2).encode("utf-8"),
        )

        return self.result(rcept_no, meta, False)
