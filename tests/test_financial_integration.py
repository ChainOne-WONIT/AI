import json
from decimal import Decimal
from pathlib import Path

import pandas as pd
import pytest

from chainone.collection.financial_audit import ACCOUNT_RULES
from chainone.preprocessing.financial_integration import (
    ACCOUNT_COLUMNS,
    OUTPUT_COLUMNS,
    PRIMARY_KEY,
    ROW_STATUSES,
    SELECTION_STATUSES,
    FinancialSourceError,
    amount_to_string,
    classify_candidate,
    determine_row_status,
    fits_financial_precision,
    integrate_financials,
    parse_financial_amount,
    parse_receipt_date,
    select_account,
    validate_integrated_financials,
)
from chainone.preprocessing.loader import load_csv

NULL = "__DART_NULL__"
CORP = "00000001"
UNCODED = "-표준계정코드 미사용-"
OCF_ID = "ifrs-full_CashFlowsFromUsedInOperatingActivities"

STANDARD = {
    "revenue_krw": ("CIS", "ifrs-full_Revenue", "매출액"),
    "operating_profit_krw": ("CIS", "dart_OperatingIncomeLoss", "영업이익"),
    "operating_cash_flow_krw": (
        "CF",
        "ifrs-full_CashFlowsFromUsedInOperatingActivities",
        "영업활동현금흐름",
    ),
    "current_assets_krw": ("BS", "ifrs-full_CurrentAssets", "유동자산"),
    "current_liabilities_krw": ("BS", "ifrs-full_CurrentLiabilities", "유동부채"),
}

DEFAULT_AMOUNTS = {
    "revenue_krw": "1000000",
    "operating_profit_krw": "-50000",
    "operating_cash_flow_krw": "-70000",
    "current_assets_krw": "300000",
    "current_liabilities_krw": "200000",
}


def make_row(
    sj_div,
    account_id,
    account_nm,
    amount,
    currency="KRW",
    detail="-",
    corp=CORP,
    year="2023",
    rcept="20240315000001",
    frmtrm="999",
):
    return {
        "rcept_no": rcept,
        "reprt_code": "11011",
        "bsns_year": year,
        "corp_code": corp,
        "sj_div": sj_div,
        "account_id": account_id,
        "account_nm": account_nm,
        "account_detail": detail,
        "thstrm_amount": amount,
        "frmtrm_amount": frmtrm,
        "bfefrmtrm_amount": "888",
        "currency": currency,
    }


def statement_rows(corp=CORP, year="2023", rcept=None, amounts=None, currency="KRW"):

    rcept = rcept or f"{int(year) + 1}0315000001"
    amounts = {**DEFAULT_AMOUNTS, **(amounts or {})}

    rows = [
        make_row(
            sj,
            account_id,
            name,
            amounts[column],
            currency=currency,
            corp=corp,
            year=year,
            rcept=rcept,
        )
        for column, (sj, account_id, name) in STANDARD.items()
        if amounts[column] is not None
    ]

    rows.append(make_row("BS", "ifrs-full_Assets", "자산총계", "500000", currency=currency,
                         corp=corp, year=year, rcept=rcept))

    return rows


def rule(column):
    return ACCOUNT_RULES[column]


# ---------------------------------------------------------------------------
# 합성 원천 환경
# ---------------------------------------------------------------------------


