"""STEP 13~15 Target 라벨·학습 데이터·분할 검증·EDA 테스트."""

from __future__ import annotations

import pandas as pd
import pytest
from test_temporal_eligibility import fin_fixture

from chainone.features.eligibility import FEATURES
from chainone.features.snapshot import SNAPSHOT_COLUMNS, typed_snapshot
from chainone.modeling.dataset import (
    MODEL_FEATURES,
    TRAINING_COLUMNS,
    build_training_dataset,
    split_checks,
    split_manifest,
)
from chainone.modeling.eda import auc, class_distribution, spearman
from chainone.targets.labeling import TARGET_COLUMNS, build_target_labels, label_snapshot


def snapshot_rows(rows: list[dict]) -> pd.DataFrame:
    base = dict.fromkeys(SNAPSHOT_COLUMNS)
    return typed_snapshot(pd.DataFrame([{**base, "corp_name": "가", **r} for r in rows]))


# ---------------------------------------------------------------------------
# STEP 13 Target
# ---------------------------------------------------------------------------

def test_label_cutoff_boundary_and_next_year():
    fin = fin_fixture()
    on_day = label_snapshot(fin, "C1", 2020, "2022-03-15")             # 2021 재무 공개 당일
    assert on_day["selection_status"] == "HELD" and on_day["target"] == 1
    before = label_snapshot(fin, "C1", 2020, "2022-03-14")
    assert before["target"] is None and before["target_status"] == "FINANCIAL_NOT_FOUND"
    assert before["label_reason"] == "LABEL_NOT_PUBLIC_BY_CUTOFF"


def test_label_version_selection_restored_and_unresolved():
    fin = fin_fixture()
    restored = label_snapshot(fin, "C1", 2019, "2021-12-31")           # 이후 정정본 사용 금지
    assert restored["selection_status"] == "RESTORED"
    assert restored["amount_rcept_no"] == "F20A"
    assert restored["current_assets_krw"] is None or pd.isna(restored["current_assets_krw"])
    assert restored["target_status"] == "PARTIAL_CONFIRMED_RISK"      # R1=1, R2=NULL
    unresolved = label_snapshot(fin, "C1", 2019, "2021-06-30")
    assert unresolved["target"] is None
    assert unresolved["target_status"] == "INVALID_FINANCIAL_DATA"
    assert unresolved["label_reason"] == "VERSION_UNRESOLVED"


def test_build_target_labels_schema_and_provenance():
    snapshot = snapshot_rows([
        {"corp_code": "C1", "base_year": 2020, "snapshot_date": "2020-12-31",
         "customer_count": 0},
        {"corp_code": "C1", "base_year": 2019, "snapshot_date": "2019-12-31",
         "customer_count": 1},
    ])
    run = {"name": "r", "base_years": [2020], "label_cutoff_date": "2022-12-31"}
    built = build_target_labels(snapshot, fin_fixture(), run)
    labels, provenance = built["labels"], built["provenance"]
    assert list(labels.columns) == TARGET_COLUMNS and len(labels) == 1
    row = labels.iloc[0]
    assert row["target_year"] == 2021 and row["target"] == 1
    assert row["target_financial_public_date"] <= "2022-12-31"
    assert str(labels.dtypes["target"]) == "Int8"
    assert provenance.iloc[0]["rcept_no"] == "F21A"
    assert provenance.iloc[0]["label_cutoff_date"] == "2022-12-31"


# ---------------------------------------------------------------------------
# STEP 14 Training dataset
# ---------------------------------------------------------------------------

def labels_for(rows: list[dict]) -> pd.DataFrame:
    frame = pd.DataFrame([{**dict.fromkeys(TARGET_COLUMNS), **r} for r in rows])
    frame["target_year"] = frame["base_year"] + 1
    frame["target"] = pd.array(frame["target"].tolist(), dtype="Int8")
    return frame


def dataset_inputs():
    snapshot = snapshot_rows([
        {"corp_code": "A", "base_year": 2020, "snapshot_date": "2020-12-31",
         "customer_count": 0, "max_contract_ratio_3y": None},
        {"corp_code": "B", "base_year": 2020, "snapshot_date": "2020-12-31",
         "max_contract_ratio_3y": 1.5},
        {"corp_code": "C", "base_year": 2021, "snapshot_date": "2021-12-31",
         "max_contract_ratio_3y": 0.2},
    ])
    labels = labels_for([
        {"corp_code": "A", "base_year": 2020, "snapshot_date": "2020-12-31", "target": 1,
         "target_status": "CONFIRMED_RISK"},
        {"corp_code": "B", "base_year": 2020, "snapshot_date": "2020-12-31", "target": None,
         "target_status": "INSUFFICIENT_DATA"},
    ])
    return snapshot, labels


