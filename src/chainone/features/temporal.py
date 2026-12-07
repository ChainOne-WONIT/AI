"""계약·정정·고객 시점(as-of) 선택 (STEP 8-5).

feature_spec §3.1, §6, §10, §11 및 data_mapping §10·§12의 시점 규칙을 구현한다.
Feature 값은 계산하지 않으며, 기준일에 사용할 수 있는 계약 버전·정정 이벤트·고객 식별
근거만 선택하고 제외 사유를 남긴다. 날짜는 'YYYY-MM-DD' 문자열(일 단위, 당일 포함)로 비교한다.
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

import pandas as pd

AMBIGUOUS_ORDER = {"public_date_conflict", "order_unverified", "prior_order_unverified"}
VALID_LINKS = {"original_observed", "linked_revalidated", "linked_new", "linked_changed"}
VALID_RATIO = {"within_tolerance"}
SINGLE_BUYER_TYPES = {"named_company", "public_institution", "foreign_named_candidate",
                      "unclassified"}

CONTRACT_SELECTION_STATUSES = (
    "SELECTED",                 # 기준일 최신 유효 버전 선택
    "HOLD_AMBIGUOUS_ORDER",     # 공개일 충돌·순서 미확정 버전 포함
    "HOLD_BROKEN_CHAIN",        # 직전 버전 미공개·그룹 외·공개 역전
    "HOLD_DUPLICATE_SEQ",       # 공개 버전 순번 중복
)

CORRECTION_CLASSES = (
    "AMOUNT_VERIFIED",          # 정정 전(>0)·후(>=0) 총액 검증
    "AMOUNT_INVALID",           # 검증 금액이나 정정 전 금액 <= 0
    "AMOUNT_UNDETERMINED",      # 금액 후보가 있으나 검증 실패(판정 불가)
    "NO_AMOUNT_CANDIDATE",      # 원천에 금액 후보 없음(비금액 정정 후보, 정책 미승인)
)

BUYER_TIME_CLASSES = (
    "POINT_IN_TIME_USABLE",     # 표준화 매핑 미적용(공시 당시 표기 = 식별키 근거)
    "UNDETERMINED",             # 별칭·유사명 매핑 적용(적용 시점 근거 없음)
    "FUTURE_INFO_POSSIBLE",     # 사명변경·합병 후속명 또는 합병 역할
    "NOT_IDENTIFIABLE",         # 식별키 없음
)


# STEP 8-8 확정 정책 분류(정정 금액 미확정, 공개 체인 미충족 제외)
UNDETERMINED_AMOUNT = {"NO_AMOUNT_CANDIDATE", "AMOUNT_UNDETERMINED", "AMOUNT_INVALID"}
CHAIN_EXCLUDED = {"EXCLUDED_ROOT_NOT_PUBLIC", "EXCLUDED_PREVIOUS_NOT_PUBLIC"}


def customer_reason(restricted: int, unidentified: int) -> str | None:
    """고객 정보 불확실성(시점 근거 부족·식별 불가)을 실제 고객 부재와 구분한다."""

    parts = (["CUSTOMER_TIME_UNCERTAIN"] if restricted else []) + (
        ["CUSTOMER_NOT_IDENTIFIABLE"] if unidentified else [])
    return "|".join(parts) or None


def to_decimal(value) -> Decimal | None:

    if value is None or (isinstance(value, float) and pd.isna(value)) or value is pd.NA:
        return None

    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return None

    return number if number.is_finite() else None


# ---------------------------------------------------------------------------
# 고객 식별 시점 근거
# ---------------------------------------------------------------------------

def normalize_name(value) -> str:
    return re.sub(r"\s", "", str(value))


def classify_buyer_time(contracts: pd.DataFrame, buyer_identity: pd.DataFrame,
                        rename_targets: set[str]) -> pd.Series:
    """계약 행별 고객 식별 시점 근거 등급(rcept_no 인덱스).

    매핑에는 적용 시작일이 없으므로 표준명이 원문 정규화 키와 다르면 당시 근거로 볼 수 없다.
    """

    identity = buyer_identity.set_index("rcept_no")
    frame = contracts[["rcept_no", "buyer_identity_key", "buyer_name_canonical"]].join(
        identity[["buyer_name_match_key", "buyer_merger_role"]], on="rcept_no")
    targets = {normalize_name(name) for name in rename_targets}

    def grade(row) -> str:
        if pd.isna(row.buyer_identity_key):
            return "NOT_IDENTIFIABLE"
        changed = row.buyer_name_canonical != row.buyer_name_match_key
        if pd.notna(row.buyer_merger_role) or (changed
                                               and normalize_name(row.buyer_name_canonical)
                                               in targets):
            return "FUTURE_INFO_POSSIBLE"
        return "UNDETERMINED" if changed else "POINT_IN_TIME_USABLE"

    return pd.Series([grade(row) for row in frame.itertuples()], index=frame["rcept_no"])


# ---------------------------------------------------------------------------
# 계약 버전 as-of 선택
# ---------------------------------------------------------------------------

def select_contract_versions(contracts: pd.DataFrame, as_of: str) -> pd.DataFrame:
    """기준일까지 공개된 버전으로 동일 계약(original_rcept_no) 그룹의 최신 유효 버전을 고른다.

    반환: 그룹당 1행(selection_status, selected_rcept_no, 공개·미래 버전 수).
    공개일 미확정·미연결 정정·근거 없는 연결은 그룹을 만들지 않는다(별도 집계 함수 참조).
    """

    linked = contracts[contracts["original_rcept_no"].notna()
                       & contracts["link_status"].isin(VALID_LINKS)]
    visible = linked[linked["public_date_confirmed"].notna()
                     & (linked["public_date_confirmed"] <= as_of)]

    roots = visible[(visible["filing_role"] == "original")
                    & (visible["rcept_no"] == visible["original_rcept_no"])]
    visible = visible[visible["original_rcept_no"].isin(roots["rcept_no"])]
    future = linked[~linked["rcept_no"].isin(visible["rcept_no"])
                    & linked["original_rcept_no"].isin(roots["rcept_no"])]
    future_counts = future.groupby("original_rcept_no").size()
    if visible.empty:
        return pd.DataFrame(columns=CONTRACT_SELECTION_COLUMNS)

    visible = visible.assign(seq=pd.to_numeric(visible["version_seq"], errors="coerce"))
    public_of = visible.set_index("rcept_no")["public_date_confirmed"]
    group_of = visible.set_index("rcept_no")["original_rcept_no"]
    key = visible["original_rcept_no"]

    ambiguous = (visible["previous_version_status"].isin(AMBIGUOUS_ORDER)
                 | visible["seq"].isna()).groupby(key).any()
    duplicate = visible.duplicated(["original_rcept_no", "seq"], keep=False)
    duplicate = duplicate.groupby(key).any()

    previous = visible["previous_version_rcept_no"]
    chain_ok = (previous.notna() & previous.isin(public_of.index)
                & (previous.map(group_of) == key)
                & (previous.map(public_of) <= visible["public_date_confirmed"]))
    broken = ((visible["filing_role"] == "correction") & ~chain_ok).groupby(key).any()

    status = pd.Series("SELECTED", index=ambiguous.index)
    status[broken] = "HOLD_BROKEN_CHAIN"
    status[duplicate] = "HOLD_DUPLICATE_SEQ"
    status[ambiguous] = "HOLD_AMBIGUOUS_ORDER"

    latest = visible.sort_values(["original_rcept_no", "seq"]).groupby(key).tail(1)
    latest = latest.set_index("original_rcept_no")
    root = roots.set_index("rcept_no")
    selected = status == "SELECTED"

    result = pd.DataFrame({
        "supplier_corp_code": root.loc[status.index, "supplier_corp_code"].to_numpy(),
        "original_rcept_no": status.index,
        "root_public_date": root.loc[status.index, "public_date_confirmed"].to_numpy(),
        "selection_status": status.to_numpy(),
        "selected_rcept_no": latest.loc[status.index, "rcept_no"].where(selected).to_numpy(),
        "selected_public_date": latest.loc[status.index, "public_date_confirmed"]
        .where(selected).to_numpy(),
        "selected_version_seq": latest.loc[status.index, "seq"].where(selected).to_numpy(),
        "visible_versions": visible.groupby(key).size().loc[status.index].to_numpy(),
        "future_versions_excluded": future_counts.reindex(status.index, fill_value=0)
        .to_numpy(),
    })

    return result.reset_index(drop=True)


CONTRACT_SELECTION_COLUMNS = [
    "supplier_corp_code", "original_rcept_no", "root_public_date", "selection_status",
    "selected_rcept_no", "selected_public_date", "selected_version_seq", "visible_versions",
    "future_versions_excluded",
]


def visibility_audit(contracts: pd.DataFrame, as_of: str) -> dict:
    """기준일 기준 계약 행 공개·제외 집계."""

    public = contracts["public_date_confirmed"]
    visible = public.notna() & (public <= as_of)
    correction = contracts["filing_role"] == "correction"
    unlinked = correction & (contracts["original_rcept_no"].isna()
                             | ~contracts["link_status"].isin(VALID_LINKS))

    return {
        "rows_visible": int(visible.sum()),
        "rows_future": int((public > as_of).sum()),
        "rows_public_unconfirmed": int(public.isna().sum()),
        "unlinked_corrections_visible": int((visible & unlinked).sum()),
    }


# ---------------------------------------------------------------------------
# 정정 이벤트
# ---------------------------------------------------------------------------

def classify_corrections(corrections: pd.DataFrame,
                         receipt_quality: pd.DataFrame) -> pd.DataFrame:
    """정정공시별 금액 판정 등급과 변경률."""

    quality = receipt_quality.set_index("rcept_no")["receipt_selection_status"]
    frame = corrections.copy()
    frame["receipt_selection_status"] = frame["rcept_no"].map(quality)

    classes, rates = [], []

    for row in frame.itertuples():
        before = to_decimal(row.before_amount_candidate)
        after = to_decimal(row.after_amount_candidate)

        if before is not None and after is not None:
            if before > 0 and after >= 0:
                classes.append("AMOUNT_VERIFIED")
                rates.append((after - before) / before)
            else:
                classes.append("AMOUNT_INVALID")
                rates.append(None)
        elif row.receipt_selection_status == "NO_SOURCE_CANDIDATE":
            classes.append("NO_AMOUNT_CANDIDATE")
            rates.append(None)
        else:
            classes.append("AMOUNT_UNDETERMINED")
            rates.append(None)

    frame["correction_class"] = classes
    frame["change_rate"] = rates
    frame["is_linked"] = (frame["original_rcept_no"].notna()
                          & frame["link_status"].isin(VALID_LINKS))
    frame["mentions_termination"] = frame["correction_reason_raw"].fillna("").str.contains("해지")
    # 해지는 검증된 정정 후 총액 0일 때만 확정한다. 언급만으로 금액을 0으로 바꾸지 않는다.
    confirmed = (frame["correction_class"] == "AMOUNT_VERIFIED") & frame[
        "after_amount_candidate"].map(lambda v: to_decimal(v) == 0)
    frame["termination_status"] = None
    frame.loc[frame["mentions_termination"], "termination_status"] = "MENTION_ONLY"
    frame.loc[confirmed, "termination_status"] = "CONFIRMED_BY_VERIFIED_AMOUNT"

    return frame


def select_correction_events(classified: pd.DataFrame, contracts: pd.DataFrame,
                             window_start: str, as_of: str,
                             include_unlinked: bool = False) -> pd.DataFrame:
    """기준일 창 [window_start, as_of]에 공개된 정정 이벤트와 사용 여부·제외 사유.

    - 연결 정정: 최초공시와 직전 버전이 기준일까지 공개되어 있어야 한다.
    - 미연결 정정: include_unlinked=False(기본, 독립 유효성 정책 미승인)이면 제외.
    - 동일 계약·동일 전후 금액 재공시는 계약 상태 불변으로 동일 사건이 확인될 때만
      DUPLICATE_REDISCLOSURE로 제외한다(금액 동일만으로 제거하지 않음).
    """

    public = classified["public_date_confirmed"]
    window = classified[public.notna() & (public >= window_start) & (public <= as_of)].copy()
    contract_public = contracts.set_index("rcept_no")["public_date_confirmed"]

    def usage(row) -> str:
        if not row.is_linked:
            return "USED" if include_unlinked else "EXCLUDED_UNLINKED"
        root_public = contract_public.get(row.original_rcept_no)
        if pd.isna(root_public) or root_public > as_of:
            return "EXCLUDED_ROOT_NOT_PUBLIC"
        previous = row.previous_version_rcept_no
        if pd.notna(previous):
            previous_public = contract_public.get(previous)
            if pd.isna(previous_public) or previous_public > row.public_date_confirmed:
                return "EXCLUDED_PREVIOUS_NOT_PUBLIC"
        return "USED"

    window["event_usage"] = [usage(row) for row in window.itertuples()]

    verified = window[(window["event_usage"] == "USED")
                      & (window["correction_class"] == "AMOUNT_VERIFIED")
                      & window["is_linked"]]
    ordered = verified.sort_values(["public_date_confirmed", "rcept_no"])
    same_pair = ordered.duplicated(["original_rcept_no", "before_amount_candidate",
                                    "after_amount_candidate"], keep="first")

    # 동일 사건 확인: 직전 버전과 해당 버전의 계약 총액이 이미 정정 후 금액과 같아야 한다
    # (계약 상태 변화 없음 = 앞선 정정의 재공시). 금액 쌍 동일만으로는 제거하지 않는다.
    amount = contracts.set_index("rcept_no")["contract_amount_krw"].map(to_decimal)
    after = ordered["after_amount_candidate"].map(to_decimal)
    unchanged = ((ordered["previous_version_rcept_no"].map(amount) == after)
                 & (ordered["rcept_no"].map(amount) == after))
    confirmed = same_pair & unchanged.fillna(False).astype(bool)

    window["same_pair_status"] = None
    window.loc[ordered.index[same_pair.to_numpy()], "same_pair_status"] = "DISTINCT_EVENT_KEPT"
    window.loc[ordered.index[confirmed.to_numpy()], "same_pair_status"] = "CONFIRMED_SAME_EVENT"
    window.loc[ordered.index[confirmed.to_numpy()], "event_usage"] = "DUPLICATE_REDISCLOSURE"

    return window