class Env:

    def __init__(self, root: Path, years=("2022", "2023", "2024")):

        self.root = root
        self.years = list(years)
        self.raw = root / "raw"
        self.collection = root / "collection"
        self.tables = root / "tables"
        self.interim = root / "interim"

        for path in (self.raw, self.collection, self.tables, self.interim):
            path.mkdir(parents=True, exist_ok=True)

        self.manifest = []
        self.corps = {}

    def write_json(self, corp, year, fs_div, status, rows=None, request=None):

        path = self.raw / corp / str(year) / f"11011_{fs_div}.json"
        path.parent.mkdir(parents=True, exist_ok=True)

        response = {"status": status, "message": "정상" if status == "000" else "없음"}

        if rows is not None:
            response["list"] = rows

        payload = {
            "request": request or {
                "corp_code": corp,
                "bsns_year": int(year),
                "fs_div": fs_div,
                "reprt_code": "11011",
            },
            "collected_at": "2026-12-05T00:00:00+00:00",
            "response": response,
        }

        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

        return path

    def success(self, corp, year, rows, fs_div="OFS", name="테스트"):

        self.corps.setdefault(corp, name)

        attempted = ["OFS"] if fs_div == "OFS" else ["OFS", "CFS"]

        if fs_div == "CFS":
            self.write_json(corp, year, "OFS", "013")

        self.write_json(corp, year, fs_div, "000", rows)

        self.manifest.append({
            "corp_code": corp,
            "bsns_year": str(year),
            "fs_div": fs_div,
            "status": "SUCCESS",
            "account_count": len(rows),
            "receipt_numbers": json.dumps(sorted({row["rcept_no"] for row in rows})),
            "attempted_fs_div": json.dumps(attempted),
        })

    def no_data(self, corp, year, name="테스트"):

        self.corps.setdefault(corp, name)
        self.write_json(corp, year, "OFS", "013")
        self.write_json(corp, year, "CFS", "013")

        self.manifest.append({
            "corp_code": corp,
            "bsns_year": str(year),
            "fs_div": None,
            "status": "NO_DATA",
            "account_count": 0,
            "receipt_numbers": "[]",
            "attempted_fs_div": json.dumps(["OFS", "CFS"]),
        })

    def full_company(self, corp, name="테스트", amounts_by_year=None):

        for year in self.years:
            amounts = (amounts_by_year or {}).get(year)
            self.success(corp, year, statement_rows(corp, year, amounts=amounts), name=name)

    def fill_no_data(self, corp):

        covered = {row["bsns_year"] for row in self.manifest if row["corp_code"] == corp}

        for year in self.years:
            if year not in covered:
                self.no_data(corp, year)

    def config(self, corp_master=None, manifest=None):

        pd.DataFrame(manifest if manifest is not None else self.manifest).to_csv(
            self.collection / "full_collection.csv", index=False, encoding="utf-8-sig"
        )

        master = corp_master if corp_master is not None else self.corps
        pd.DataFrame(
            {"corp_code": list(master), "corp_name": list(master.values())}
        ).to_csv(self.tables / "opendart_corp_codes.csv", index=False, encoding="utf-8-sig")

        pd.DataFrame({"supplier_corp_code": sorted(self.corps)}).to_csv(
            self.tables / "contract_versions.csv", index=False, encoding="utf-8-sig"
        )

        success = sum(row["status"] == "SUCCESS" for row in self.manifest)

        return {
            "paths": {
                "raw_financials": str(self.raw),
                "financial_collection": str(self.collection),
                "opendart_tables": str(self.tables),
                "interim": str(self.interim),
                "reports": str(self.root / "reports"),
            },
            "financials": {
                "start_year": int(self.years[0]),
                "end_year": int(self.years[-1]),
                "reprt_code": "11011",
                "fs_div_priority": ["OFS", "CFS"],
                "expected_success": success,
                "expected_columns": 13,
                "sources": {
                    "manifest": "full_collection.csv",
                    "corp_master": "opendart_corp_codes.csv",
                    "suppliers": "contract_versions.csv",
                },
                "unit_anomaly": {"ratio_threshold": 300, "min_accounts": 2},
                "null_token": NULL,
                "output": "integrated_financials.csv",
            },
        }


@pytest.fixture
def env(tmp_path):
    return Env(tmp_path)


def row_of(result, corp, year):
    df = result["integrated"]
    return df[(df["corp_code"] == corp) & (df["bsns_year"] == int(year))].iloc[0]


def audit_of(result, corp, year, column):
    df = result["account_audit"]
    return df[
        (df["corp_code"] == corp)
        & (df["bsns_year"] == str(year))
        & (df["feature_account"] == column)
    ].iloc[0]


