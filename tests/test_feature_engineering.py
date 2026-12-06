"""STEP 9~12 Feature(X1~X10)·Snapshot 수작업 계산 fixture (feature_spec §12)."""

from __future__ import annotations

from decimal import Decimal

import pandas as pd
import pytest
from test_temporal_eligibility import contract, fin_fixture

from chainone.features.contract_features import contract_features, year_contracts
from chainone.features.correction_features import correction_features
from chainone.features.customer_features import customer_features, year_customers
from chainone.features.eligibility import evaluate
from chainone.features.snapshot import (
    SNAPSHOT_COLUMNS,
    build_features,
    feature_checks,
    typed_snapshot,
)
from chainone.features.temporal import select_contract_versions

USABLE = {"POINT_IN_TIME_USABLE"}
VALID_X3 = {"status": "VALID", "selection": {"revenue_krw": "1000", "amount_rcept_no": "F"}}


def frame_for(rows: list[dict], year: int, buyer: dict | None = None) -> pd.DataFrame:
    contracts = pd.DataFrame(rows)
    classes = pd.Series({r: (buyer or {}).get(r, "POINT_IN_TIME_USABLE")
                         for r in contracts["rcept_no"]})
    selection = select_contract_versions(contracts, f"{year}-12-31")
    return year_contracts(selection, contracts, classes, year, USABLE)


def values(results: list[dict]) -> dict:
    return {r["feature"]: r["value"] for r in results}


def statuses(results: list[dict]) -> dict:
    return {r["feature"]: r["status"] for r in results}


# ---------------------------------------------------------------------------
# X1~X3
# ---------------------------------------------------------------------------

def test_x1_x2_ratio_boundary_includes_100():
    rows = [contract(f"O{i}", f"O{i}", "2024-03-01", 1, role="original",
                     contract_to_revenue_pct=pct)
            for i, pct in enumerate(["99.9", "100", "150"])]
    out = values(contract_features(frame_for(rows, 2024), VALID_X3))
    assert out["max_contract_ratio_3y"] == Decimal("1.5")
    assert out["contract_ratio_over_100_count"] == 2


def test_x1_window_and_x2_zero_vs_null():
    old = [contract("O1", "O1", "2021-12-31", 1, role="original",
                    contract_to_revenue_pct="300")]                  # 창(2022~2024) 밖
    out = contract_features(frame_for(old, 2024), VALID_X3)
    assert values(out)["max_contract_ratio_3y"] is None
    assert values(out)["contract_ratio_over_100_count"] == 0          # 대상 없음 확인
    invalid = [contract("O1", "O1", "2023-01-01", 1, role="original",
                        contract_ratio_quality_status="mismatch")]
    out = contract_features(frame_for(invalid, 2024), VALID_X3)
    assert values(out)["contract_ratio_over_100_count"] is None      # 판정 불가


def test_x3_latest_version_before_as_of_and_future_blocked():
    rows = [
        contract("O1", "O1", "2023-01-10", 1, role="original", contract_amount_krw="10000",
                 contract_start_date="2024-01-01", contract_end_date="2024-12-31"),
        contract("C1", "O1", "2024-06-01", 2, previous="O1", contract_amount_krw="8000",
                 contract_start_date="2024-01-01", contract_end_date="2024-12-31"),
        contract("C2", "O1", "2025-01-01", 3, previous="C1", contract_amount_krw="5000",
                 contract_start_date="2024-01-01", contract_end_date="2024-12-31"),
    ]
    frame = frame_for(rows, 2024)
    assert len(frame) == 1 and frame.iloc[0]["selected_rcept_no"] == "C1"
    assert values(contract_features(frame, VALID_X3))["annual_revenue_contribution"] \
        == Decimal(8)


