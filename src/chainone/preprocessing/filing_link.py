"""사업보고서 공시목록 정규화 및 재무 접수번호 연결.

- 보고서명 앞 대괄호 표기([기재정정] 등)로 정정 여부를 판정하고 "(YYYY.MM)"에서 보고 기간을 읽는다.
- 같은 기업·같은 보고 기간의 최초 제출본(정정 아님 중 최초 접수)과 현재 버전(최종 접수)을 구분한다.
- 재무 rcept_no를 공시목록과 연결해 접수일·보고 기간·정정 여부를 검증한다.
공시목록만으로 과거 재무 금액을 복원하거나 현재 결산월을 과거에 소급 적용하지 않는다.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd

REPORT_NAME_PATTERN = re.compile(
    r"^(?P<tags>(?:\[[^\]]+\])*)\s*(?P<base>.*?)\s*\((?P<year>\d{4})\.(?P<month>\d{2})\)\s*$"
)
TAG_PATTERN = re.compile(r"\[([^\]]+)\]")

FILING_COLUMNS = [
    "corp_code",
    "rcept_no",
    "rcept_dt",
    "report_nm",
    "report_base_nm",
    "report_kind",
    "report_tags",
    "is_amendment",
    "rm",
    "is_withdrawn",
    "period_ym",
    "period_year",
    "period_month",
    "flr_nm",
    "original_rcept_no",
    "original_rcept_dt",
    "latest_rcept_no",
    "latest_rcept_dt",
    "version_count",
    "version_seq",
]

LINK_STATUSES = (
    "MATCHED",            # 재무 rcept_no가 공시목록에 존재
    "NOT_IN_LIST",        # 공시목록 수집 기업이나 rcept_no 없음
    "CORP_NOT_COLLECTED", # 공시목록 미수집 기업
)

REPORT_KINDS = {
    "사업보고서": "ANNUAL",
    "반기보고서": "HALF",
    "분기보고서": "QUARTER",
}  # 그 외(제출기한연장신고서 등)는 OTHER

# list.json은 pblntf_detail_ty=A001을 지정해도 반기·분기보고서를 함께 반환하므로(Pilot 확인)
# 보고서명으로 종류를 판정한다.

FISCAL_MONTH_CHECKS = (
    "SAME_AS_CURRENT",     # 보고 기간 월 == 현재 acc_mt
    "DIFFERS_FROM_CURRENT",# 보고 기간 월 != 현재 acc_mt (결산월 변경 또는 기간 불일치)
    "NOT_AVAILABLE",       # 보고 기간 또는 acc_mt 없음
)


def parse_report_name(report_nm: str) -> dict:
    """보고서명에서 정정 표기와 보고 기간(YYYY.MM)을 분리한다. 형식이 다르면 기간은 None."""

    text = (report_nm or "").strip()
    match = REPORT_NAME_PATTERN.match(text)

    if match is None:
        tags = TAG_PATTERN.findall(text)
        return {"report_base_nm": TAG_PATTERN.sub("", text).strip(), "report_tags": tags,
                "is_amendment": any("정정" in tag for tag in tags),
                "period_year": None, "period_month": None, "period_ym": None}

    tags = TAG_PATTERN.findall(match["tags"])
    month = int(match["month"])
    valid = 1 <= month <= 12

    return {
        "report_base_nm": match["base"].strip(),
        "report_tags": tags,
        "is_amendment": any("정정" in tag for tag in tags),
        "period_year": int(match["year"]) if valid else None,
        "period_month": month if valid else None,
        "period_ym": f"{match['year']}.{match['month']}" if valid else None,
    }


def load_filing_rows(raw_dir: str | Path, corp_codes: list[str]) -> list[dict]:
    """페이지 캐시에서 공시 행을 읽는다(history 제외)."""

    rows = []

    for corp_code in corp_codes:
        for path in sorted((Path(raw_dir) / corp_code).glob("page_*.json")):
            response = json.loads(path.read_text(encoding="utf-8"))["response"]

            if response.get("status") != "000":
                continue

            for item in response["list"]:
                rows.append({"corp_code": corp_code, **item})

    return rows


def build_filing_table(rows: list[dict]) -> pd.DataFrame:

    records = []

    for row in rows:
        parsed = parse_report_name(row.get("report_nm"))
        rm = row.get("rm") or ""
        records.append({
            "corp_code": row["corp_code"],
            "rcept_no": row.get("rcept_no"),
            "rcept_dt": row.get("rcept_dt"),
            "report_nm": row.get("report_nm"),
            "report_base_nm": parsed["report_base_nm"],
            "report_kind": REPORT_KINDS.get(parsed["report_base_nm"], "OTHER"),
            "report_tags": "|".join(parsed["report_tags"]) or None,
            "is_amendment": parsed["is_amendment"],
            "rm": rm or None,
            "is_withdrawn": "철" in rm,
            "period_ym": parsed["period_ym"],
            "period_year": parsed["period_year"],
            "period_month": parsed["period_month"],
            "flr_nm": row.get("flr_nm"),
        })

    frame = pd.DataFrame(records, columns=FILING_COLUMNS[:14])

    if frame.empty:
        return pd.DataFrame(columns=FILING_COLUMNS)

    frame = frame.sort_values(["corp_code", "report_kind", "period_ym", "rcept_dt", "rcept_no"],
                              na_position="last").reset_index(drop=True)

    for column in FILING_COLUMNS[14:]:
        frame[column] = None

    keyed = frame["period_ym"].notna()

    for _, group in frame[keyed].groupby(["corp_code", "report_kind", "period_ym"], sort=False):
        live = group[~group["is_withdrawn"]]
        originals = live[~live["is_amendment"]]
        latest = live.iloc[-1] if len(live) else None
        original = originals.iloc[0] if len(originals) else None

        frame.loc[group.index, "version_count"] = len(group)
        frame.loc[group.index, "version_seq"] = range(1, len(group) + 1)

        if original is not None:
            frame.loc[group.index, "original_rcept_no"] = original["rcept_no"]
            frame.loc[group.index, "original_rcept_dt"] = original["rcept_dt"]

        if latest is not None:
            frame.loc[group.index, "latest_rcept_no"] = latest["rcept_no"]
            frame.loc[group.index, "latest_rcept_dt"] = latest["rcept_dt"]

    return frame[FILING_COLUMNS]


def fiscal_month_check(period_month, acc_mt) -> str:

    if pd.isna(period_month) or acc_mt is None or pd.isna(acc_mt) or acc_mt == "":
        return "NOT_AVAILABLE"

    return "SAME_AS_CURRENT" if int(period_month) == int(acc_mt) else "DIFFERS_FROM_CURRENT"


def link_financials(
    financials: pd.DataFrame,
    filings: pd.DataFrame,
    collected_corps: set[str],
    acc_mt: dict[str, str],
) -> pd.DataFrame:
    """재무 행(corp_code, bsns_year, rcept_no)을 공시목록과 연결한다."""

    columns = ["rcept_no", "rcept_dt", "report_nm", "report_kind", "is_amendment", "is_withdrawn",
               "period_ym", "period_year", "period_month", "original_rcept_no",
               "original_rcept_dt", "latest_rcept_no", "latest_rcept_dt", "version_count"]

    base = financials[["corp_code", "corp_name", "bsns_year", "rcept_no"]].copy()
    merged = base.merge(filings[columns], on="rcept_no", how="left")

    def status(row) -> str:
        if row["corp_code"] not in collected_corps:
            return "CORP_NOT_COLLECTED"
        return "MATCHED" if pd.notna(row["rcept_dt"]) else "NOT_IN_LIST"

    merged["link_status"] = merged.apply(status, axis=1)
    matched = merged["link_status"] == "MATCHED"

    merged["rcept_dt_matches_rcept_no"] = None
    merged.loc[matched, "rcept_dt_matches_rcept_no"] = (
        merged.loc[matched, "rcept_dt"] == merged.loc[matched, "rcept_no"].str[:8]
    )

    merged["period_year_minus_bsns_year"] = None
    merged.loc[matched, "period_year_minus_bsns_year"] = (
        merged.loc[matched, "period_year"].astype("Int64")
        - merged.loc[matched, "bsns_year"].astype(int)
    )

    merged["is_latest_version"] = None
    merged.loc[matched, "is_latest_version"] = (
        merged.loc[matched, "rcept_no"] == merged.loc[matched, "latest_rcept_no"]
    )

    # 공개일: 정확히 매칭된 공시(현재 금액 버전)의 rcept_dt. 최초 공개일: 같은 보고 기간
    # 최초 제출본의 rcept_dt. 둘이 다르면 기준일에 따라 이전 버전 금액이 필요할 수 있다.
    annual = matched & (merged["report_kind"] == "ANNUAL")
    valid_dt = merged["rcept_dt"].fillna("").str.fullmatch(r"\d{8}")
    public_ok = annual & valid_dt

    merged["financial_public_date"] = merged["rcept_dt"].where(public_ok)
    merged["financial_first_public_date"] = merged["original_rcept_dt"].where(public_ok)
    merged["public_date_status"] = public_ok.map({True: "VERIFIED", False: "UNVERIFIED"})
    merged["version_differs_from_original"] = None
    merged.loc[public_ok, "version_differs_from_original"] = (
        merged.loc[public_ok, "original_rcept_no"] != merged.loc[public_ok, "rcept_no"]
    )

    periods = annual_periods(filings)
    merged["prior_annual_period_ym"] = [
        prior_period(periods.get(corp, []), ym) if ok else None
        for corp, ym, ok in zip(merged["corp_code"], merged["period_ym"], annual, strict=True)
    ]
    merged["fiscal_period_months"] = [
        months_between(prior, ym) for prior, ym
        in zip(merged["prior_annual_period_ym"], merged["period_ym"], strict=True)
    ]

    reasons = [
        fiscal_month_reason(row, periods) for row in merged.to_dict("records")
    ]
    merged["fiscal_month_reason"] = reasons
    merged["fiscal_month_status"] = [
        "VERIFIED" if reason == "REPORT_PERIOD" else "UNVERIFIED" for reason in reasons
    ]
    merged["report_fiscal_month"] = merged["period_month"].where(
        merged["fiscal_month_status"] == "VERIFIED"
    ).astype("Int64")

    # 현재 acc_mt는 비교용으로만 기록하며 과거 연도에 적용하지 않는다.
    merged["current_acc_mt"] = merged["corp_code"].map(acc_mt)
    merged["fiscal_month_check"] = [
        fiscal_month_check(month, current) if is_matched else "NOT_AVAILABLE"
        for month, current, is_matched in zip(
            merged["report_fiscal_month"], merged["current_acc_mt"], matched, strict=True
        )
    ]

    return merged


def annual_periods(filings: pd.DataFrame) -> dict[str, list[str]]:
    """기업별 사업보고서 보고 기간(철회 제외) 목록."""

    live = filings[(filings["report_kind"] == "ANNUAL") & ~filings["is_withdrawn"].astype(bool)
                   & filings["period_ym"].notna()]

    return {corp: sorted(set(group["period_ym"])) for corp, group in live.groupby("corp_code")}


def prior_period(periods: list[str], period_ym) -> str | None:

    if period_ym is None or pd.isna(period_ym):
        return None

    earlier = [period for period in periods if period < period_ym]

    return earlier[-1] if earlier else None


def months_between(start, end) -> int | None:

    if start is None or end is None or pd.isna(start) or pd.isna(end):
        return None

    (y1, m1), (y2, m2) = (map(int, start.split(".")), map(int, end.split(".")))

    return (y2 - y1) * 12 + (m2 - m1)


def fiscal_month_reason(row: dict, periods: dict[str, list[str]]) -> str:
    """보고서 보고 기간으로 해당 사업연도 결산월을 판정한다. 근거 부족·충돌은 UNVERIFIED."""

    if row["link_status"] != "MATCHED":
        return "NOT_MATCHED"

    if row["report_kind"] != "ANNUAL":
        return "NOT_ANNUAL_REPORT"

    if row["period_ym"] is None or pd.isna(row["period_ym"]):
        return "PERIOD_MISSING"

    if int(row["period_year"]) != int(row["bsns_year"]):
        return "PERIOD_YEAR_MISMATCH"

    same_year = [p for p in periods.get(row["corp_code"], []) if p[:4] == row["period_ym"][:4]]

    if len(same_year) > 1:
        return "MULTIPLE_ANNUAL_PERIODS_IN_YEAR"

    months = row["fiscal_period_months"]

    if months is not None and not pd.isna(months) and int(months) != 12:
        return "FISCAL_PERIOD_NOT_12_MONTHS"

    return "REPORT_PERIOD"


def feature_snapshot_dates(base_years: list[int]) -> list[str]:
    return [f"{year}1231" for year in base_years]


def version_as_of(filings_group: pd.DataFrame, as_of: str) -> pd.Series | None:
    """기준일까지 공개된(철회 제외) 같은 보고서의 최신 버전."""

    public = filings_group[(filings_group["rcept_dt"] <= as_of)
                           & ~filings_group["is_withdrawn"].astype(bool)]

    return public.sort_values(["rcept_dt", "rcept_no"]).iloc[-1] if len(public) else None


def select_restoration_targets(
    links: pd.DataFrame,
    filings: pd.DataFrame,
    base_years: list[int],
    feature_max_age: int,
    label_cutoffs: list[str],
) -> pd.DataFrame:
    """기준일 시점에 사용될 재무 행 중, 기준일에 필요한 버전이 보유 버전과 다른 경우를 선별한다.

    필요 버전 = 기준일까지 공개된(철회 제외) 같은 보고서의 최신 버전.

    Feature(X3): 스냅샷 t-12-31까지 최초 공개된 사업연도 중 최신(최대 경과 feature_max_age년).
    Target: target_year = base_year + 1 재무를 각 label_cutoff에 적용.
    """

    usable = links[links["public_date_status"] == "VERIFIED"].copy()
    usable["bsns_year_int"] = usable["bsns_year"].astype(int)

    uses = []

    for _, group in usable.groupby("corp_code"):
        for base_year in base_years:
            as_of = f"{base_year}1231"
            public = group[(group["financial_first_public_date"] <= as_of)
                           & (group["bsns_year_int"] >= base_year - feature_max_age)
                           & (group["bsns_year_int"] <= base_year)]

            if len(public):
                row = public.sort_values("bsns_year_int").iloc[-1]
                uses.append((row, "FEATURE_SNAPSHOT", as_of, base_year))

        for _, row in group.iterrows():
            for cutoff in label_cutoffs:
                if row["financial_first_public_date"] <= cutoff:
                    uses.append((row, "TARGET_LABEL_CUTOFF", cutoff, row["bsns_year_int"] - 1))

    groups = {
        key: frame for key, frame
        in filings[filings["report_kind"] == "ANNUAL"].groupby(["corp_code", "period_ym"])
    }

    records = []

    for row, role, as_of, base_year in uses:
        required = version_as_of(groups[(row["corp_code"], row["period_ym"])], as_of)

        if required is not None and required["rcept_no"] == row["rcept_no"]:
            continue  # 기준일에 필요한 버전 = 보유 버전: 복원 불필요

        if row["financial_public_date"] > as_of:
            reason = "HELD_PUBLISHED_AFTER_AS_OF"   # 보유 버전이 기준일 이후 공개
        else:
            reason = "NEWER_VERSION_BY_AS_OF"       # 기준일까지 보유본보다 새 버전 공개

        records.append({
            "corp_code": row["corp_code"],
            "bsns_year": row["bsns_year"],
            "base_year": base_year,
            "usage_role": role,
            "as_of_date": as_of,
            "restoration_reason": reason,
            "held_rcept_no": row["rcept_no"],
            "held_public_date": row["financial_public_date"],
            "restore_rcept_no": None if required is None else required["rcept_no"],
            "restore_public_date": None if required is None else required["rcept_dt"],
            "restore_report_nm": None if required is None else required["report_nm"],
            "prior_version_status": "AVAILABLE" if required is not None else "NO_PRIOR_VERSION",
            "fiscal_month_status": row["fiscal_month_status"],
            "report_fiscal_month": row["report_fiscal_month"],
        })

    return pd.DataFrame(records, columns=RESTORATION_COLUMNS)


RESTORATION_COLUMNS = [
    "corp_code", "bsns_year", "base_year", "usage_role", "as_of_date", "restoration_reason",
    "held_rcept_no",
    "held_public_date", "restore_rcept_no", "restore_public_date", "restore_report_nm",
    "prior_version_status", "fiscal_month_status", "report_fiscal_month",
]