def metric(result, name):
    quality = result["quality"]
    return quality.loc[quality["metric"] == name, "value"].iloc[0]


# ---------------------------------------------------------------------------
# 스키마·상수
# ---------------------------------------------------------------------------


def test_output_schema():

    assert OUTPUT_COLUMNS == [
        "corp_code", "corp_name", "bsns_year", "fs_div", "rcept_no",
        "financial_public_date", "revenue_krw", "operating_profit_krw",
        "operating_cash_flow_krw", "current_assets_krw", "current_liabilities_krw",
        "currency_code", "financial_data_status",
    ]
    assert PRIMARY_KEY == ["corp_code", "bsns_year", "fs_div", "rcept_no"]
    assert ACCOUNT_COLUMNS == list(ACCOUNT_RULES)


def test_status_enums_are_separate():

    assert ROW_STATUSES == (
        "COMPLETE", "PARTIAL", "UNUSABLE", "FISCAL_YEAR_MISMATCH", "UNIT_ANOMALY_REVIEW",
    )
    assert len(SELECTION_STATUSES) == 7
    assert not set(ROW_STATUSES) & set(SELECTION_STATUSES)


# ---------------------------------------------------------------------------
# 금액
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("0", (Decimal("0"), "VALID")),
        ("-123", (Decimal("-123"), "VALID")),
        ("1,234", (Decimal("1234"), "VALID")),
        ("", (None, "MISSING")),
        ("   ", (None, "MISSING")),
        (None, (None, "MISSING")),
        ("-", (None, "INVALID_FORMAT")),
        ("abc", (None, "INVALID_FORMAT")),
        ("NaN", (None, "INVALID_FORMAT")),
        ("Infinity", (None, "INVALID_FORMAT")),
        ("100.5", (None, "NON_INTEGER")),
        ("9" * 20, (Decimal("9" * 20), "VALID")),
        ("1" + "0" * 20, (None, "OUT_OF_RANGE")),
        ("-" + "9" * 20, (Decimal("-" + "9" * 20), "VALID")),
    ],
)
def test_parse_financial_amount(raw, expected):

    assert parse_financial_amount(raw) == expected


def test_large_amount_precision_preserved():

    raw = "32431035679000001"
    amount, state = parse_financial_amount(raw)

    assert state == "VALID"
    assert amount_to_string(amount) == raw
    assert float(raw) != int(raw)  # float 변환 시 손실되는 값


def test_fractional_amount_not_truncated():

    with pytest.raises(ValueError):
        amount_to_string(Decimal("10.5"))


@pytest.mark.parametrize(
    "value, ok",
    [("0", True), ("-5", True), ("9" * 20, True), ("1" + "0" * 20, False),
     ("1.0", False), ("1E+3", False), ("007", False)],
)
def test_fits_financial_precision(value, ok):

    assert fits_financial_precision(value) is ok


# ---------------------------------------------------------------------------
# 계정 선정
# ---------------------------------------------------------------------------


def test_single_candidate_selected():

    rows = statement_rows()
    result = select_account(rows, rule("revenue_krw"), "KRW")

    assert result["selection_status"] == "SELECTED"
    assert result["amount"] == Decimal("1000000")


def test_same_meaning_same_amount_deduplicated():

    rows = [
        make_row("CIS", "ifrs-full_Revenue", "매출액", "500"),
        make_row("CIS", UNCODED, "매출액", "500"),
    ]
    result = select_account(rows, rule("revenue_krw"), "KRW")

    assert result["selection_status"] == "DEDUPLICATED"
    assert result["amount"] == Decimal("500")


def test_same_amount_different_meaning_not_deduplicated():

    rows = [
        make_row("CIS", "ifrs-full_Revenue", "영업수익", "500"),
        make_row("CIS", "ifrs-full_RevenueFromRenderingOfServices", "매출액", "500"),
    ]
    result = select_account(rows, rule("revenue_krw"), "KRW")

    assert result["selection_status"] == "CONFLICT"
    assert result["reason"] == "ID_NAME_CONFLICT"
    assert result["amount"] is None


