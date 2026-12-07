"""OpenDART 재무 원천 JSON 통합 (로드맵 STEP 7).

수집 manifest(full_collection.csv)가 선택한 재무제표 JSON에서 재무계정 5개를
추출해 integrated_financials.csv(13열)와 감사·근거 보고서를 생성한다.
설계 기준: data_mapping.md §4·§11, data_dictionary.md §4·§11, target_spec.md §4·§5.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

import pandas as pd

from chainone.collection.financial_audit import (
    ACCOUNT_RULES,
    find_account_candidates,
    is_valid_amount,
)
from chainone.preprocessing.contract_integration import validate_date_column
from chainone.preprocessing.loader import load_csv
from chainone.preprocessing.validation import (
    validate_identifier,
    validate_primary_key,
    validate_required_columns,
    validate_row_count,
)

ACCOUNT_COLUMNS = list(ACCOUNT_RULES)

OUTPUT_COLUMNS = [
    "corp_code",
    "corp_name",
    "bsns_year",
    "fs_div",
    "rcept_no",
    "financial_public_date",
    *ACCOUNT_COLUMNS,
    "currency_code",
    "financial_data_status",
]

PRIMARY_KEY = ["corp_code", "bsns_year", "fs_div", "rcept_no"]

MANIFEST_COLUMNS = [
    "corp_code",
    "bsns_year",
    "fs_div",
    "status",
    "account_count",
    "receipt_numbers",
    "attempted_fs_div",
]

MANIFEST_STATUSES = {"SUCCESS", "NO_DATA", "ERROR"}

# 행 단위 상태 (data_dictionary.md §11)
ROW_STATUSES = (
    "COMPLETE",
    "PARTIAL",
    "UNUSABLE",
    "FISCAL_YEAR_MISMATCH",
    "UNIT_ANOMALY_REVIEW",
)

# 계정 단위 상태 (data_mapping.md §11-5)
SELECTION_STATUSES = (
    "SELECTED",
    "DEDUPLICATED",
    "CONFLICT",
    "NOT_FOUND",
    "MISSING_AMOUNT",
    "INVALID_AMOUNT",
    "CURRENCY_REVIEW",
)

USABLE_SELECTIONS = {"SELECTED", "DEDUPLICATED"}

UNCODED_ACCOUNT_IDS = {"-표준계정코드 미사용-", ""}
TOTAL_DETAIL_VALUES = {"-", ""}

# DECIMAL(20,0): 정수 20자리
AMOUNT_MAX_DIGITS = 20

SUCCESS_RESPONSE = "000"
NO_DATA_RESPONSE = "013"

PUBLIC_DATE_STATUS = "UNVERIFIED_NO_SOURCE"
FISCAL_EVIDENCE = "NOT_COLLECTED"
VERSION_STATUS = "LATEST_ONLY_NO_HISTORY"


class FinancialSourceError(ValueError):
    """원천 JSON·manifest 불일치. 산출물 게시를 차단한다."""


# ---------------------------------------------------------------------------
# 금액 처리
# ---------------------------------------------------------------------------


def is_missing(value) -> bool:

    if value is None:
        return True

    if isinstance(value, float) and pd.isna(value):
        return True

    return str(value).strip() == ""


def parse_financial_amount(value) -> tuple[Decimal | None, str]:
    """thstrm_amount 원문을 DECIMAL(20,0) 금액으로 해석한다.

    반환: (금액, 상태). 상태는 VALID, MISSING, INVALID_FORMAT, NON_INTEGER, OUT_OF_RANGE.
    float 변환이나 반올림을 하지 않는다.
    """

    if is_missing(value):
        return None, "MISSING"

    if not is_valid_amount(value):
        return None, "INVALID_FORMAT"

    try:
        amount = Decimal(str(value).replace(",", "").strip())

    except InvalidOperation:
        return None, "INVALID_FORMAT"

    if not amount.is_finite():
        return None, "INVALID_FORMAT"

    if amount != amount.to_integral_value():
        return None, "NON_INTEGER"

    if abs(amount) >= Decimal(10) ** AMOUNT_MAX_DIGITS:
        return None, "OUT_OF_RANGE"

    return amount, "VALID"


def amount_to_string(amount: Decimal) -> str:
    """정수 Decimal을 지수 표기 없는 평문 문자열로 변환한다."""

    if amount != amount.to_integral_value():
        raise ValueError(f"non-integer amount {amount}")

    return str(int(amount))


def fits_financial_precision(value) -> bool:
    """문자열 금액이 DECIMAL(20,0) 평문 정수인지 확인한다."""

    text = str(value)
    digits = text[1:] if text.startswith("-") else text

    return digits.isdigit() and len(digits) <= AMOUNT_MAX_DIGITS and (
        digits == "0" or not digits.startswith("0")
    )


# ---------------------------------------------------------------------------
# 계정 선정
# ---------------------------------------------------------------------------


def classify_candidate(row: dict, rule: dict) -> str:
    """후보의 의미 근거를 분류한다.

    STANDARD_ID: 규칙의 표준계정 ID와 일치.
    UNCODED_NAME: 표준계정코드 미사용 행이 규칙의 총액 계정명과 일치.
    ID_NAME_CONFLICT: 계정명은 일치하지만 다른 표준계정 ID를 가짐.
    NON_TOTAL_DETAIL: account_detail이 세부항목을 가리킴.
    """

    detail = row.get("account_detail")
    detail = "" if is_missing(detail) else str(detail).strip()

    if detail not in TOTAL_DETAIL_VALUES:
        return "NON_TOTAL_DETAIL"

    account_id = row.get("account_id")
    account_id = "" if is_missing(account_id) else str(account_id).strip()

    if account_id in rule["ids"]:
        return "STANDARD_ID"

    if account_id in UNCODED_ACCOUNT_IDS:
        return "UNCODED_NAME"

    return "ID_NAME_CONFLICT"


def select_account(
    rows: list[dict],
    rule: dict,
    file_currency: str | None,
) -> dict:
    """한 재무제표 버전에서 계정 하나의 당기 금액을 선정한다.

    첫 후보 선택·합산·평균·전기값 대체를 하지 않는다.
    """

    candidates = find_account_candidates(rows, rule)

    info = {
        "candidates": candidates,
        "classes": [classify_candidate(row, rule) for row in candidates],
        "amount": None,
    }

    if not candidates:
        return {**info, "selection_status": "NOT_FOUND", "reason": "NO_CANDIDATE"}

    if "NON_TOTAL_DETAIL" in info["classes"]:
        return {**info, "selection_status": "CONFLICT", "reason": "NON_TOTAL_DETAIL"}

    if "ID_NAME_CONFLICT" in info["classes"]:
        return {**info, "selection_status": "CONFLICT", "reason": "ID_NAME_CONFLICT"}

    parsed = [parse_financial_amount(row.get("thstrm_amount")) for row in candidates]

    invalid = sorted({state for _, state in parsed if state not in {"VALID", "MISSING"}})

    if invalid:
        return {
            **info,
            "selection_status": "INVALID_AMOUNT",
            "reason": "|".join(invalid),
        }

    amounts = [amount for amount, state in parsed if state == "VALID"]

    if not amounts:
        return {**info, "selection_status": "MISSING_AMOUNT", "reason": "EMPTY_AMOUNT"}

    if len(set(amounts)) > 1:
        return {**info, "selection_status": "CONFLICT", "reason": "AMOUNT_CONFLICT"}

    currencies = {
        str(row.get("currency")).strip()
        for row in candidates
        if not is_missing(row.get("currency"))
    }

    if file_currency != "KRW" or currencies != {"KRW"}:
        reason = "MIXED_CURRENCY" if file_currency is None else "NON_KRW_CURRENCY"
        return {**info, "selection_status": "CURRENCY_REVIEW", "reason": reason}

    if len(candidates) == 1:
        return {
            **info,
            "selection_status": "SELECTED",
            "reason": "SINGLE_CANDIDATE",
            "amount": amounts[0],
        }

    reason = (
        "SAME_MEANING_SAME_AMOUNT"
        if len(amounts) == len(candidates)
        else "SAME_AMOUNT_WITH_EMPTY_CANDIDATE"
    )

    return {
        **info,
        "selection_status": "DEDUPLICATED",
        "reason": reason,
        "amount": amounts[0],
    }


# ---------------------------------------------------------------------------
# 원천 검증
# ---------------------------------------------------------------------------


def statement_path(raw_dir: Path, corp_code: str, year, fs_div: str, reprt_code: str) -> Path:

    return raw_dir / corp_code / str(year) / f"{reprt_code}_{fs_div}.json"


def parse_receipt_date(rcept_no: str) -> date:

    text = str(rcept_no)

    if len(text) != 14 or not text.isdigit():
        raise FinancialSourceError(f"invalid rcept_no format: {rcept_no}")

    try:
        return date(int(text[:4]), int(text[4:6]), int(text[6:8]))

    except ValueError as exc:
        raise FinancialSourceError(f"invalid rcept_no date: {rcept_no}") from exc


def validate_manifest(
    manifest: pd.DataFrame,
    expected_pairs: set[tuple[str, str]],
    fs_div_priority: list[str],
) -> None:

    validate_required_columns(manifest, MANIFEST_COLUMNS, "full_collection")
    validate_primary_key(manifest, ["corp_code", "bsns_year"], "full_collection")
    validate_identifier(manifest["corp_code"], 8, "full_collection.corp_code")
    validate_identifier(manifest["bsns_year"], 4, "full_collection.bsns_year")

    unknown = set(manifest["status"].dropna()) - MANIFEST_STATUSES

    if manifest["status"].isna().any() or unknown:
        raise FinancialSourceError(f"full_collection: invalid status {sorted(unknown)}")

    success = manifest["status"] == "SUCCESS"

    if not manifest.loc[success, "fs_div"].isin(fs_div_priority).all():
        raise FinancialSourceError("full_collection: SUCCESS row without valid fs_div")

    if manifest.loc[~success, "fs_div"].notna().any():
        raise FinancialSourceError("full_collection: non-SUCCESS row with fs_div")

    pairs = set(zip(manifest["corp_code"], manifest["bsns_year"], strict=True))

    missing = expected_pairs - pairs
    extra = pairs - expected_pairs

    if missing or extra:
        raise FinancialSourceError(
            f"full_collection: {len(missing)} missing, {len(extra)} unexpected company-years"
        )


def read_json(path: Path) -> tuple[dict, str]:

    if not path.is_file():
        raise FinancialSourceError(f"source not found: {path}")

    raw = path.read_bytes()

    try:
        payload = json.loads(raw.decode("utf-8"))

    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise FinancialSourceError(f"invalid JSON: {path}") from exc

    if not isinstance(payload, dict) or not {"request", "response"} <= set(payload):
        raise FinancialSourceError(f"invalid JSON structure: {path}")

    return payload, hashlib.sha256(raw).hexdigest()


def validate_request(payload: dict, corp_code: str, year: str, fs_div: str, reprt_code: str):

    request = payload["request"]

    actual = (
        str(request.get("corp_code")),
        str(request.get("bsns_year")),
        str(request.get("fs_div")),
        str(request.get("reprt_code")),
    )

    if actual != (corp_code, str(year), fs_div, reprt_code):
        raise FinancialSourceError(
            f"request metadata mismatch for {corp_code}/{year}/{fs_div}: {actual}"
        )


def load_statement(
    raw_dir: Path,
    manifest_row: dict,
    reprt_code: str,
) -> list[dict]:
    """SUCCESS manifest 행의 JSON을 검증하고 접수번호별 재무제표 버전을 반환한다."""

    corp_code = manifest_row["corp_code"]
    year = manifest_row["bsns_year"]
    fs_div = manifest_row["fs_div"]

    path = statement_path(raw_dir, corp_code, year, fs_div, reprt_code)
    payload, sha256 = read_json(path)

    validate_request(payload, corp_code, year, fs_div, reprt_code)

    response = payload["response"]

    if response.get("status") != SUCCESS_RESPONSE:
        raise FinancialSourceError(f"response.status is not 000: {path}")

    rows = response.get("list")

    if not isinstance(rows, list) or not rows:
        raise FinancialSourceError(f"empty account list: {path}")

    if len(rows) != int(manifest_row["account_count"]):
        raise FinancialSourceError(f"account_count mismatch: {path}")

    for row in rows:

        if row.get("corp_code") != corp_code:
            raise FinancialSourceError(f"row corp_code mismatch: {path}")

        if row.get("reprt_code") != reprt_code:
            raise FinancialSourceError(f"row reprt_code mismatch: {path}")

        parse_receipt_date(row.get("rcept_no"))

    receipts = sorted({row["rcept_no"] for row in rows})

    if receipts != sorted(json.loads(manifest_row["receipt_numbers"])):
        raise FinancialSourceError(f"receipt_numbers mismatch: {path}")

    rel_path = path.relative_to(raw_dir).as_posix()

    statements = []

    for rcept_no in receipts:

        group = []

        for index, row in enumerate(rows):
            if row.get("rcept_no") == rcept_no:
                group.append({**row, "_row_index": index})

        currencies = {
            str(row.get("currency")).strip()
            for row in group
            if not is_missing(row.get("currency"))
        }

        source_years = sorted({str(row.get("bsns_year")) for row in group})

        statements.append({
            "corp_code": corp_code,
            "bsns_year": str(year),
            "fs_div": fs_div,
            "rcept_no": rcept_no,
            "rows": group,
            "source_path": rel_path,
            "source_sha256": sha256,
            "collected_at": payload.get("collected_at"),
            "source_years": source_years,
            "fiscal_year_mismatch": source_years != [str(year)],
            "file_currency": next(iter(currencies)) if len(currencies) == 1 else None,
            "currencies": sorted(currencies),
            "account_row_count": len(group),
        })

    return statements


def verify_no_data_evidence(
    raw_dir: Path,
    manifest_row: dict,
    reprt_code: str,
) -> None:
    """NO_DATA 및 CFS 선택 행의 OFS·CFS 013 응답 근거를 확인한다."""

    corp_code = manifest_row["corp_code"]
    year = manifest_row["bsns_year"]
    attempted = json.loads(manifest_row["attempted_fs_div"])

    if manifest_row["status"] == "NO_DATA":
        no_data_divs = attempted

    else:
        no_data_divs = attempted[:-1]

        if attempted[-1] != manifest_row["fs_div"]:
            raise FinancialSourceError(f"attempted_fs_div mismatch: {corp_code}/{year}")

    for fs_div in no_data_divs:

        path = statement_path(raw_dir, corp_code, year, fs_div, reprt_code)
        payload, _ = read_json(path)

        validate_request(payload, corp_code, year, fs_div, reprt_code)

        if payload["response"].get("status") != NO_DATA_RESPONSE:
            raise FinancialSourceError(f"expected 013 response: {path}")


# ---------------------------------------------------------------------------
# 단위 이상 탐지
# ---------------------------------------------------------------------------


def detect_unit_anomalies(
    amounts: pd.DataFrame,
    ratio_threshold: Decimal,
    min_accounts: int,
) -> tuple[pd.DataFrame, set[tuple]]:
    """인접 사업연도 대비 급변 계정을 탐지한다.

    amounts 컬럼: statement_key, corp_code, bsns_year(int), fs_div, account, amount(Decimal).
    같은 기업·같은 fs_div의 직전·직후 사업연도 중 0이 아닌 값이 하나 이상 있고,
    모든 비교 값 대비 절댓값 배율이 threshold 이상이면 급변으로 표시한다.
    급변 계정이 min_accounts 이상인 재무제표 버전을 다계정 단위 이상 의심으로 반환한다.
    탐지 결과는 원천 단위 오류의 확정 증거가 아니다.
    """

    lookup = {
        (row.corp_code, row.fs_div, row.account, row.bsns_year): row.amount
        for row in amounts.itertuples()
    }

    records = []

    for row in amounts.itertuples():

        value = abs(row.amount)
        ratios = {}

        for label, year in (("prev", row.bsns_year - 1), ("next", row.bsns_year + 1)):

            neighbor = lookup.get((row.corp_code, row.fs_div, row.account, year))

            if neighbor is None or neighbor == 0:
                continue

            ratios[label] = (neighbor, value / abs(neighbor))

        flagged = bool(
            value != 0
            and ratios
            and all(ratio >= ratio_threshold for _, ratio in ratios.values())
        )

        sign_change = any(
            (neighbor < 0) != (row.amount < 0) for neighbor, _ in ratios.values()
        )

        records.append({
            "statement_key": row.statement_key,
            "account": row.account,
            "amount": row.amount,
            "prev_amount": ratios.get("prev", (None, None))[0],
            "prev_ratio": ratios.get("prev", (None, None))[1],
            "next_amount": ratios.get("next", (None, None))[0],
            "next_ratio": ratios.get("next", (None, None))[1],
            "sign_change": sign_change,
            "unit_jump": flagged,
        })

    jumps = pd.DataFrame(
        records,
        columns=[
            "statement_key", "account", "amount", "prev_amount", "prev_ratio",
            "next_amount", "next_ratio", "sign_change", "unit_jump",
        ],
    )

    counts = jumps[jumps["unit_jump"]].groupby("statement_key").size()

    anomalies = set(counts[counts >= min_accounts].index)

    return jumps, anomalies


def format_ratio(value) -> str | None:

    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None

    return format(Decimal(value).quantize(Decimal("0.01")), "f")


# ---------------------------------------------------------------------------
# 행 상태
# ---------------------------------------------------------------------------


def determine_row_status(
    output_amounts: dict,
    fiscal_year_mismatch: bool,
    unit_anomaly: bool,
) -> str:
    """사업연도 불일치 > 단위 이상 > 확보 계정 수 순서로 대표 상태를 정한다."""

    if fiscal_year_mismatch:
        return "FISCAL_YEAR_MISMATCH"

    if unit_anomaly:
        return "UNIT_ANOMALY_REVIEW"

    valid = sum(value is not None for value in output_amounts.values())

    if valid == len(ACCOUNT_COLUMNS):
        return "COMPLETE"

    if valid == 0:
        return "UNUSABLE"

    return "PARTIAL"


# ---------------------------------------------------------------------------
# 최종 검증
# ---------------------------------------------------------------------------


def validate_integrated_financials(
    df: pd.DataFrame,
    expected_rows: int | None = None,
) -> None:

    if list(df.columns) != OUTPUT_COLUMNS:
        raise ValueError("integrated_financials: column names or order mismatch")

    if expected_rows is not None:
        validate_row_count(df, expected_rows, "integrated_financials")

    validate_primary_key(df, PRIMARY_KEY, "integrated_financials")
    validate_identifier(df["corp_code"], 8, "integrated_financials.corp_code")
    validate_identifier(df["rcept_no"], 14, "integrated_financials.rcept_no")
    validate_identifier(df["bsns_year"].astype("string"), 4, "integrated_financials.bsns_year")

    if not df["fs_div"].isin(["OFS", "CFS"]).all():
        raise ValueError("integrated_financials: invalid fs_div")

    if not df["financial_data_status"].isin(ROW_STATUSES).all():
        raise ValueError("integrated_financials: invalid financial_data_status")

    validate_date_column(df["financial_public_date"], "financial_public_date")

    amounts = df[ACCOUNT_COLUMNS]

    for column in ACCOUNT_COLUMNS:
        for value in df[column].dropna():
            if not fits_financial_precision(value):
                raise ValueError(f"{column}: value outside DECIMAL(20,0) {value}")

    present = amounts.notna().sum(axis=1)
    status = df["financial_data_status"]

    blocked = status.isin(["FISCAL_YEAR_MISMATCH", "UNIT_ANOMALY_REVIEW"])

    if (present[blocked] > 0).any():
        raise ValueError("integrated_financials: amounts present in quarantined rows")

    non_krw = df["currency_code"].ne("KRW").fillna(True)

    if (present[non_krw] > 0).any():
        raise ValueError("integrated_financials: non-KRW amounts in *_krw columns")

    expected_status = pd.Series("PARTIAL", index=df.index)
    expected_status[present == len(ACCOUNT_COLUMNS)] = "COMPLETE"
    expected_status[present == 0] = "UNUSABLE"

    if (status[~blocked] != expected_status[~blocked]).any():
        raise ValueError("integrated_financials: status inconsistent with amounts")


# ---------------------------------------------------------------------------
# 통합
# ---------------------------------------------------------------------------


def joined(values) -> str | None:

    values = ["" if is_missing(value) else str(value) for value in values]

    return "|".join(values) if values else None


def receipt_review_reasons(
    receipt_date: date,
    year: int,
    shared_years: list[str],
    fiscal_year_mismatch: bool,
) -> list[str]:

    reasons = []
    days = (receipt_date - date(year, 12, 31)).days

    if days <= 0:
        reasons.append("RECEIPT_ON_OR_BEFORE_DEC31_POSSIBLE_NON_DECEMBER_FY")

    if days > 120:
        reasons.append("RECEIPT_AFTER_120_DAYS_POSSIBLE_LATE_OR_AMENDED")

    if receipt_date.year - year >= 2:
        reasons.append("RECEIPT_TWO_OR_MORE_YEARS_LATER")

    if len(shared_years) > 1:
        reasons.append("RECEIPT_SHARED_ACROSS_YEARS")

    if fiscal_year_mismatch:
        reasons.append("FISCAL_YEAR_MISMATCH")

    if not reasons:
        reasons.append("STANDARD_TIMING_CANDIDATE")

    return reasons


def integrate_financials(config: dict) -> dict[str, pd.DataFrame]:

    paths = config["paths"]
    settings = config["financials"]
    null_token = settings["null_token"]
    reprt_code = str(settings["reprt_code"])
    fs_div_priority = list(settings["fs_div_priority"])

    raw_dir = Path(paths["raw_financials"])

    manifest = load_csv(
        Path(paths["financial_collection"]) / settings["sources"]["manifest"],
        null_token=null_token,
    )

    corp_master = load_csv(
        Path(paths["opendart_tables"]) / settings["sources"]["corp_master"],
        required_columns=["corp_code", "corp_name"],
        null_token=null_token,
    )

    validate_primary_key(corp_master, ["corp_code"], "opendart_corp_codes")

    suppliers = load_csv(
        Path(paths["opendart_tables"]) / settings["sources"]["suppliers"],
        required_columns=["supplier_corp_code"],
        null_token=null_token,
    )["supplier_corp_code"].dropna().str.strip().unique()

    years = [str(year) for year in range(settings["start_year"], settings["end_year"] + 1)]

    expected_pairs = {(code, year) for code in suppliers for year in years}

    validate_manifest(manifest, expected_pairs, fs_div_priority)

    manifest_rows = manifest.to_dict("records")

    # NO_DATA·CFS 선택의 013 근거 및 OFS 우선 정책 검증
    referenced = set()

    for row in manifest_rows:

        if row["status"] == "ERROR":
            continue

        if row["status"] == "NO_DATA" or row["fs_div"] != fs_div_priority[0]:
            verify_no_data_evidence(raw_dir, row, reprt_code)

        for fs_div in json.loads(row["attempted_fs_div"]):
            referenced.add(f"{row['corp_code']}/{row['bsns_year']}/{reprt_code}_{fs_div}.json")

    statements = []

    for row in manifest_rows:
        if row["status"] == "SUCCESS":
            statements.extend(load_statement(raw_dir, row, reprt_code))

    all_files = {
        path.relative_to(raw_dir).as_posix()
        for path in raw_dir.rglob("*")
        if path.is_file()
    }
    history_files = [path for path in all_files if "/history/" in f"/{path}"]

    receipt_years: dict[str, set[str]] = {}

    for statement in statements:
        receipt_years.setdefault(statement["rcept_no"], set()).add(statement["bsns_year"])

    names = dict(zip(corp_master["corp_code"], corp_master["corp_name"], strict=True))

    # 계정 선정
    for statement in statements:

        statement["key"] = tuple(statement[column] for column in PRIMARY_KEY)
        statement["selections"] = {
            column: select_account(statement["rows"], rule, statement["file_currency"])
            for column, rule in ACCOUNT_RULES.items()
        }

    # 단위 이상 탐지: 사업연도 불일치 행을 제외한 선정 금액만 비교한다
    usable = [
        {
            "statement_key": statement["key"],
            "corp_code": statement["corp_code"],
            "bsns_year": int(statement["bsns_year"]),
            "fs_div": statement["fs_div"],
            "account": column,
            "amount": selection["amount"],
        }
        for statement in statements
        if not statement["fiscal_year_mismatch"]
        for column, selection in statement["selections"].items()
        if selection["selection_status"] in USABLE_SELECTIONS
    ]

    unit_settings = settings["unit_anomaly"]

    jumps, anomalies = detect_unit_anomalies(
        pd.DataFrame(
            usable,
            columns=["statement_key", "corp_code", "bsns_year", "fs_div", "account", "amount"],
        ),
        Decimal(str(unit_settings["ratio_threshold"])),
        int(unit_settings["min_accounts"]),
    )

    jump_lookup = {
        (row.statement_key, row.account): row for row in jumps.itertuples()
    }

    output_rows, audit_rows, provenance_rows, review_rows = [], [], [], []

    for statement in statements:

        key = statement["key"]
        fy_mismatch = statement["fiscal_year_mismatch"]
        unit_anomaly = key in anomalies

        quarantine = []

        if fy_mismatch:
            quarantine.append("FISCAL_YEAR_MISMATCH")

        if unit_anomaly:
            quarantine.append("UNIT_ANOMALY_REVIEW")

        outputs = {}
        anomaly_detail = {}

        for column, selection in statement["selections"].items():

            amount = selection["amount"]
            output = None if quarantine or amount is None else amount_to_string(amount)
            outputs[column] = output

            jump = jump_lookup.get((key, column))

            if jump is not None and jump.unit_jump:
                anomaly_detail[column] = {
                    "amount": amount_to_string(jump.amount),
                    "prev_amount": None if jump.prev_amount is None
                    else amount_to_string(jump.prev_amount),
                    "prev_ratio": format_ratio(jump.prev_ratio),
                    "next_amount": None if jump.next_amount is None
                    else amount_to_string(jump.next_amount),
                    "next_ratio": format_ratio(jump.next_ratio),
                }

            candidates = selection["candidates"]

            audit_rows.append({
                "corp_code": key[0],
                "bsns_year": key[1],
                "fs_div": key[2],
                "rcept_no": key[3],
                "feature_account": column,
                "source_path": statement["source_path"],
                "source_row_index": joined(row["_row_index"] for row in candidates),
                "account_id": joined(row.get("account_id") for row in candidates),
                "account_nm": joined(row.get("account_nm") for row in candidates),
                "account_detail": joined(row.get("account_detail") for row in candidates),
                "sj_div": joined(row.get("sj_div") for row in candidates),
                "currency": joined(row.get("currency") for row in candidates),
                "amount_raw": joined(row.get("thstrm_amount") for row in candidates),
                "candidate_count": len(candidates),
                "candidate_classes": joined(selection["classes"]),
                "selection_status": selection["selection_status"],
                "reason": selection["reason"],
                "selected_amount": None if amount is None else amount_to_string(amount),
                "row_quarantine": joined(quarantine) or None,
                "output_amount": output,
                "prev_year_ratio": None if jump is None else format_ratio(jump.prev_ratio),
                "next_year_ratio": None if jump is None else format_ratio(jump.next_ratio),
                "unit_jump_flag": None if jump is None else bool(jump.unit_jump),
                "sign_change_vs_neighbor": None if jump is None else bool(jump.sign_change),
            })

        status = determine_row_status(outputs, fy_mismatch, unit_anomaly)

        receipt_date = parse_receipt_date(statement["rcept_no"])
        shared_years = sorted(receipt_years[statement["rcept_no"]])

        output_rows.append({
            "corp_code": key[0],
            "corp_name": names.get(key[0]),
            "bsns_year": int(key[1]),
            "fs_div": key[2],
            "rcept_no": key[3],
            # 검증된 공개일 근거가 없으므로 접수일 후보·수집시각을 사용하지 않는다
            "financial_public_date": None,
            **outputs,
            "currency_code": statement["file_currency"],
            "financial_data_status": status,
        })

        provenance_rows.append({
            "corp_code": key[0],
            "bsns_year": key[1],
            "fs_div": key[2],
            "rcept_no": key[3],
            "source_path": statement["source_path"],
            "source_sha256": statement["source_sha256"],
            "collected_at": statement["collected_at"],
            "requested_bsns_year": key[1],
            "source_bsns_years": joined(statement["source_years"]),
            "account_row_count": statement["account_row_count"],
            "source_currencies": joined(statement["currencies"]),
            "receipt_date_candidate": receipt_date.isoformat(),
            "financial_public_date": None,
            "public_date_status": PUBLIC_DATE_STATUS,
            "fiscal_year_end_month": None,
            "fiscal_evidence": FISCAL_EVIDENCE,
            "version_status": VERSION_STATUS,
            "receipt_shared_years": joined(shared_years),
            "financial_data_status": status,
            "quarantine_reasons": joined(quarantine) or None,
            "unit_anomaly_detail": (
                json.dumps(anomaly_detail, ensure_ascii=False, sort_keys=True)
                if anomaly_detail else None
            ),
        })

        review_rows.append({
            "corp_code": key[0],
            "bsns_year": key[1],
            "fs_div": key[2],
            "rcept_no": key[3],
            "receipt_date_candidate": receipt_date.isoformat(),
            "receipt_year_lag": receipt_date.year - int(key[1]),
            "days_after_calendar_year_end": (receipt_date - date(int(key[1]), 12, 31)).days,
            "reason": joined(
                receipt_review_reasons(receipt_date, int(key[1]), shared_years, fy_mismatch)
            ),
            "resolution_status": "UNRESOLVED",
        })

    def frame(rows, columns=None):
        df = pd.DataFrame(rows, columns=columns)
        return df.sort_values(PRIMARY_KEY, kind="mergesort").reset_index(drop=True)

    integrated = frame(output_rows, OUTPUT_COLUMNS)
    integrated["bsns_year"] = integrated["bsns_year"].astype("Int64")

    audit = pd.DataFrame(audit_rows)
    audit["_order"] = audit["feature_account"].map(ACCOUNT_COLUMNS.index)
    audit = (
        audit.sort_values([*PRIMARY_KEY, "_order"], kind="mergesort")
        .drop(columns="_order")
        .reset_index(drop=True)
    )

    provenance = frame(provenance_rows)
    receipt_review = frame(review_rows)

    validate_integrated_financials(integrated, settings["expected_success"])

    quality = build_quality(
        integrated=integrated,
        audit=audit,
        manifest=manifest,
        corp_master=corp_master,
        all_files=all_files,
        referenced=referenced,
        history_files=history_files,
        jumps=jumps,
        statements=statements,
    )

    return {
        "integrated": integrated,
        "account_audit": audit,
        "provenance": provenance,
        "receipt_review": receipt_review,
        "quality": quality,
    }


def build_quality(
    integrated: pd.DataFrame,
    audit: pd.DataFrame,
    manifest: pd.DataFrame,
    corp_master: pd.DataFrame,
    all_files: set[str],
    referenced: set[str],
    history_files: list[str],
    jumps: pd.DataFrame,
    statements: list[dict],
) -> pd.DataFrame:

    metrics: list[tuple[str, object]] = []
    add = metrics.append

    status_counts = manifest["status"].value_counts()

    add(("manifest_rows", len(manifest)))

    for status in sorted(MANIFEST_STATUSES):
        add((f"manifest_{status.lower()}", int(status_counts.get(status, 0))))

    for fs_div in ("OFS", "CFS"):
        add((
            f"manifest_success_{fs_div.lower()}",
            int(((manifest["status"] == "SUCCESS") & (manifest["fs_div"] == fs_div)).sum()),
        ))

    add(("source_json_files", len(all_files)))
    add(("source_history_files", len(history_files)))
    add(("source_files_not_in_manifest", len(all_files - referenced)))
    add(("manifest_files_missing", len(referenced - all_files)))
    add(("selected_account_rows", sum(s["account_row_count"] for s in statements)))

    add(("output_rows", len(integrated)))
    add(("output_columns", len(integrated.columns)))
    add(("duplicate_primary_key", int(integrated.duplicated(PRIMARY_KEY).sum())))
    add(("null_primary_key", int(integrated[PRIMARY_KEY].isna().any(axis=1).sum())))

    fk_missing = ~integrated["corp_code"].isin(corp_master["corp_code"])
    add(("corp_master_fk_missing", int(fk_missing.sum())))

    for status in ROW_STATUSES:
        add((
            f"status_{status.lower()}",
            int((integrated["financial_data_status"] == status).sum()),
        ))

    for column in ACCOUNT_COLUMNS:
        add((f"{column}_output_non_null", int(integrated[column].notna().sum())))

    for column in ACCOUNT_COLUMNS:
        part = audit[audit["feature_account"] == column]
        for status in SELECTION_STATUSES:
            add((
                f"{column}_selection_{status.lower()}",
                int((part["selection_status"] == status).sum()),
            ))

    present = integrated[ACCOUNT_COLUMNS].notna()
    target_columns = ACCOUNT_COLUMNS[1:]

    add(("rows_all_5_accounts", int(present.all(axis=1).sum())))
    add(("rows_target_4_accounts", int(present[target_columns].all(axis=1).sum())))
    add((
        "rows_target_4_accounts_2021_2025",
        int((present[target_columns].all(axis=1) & integrated["bsns_year"].between(2021, 2025))
            .sum()),
    ))
    add((
        "positive_revenue_rows",
        int(integrated["revenue_krw"].dropna().map(lambda v: Decimal(v) > 0).sum()),
    ))
    add(("non_krw_rows", int(integrated["currency_code"].ne("KRW").fillna(True).sum())))
    add((
        "non_krw_amounts_in_krw_columns",
        int(present[integrated["currency_code"].ne("KRW").fillna(True)].sum().sum()),
    ))

    blocked = integrated["financial_data_status"].isin(
        ["FISCAL_YEAR_MISMATCH", "UNIT_ANOMALY_REVIEW"]
    )
    add(("quarantined_amounts_in_output", int(present[blocked].sum().sum())))
    add(("verified_financial_public_date", int(integrated["financial_public_date"].notna().sum())))

    # 출력 금액과 원천 금액의 정확 일치(정밀도 손실 0) 확인
    out = audit[audit["output_amount"].notna()]
    mismatch = sum(
        Decimal(raw.split("|")[0].replace(",", "")) != Decimal(value)
        for raw, value in zip(out["amount_raw"], out["output_amount"], strict=True)
    )
    add(("amount_precision_mismatch", int(mismatch)))

    # 출력 행과 계정 근거의 재무제표 범위(OFS/CFS) 일치
    mixed = (
        audit["source_path"].str.extract(r"_(OFS|CFS)\.json$")[0] != audit["fs_div"]
    ).sum()
    add(("ofs_cfs_mixed_accounts", int(mixed)))

    add(("unit_jump_accounts", int(jumps["unit_jump"].sum())))
    add((
        "unit_jump_single_account_review",
        int((audit["unit_jump_flag"].eq(True) & audit["row_quarantine"].isna()).sum()),
    ))

    return pd.DataFrame(
        [{"stage": "financials", "metric": metric, "value": value} for metric, value in metrics]
    )


__all__ = [
    "ACCOUNT_COLUMNS",
    "OUTPUT_COLUMNS",
    "PRIMARY_KEY",
    "ROW_STATUSES",
    "SELECTION_STATUSES",
    "FinancialSourceError",
    "amount_to_string",
    "classify_candidate",
    "detect_unit_anomalies",
    "determine_row_status",
    "fits_financial_precision",
    "integrate_financials",
    "load_statement",
    "parse_financial_amount",
    "parse_receipt_date",
    "select_account",
    "validate_integrated_financials",
    "validate_manifest",
    "verify_no_data_evidence",
]
