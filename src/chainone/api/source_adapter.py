"""AI Server 원천 데이터 JSON(Local AI DB 테이블 T1~T7 행) → 기존 Feature 입력(원천 표 9개) 어댑터.

흐름: JSON(from_json) → DataFrame 7개 → 원천 표 9개(to_source_tables).
Feature 계산·예측 호출은 chainone.api.inference가 맡는다.

입력 JSON
- {"request": {"corp_code": ..., "as_of_date": "YYYY-MM-DD"}, "ai_company_profile": [...], ...}
- 키 = 테이블 이름(DB_COLUMNS), 값 = 행 객체 배열(행 1개는 객체도 허용),
  행 키 = 테이블 컬럼. 없는 테이블은 빈 표, AUTO_INCREMENT 키(financial_id, mapping_id)는 무시,
  그 밖의 모르는 컬럼은 거부.
- NULL은 null, 금액·비율은 숫자 또는 숫자 문자열,
  날짜는 'YYYY-MM-DD'(DATE 컬럼) 또는 'YYYYMMDD'(CHAR(8) 컬럼).
- ai_contract_versions에는 as_of_date 이전 공시 전체와, 정정 공시가 가리키는
  원본·직전 공시가 있어야 한다(X7 등 3년 비교 Feature가 기간 밖 공시를 사용).
  원본·직전 공시가 빠지면 MissingSourceError로 먼저 멈춘다.

출력 원천 표 9개는 load_asof_inputs가 CSV를 읽은 결과와 같은 형태다:
모든 값은 문자열, NULL은 NaN (read_csv(dtype=str, na_values=[null_token, ""])와 동일).
"""

from __future__ import annotations

import datetime as dt
import json
from decimal import Decimal
from pathlib import Path

import numpy as np
import pandas as pd

# ---------------------------------------------------------------------------
# Local AI DB 테이블 열 (AUTO_INCREMENT 키 제외)
# ---------------------------------------------------------------------------
DB_COLUMNS = {
    "ai_company_profile": [
        "corp_code",
        "corp_name",
        "corp_eng_name",
        "stock_code",
        "modify_date",
        "bizr_no",
        "jurir_no",
    ],
    "ai_contract_versions": [
        "rcept_no",
        "original_rcept_no",
        "previous_version_rcept_no",
        "supplier_corp_code",
        "supplier_name",
        "report_nm",
        "filing_role",
        "version_seq",
        "previous_version_status",
        "link_status",
        "public_date_confirmed",
        "public_date_status",
        "item_name",
        "contract_date",
        "contract_start_date",
        "contract_end_date",
        "contract_amount_krw",
        "supplier_revenue_krw",
        "contract_to_revenue_pct",
        "contract_ratio_quality_status",
        "buyer_name_raw",
        "buyer_name_canonical",
        "buyer_type",
        "relationship_status",
        "buyer_identity_key",
        "buyer_relationships_json",
        "buyer_name_match_key",
        "buyer_merger_role",
        "buyer_identity_status",
        "identity_evidence",
    ],
    "ai_correction_events": [
        "rcept_no",
        "correction_date",
        "correction_reason_raw",
        "before_amount_candidate",
        "after_amount_candidate",
        "source_candidate_count",
        "eligible_candidate_count",
        "held_candidate_count",
        "unverified_candidate_count",
        "distinct_eligible_pair_count",
        "selected_item_seq",
        "receipt_selection_status",
        "receipt_selection_reason",
    ],
    "ai_financial_filings": [
        "rcept_no",
        "corp_code",
        "rcept_dt",
        "report_nm",
        "report_kind",
        "report_tags",
        "is_amendment",
        "rm",
        "is_withdrawn",
        "period_ym",
        "flr_nm",
        "original_rcept_no",
        "version_seq",
    ],
    "ai_financials": [
        "corp_code",
        "bsns_year",
        "amount_source",
        "rcept_no",
        "fs_div",
        "revenue_krw",
        "operating_profit_krw",
        "operating_cash_flow_krw",
        "current_assets_krw",
        "current_liabilities_krw",
        "currency_code",
        "financial_data_status",
        "restoration_status",
        "account_statuses",
        "amount_precision",
        "source_path",
        "source_sha256",
        "financial_first_public_date",
        "fiscal_month_status",
        "report_fiscal_month",
        "fiscal_month_reason",
        "fiscal_period_months",
        "prior_annual_period_ym",
        "current_acc_mt",
        "fiscal_month_check",
        "link_public_date_status",
        "financial_link_status",
    ],
    "ai_financial_asof_resolutions": [
        "corp_code",
        "bsns_year",
        "as_of_date",
        "usage_role",
        "base_year",
        "restoration_reason",
        "held_rcept_no",
        "required_rcept_no",
        "resolution_status",
        "amount_rcept_no",
        "amount_public_date",
        "skipped_attachment_rcept_nos",
        "attachment_evidence",
        "resolution_reason",
    ],
    "ai_customer_name_history": [
        "mapping_type",
        "old_name",
        "new_name",
        "relationship_type",
        "source_url",
    ],
}
AUTO_KEYS = {"financial_id", "mapping_id"}