def test_standard_id_name_conflict_single_candidate_held():

    rows = [make_row("CIS", "ifrs-full_ProfitLossFromOperatingActivities", "영업이익", "10")]
    result = select_account(rows, rule("operating_profit_krw"), "KRW")

    assert classify_candidate(rows[0], rule("operating_profit_krw")) == "ID_NAME_CONFLICT"
    assert result["selection_status"] == "CONFLICT"
    assert result["amount"] is None


def test_amount_conflict_held():

    rows = [
        make_row("CF", OCF_ID, "영업활동현금흐름", "10"),
        make_row("CF", UNCODED, "영업활동으로인한현금흐름", "-20"),
    ]
    result = select_account(rows, rule("operating_cash_flow_krw"), "KRW")

    assert result["selection_status"] == "CONFLICT"
    assert result["reason"] == "AMOUNT_CONFLICT"
    assert result["amount"] is None


def test_no_first_candidate_sum_or_average():

    rows = [
        make_row("BS", "ifrs-full_CurrentAssets", "유동자산", "100"),
        make_row("BS", UNCODED, "유동자산", "300"),
    ]
    result = select_account(rows, rule("current_assets_krw"), "KRW")

    assert result["amount"] is None
    assert result["selection_status"] == "CONFLICT"


def test_missing_amount_and_no_prior_period_substitution():

    rows = [make_row("BS", "ifrs-full_CurrentAssets", "유동자산", "", frmtrm="12345")]
    result = select_account(rows, rule("current_assets_krw"), "KRW")

    assert result["selection_status"] == "MISSING_AMOUNT"
    assert result["amount"] is None


def test_not_found():

    rows = [make_row("BS", "ifrs-full_Assets", "자산총계", "10")]
    result = select_account(rows, rule("current_assets_krw"), "KRW")

    assert result["selection_status"] == "NOT_FOUND"


def test_invalid_amount_rejected():

    rows = [make_row("BS", "ifrs-full_CurrentAssets", "유동자산", "1.5")]
    result = select_account(rows, rule("current_assets_krw"), "KRW")

    assert result["selection_status"] == "INVALID_AMOUNT"
    assert result["reason"] == "NON_INTEGER"


def test_non_total_detail_held():

    rows = [make_row("BS", "ifrs-full_CurrentAssets", "유동자산", "10", detail="자본금 [member]")]
    result = select_account(rows, rule("current_assets_krw"), "KRW")

    assert result["selection_status"] == "CONFLICT"
    assert result["reason"] == "NON_TOTAL_DETAIL"


def test_zero_and_negative_preserved():

    rows = [
        make_row("CIS", "dart_OperatingIncomeLoss", "영업이익", "0"),
        make_row("CF", OCF_ID, "영업활동현금흐름", "-7"),
    ]

    assert select_account(rows, rule("operating_profit_krw"), "KRW")["amount"] == Decimal("0")
    assert select_account(rows, rule("operating_cash_flow_krw"), "KRW")["amount"] == Decimal("-7")


@pytest.mark.parametrize(
    "file_currency, reason", [("USD", "NON_KRW_CURRENCY"), (None, "MIXED_CURRENCY")]
)
def test_currency_review(file_currency, reason):

    rows = [make_row("BS", "ifrs-full_CurrentAssets", "유동자산", "10", currency="USD")]
    result = select_account(rows, rule("current_assets_krw"), file_currency)

    assert result["selection_status"] == "CURRENCY_REVIEW"
    assert result["reason"] == reason
    assert result["amount"] is None


def test_receipt_date_parsing():

    assert parse_receipt_date("20240315000001").isoformat() == "2024-03-15"

    for bad in ("2024031500000", "20241345000001", "abcdefghijklmn"):
        with pytest.raises(FinancialSourceError):
            parse_receipt_date(bad)


