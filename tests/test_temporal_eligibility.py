"""STEP 8-5~8-7 시점 검증·학습 적격성 모듈 테스트."""

from __future__ import annotations

import pandas as pd
import pytest

from chainone.features.eligibility import (
    evaluate,
    feature_availability,
    grade,
    quality_checks,
    summarize,
)
from chainone.features.financial_asof import FinancialAsOf, label_target
from chainone.features.temporal import (
    classify_buyer_time,
    classify_corrections,
    select_contract_versions,
    select_correction_events,
)

ACC = ["revenue_krw", "operating_profit_krw", "operating_cash_flow_krw",
       "current_assets_krw", "current_liabilities_krw"]


def contract(rcept, original, public, seq, role="correction", previous=None, **extra):
    row = {"rcept_no": rcept, "supplier_corp_code": "C1", "original_rcept_no": original,
           "link_status": "linked_changed" if role == "correction" else "original_observed",
           "public_date_confirmed": public, "filing_role": role, "version_seq": str(seq),
           "previous_version_status": None, "previous_version_rcept_no": previous,
           "buyer_identity_key": "B1", "buyer_name_canonical": "가", "contract_amount_krw": "100",
           "contract_start_date": "2020-01-01", "contract_end_date": "2020-12-31",
           "contract_to_revenue_pct": "10", "contract_ratio_quality_status": "within_tolerance"}
    row.update(extra)
    return row


def chain() -> pd.DataFrame:
    return pd.DataFrame([
        contract("R0", "R0", "2020-03-01", 1, role="original"),
        contract("R1", "R0", "2020-12-31", 2, previous="R0"),
        contract("R2", "R0", "2021-01-01", 3, previous="R1"),
    ])


# ---------------------------------------------------------------------------
# 계약 버전 선택
# ---------------------------------------------------------------------------

def test_contract_boundary_inclusive_and_future_excluded():
    sel = select_contract_versions(chain(), "2020-12-31").iloc[0]
    assert sel["selection_status"] == "SELECTED"
    assert sel["selected_rcept_no"] == "R1"           # 당일 공개 포함
    assert sel["future_versions_excluded"] == 1       # 다음 날 공개 제외


def test_contract_latest_after_boundary_and_before_root():
    assert select_contract_versions(chain(), "2021-01-01").iloc[0]["selected_rcept_no"] == "R2"
    assert select_contract_versions(chain(), "2020-02-29").empty


def test_contract_holds():
    ambiguous = chain()
    ambiguous.loc[1, "previous_version_status"] = "order_unverified"
    assert select_contract_versions(ambiguous, "2021-12-31").iloc[0]["selection_status"] \
        == "HOLD_AMBIGUOUS_ORDER"

    broken = chain()
    broken.loc[2, "previous_version_rcept_no"] = "RX"
    sel = select_contract_versions(broken, "2021-12-31").iloc[0]
    assert sel["selection_status"] == "HOLD_BROKEN_CHAIN" and pd.isna(sel["selected_rcept_no"])

    duplicate = chain()
    duplicate.loc[2, "version_seq"] = "2"
    assert select_contract_versions(duplicate, "2021-12-31").iloc[0]["selection_status"] \
        == "HOLD_DUPLICATE_SEQ"


def test_unlinked_correction_not_grouped():
    frame = chain()
    frame.loc[1, "link_status"] = "unlinked"
    sel = select_contract_versions(frame, "2020-12-31").iloc[0]
    assert sel["selected_rcept_no"] == "R0" and sel["visible_versions"] == 1


# ---------------------------------------------------------------------------
# 정정 이벤트·고객 시점 근거
# ---------------------------------------------------------------------------

