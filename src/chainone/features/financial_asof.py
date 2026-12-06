"""재무제표 기준일(as-of) 버전 선택 및 Target 판정 (STEP 8-6).

- 금액 버전: 기준일까지 공개된 같은 사업보고서의 최신 비철회 버전. 보유 버전(통합 CSV)이면
  그대로, 다르면 STEP 8-4 판정(full_asof_resolution)의 HELD/RESTORED만 사용하고
  UNRESOLVED는 제외한다(최신본·미래 정정본 대체 금지).
- 결산월: 사업연도별 VERIFIED이며 12월인 행만 적격. 미검증은 보류(HOLD), 비12월은 제외.
- 복원 버전의 미추출 계정은 NULL 유지(다른 버전·범위 값 보충 없음).
- Target: target_spec §2·§3·§8.1·§13의 R1/R2 세 값 논리와 상태 우선순위.
"""

from __future__ import annotations

from decimal import Decimal

import pandas as pd

from chainone.features.temporal import to_decimal

ACCOUNTS = ["revenue_krw", "operating_profit_krw", "operating_cash_flow_krw",
            "current_assets_krw", "current_liabilities_krw"]
INVALID_ROW_STATUSES = {"FISCAL_YEAR_MISMATCH", "UNIT_ANOMALY_REVIEW", "UNUSABLE"}

SELECTION_STATUSES = (
    "HELD",                  # 보유 버전 = 기준일 금액 버전
    "RESTORED",              # 복원 버전 사용
    "UNRESOLVED",            # 복원 실패·근거 부족(제외)
    "NOT_PUBLIC",            # 기준일까지 최초 공개 전
    "FISCAL_MONTH_HOLD",     # 사업연도 결산월 미검증(보류)
    "NON_DECEMBER",          # 비12월 결산(초기 모델 제외)
    "FINANCIAL_NOT_FOUND",   # 재무 행 없음
    "RESOLUTION_MISSING",    # 필요 버전 ≠ 보유 버전인데 판정 없음(오류)
)


def iso(date_yyyymmdd: str | None) -> str | None:
    if date_yyyymmdd is None or pd.isna(date_yyyymmdd):
        return None
    text = str(date_yyyymmdd)
    return f"{text[:4]}-{text[4:6]}-{text[6:8]}" if len(text) == 8 else text