def test_row_status_priority():

    full = dict.fromkeys(ACCOUNT_COLUMNS, "1")
    empty = dict.fromkeys(ACCOUNT_COLUMNS)

    assert determine_row_status(full, True, True) == "FISCAL_YEAR_MISMATCH"
    assert determine_row_status(full, False, True) == "UNIT_ANOMALY_REVIEW"
    assert determine_row_status(full, False, False) == "COMPLETE"
    assert determine_row_status({**empty, "revenue_krw": "1"}, False, False) == "PARTIAL"
    assert determine_row_status(empty, False, False) == "UNUSABLE"


# ---------------------------------------------------------------------------
# 통합 (합성 원천)
# ---------------------------------------------------------------------------


def test_integration_basic(env):

    env.full_company(CORP)
    env.no_data("00000002", "2022")
    env.success("00000002", "2023", statement_rows("00000002", "2023"), fs_div="CFS")
    env.success("00000002", "2024", statement_rows("00000002", "2024"))

    result = integrate_financials(env.config())
    df = result["integrated"]

    assert list(df.columns) == OUTPUT_COLUMNS
    assert len(df) == 5  # NO_DATA 행은 생성하지 않는다
    assert not df.duplicated(PRIMARY_KEY).any()
    assert df["financial_data_status"].eq("COMPLETE").all()
    assert df["financial_public_date"].isna().all()
    assert row_of(result, CORP, "2023")["operating_profit_krw"] == "-50000"
    assert len(result["account_audit"]) == len(df) * 5
    assert metric(result, "manifest_no_data") == 1


def test_cfs_selection_uses_cfs_file_only(env):

    env.full_company(CORP)
    env.success("00000002", "2023", statement_rows("00000002", "2023"), fs_div="CFS")
    env.fill_no_data("00000002")

    result = integrate_financials(env.config())
    audit = result["account_audit"]
    cfs = audit[audit["corp_code"] == "00000002"]

    assert row_of(result, "00000002", "2023")["fs_div"] == "CFS"
    assert cfs["source_path"].str.endswith("11011_CFS.json").all()
    assert metric(result, "ofs_cfs_mixed_accounts") == 0


def test_cfs_selected_while_ofs_has_data_fails(env):

    env.full_company(CORP)
    env.success("00000002", "2023", statement_rows("00000002", "2023"), fs_div="CFS")
    env.fill_no_data("00000002")
    env.write_json("00000002", "2023", "OFS", "000", statement_rows("00000002", "2023"))

    with pytest.raises(FinancialSourceError, match="expected 013"):
        integrate_financials(env.config())


def test_public_date_not_taken_from_receipt_or_collected_at(env):

    env.full_company(CORP)
    result = integrate_financials(env.config())

    assert result["integrated"]["financial_public_date"].isna().all()
    assert result["provenance"]["financial_public_date"].isna().all()
    assert result["provenance"]["receipt_date_candidate"].iloc[0] == "2023-03-15"
    assert result["provenance"]["public_date_status"].eq("UNVERIFIED_NO_SOURCE").all()
    assert metric(result, "verified_financial_public_date") == 0


def test_non_krw_statement_kept_with_null_amounts(env):

    env.full_company(CORP)
    env.success("00000002", "2023", statement_rows("00000002", "2023", currency="USD"))
    env.fill_no_data("00000002")

    result = integrate_financials(env.config())
    row = row_of(result, "00000002", "2023")

    assert row["currency_code"] == "USD"
    assert row[ACCOUNT_COLUMNS].isna().all()
    assert row["financial_data_status"] == "UNUSABLE"
    assert audit_of(result, "00000002", "2023", "revenue_krw")["selection_status"] == (
        "CURRENCY_REVIEW"
    )


def test_mixed_currency_blocked(env):

    rows = statement_rows("00000002", "2023")
    rows[0]["currency"] = "USD"

    env.full_company(CORP)
    env.success("00000002", "2023", rows)
    env.fill_no_data("00000002")

    row = row_of(integrate_financials(env.config()), "00000002", "2023")

    assert pd.isna(row["currency_code"])
    assert row[ACCOUNT_COLUMNS].isna().all()