def corrections_frame() -> pd.DataFrame:
    base = {"supplier_corp_code": "C1", "original_rcept_no": "R0",
            "link_status": "linked_changed", "previous_version_rcept_no": "R0",
            "correction_reason_raw": None}
    rows = [
        {**base, "rcept_no": "E1", "public_date_confirmed": "2020-05-01",
         "before_amount_candidate": "100", "after_amount_candidate": "50"},
        {**base, "rcept_no": "E2", "public_date_confirmed": "2020-06-01",
         "before_amount_candidate": "100", "after_amount_candidate": "50"},
        {**base, "rcept_no": "E3", "public_date_confirmed": "2020-07-01",
         "before_amount_candidate": None, "after_amount_candidate": None,
         "correction_reason_raw": "계약 해지"},
        {**base, "rcept_no": "E4", "public_date_confirmed": "2020-08-01",
         "before_amount_candidate": None, "after_amount_candidate": None,
         "link_status": "unlinked"},
        {**base, "rcept_no": "E5", "public_date_confirmed": "2021-01-01",
         "before_amount_candidate": "100", "after_amount_candidate": "80"},
        {**base, "rcept_no": "E6", "public_date_confirmed": "2020-09-01",
         "before_amount_candidate": "0", "after_amount_candidate": "10"},
    ]
    quality = pd.DataFrame({"rcept_no": ["E3", "E4"],
                            "receipt_selection_status": ["NO_SOURCE_CANDIDATE",
                                                         "NO_VALID_CANDIDATE"]})
    return classify_corrections(pd.DataFrame(rows), quality)


def test_correction_classes_and_termination():
    frame = corrections_frame().set_index("rcept_no")
    assert frame.loc["E1", "correction_class"] == "AMOUNT_VERIFIED"
    assert frame.loc["E1", "change_rate"] == pytest.approx(-0.5)
    assert frame.loc["E3", "correction_class"] == "NO_AMOUNT_CANDIDATE"
    assert frame.loc["E3", "mentions_termination"]
    assert frame.loc["E4", "correction_class"] == "AMOUNT_UNDETERMINED"
    assert frame.loc["E6", "correction_class"] == "AMOUNT_INVALID"


def test_correction_window_unlinked_and_same_pair_kept():
    events = select_correction_events(corrections_frame(), chain(), "2019-01-01", "2020-12-31")
    frame = events.set_index("rcept_no")
    usage = frame["event_usage"]
    assert "E5" not in usage.index                      # 기준일 이후
    assert usage["E1"] == "USED"
    assert usage["E2"] == "USED"                        # 금액 쌍 동일만으로 제거하지 않음
    assert frame.loc["E2", "same_pair_status"] == "DISTINCT_EVENT_KEPT"
    assert usage["E4"] == "EXCLUDED_UNLINKED"
    included = select_correction_events(corrections_frame(), chain(), "2019-01-01",
                                        "2020-12-31", include_unlinked=True)
    assert included.set_index("rcept_no").loc["E4", "event_usage"] == "USED"


def test_confirmed_same_event_redisclosure_deduplicated():
    contracts = pd.concat([chain(), pd.DataFrame([
        contract("E1", "R0", "2020-05-01", 4, previous="R0", contract_amount_krw="50"),
        contract("E2", "R0", "2020-06-01", 5, previous="E1", contract_amount_krw="50"),
    ])], ignore_index=True)
    classified = corrections_frame()
    classified.loc[classified["rcept_no"] == "E2", "previous_version_rcept_no"] = "E1"
    events = select_correction_events(classified, contracts, "2019-01-01", "2020-12-31")
    frame = events.set_index("rcept_no")
    assert frame.loc["E2", "event_usage"] == "DUPLICATE_REDISCLOSURE"
    assert frame.loc["E2", "same_pair_status"] == "CONFIRMED_SAME_EVENT"
    assert frame.loc["E1", "event_usage"] == "USED"