# ---------------------------------------------------------------------------
# 원천 표 열 (기존 CSV 헤더 순서)
# ---------------------------------------------------------------------------
CONTRACT_COLS = DB_COLUMNS["ai_contract_versions"][:26]
BUYER_COLS = [
    "rcept_no",
    "buyer_name_match_key",
    "buyer_merger_role",
    "buyer_identity_status",
    "identity_evidence",
]
CORRECTION_COLS = [
    "rcept_no",
    "original_rcept_no",
    "supplier_corp_code",
    "correction_date",
    "public_date_confirmed",
    "public_date_status",
    "correction_reason_raw",
    "previous_version_rcept_no",
    "link_status",
    "before_amount_candidate",
    "after_amount_candidate",
]
RECEIPT_COLS = [
    "rcept_no",
    "source_candidate_count",
    "eligible_candidate_count",
    "held_candidate_count",
    "unverified_candidate_count",
    "distinct_eligible_pair_count",
    "selected_item_seq",
    "receipt_selection_status",
    "receipt_selection_reason",
]
AMT = [
    "revenue_krw",
    "operating_profit_krw",
    "operating_cash_flow_krw",
    "current_assets_krw",
    "current_liabilities_krw",
]
FINANCIAL_COLS = (
    ["corp_code", "corp_name", "bsns_year", "fs_div", "rcept_no", "financial_public_date"]
    + AMT
    + ["currency_code", "financial_data_status"]
)
LINK_FIN_COLS = [
    "financial_first_public_date",
    "fiscal_month_status",
    "report_fiscal_month",
    "fiscal_month_reason",
    "fiscal_period_months",
    "prior_annual_period_ym",
    "current_acc_mt",
    "fiscal_month_check",
]
RESTORED_COLS = (
    ["corp_code", "bsns_year", "fs_div", "rcept_no", "rcept_dt", "report_nm"]
    + AMT
    + [
        "currency_code",
        "restoration_status",
        "account_statuses",
        "precision",
        "source_path",
        "source_sha256",
    ]
)
RESOLUTION_COLS = DB_COLUMNS["ai_financial_asof_resolutions"]


class MissingSourceError(ValueError):
    """입력 JSON에 계산에 필요한 공시 행이 빠졌을 때."""


# ---------------------------------------------------------------------------
# 1) JSON 입력
# ---------------------------------------------------------------------------
def parse_payload(payload) -> dict:
    """JSON 문자열·bytes·파일 경로(Path) 또는 파싱된 dict.

    문자열은 소수를 Decimal로 읽어 float 오차를 막는다.
    """

    if isinstance(payload, Path):
        payload = payload.read_text(encoding="utf-8")
    if isinstance(payload, (str, bytes, bytearray)):
        payload = json.loads(payload, parse_float=Decimal)
    if not isinstance(payload, dict):
        raise ValueError("payload must be a JSON object")
    return payload


def request_base_years(payload) -> list[int] | None:
    """request.as_of_date('YYYY-MM-DD' 또는 'YYYYMMDD')의 연도 → [기준연도]. 없으면 None."""

    as_of = (parse_payload(payload).get("request") or {}).get("as_of_date")
    return [int(str(as_of)[:4])] if as_of else None


def from_json(payload) -> dict[str, pd.DataFrame]:
    """JSON → 테이블별 DataFrame(값은 JSON 자료형 그대로)."""

    payload = parse_payload(payload)
    out = {}
    for table, cols in DB_COLUMNS.items():
        rows = payload.get(table) or []
        if isinstance(rows, dict):
            rows = [rows]
        extra = sorted({k for r in rows for k in r} - set(cols) - AUTO_KEYS)
        if extra:
            raise ValueError(f"{table}: unknown columns {extra}")
        out[table] = pd.DataFrame(
            [[r.get(c) for c in cols] for r in rows], columns=cols, dtype=object
        )
    return out


# ---------------------------------------------------------------------------
# 2) 값 → 기존 CSV 문자열 규칙
# ---------------------------------------------------------------------------
def _text(v):
    """Decimal은 자릿수 그대로, 날짜는 'YYYY-MM-DD', 정수는 '12', 빈 문자열·NULL은 NaN."""

    if v is None or (isinstance(v, float) and np.isnan(v)):
        return np.nan
    if isinstance(v, (bytes, bytearray)):
        v = v.decode("utf-8")
    if isinstance(v, Decimal):
        return format(v, "f")
    if isinstance(v, (dt.date, dt.datetime)):
        return v.strftime("%Y-%m-%d")
    if isinstance(v, (bool, np.bool_)):
        return str(int(v))
    if isinstance(v, (int, np.integer)):
        return str(int(v))
    if isinstance(v, (float, np.floating)):
        return format(Decimal(repr(float(v))), "f")
    s = str(v)
    return np.nan if s == "" else s