def test_fiscal_year_mismatch_row_preserved_and_blocked(env):

    env.full_company(CORP)
    shared = "20260324000091"
    env.success("00000002", "2024", statement_rows("00000002", "2025", rcept=shared))
    env.years.append("2025")
    env.success("00000002", "2025", statement_rows("00000002", "2025", rcept=shared))
    env.success(CORP, "2025", statement_rows(CORP, "2025"))
    for year in ("2022", "2023"):
        env.no_data("00000002", year)

    result = integrate_financials(env.config())
    mismatch = row_of(result, "00000002", "2024")
    normal = row_of(result, "00000002", "2025")

    assert mismatch["financial_data_status"] == "FISCAL_YEAR_MISMATCH"
    assert mismatch[ACCOUNT_COLUMNS].isna().all()
    assert normal["financial_data_status"] == "COMPLETE"
    assert mismatch["rcept_no"] == normal["rcept_no"] == shared

    prov = result["provenance"]
    record = prov[(prov["corp_code"] == "00000002") & (prov["bsns_year"] == "2024")].iloc[0]

    assert record["source_bsns_years"] == "2025"
    assert record["receipt_shared_years"] == "2024|2025"
    assert audit_of(result, "00000002", "2024", "revenue_krw")["selected_amount"] == "1000000"


def test_unit_anomaly_quarantined(env):

    scaled = {column: str(int(value) * 1_000_000) for column, value in DEFAULT_AMOUNTS.items()}
    env.full_company(CORP, amounts_by_year={"2023": scaled})

    result = integrate_financials(env.config())
    row = row_of(result, CORP, "2023")

    assert row["financial_data_status"] == "UNIT_ANOMALY_REVIEW"
    assert row[ACCOUNT_COLUMNS].isna().all()
    assert row_of(result, CORP, "2022")["financial_data_status"] == "COMPLETE"

    audit = audit_of(result, CORP, "2023", "revenue_krw")

    assert audit["selected_amount"] == scaled["revenue_krw"]  # 원천 금액 보존, 보정하지 않음
    assert audit["prev_year_ratio"] == "1000000.00"
    assert audit["row_quarantine"] == "UNIT_ANOMALY_REVIEW"

    detail = result["provenance"].set_index("bsns_year").loc["2023", "unit_anomaly_detail"]
    assert json.loads(detail)["revenue_krw"]["amount"] == scaled["revenue_krw"]


def test_single_account_jump_only_reviewed(env):

    env.full_company(CORP, amounts_by_year={"2023": {"operating_cash_flow_krw": "-70000000"}})

    result = integrate_financials(env.config())
    row = row_of(result, CORP, "2023")

    assert row["financial_data_status"] == "COMPLETE"
    assert row["operating_cash_flow_krw"] == "-70000000"
    assert bool(audit_of(result, CORP, "2023", "operating_cash_flow_krw")["unit_jump_flag"])


def test_zero_neighbor_not_divided(env):

    zero = dict.fromkeys(ACCOUNT_COLUMNS, "0")
    env.full_company(CORP, amounts_by_year={"2022": zero})

    result = integrate_financials(env.config())

    assert row_of(result, CORP, "2023")["financial_data_status"] == "COMPLETE"


def test_quarantine_priority_fiscal_over_unit(env):

    scaled = {column: str(int(value) * 1_000_000) for column, value in DEFAULT_AMOUNTS.items()}
    env.success(CORP, "2022", statement_rows(CORP, "2022"))
    env.success(CORP, "2023", statement_rows(CORP, "2024", amounts=scaled))
    env.success(CORP, "2024", statement_rows(CORP, "2024"))

    result = integrate_financials(env.config())

    assert row_of(result, CORP, "2023")["financial_data_status"] == "FISCAL_YEAR_MISMATCH"


def test_fk_missing_recorded(env):

    env.full_company(CORP)
    env.full_company("00000002")

    result = integrate_financials(env.config(corp_master={CORP: "테스트"}))

    assert metric(result, "corp_master_fk_missing") == 3
    assert pd.isna(row_of(result, "00000002", "2023")["corp_name"])