def test_x3_example_and_leap_year_and_one_day_contract():
    rows = [
        contract("A", "A", "2020-01-05", 1, role="original", contract_amount_krw="30000",
                 contract_start_date="2023-01-01", contract_end_date="2025-12-30"),
        contract("B", "B", "2020-01-05", 1, role="original", contract_amount_krw="366",
                 contract_start_date="2019-07-01", contract_end_date="2020-06-30"),
        contract("C", "C", "2020-01-05", 1, role="original", contract_amount_krw="7",
                 contract_start_date="2020-02-29", contract_end_date="2020-02-29"),
    ]
    frame = frame_for(rows, 2020).set_index("selected_rcept_no")
    assert frame.loc["B", "total_days"] == 366 and frame.loc["B", "overlap_days"] == 182
    assert frame.loc["B", "contribution"] == Decimal(182)
    assert frame.loc["C", "contribution"] == Decimal(7)               # 당일 계약 전액

    example = frame_for(rows[:1], 2024)                               # 1,095일 중 366일(윤년)
    assert example.iloc[0]["total_days"] == 1095
    x3 = {"status": "VALID", "selection": {"revenue_krw": "50000", "amount_rcept_no": "F"}}
    value = values(contract_features(example, x3))["annual_revenue_contribution"]
    assert value == Decimal(30000) * 366 / 1095 / 50000


def test_x3_zero_null_and_unknown_period():
    none = frame_for([contract("A", "A", "2024-01-05", 1, role="original",
                               contract_start_date="2023-01-01",
                               contract_end_date="2023-12-31")], 2024)
    out = contract_features(none, VALID_X3)
    assert values(out)["annual_revenue_contribution"] == 0            # 중첩 없음 확인
    unknown = frame_for([contract("A", "A", "2024-01-05", 1, role="original",
                                  contract_start_date=None, contract_end_date=None)], 2024)
    out = contract_features(unknown, VALID_X3)
    assert values(out)["annual_revenue_contribution"] is None         # 기간 판정 불가
    out = contract_features(none, {"status": "NO_POSITIVE_REVENUE", "selection": None})
    assert values(out)["annual_revenue_contribution"] is None


# ---------------------------------------------------------------------------
# X4~X8
# ---------------------------------------------------------------------------

def customer_rows(year: int, amounts: dict[str, str], prefix: str) -> list[dict]:
    return [contract(f"{prefix}{key}", f"{prefix}{key}", f"{year}-01-05", 1, role="original",
                     buyer_identity_key=key, contract_amount_krw=amount,
                     contract_start_date=f"{year}-01-01", contract_end_date=f"{year}-12-31")
            for key, amount in amounts.items()]


def states_for(rows_by_year: dict[int, list[dict]], buyer=None) -> dict:
    return {year: year_customers(frame_for(rows, year, buyer) if rows else None)
            for year, rows in rows_by_year.items()}


def test_x4_x5_x6_example():
    rows = customer_rows(2024, {"K1": "60", "K2": "30", "K3": "10"}, "A")
    states = states_for({2021: [], 2022: [], 2023: [], 2024: rows})
    out = values(customer_features(states, 2024))
    assert out["customer_concentration_hhi"] == Decimal("0.46")
    assert out["top_customer_ratio"] == Decimal("0.6")
    assert out["customer_count"] == 3
    assert out["concentration_change_3y"] is None                    # 3년 전 HHI 없음
    assert out["new_customer_ratio"] == 1


def test_x7_x8_independent_history():
    states = states_for({
        2021: customer_rows(2021, {"K1": "50", "K2": "50"}, "P"),
        2022: [], 2023: customer_rows(2023, {"K3": "10"}, "Q"),
        2024: customer_rows(2024, {"K1": "40", "K3": "10", "K4": "30", "K5": "20"}, "N"),
    })
    out = values(customer_features(states, 2024))
    assert out["concentration_change_3y"] == Decimal("0.3") - Decimal("0.5")
    assert out["new_customer_ratio"] == Decimal("0.5")


def test_customer_uncertainty_vs_absence():
    rows = customer_rows(2024, {"K1": "60"}, "A")
    uncertain = states_for({2021: [], 2022: [], 2023: [], 2024: rows},
                           buyer={"AK1": "UNDETERMINED"})
    out = customer_features(uncertain, 2024)
    assert values(out)["customer_count"] is None
    assert {r["reason"] for r in out if r["feature"] == "customer_count"} \
        == {"CUSTOMER_TIME_UNCERTAIN"}
    absent = states_for({2021: [], 2022: [], 2023: [], 2024: []})
    out = customer_features(absent, 2024)
    assert values(out)["customer_count"] == 0
    assert statuses(out)["customer_count"] == "NO_EVENTS_CONFIRMED"
    assert values(out)["customer_concentration_hhi"] is None
    assert values(out)["new_customer_ratio"] is None