def test_training_join_cardinality_null_exclusion_and_preservation():
    snapshot, labels = dataset_inputs()
    out = build_training_dataset(snapshot, labels)
    dataset, join = out["dataset"], out["join"]
    assert list(dataset.columns) == TRAINING_COLUMNS
    assert join == {"snapshot_rows": 2, "label_rows": 2, "matched": 2, "snapshot_only": 0,
                    "label_only": 0, "target_null_excluded": 1,
                    "all_features_null_excluded": 0, "training_rows": 1}
    row = dataset.iloc[0]
    assert row["corp_code"] == "A" and row["target"] == 1
    assert row["customer_count"] == 0 and pd.isna(row["max_contract_ratio_3y"])
    assert str(dataset.dtypes["customer_count"]) == "Int64"
    assert MODEL_FEATURES == FEATURES
    assert not set(TRAINING_COLUMNS) - set(MODEL_FEATURES) & set(MODEL_FEATURES)


def test_training_rejects_duplicate_keys():
    snapshot, labels = dataset_inputs()
    with pytest.raises(ValueError):
        build_training_dataset(snapshot, pd.concat([labels, labels], ignore_index=True))


# ---------------------------------------------------------------------------
# STEP 15 Split
# ---------------------------------------------------------------------------

def split_outputs(train_public: str, eval_year: int = 2022):
    def output(base_year, corp, public, cutoff, target=1):
        labels = labels_for([{"corp_code": corp, "base_year": base_year,
                              "snapshot_date": f"{base_year}-12-31", "target": target,
                              "target_status": "CONFIRMED_RISK",
                              "operating_cashflow_risk_flag": 1, "liquidity_risk_flag": 0,
                              "target_financial_public_date": public}])
        provenance = labels[["corp_code", "base_year", "snapshot_date", "target_year"]].assign(
            public_date=public, label_cutoff_date=cutoff)
        snapshot = snapshot_rows([{"corp_code": corp, "base_year": base_year,
                                   "snapshot_date": f"{base_year}-12-31",
                                   "customer_count": 1}])
        dataset = build_training_dataset(snapshot, labels)["dataset"]
        return {"labels": labels, "provenance": provenance, "dataset": dataset}, snapshot

    train, s1 = output(2020, "A", train_public, "2022-12-31")
    evaluation, s2 = output(eval_year, "B", "2023-04-01", "2024-12-31")
    snapshot = pd.concat([s1, s2], ignore_index=True)
    runs = {"tr": {"label_cutoff_date": "2022-12-31"}, "ev": {"label_cutoff_date": "2024-12-31"}}
    splits = [{"run": "tr", "fold_id": "F", "split_role": "train"},
              {"run": "ev", "fold_id": "F", "split_role": "validation"}]
    return {"tr": train, "ev": evaluation}, snapshot, splits, runs


def test_split_checks_pass_and_detect_leakage():
    outputs, snapshot, splits, runs = split_outputs("2021-03-15")
    checks = split_checks(outputs, snapshot, splits, runs)
    assert (checks["result"] == "PASS").all(), checks[checks["result"] != "PASS"]

    outputs, snapshot, splits, runs = split_outputs("2023-01-10")     # 평가 기준일 이후 라벨
    checks = split_checks(outputs, snapshot, splits, runs).set_index("check")
    assert checks.loc["tr_label_after_cutoff", "result"] == "FAIL"
    assert checks.loc["F_validation_train_label_public_after_eval_snapshot", "result"] == "FAIL"

    outputs, snapshot, splits, runs = split_outputs("2021-03-15", eval_year=2020)
    checks = split_checks(outputs, snapshot, splits, runs).set_index("check")
    assert checks.loc["F_validation_base_year_order", "result"] == "FAIL"


def test_split_manifest_reasons():
    snapshot, labels = dataset_inputs()
    dataset = build_training_dataset(snapshot, labels)["dataset"]
    manifest = split_manifest(labels, dataset, {"name": "r", "label_cutoff_date": "2022-12-31"},
                              {"fold_id": "F", "split_role": "train",
                               "training_cutoff_date": "2022-12-31"})
    assert manifest.set_index("corp_code")["eligibility_reason"].to_dict() == {
        "A": "TRAINING_ELIGIBLE", "B": "TARGET_INSUFFICIENT_DATA"}


# ---------------------------------------------------------------------------
# EDA
# ---------------------------------------------------------------------------

def test_eda_statistics():
    target = pd.Series([0, 0, 1, 1])
    assert auc(pd.Series([1.0, 2.0, 3.0, 4.0]), target) == 1.0
    assert auc(pd.Series([1.0, 1.0, 1.0, 1.0]), target) == 0.5
    assert spearman(pd.Series([1.0, 2.0, 3.0, 4.0]), target) == pytest.approx(0.8944, abs=1e-4)
    frame = pd.DataFrame({"base_year": [2020, 2020], "target": [0, 1]})
    dist = class_distribution({"dev": frame, "test": frame}, frozen={"test"})
    assert dist[dist["run"] == "dev"]["positive_rate"].iloc[0] == 0.5
    assert "positive_rate" not in dist[dist["run"] == "test"].dropna(axis=1).columns