def test_termination_requires_verified_zero():
    frame = corrections_frame()
    assert frame.set_index("rcept_no").loc["E3", "termination_status"] == "MENTION_ONLY"
    assert frame.set_index("rcept_no").loc["E3", "change_rate"] is None   # 0으로 대체 안 함
    extra = pd.DataFrame([{"rcept_no": "T1", "supplier_corp_code": "C1",
                           "original_rcept_no": "R0", "link_status": "linked_changed",
                           "previous_version_rcept_no": "R0",
                           "public_date_confirmed": "2020-05-01",
                           "before_amount_candidate": "100", "after_amount_candidate": "0",
                           "correction_reason_raw": "계약 해지"}])
    confirmed = classify_corrections(extra, pd.DataFrame(columns=["rcept_no",
                                                                  "receipt_selection_status"]))
    assert confirmed.loc[0, "termination_status"] == "CONFIRMED_BY_VERIFIED_AMOUNT"
    assert confirmed.loc[0, "change_rate"] == -1


def test_correction_root_not_public():
    contracts = chain()
    contracts.loc[0, "public_date_confirmed"] = "2020-10-01"
    events = select_correction_events(corrections_frame(), contracts, "2019-01-01",
                                      "2020-06-30")
    assert set(events["event_usage"]) == {"EXCLUDED_PREVIOUS_NOT_PUBLIC"} or \
        set(events["event_usage"]) == {"EXCLUDED_ROOT_NOT_PUBLIC"}
    assert (events["event_usage"] != "USED").all()


def test_buyer_time_classes():
    contracts = pd.DataFrame({
        "rcept_no": ["A", "B", "C", "D", "E"],
        "buyer_identity_key": ["k1", "k2", "k3", None, "k5"],
        "buyer_name_canonical": ["삼성", "엘지", "신사명", None, "현대"],
    })
    identity = pd.DataFrame({
        "rcept_no": ["A", "B", "C", "D", "E"],
        "buyer_name_match_key": ["삼성", "LG", "구사명", None, "현대"],
        "buyer_merger_role": [None, None, None, None, "predecessor"],
    })
    grades = classify_buyer_time(contracts, identity, {"신사명"})
    assert grades.to_dict() == {"A": "POINT_IN_TIME_USABLE", "B": "UNDETERMINED",
                                "C": "FUTURE_INFO_POSSIBLE", "D": "NOT_IDENTIFIABLE",
                                "E": "FUTURE_INFO_POSSIBLE"}


# ---------------------------------------------------------------------------
# 재무 as-of 선택
# ---------------------------------------------------------------------------

def fin_fixture(fiscal_status="VERIFIED", fiscal_month="12") -> FinancialAsOf:
    amounts = {"revenue_krw": "1000", "operating_profit_krw": "-1",
               "operating_cash_flow_krw": "-1", "current_assets_krw": "5",
               "current_liabilities_krw": "10"}
    financials = pd.DataFrame([
        {"corp_code": "C1", "bsns_year": "2020", "fs_div": "CFS",
         "financial_data_status": "COMPLETE", **amounts},
        {"corp_code": "C1", "bsns_year": "2021", "fs_div": "CFS",
         "financial_data_status": "COMPLETE", **amounts},
    ])
    links = pd.DataFrame([
        {"corp_code": "C1", "bsns_year": "2020", "rcept_no": "F20B", "rcept_dt": "20220601",
         "financial_first_public_date": "20210315", "fiscal_month_status": fiscal_status,
         "report_fiscal_month": fiscal_month, "period_ym": "202012"},
        {"corp_code": "C1", "bsns_year": "2021", "rcept_no": "F21A", "rcept_dt": "20220315",
         "financial_first_public_date": "20220315", "fiscal_month_status": "VERIFIED",
         "report_fiscal_month": "12", "period_ym": "202112"},
    ])
    filings = pd.DataFrame([
        {"corp_code": "C1", "period_ym": "202012", "report_kind": "ANNUAL",
         "is_withdrawn": "False", "rcept_dt": "20210315", "rcept_no": "F20A"},
        {"corp_code": "C1", "period_ym": "202012", "report_kind": "ANNUAL",
         "is_withdrawn": "False", "rcept_dt": "20220601", "rcept_no": "F20B"},
        {"corp_code": "C1", "period_ym": "202112", "report_kind": "ANNUAL",
         "is_withdrawn": "False", "rcept_dt": "20220315", "rcept_no": "F21A"},
    ])
    resolution = pd.DataFrame([
        {"corp_code": "C1", "bsns_year": "2020", "as_of_date": "20211231",
         "resolution_status": "RESTORED", "amount_rcept_no": "F20A",
         "amount_public_date": "20210315", "skipped_attachment_rcept_nos": None},
        {"corp_code": "C1", "bsns_year": "2020", "as_of_date": "20210630",
         "resolution_status": "UNRESOLVED", "amount_rcept_no": None,
         "amount_public_date": None, "skipped_attachment_rcept_nos": None},
    ])
    versions = pd.DataFrame([{"rcept_no": "F20A", **amounts, "revenue_krw": "900",
                              "current_assets_krw": None}])
    return FinancialAsOf(financials, links, filings, resolution, versions)