def test_rerun_is_deterministic(env):

    env.full_company(CORP)
    config = env.config()

    first = integrate_financials(config)
    second = integrate_financials(config)

    for name in ("integrated", "account_audit", "provenance", "receipt_review", "quality"):
        pd.testing.assert_frame_equal(first[name], second[name])


def test_csv_roundtrip(env, tmp_path):

    scaled = {column: "9" * 17 for column in ACCOUNT_COLUMNS}
    env.full_company(CORP, amounts_by_year={"2024": scaled})

    df = integrate_financials(env.config())["integrated"]
    path = tmp_path / "out.csv"
    df.to_csv(path, index=False, encoding="utf-8-sig", na_rep=NULL)

    reloaded = load_csv(path, null_token=NULL)

    validate_integrated_financials(reloaded, len(df))
    pd.testing.assert_frame_equal(df.astype("string"), reloaded.astype("string"))
    assert reloaded["corp_code"].iloc[0] == CORP


# ---------------------------------------------------------------------------
# 원천 검증 실패
# ---------------------------------------------------------------------------


def test_manifest_duplicate_pk(env):

    env.full_company(CORP)
    env.manifest.append(dict(env.manifest[0]))

    with pytest.raises(ValueError, match="duplicate primary key"):
        integrate_financials(env.config())


def test_manifest_null_pk(env):

    env.full_company(CORP)
    env.manifest[0]["bsns_year"] = None

    with pytest.raises(ValueError, match="NULL primary key"):
        integrate_financials(env.config())


def test_manifest_incomplete(env):

    env.full_company(CORP)
    env.manifest.pop()

    with pytest.raises(FinancialSourceError, match="missing"):
        integrate_financials(env.config())


def test_missing_json(env):

    env.full_company(CORP)
    (env.raw / CORP / "2023" / "11011_OFS.json").unlink()

    with pytest.raises(FinancialSourceError, match="source not found"):
        integrate_financials(env.config())


def test_invalid_json(env):

    env.full_company(CORP)
    (env.raw / CORP / "2023" / "11011_OFS.json").write_text("{broken", encoding="utf-8")

    with pytest.raises(FinancialSourceError, match="invalid JSON"):
        integrate_financials(env.config())


def test_request_metadata_mismatch(env):

    env.full_company(CORP)
    env.write_json(
        CORP, "2023", "OFS", "000", statement_rows(CORP, "2023"),
        request={"corp_code": CORP, "bsns_year": 2022, "fs_div": "OFS", "reprt_code": "11011"},
    )

    with pytest.raises(FinancialSourceError, match="request metadata mismatch"):
        integrate_financials(env.config())


def test_row_corp_code_mismatch(env):

    rows = statement_rows(CORP, "2023")
    rows[2]["corp_code"] = "00000009"

    env.success(CORP, "2022", statement_rows(CORP, "2022"))
    env.success(CORP, "2023", rows)
    env.success(CORP, "2024", statement_rows(CORP, "2024"))

    with pytest.raises(FinancialSourceError, match="row corp_code mismatch"):
        integrate_financials(env.config())


def test_receipt_numbers_mismatch(env):

    env.full_company(CORP)
    env.manifest[1]["receipt_numbers"] = json.dumps(["20990101000001"])

    with pytest.raises(FinancialSourceError, match="receipt_numbers mismatch"):
        integrate_financials(env.config())


def test_account_count_mismatch(env):

    env.full_company(CORP)
    env.manifest[1]["account_count"] = 999

    with pytest.raises(FinancialSourceError, match="account_count mismatch"):
        integrate_financials(env.config())


def test_no_data_requires_013_evidence(env):

    env.full_company(CORP)
    env.no_data("00000002", "2022")
    env.write_json("00000002", "2022", "CFS", "000", statement_rows("00000002", "2022"))
    for year in ("2023", "2024"):
        env.no_data("00000002", year)

    with pytest.raises(FinancialSourceError, match="expected 013"):
        integrate_financials(env.config())