def _as_text(frame: pd.DataFrame) -> pd.DataFrame:
    return frame.apply(lambda col: col.map(_text)).astype(object)


_TRUE = {"1", "true"}
_FALSE = {"0", "false"}


def _bool_value(v):
    if pd.isna(v):
        return v
    key = str(v).strip().lower()
    if key in _TRUE:
        return "True"
    if key in _FALSE:
        return "False"
    raise ValueError(f"invalid boolean value: {v!r}")


def _bool_text(s: pd.Series) -> pd.Series:
    """0/1·true/false(JSON bool, 숫자, 대소문자 무관 문자열) → 기존 CSV의 'True'/'False'.

    그 밖의 값은 조용히 False로 바꾸지 않고 오류를 낸다.
    """

    return s.map(_bool_value)


def check_contract_chain(contracts: pd.DataFrame) -> None:
    """original_rcept_no·previous_version_rcept_no가 가리키는 공시가 같은 입력 안에 있는지 검사한다.

    빠지면 Feature 코드가 그 계약을 조용히 버리거나 빈 표로 KeyError를 내므로
    누락 목록과 함께 먼저 멈춘다.
    """

    have = set(contracts["rcept_no"].dropna())
    missing = []
    for col in ("original_rcept_no", "previous_version_rcept_no"):
        refs = contracts[contracts[col].notna() & ~contracts[col].isin(have)]
        missing += [(r["rcept_no"], col, r[col]) for _, r in refs.iterrows()]
    if missing:
        lines = "\n".join(f"  {rc} 의 {col} = {ref} (없음)" for rc, col, ref in missing[:20])
        more = f"\n  ... 외 {len(missing) - 20}건" if len(missing) > 20 else ""
        raise MissingSourceError(
            f"ai_contract_versions 원본/직전 공시 누락 {len(missing)}건:\n{lines}{more}\n"
            "참조된 공시 행(기간 밖 원본 포함)을 ai_contract_versions에 넣어 다시 보내야 한다."
        )


# ---------------------------------------------------------------------------
# 3) DB 테이블 7개 → 원천 표 9개
# ---------------------------------------------------------------------------
def to_source_tables(db: dict[str, pd.DataFrame]) -> dict:
    t1 = _as_text(db["ai_company_profile"])
    t2 = _as_text(db["ai_contract_versions"])
    t3 = _as_text(db["ai_correction_events"])
    t4 = _as_text(db["ai_financials"])
    t5 = _as_text(db["ai_financial_filings"])
    t6 = _as_text(db["ai_financial_asof_resolutions"])
    t7 = _as_text(db["ai_customer_name_history"])

    check_contract_chain(t2)
    contracts = t2[CONTRACT_COLS].reset_index(drop=True)
    buyer_identity = t2[BUYER_COLS].reset_index(drop=True)

    corr = t3.merge(
        t2[
            [
                "rcept_no",
                "original_rcept_no",
                "supplier_corp_code",
                "public_date_confirmed",
                "public_date_status",
                "previous_version_rcept_no",
                "link_status",
            ]
        ],
        on="rcept_no",
        how="inner",
    )
    if len(corr) != len(t3):
        raise MissingSourceError("ai_correction_events rows without ai_contract_versions parent")
    corrections = corr[CORRECTION_COLS].reset_index(drop=True)
    receipt_quality = t3[RECEIPT_COLS].reset_index(drop=True)

    filings = t5.assign(
        is_amendment=_bool_text(t5["is_amendment"]), is_withdrawn=_bool_text(t5["is_withdrawn"])
    ).reset_index(drop=True)

    integ = t4[t4["amount_source"] == "INTEGRATED"]
    names = t1.set_index("corp_code")["corp_name"]
    financials = integ.assign(
        corp_name=integ["corp_code"].map(names), financial_public_date=np.nan
    )[FINANCIAL_COLS].reset_index(drop=True)

    links = (
        integ[
            ["corp_code", "bsns_year", "rcept_no"]
            + LINK_FIN_COLS
            + ["link_public_date_status", "financial_link_status"]
        ]
        .rename(
            columns={
                "link_public_date_status": "public_date_status",
                "financial_link_status": "link_status",
            }
        )
        .merge(filings.drop(columns=["corp_code", "version_seq"]), on="rcept_no", how="left")
        .reset_index(drop=True)
    )

    restored = (
        t4[t4["amount_source"] == "XBRL_RESTORED"]
        .rename(columns={"amount_precision": "precision"})
        .merge(t5[["rcept_no", "rcept_dt", "report_nm"]], on="rcept_no", how="left")[RESTORED_COLS]
        .reset_index(drop=True)
    )

    resolution = t6[RESOLUTION_COLS].reset_index(drop=True)
    rename_targets = set(t7["new_name"].dropna())

    return {
        "contracts": contracts,
        "buyer_identity": buyer_identity,
        "corrections": corrections,
        "receipt_quality": receipt_quality,
        "financials": financials,
        "links": links,
        "filings": filings,
        "resolution": resolution,
        "restored_versions": restored,
        "rename_targets": rename_targets,
    }