def test_financial_asof_statuses():
    fin = fin_fixture()
    assert fin.select("C1", 2020, "2022-12-31")["selection_status"] == "HELD"
    restored = fin.select("C1", 2020, "2021-12-31")
    assert restored["selection_status"] == "RESTORED"
    assert restored["revenue_krw"] == "900" and pd.isna(restored["current_assets_krw"])
    assert fin.select("C1", 2020, "2021-06-30")["selection_status"] == "UNRESOLVED"
    assert fin.select("C1", 2020, "2021-03-14")["selection_status"] == "NOT_PUBLIC"
    assert fin.select("C1", 2020, "2021-09-30")["selection_status"] == "RESOLUTION_MISSING"
    assert fin.select("C1", 2019, "2022-12-31")["selection_status"] == "FINANCIAL_NOT_FOUND"
    assert fin_fixture("UNVERIFIED").select("C1", 2020, "2022-12-31")["selection_status"] \
        == "FISCAL_MONTH_HOLD"
    assert fin_fixture(fiscal_month="3").select("C1", 2020, "2022-12-31")[
        "selection_status"] == "NON_DECEMBER"


def test_latest_public_year_uses_first_public_date():
    fin = fin_fixture()
    assert fin.latest_public_year("C1", "2021-12-31", 2, 2021) == 2020
    assert fin.latest_public_year("C1", "2022-12-31", 2, 2022) == 2021
    assert fin.latest_public_year("C1", "2020-12-31", 2, 2020) is None


@pytest.mark.parametrize("op, ocf, ca, cl, target, status", [
    ("-1", "-1", "10", "5", 1, "CONFIRMED_RISK"),
    ("1", "-1", "5", "10", 1, "CONFIRMED_RISK"),
    ("1", "1", "5", "10", 0, "CONFIRMED_NORMAL"),
    ("1", "-1", "5", "0", 0, "CONFIRMED_NORMAL"),          # CL=0 → 유동성 위험 0
    ("1", "-1", "-5", "10", None, "INSUFFICIENT_DATA"),   # 음수 CA → NULL
    ("-1", "-1", None, None, 1, "PARTIAL_CONFIRMED_RISK"),
    (None, "1", None, None, 0, "CONFIRMED_NORMAL"),
    (None, None, "5", "10", None, "INSUFFICIENT_DATA"),
])
def test_label_target_truth_table(op, ocf, ca, cl, target, status):
    result = label_target({"operating_profit_krw": op, "operating_cash_flow_krw": ocf,
                           "current_assets_krw": ca, "current_liabilities_krw": cl})
    assert result["target"] == target and result["target_status"] == status


# ---------------------------------------------------------------------------
# Feature 사용 가능 여부·통합
# ---------------------------------------------------------------------------

def test_grade():
    assert grade(0, 0) == "UNAVAILABLE"
    assert grade(0, 0, "NO_EVENTS_CONFIRMED") == "NO_EVENTS_CONFIRMED"
    assert grade(1, 2) == "PARTIAL" and grade(2, 2) == "COMPLETE" and grade(0, 2) \
        == "UNAVAILABLE"