def test_customer_partial_with_unidentified_buyer():
    rows = customer_rows(2024, {"K1": "60", "K2": "40"}, "A")
    rows[1]["buyer_identity_key"] = None
    out = customer_features(states_for({2021: [], 2022: [], 2023: [], 2024: rows}), 2024)
    assert values(out)["customer_concentration_hhi"] == 1
    assert statuses(out)["customer_count"] == "PARTIAL"


# ---------------------------------------------------------------------------
# X9~X10
# ---------------------------------------------------------------------------

def events(rates: list[tuple[str, str]], extra: list[dict] | None = None) -> pd.DataFrame:
    rows = [{"rcept_no": f"E{i}", "public_date_confirmed": f"2024-0{i + 1}-01",
             "event_usage": "USED", "correction_class": "AMOUNT_VERIFIED",
             "change_rate": (Decimal(after) - Decimal(before)) / Decimal(before)}
            for i, (before, after) in enumerate(rates)]
    return pd.DataFrame(rows + (extra or []))


@pytest.mark.parametrize("rates, x9, x10", [
    ([("100", "120"), ("100", "40"), ("200", "300"), ("100", "30")], 3, Decimal("-0.7")),
    ([("100", "150"), ("100", "50"), ("100", "120")], 2, Decimal("-0.5")),     # 동률 감액 우선
    ([("100", "0")], 1, Decimal(-1)),
    ([("10000", "14999")], 0, Decimal("0.4999")),                              # 50% 미만
    ([("100", "100")], 0, Decimal(0)),
])
def test_x9_x10_examples(rates, x9, x10):
    out = values(correction_features(events(rates)))
    assert out["major_contract_correction_count"] == x9
    assert out["max_contract_amount_change_rate"] == x10


def test_x10_tie_same_sign_earliest_public():
    out = correction_features(events([("100", "40"), ("100", "40")]))
    assert {r["feature"]: r["sources"] for r in out}["max_contract_amount_change_rate"] == "E0"


def test_x9_x10_null_vs_zero():
    empty = events([]).reindex(columns=["rcept_no", "public_date_confirmed", "event_usage",
                                        "correction_class", "change_rate"])
    out = correction_features(empty)
    assert values(out) == {"major_contract_correction_count": 0,
                           "max_contract_amount_change_rate": 0}
    undetermined = events([], [{"rcept_no": "U", "public_date_confirmed": "2024-01-01",
                                "event_usage": "USED", "correction_class": "NO_AMOUNT_CANDIDATE",
                                "change_rate": None}])
    assert values(correction_features(undetermined)) == {
        "major_contract_correction_count": None, "max_contract_amount_change_rate": None}
    unlinked = events([], [{"rcept_no": "L", "public_date_confirmed": "2024-01-01",
                            "event_usage": "EXCLUDED_UNLINKED",
                            "correction_class": "AMOUNT_VERIFIED", "change_rate": Decimal(1)}])
    out = correction_features(unlinked)
    assert values(out)["major_contract_correction_count"] is None    # 미연결 제외 ≠ 정정 없음
    assert {r["reason"] for r in out} == {"UNLINKED_CORRECTIONS_EXCLUDED"}
    duplicate = events([("100", "200")], [{"rcept_no": "D", "public_date_confirmed": "2024-05-01",
                                           "event_usage": "DUPLICATE_REDISCLOSURE",
                                           "correction_class": "AMOUNT_VERIFIED",
                                           "change_rate": Decimal(1)}])
    out = correction_features(duplicate)
    assert values(out)["major_contract_correction_count"] == 1        # 동일 사건 1회
    assert statuses(out)["major_contract_correction_count"] == "COMPLETE"


# ---------------------------------------------------------------------------
# Snapshot
# ---------------------------------------------------------------------------

