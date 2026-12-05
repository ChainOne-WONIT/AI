from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation
from pathlib import Path

import pandas as pd

ACCOUNT_RULES = {
    "revenue_krw": {
        "statements": {"IS", "CIS"},
        "ids": {
            "ifrs-full_Revenue",
            "ifrs_Revenue",
        },
        "names": {
            "매출액",
            "수익(매출액)",
        },
    },

    "operating_profit_krw": {
        "statements": {"IS", "CIS"},
        "ids": {
            "dart_OperatingIncomeLoss",
        },
        "names": {
            "영업이익",
            "영업이익(손실)",
            "영업손익",
        },
    },

    "operating_cash_flow_krw": {
        "statements": {"CF"},
        "ids": {
            "ifrs-full_CashFlowsFromUsedInOperatingActivities",
            "ifrs_CashFlowsFromUsedInOperatingActivities",
        },
        "names": {
            "영업활동현금흐름",
            "영업활동으로인한현금흐름",
        },
    },

    "current_assets_krw": {
        "statements": {"BS"},
        "ids": {
            "ifrs-full_CurrentAssets",
            "ifrs_CurrentAssets",
        },
        "names": {
            "유동자산",
        },
    },

    "current_liabilities_krw": {
        "statements": {"BS"},
        "ids": {
            "ifrs-full_CurrentLiabilities",
            "ifrs_CurrentLiabilities",
        },
        "names": {
            "유동부채",
        },
    },
}

def normalize_name(value: str) -> str:
    return "".join(str(value).split())


def is_valid_amount(value) -> bool:

    if value is None:
        return False

    try:
        amount = Decimal(
            str(value).replace(",", "").strip()
        )
        return amount.is_finite()

    except InvalidOperation:
        return False


def find_account_candidates(
    rows: list[dict],
    rule: dict,
) -> list[dict]:

    candidates = []

    for row in rows:

        if row.get("sj_div") not in rule["statements"]:
            continue

        account_id = row.get("account_id")
        account_nm = normalize_name(
            row.get("account_nm", "")
        )

        if (
            account_id in rule["ids"]
            or account_nm in rule["names"]
        ):
            candidates.append(row)

    return candidates


def audit_financial_files(
    collection_results: list[dict],
    raw_dir: str | Path,
    reprt_code: str,
) -> pd.DataFrame:

    raw_dir = Path(raw_dir)
    audit_rows = []

    for result in collection_results:

        corp_code = result["corp_code"]
        year = result["bsns_year"]
        fs_div = result["fs_div"]

        audit = {
            "corp_code": corp_code,
            "bsns_year": year,
            "fs_div": fs_div,
            "collection_status": result["status"],
            "receipt_count": len(
                result.get("receipt_numbers", [])
            ),
        }

        for column in ACCOUNT_RULES:
            audit[column] = "NOT_COLLECTED"

        if result["status"] != "SUCCESS":
            audit_rows.append(audit)
            continue

        path = (
            raw_dir
            / corp_code
            / str(year)
            / f"{reprt_code}_{fs_div}.json"
        )

        payload = json.loads(
            path.read_text(encoding="utf-8")
        )

        rows = payload["response"]["list"]

        for column, rule in ACCOUNT_RULES.items():

            candidates = find_account_candidates(
                rows,
                rule,
            )

            valid = [
                row for row in candidates
                if is_valid_amount(
                    row.get("thstrm_amount")
                )
            ]

            if not candidates:
                status = "NOT_FOUND"

            elif not valid:
                status = "MISSING_AMOUNT"

            elif len(candidates) > 1:
                status = "MULTIPLE_CANDIDATES"

            elif valid[0].get("currency") != "KRW":
                status = "CURRENCY_REVIEW"

            else:
                status = "FOUND"

            audit[column] = status

        audit_rows.append(audit)

    return pd.DataFrame(audit_rows)