def test_partial_missing_keeps_snapshot_available():
    columns = ["x12_total", "x12_valid", "held", "overlap", "overlap_amount_valid",
               "identified", "identified_amount", "restricted", "unidentified_overlap"]
    state = pd.DataFrame([[2, 1, 0, 2, 1, 1, 1, 0, 1]], columns=columns, index=["C1"])
    state["customers"] = [frozenset({"B1"})]
    rows = feature_availability("C1", 2020, {2020: state}, pd.DataFrame(),
                                {"status": "NO_PUBLIC_FINANCIAL"})
    status = {r["feature"]: r["availability_status"] for r in rows}
    assert status["max_contract_ratio_3y"] == "PARTIAL"
    assert status["annual_revenue_contribution"] == "UNAVAILABLE"
    assert status["customer_concentration_hhi"] == "PARTIAL"
    assert status["new_customer_ratio"] == "UNAVAILABLE"           # 과거 연도 미재현
    assert status["major_contract_correction_count"] == "NO_EVENTS_CONFIRMED"
    assert sum(s != "UNAVAILABLE" for s in status.values()) > 0
    reason = {r["feature"]: r["reason"] for r in rows}
    assert reason["customer_count"] == "CUSTOMER_NOT_IDENTIFIABLE"


def availability_for(state_values, corrections=None):
    columns = ["x12_total", "x12_valid", "held", "overlap", "overlap_amount_valid",
               "identified", "identified_amount", "restricted", "unidentified_overlap"]
    state = pd.DataFrame([state_values], columns=columns, index=["C1"])
    state["customers"] = [None]
    rows = feature_availability("C1", 2020, {2020: state},
                                pd.DataFrame() if corrections is None else corrections,
                                {"status": "VALID"})
    return {r["feature"]: (r["availability_status"], r["reason"]) for r in rows}


def test_customer_uncertainty_distinct_from_absence():
    uncertain = availability_for([0, 0, 0, 1, 1, 0, 0, 1, 0])     # 시점 근거 없는 고객만
    assert uncertain["customer_count"] == ("UNAVAILABLE", "CUSTOMER_TIME_UNCERTAIN")
    assert uncertain["customer_concentration_hhi"] == ("UNAVAILABLE",
                                                       "CUSTOMER_TIME_UNCERTAIN")
    absent = availability_for([0, 0, 0, 0, 0, 0, 0, 0, 0])        # 중첩 계약 없음
    assert absent["customer_count"] == ("NO_EVENTS_CONFIRMED", None)
    assert absent["customer_concentration_hhi"] == ("UNAVAILABLE", "NO_OVERLAP_CONTRACT")


@pytest.mark.parametrize("counts, expected", [
    ({}, ("NO_EVENTS_CONFIRMED", None)),
    ({"n_undetermined": 1}, ("UNAVAILABLE", "AMOUNT_CHANGE_UNDETERMINED")),
    ({"n_unlinked_excluded": 2}, ("UNAVAILABLE", "UNLINKED_CORRECTIONS_EXCLUDED")),
    ({"n_verified": 1}, ("COMPLETE", None)),
    ({"n_verified": 1, "n_undetermined": 1, "n_unlinked_excluded": 1},
     ("PARTIAL", "AMOUNT_CHANGE_UNDETERMINED|UNLINKED_CORRECTIONS_EXCLUDED")),
])
def test_x9_x10_null_vs_zero(counts, expected):
    base = {"n_events": 0, "n_verified": 0, "n_undetermined": 0, "n_unlinked_excluded": 0,
            "n_chain_excluded": 0}
    row = {**base, **counts}
    row["n_events"] = sum(v for k, v in row.items() if k != "n_events") or 0
    corrections = pd.DataFrame([row], index=["C1"]) if counts else None
    result = availability_for([0, 0, 0, 0, 0, 0, 0, 0, 0], corrections)
    assert result["major_contract_correction_count"] == expected
    assert result["max_contract_amount_change_rate"] == expected