def snapshot_inputs():
    contracts = pd.DataFrame([
        contract("R0", "R0", "2021-02-01", 1, role="original", contract_amount_krw="450",
                 contract_start_date="2021-01-01", contract_end_date="2021-12-31",
                 supplier_name="공급사"),
        contract("R1", "R0", "2022-02-01", 2, previous="R0", contract_amount_krw="900",
                 contract_start_date="2021-01-01", contract_end_date="2021-12-31",
                 supplier_name="미래사명"),
    ])
    corrections = pd.DataFrame(columns=[
        "rcept_no", "supplier_corp_code", "original_rcept_no", "public_date_confirmed",
        "previous_version_rcept_no", "link_status", "before_amount_candidate",
        "after_amount_candidate", "correction_reason_raw", "receipt_selection_status",
        "correction_class", "change_rate", "is_linked", "mentions_termination"])
    buyer = pd.Series("POINT_IN_TIME_USABLE", index=contracts["rcept_no"])
    settings = {"feature_base_years": [2021], "x3_max_age": 2,
                "buyer_time_classes_usable": ["POINT_IN_TIME_USABLE"],
                "include_unlinked_corrections": False, "target_runs": []}
    return contracts, corrections, buyer, settings


def test_snapshot_end_to_end_schema_and_determinism():
    contracts, corrections, buyer, settings = snapshot_inputs()
    fin = fin_fixture()
    result = evaluate(contracts, corrections, buyer, fin, settings)
    built = build_features(result, contracts)
    snapshot = built["snapshot"]

    assert list(snapshot.columns) == SNAPSHOT_COLUMNS and len(snapshot) == 1
    row = snapshot.iloc[0]
    assert row["corp_name"] == "공급사"                                # 미래 사명 미사용
    assert row["annual_revenue_contribution"] == pytest.approx(0.5)   # 450 / 복원 매출 900
    assert row["customer_count"] == 1 and row["customer_concentration_hhi"] == 1
    assert row["major_contract_correction_count"] == 0                # 정정 없음 확인
    assert str(snapshot.dtypes["customer_count"]) == "Int64"
    assert str(snapshot.dtypes["top_customer_ratio"]) == "Float64"

    availability = result["feature_availability"].set_index("feature")["availability_status"]
    assert availability.to_dict() == built["status"].set_index("feature")["status"].to_dict()
    assert row["concentration_change_3y"] is pd.NA                    # 부분 결측에도 행 유지

    again = build_features(evaluate(contracts, corrections, buyer, fin, settings),
                           contracts)["snapshot"]
    pd.testing.assert_frame_equal(snapshot, again)

    x3_public = result["x3_selection"].set_index(["corp_code", "base_year"])[
        "amount_public_date"]
    checks = feature_checks(snapshot, built["status"], contracts, result["correction_events"],
                            x3_public)
    assert (checks["result"] == "PASS").all(), checks[checks["result"] != "PASS"]


def test_typed_snapshot_roundtrip(tmp_path):
    frame = typed_snapshot(pd.DataFrame([{
        "corp_code": "00123", "corp_name": None, "base_year": 2024,
        "snapshot_date": "2024-12-31", "max_contract_ratio_3y": 0.1,
        "contract_ratio_over_100_count": 0, "annual_revenue_contribution": None,
        "customer_concentration_hhi": None, "top_customer_ratio": None, "customer_count": 0,
        "concentration_change_3y": None, "new_customer_ratio": None,
        "major_contract_correction_count": None, "max_contract_amount_change_rate": None}]))
    path = tmp_path / "snap.csv"
    frame.to_csv(path, index=False, na_rep="__DART_NULL__")
    loaded = pd.read_csv(path, dtype=str, keep_default_na=False, na_values=["__DART_NULL__"])
    numeric = {c: pd.to_numeric(loaded[c]) for c in SNAPSHOT_COLUMNS[4:]}
    again = typed_snapshot(loaded.assign(**numeric, base_year=loaded["base_year"].astype(int)))
    pd.testing.assert_frame_equal(frame, again)
    assert again.iloc[0]["corp_code"] == "00123"