def test_validator_rejects_quarantined_amounts():

    df = pd.DataFrame([{
        "corp_code": CORP, "corp_name": "x", "bsns_year": "2023", "fs_div": "OFS",
        "rcept_no": "20240315000001", "financial_public_date": None,
        **dict.fromkeys(ACCOUNT_COLUMNS, "1"), "currency_code": "KRW",
        "financial_data_status": "UNIT_ANOMALY_REVIEW",
    }], columns=OUTPUT_COLUMNS)

    with pytest.raises(ValueError, match="quarantined"):
        validate_integrated_financials(df)

    df["financial_data_status"] = "COMPLETE"
    df["currency_code"] = "USD"

    with pytest.raises(ValueError, match="non-KRW"):
        validate_integrated_financials(df)


def test_validator_rejects_column_order():

    df = pd.DataFrame(columns=list(reversed(OUTPUT_COLUMNS)))

    with pytest.raises(ValueError, match="column"):
        validate_integrated_financials(df)


# ---------------------------------------------------------------------------
# 파이프라인 · 품질보고서 보존
# ---------------------------------------------------------------------------


def load_pipeline_module():

    import importlib.util

    path = Path(__file__).resolve().parents[1] / "pipelines" / "data_pipeline.py"
    spec = importlib.util.spec_from_file_location("data_pipeline_financials", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    return module


EXISTING_QUALITY = pd.DataFrame(
    {
        "stage": ["contracts", "contracts", "corrections", "corrections"],
        "metric": ["output_rows", "pk_duplicates", "output_rows", "nullable_note"],
        "value": ["65747", "0", "1234", NULL],
    }
)


def read_quality(path):
    return pd.read_csv(
        path, dtype="string", keep_default_na=False, na_values=[NULL], encoding="utf-8-sig"
    )


def test_save_quality_report_preserves_other_stages(tmp_path):

    pipeline = load_pipeline_module()
    path = tmp_path / "integration_quality.csv"
    EXISTING_QUALITY.to_csv(path, index=False, encoding="utf-8-sig")
    before = read_quality(path)

    first = pd.DataFrame({"stage": ["financials"] * 2, "metric": ["a", "b"], "value": ["1", "2"]})
    pipeline.save_quality_report(first, path)
    after_add = read_quality(path)

    second = pd.DataFrame({"stage": ["financials"], "metric": ["a"], "value": ["9"]})
    pipeline.save_quality_report(second, path)
    after_update = read_quality(path)

    for result in (after_add, after_update):
        kept = result[result["stage"] != "financials"].reset_index(drop=True)
        pd.testing.assert_frame_equal(kept, before)

    financials = after_update[after_update["stage"] == "financials"]

    assert financials[["metric", "value"]].values.tolist() == [["a", "9"]]  # stale 지표 교체


def test_run_financials_preserves_quality_and_is_deterministic(env):

    pipeline = load_pipeline_module()
    env.full_company(CORP)
    config = env.config()

    reports = Path(config["paths"]["reports"])
    reports.mkdir(parents=True, exist_ok=True)
    quality_path = reports / "integration_quality.csv"
    EXISTING_QUALITY.to_csv(quality_path, index=False, encoding="utf-8-sig")
    before = read_quality(quality_path)

    outputs = [
        Path(config["paths"]["interim"]) / "integrated_financials.csv",
        reports / "financial_account_audit.csv",
        reports / "financial_provenance.csv",
        quality_path,
    ]

    pipeline.run_financials(config)
    first = [path.read_bytes() for path in outputs]

    pipeline.run_financials(config)
    second = [path.read_bytes() for path in outputs]

    assert first == second

    quality = read_quality(quality_path)
    kept = quality[quality["stage"] != "financials"].reset_index(drop=True)

    pd.testing.assert_frame_equal(kept, before)
    assert not quality.loc[quality["stage"] == "financials", "metric"].duplicated().any()
    assert (
        quality.loc[quality["metric"] == "csv_roundtrip_validation", "value"].tolist()
        == ["PASS"]
    )