def test_policy_validation_rejects_unapproved_settings():
    from chainone.features.eligibility import validate_policy
    ok = {"buyer_time_classes_usable": ["POINT_IN_TIME_USABLE"],
          "include_unlinked_corrections": False}
    validate_policy(ok)
    for bad in ({**ok, "buyer_time_classes_usable": ["POINT_IN_TIME_USABLE", "UNDETERMINED"]},
                {**ok, "include_unlinked_corrections": True},
                {**ok, "no_amount_candidate_as_non_amount": True}):
        with pytest.raises(ValueError):
            validate_policy(bad)


def test_evaluate_integration_and_quality_checks():
    contracts = chain()
    contracts["supplier_corp_code"] = "C1"
    classified = corrections_frame()
    buyer = pd.Series("POINT_IN_TIME_USABLE", index=contracts["rcept_no"])
    settings = {"feature_base_years": [2020], "x3_max_age": 2,
                "buyer_time_classes_usable": ["POINT_IN_TIME_USABLE"],
                "include_unlinked_corrections": False,
                "target_runs": [{"name": "early", "base_years": [2020],
                                 "label_cutoff_date": "2021-12-31"},
                                {"name": "late", "base_years": [2020],
                                 "label_cutoff_date": "2022-12-31"}]}
    fin = fin_fixture()
    result = evaluate(contracts, classified, buyer, fin, settings)

    snap = result["snapshots"].iloc[0]
    assert snap["fiscal_status"] == "FISCAL_UNKNOWN"       # 2020-12-31에 공개 재무 없음
    assert not snap["feature_eligible"]

    targets = result["targets"].set_index("run")
    assert targets.loc["early", "exclusion_reason"] == "LABEL_NOT_PUBLIC_BY_CUTOFF"
    assert targets.loc["late", "target"] == 1
    assert targets.loc["late", "exclusion_reason"] == "FEATURE_FISCAL_UNKNOWN"
    assert not targets["training_eligible"].any()

    selection = result["contract_selection"]
    assert set(selection["as_of_date"]) == {"2020-12-31"}   # 2017~2019 기준일에는 미공개
    assert selection.iloc[0]["selected_rcept_no"] == "R1"

    checks = quality_checks(result, contracts, fin, {"C1"}, [["early", "late"]])
    assert (checks["result"] == "PASS").all(), checks[checks["result"] != "PASS"]
    summary = summarize(result)
    assert {"snapshot", "feature", "target"} >= set(summary["section"])


def test_quality_checks_detect_leakage():
    contracts = chain()
    buyer = pd.Series("POINT_IN_TIME_USABLE", index=contracts["rcept_no"])
    settings = {"feature_base_years": [2020], "x3_max_age": 2,
                "buyer_time_classes_usable": ["POINT_IN_TIME_USABLE"],
                "include_unlinked_corrections": False, "target_runs": []}
    fin = fin_fixture()
    result = evaluate(contracts, corrections_frame(), buyer, fin, settings)
    result["contract_selection"].loc[0, "selected_public_date"] = "2099-01-01"
    result["targets"] = pd.DataFrame([
        {"run": "train", "corp_code": "C1", "base_year": 2020, "snapshot_date": "2020-12-31",
         "target_year": 2021, "label_cutoff_date": "2022-12-31", "selection_status": "HELD",
         "amount_rcept_no": "F21A", "amount_public_date": "2022-03-15", "target": 0,
         "target_status": "INSUFFICIENT_DATA", "training_eligible": True},
        {"run": "eval", "corp_code": "C1", "base_year": 2020, "snapshot_date": "2020-12-31",
         "target_year": 2021, "label_cutoff_date": "2022-12-31", "selection_status": "HELD",
         "amount_rcept_no": "F21A", "amount_public_date": "2022-03-15", "target": None,
         "target_status": "INSUFFICIENT_DATA", "training_eligible": False},
    ])
    checks = quality_checks(result, contracts, fin, {"C1"},
                            [["train", "eval"]]).set_index("check")
    assert checks.loc["contract_future_version_used", "result"] == "FAIL"
    assert checks.loc["target_zero_not_confirmed", "result"] == "FAIL"
    assert checks.loc["split_train_vs_eval", "result"] == "FAIL"