class FinancialAsOf:
    """재무 행(corp_code, bsns_year)의 기준일 금액 버전 선택기. 날짜 입력은 'YYYY-MM-DD'."""

    def __init__(self, financials: pd.DataFrame, links: pd.DataFrame, filings: pd.DataFrame,
                 resolution: pd.DataFrame, versions: pd.DataFrame):

        self.fin = financials.set_index(["corp_code", "bsns_year"])
        self.links = links.set_index(["corp_code", "bsns_year"])
        annual = filings[filings["report_kind"] == "ANNUAL"].copy()
        annual["is_withdrawn"] = annual["is_withdrawn"].astype(str) == "True"
        self.groups = {key: frame for key, frame in annual.groupby(["corp_code", "period_ym"])}
        res = resolution.copy()
        res["as_of"] = res["as_of_date"].map(iso)
        self.resolution = res.drop_duplicates(["corp_code", "bsns_year", "as_of"]) \
            .set_index(["corp_code", "bsns_year", "as_of"])
        self.versions = versions.set_index("rcept_no")
        self.years = financials.groupby("corp_code")["bsns_year"].apply(
            lambda s: sorted(s.astype(int)))

    def required_version(self, corp: str, period_ym: str, as_of: str) -> str | None:

        group = self.groups.get((corp, period_ym))
        if group is None:
            return None
        cutoff = as_of.replace("-", "")
        public = group[(group["rcept_dt"] <= cutoff) & ~group["is_withdrawn"]]
        if public.empty:
            return None
        return public.sort_values(["rcept_dt", "rcept_no"]).iloc[-1]["rcept_no"]

    def select(self, corp: str, bsns_year: int | str, as_of: str) -> dict:

        key = (corp, str(bsns_year))
        base = {"corp_code": corp, "bsns_year": str(bsns_year), "as_of_date": as_of,
                "fs_div": None, "amount_rcept_no": None, "amount_public_date": None,
                "first_public_date": None, "row_status": None,
                **dict.fromkeys(ACCOUNTS)}

        if key not in self.fin.index or key not in self.links.index:
            return {**base, "selection_status": "FINANCIAL_NOT_FOUND"}

        row, link = self.fin.loc[key], self.links.loc[key]
        base.update({"fs_div": row["fs_div"], "row_status": row["financial_data_status"],
                     "first_public_date": iso(link["financial_first_public_date"])})

        if link["fiscal_month_status"] != "VERIFIED":
            return {**base, "selection_status": "FISCAL_MONTH_HOLD"}

        if int(float(link["report_fiscal_month"])) != 12:
            return {**base, "selection_status": "NON_DECEMBER"}

        if base["first_public_date"] is None or base["first_public_date"] > as_of:
            return {**base, "selection_status": "NOT_PUBLIC"}

        required = self.required_version(corp, link["period_ym"], as_of)

        if required == link["rcept_no"]:
            return {**base, "selection_status": "HELD", "amount_rcept_no": required,
                    "amount_public_date": iso(link["rcept_dt"]),
                    **{a: row[a] for a in ACCOUNTS}}

        res_key = (corp, str(bsns_year), as_of)

        if res_key not in self.resolution.index:
            return {**base, "selection_status": "RESOLUTION_MISSING"}

        res = self.resolution.loc[res_key]
        status = res["resolution_status"]

        if status == "HELD":
            return {**base, "selection_status": "HELD", "amount_rcept_no": link["rcept_no"],
                    "amount_public_date": iso(link["rcept_dt"]),
                    **{a: row[a] for a in ACCOUNTS}}

        if status == "RESTORED":
            version = self.versions.loc[res["amount_rcept_no"]]
            return {**base, "selection_status": "RESTORED",
                    "amount_rcept_no": res["amount_rcept_no"],
                    "amount_public_date": iso(res["amount_public_date"]),
                    **{a: version[a] for a in ACCOUNTS}}

        return {**base, "selection_status": "UNRESOLVED"}

    def latest_public_year(self, corp: str, snapshot: str, max_age: int,
                           base_year: int) -> int | None:
        """X3 분모 연도: 기준일까지 최초 공개된 사업연도 중 최신(base_year-max_age 이상)."""

        candidates = []

        for year in self.years.get(corp, []):
            if not base_year - max_age <= year <= base_year:
                continue
            link = self.links.loc[(corp, str(year))] if (corp, str(year)) in self.links.index \
                else None
            first = None if link is None else iso(link["financial_first_public_date"])
            if first is not None and first <= snapshot:
                candidates.append(year)

        return max(candidates) if candidates else None


# ---------------------------------------------------------------------------
# Target (R1/R2 세 값 논리)
# ---------------------------------------------------------------------------

def three_and(left: bool | None, right: bool | None) -> int | None:
    if left is False or right is False:
        return 0
    if left is True and right is True:
        return 1
    return None


def label_target(amounts: dict) -> dict:
    """선택된 재무 금액으로 R1·R2·Target·상태를 계산한다(target_spec §2·§3·§8.1)."""

    op = to_decimal(amounts.get("operating_profit_krw"))
    ocf = to_decimal(amounts.get("operating_cash_flow_krw"))
    ca = to_decimal(amounts.get("current_assets_krw"))
    cl = to_decimal(amounts.get("current_liabilities_krw"))

    op_neg = None if op is None else op < 0
    ocf_neg = None if ocf is None else ocf < 0

    if ca is None or cl is None or ca < 0 or cl < 0:
        liquidity = None
    elif cl == Decimal(0):
        liquidity = False
    else:
        liquidity = ca < cl

    r1 = three_and(op_neg, ocf_neg)
    r2 = three_and(ocf_neg, liquidity)

    if r1 == 1 or r2 == 1:
        target = 1
        status = "CONFIRMED_RISK" if r1 is not None and r2 is not None \
            else "PARTIAL_CONFIRMED_RISK"
    elif r1 == 0 and r2 == 0:
        target, status = 0, "CONFIRMED_NORMAL"
    else:
        target, status = None, "INSUFFICIENT_DATA"

    return {"operating_cashflow_risk_flag": r1, "liquidity_risk_flag": r2,
            "target": target, "target_status": status}
