from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from chainone.collection.opendart_client import (
    OpenDartClient,
    OpenDartError,
)


def load_supplier_codes(
    csv_path: str | Path,
) -> list[str]:

    df = pd.read_csv(
        csv_path,
        dtype={"supplier_corp_code": "string"},
        na_values=["__DART_NULL__"],
    )

    if "supplier_corp_code" not in df.columns:
        raise ValueError(
            "supplier_corp_code 컬럼이 없습니다."
        )

    codes = (
        df["supplier_corp_code"]
        .dropna()
        .str.strip()
    )

    valid_mask = codes.str.fullmatch(
        r"\d{8}"
    ).fillna(False)

    if not valid_mask.all():
        raise ValueError(
            "8자리 형식에 맞지 않는 기업코드가 있습니다."
        )

    return sorted(
        codes.unique().tolist()
    )


class FinancialCollector:

    def __init__(
        self,
        client: OpenDartClient,
        config: dict,
    ):
        self.client = client
        self.config = config

        self.raw_dir = Path(
            config["paths"]["raw_financials"]
        )

        self.raw_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

    def get_cache_path(
        self,
        corp_code: str,
        year: int,
        fs_div: str,
    ) -> Path:

        reprt_code = self.config["collection"]["reprt_code"]

        return (
            self.raw_dir
            / corp_code
            / str(year)
            / f"{reprt_code}_{fs_div}.json"
        )

    def fetch_statement(
        self,
        corp_code: str,
        year: int,
        fs_div: str,
        refresh: bool = False,
    ) -> dict:

        path = self.get_cache_path(
            corp_code,
            year,
            fs_div,
        )

        if path.exists() and not refresh:

            try:
                cached = json.loads(
                    path.read_text(encoding="utf-8")
                )

                request = cached["request"]
                payload = cached["response"]

                valid_request = (
                    request["corp_code"] == corp_code
                    and request["bsns_year"] == year
                    and request["fs_div"] == fs_div
                    and request["reprt_code"]
                    == self.config["collection"]["reprt_code"]
                )

                valid_response = (
                    payload.get("status") == "013"
                    or (
                        payload.get("status") == "000"
                        and isinstance(payload.get("list"), list)
                        and bool(payload["list"])
                    )
                )

                if valid_request and valid_response:
                    return cached

            except (
                OSError,
                ValueError,
                KeyError,
                TypeError,
                AttributeError,
            ):
                pass

        response = self.client.get_financial_statements(
            corp_code=corp_code,
            bsns_year=year,
            fs_div=fs_div,
            reprt_code=self.config["collection"]["reprt_code"],
        )

        payload = {
            "request": {
                "corp_code": corp_code,
                "bsns_year": year,
                "fs_div": fs_div,
                "reprt_code": (
                    self.config["collection"]["reprt_code"]
                ),
            },
            "collected_at": datetime.now(
                UTC
            ).isoformat(),
            "response": response,
        }

        path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        # 기존에 수집한 응답은 덮어쓰기 전에 보존
        if path.exists():
            archive_dir = path.parent / "history"
            archive_dir.mkdir(exist_ok=True)

            timestamp = datetime.now(
                UTC
            ).strftime("%Y%m%dT%H%M%S%f")

            archive_path = (
                archive_dir
                / f"{path.stem}_{timestamp}.json"
            )

            archive_path.write_bytes(
                path.read_bytes()
            )

        temp_path = path.with_suffix(".tmp")

        temp_path.write_text(
            json.dumps(
                payload,
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        temp_path.replace(path)

        return payload

    def collect_company_year(
        self,
        corp_code: str,
        year: int,
        refresh: bool = False,
    ) -> dict:

        attempts = []

        for fs_div in self.config["collection"]["fs_div_priority"]:

            payload = self.fetch_statement(
                corp_code=corp_code,
                year=year,
                fs_div=fs_div,
                refresh=refresh,
            )

            response = payload["response"]
            status = response["status"]

            attempts.append(fs_div)

            if status == "000":

                rows = response["list"]

                receipt_numbers = sorted({
                    row["rcept_no"]
                    for row in rows
                    if row.get("rcept_no")
                })

                return {
                    "corp_code": corp_code,
                    "bsns_year": year,
                    "fs_div": fs_div,
                    "status": "SUCCESS",
                    "account_count": len(rows),
                    "receipt_numbers": receipt_numbers,
                    "attempted_fs_div": attempts,
                }

            if status != "013":
                raise OpenDartError(
                    "예상하지 못한 재무제표 응답"
                )

        return {
            "corp_code": corp_code,
            "bsns_year": year,
            "fs_div": None,
            "status": "NO_DATA",
            "account_count": 0,
            "receipt_numbers": [],
            "attempted_fs_div": attempts,
        }