"""DEV_2022 성능 진단 함수 테스트(합성 데이터)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from test_modeling import synthetic

from chainone.modeling.dataset import MODEL_FEATURES
from chainone.modeling.diagnostics import (
    FEATURE_GROUPS,
    adversarial_auc,
    fit_subset,
    l2_logistic,
    lift_at,
    paired_bootstrap,
    psi,
    score_bands,
    score_report,
)
from chainone.modeling.train import feature_matrix, lgb_params, target_vector


def test_feature_groups_partition_x1_x10():
    groups = [f for cols in FEATURE_GROUPS.values() for f in cols]
    assert groups == MODEL_FEATURES


def test_lift_and_score_bands():
    y = np.array([1, 1, 0, 0, 0, 0, 0, 0, 1, 0])
    p = np.linspace(1, 0.1, 10)
    top = lift_at(y, p, 0.2)
    assert top["rows"] == 2 and top["precision"] == 1.0
    assert top["lift"] == pytest.approx(1 / 0.3) and top["recall"] == pytest.approx(2 / 3)
    bands = score_bands(y, p, 5)
    assert bands["rows"].sum() == 10 and bands.iloc[0]["positive_rate"] == 1.0


def test_score_report_and_paired_bootstrap():
    rng = np.random.default_rng(0)
    y = rng.integers(0, 2, 200)
    good = y * 0.5 + rng.random(200) * 0.5
    report = score_report(y, good, y, good)
    assert report["gap_roc_auc"] == 0 and report["top10_lift"] > 1
    diff = paired_bootstrap(y, good, rng.random(200), 200, 0)
    assert diff["diff_roc_auc_ci_low"] > 0


def test_logistic_baseline_handles_nulls_and_subset_fit():
    frame = synthetic()
    x, y = feature_matrix(frame), target_vector(frame)
    x["customer_concentration_hhi"] = np.nan                     # 전부 결측 열
    p = l2_logistic(x, y, 42).predict_proba(x)[:, 1]
    assert ((p > 0) & (p < 1)).all()
    kept = [f for f in MODEL_FEATURES if f not in FEATURE_GROUPS["customer_X4_X8"]]
    booster = fit_subset(x, y, kept, lgb_params({"num_leaves": 7}, 42, 1), 20)
    assert booster.feature_name() == kept


def test_psi_and_adversarial_auc_detect_shift():
    rng = np.random.default_rng(1)
    same = pd.Series(rng.normal(size=500))
    assert psi(same, pd.Series(rng.normal(size=500))) < 0.1
    assert psi(same, pd.Series(rng.normal(3, 1, size=500))) > 1
    with_null = pd.Series([np.nan] * 250 + list(rng.normal(size=250)))
    assert psi(same, with_null) > 1

    x_a = feature_matrix(synthetic(200, 2))
    x_b = x_a + 5
    params = lgb_params({"num_leaves": 3, "min_child_samples": 5}, 42, 1)
    assert adversarial_auc(x_a, x_b, params, 20, 42) > 0.9


def test_link_diagnostics_appends_without_touching_existing(tmp_path):
    import json

    from chainone.modeling.artifacts import link_diagnostics, write_json

    model_dir, report_dir = tmp_path / "models" / "v", tmp_path / "reports"
    diag_dir = report_dir / "modeling" / "diagnostics"
    diag_dir.mkdir(parents=True)
    model_dir.mkdir(parents=True)
    row = {"experiment": "L2 Logistic", "role": "baseline", "train_roc_auc": 0.6,
           "valid_roc_auc": 0.55, "gap_roc_auc": 0.05, "train_ap": 0.4, "valid_ap": 0.35,
           "gap_ap": 0.05, "valid_brier": 0.2, "valid_precision_0_5": 0.5,
           "valid_recall_0_5": 0.1, "top10_lift": 1.5, "top20_lift": 1.2, "top30_lift": 1.1,
           "diff_roc_auc_ci_low": -0.1, "diff_roc_auc_ci_high": 0.0, "diff_ap_ci_low": -0.1,
           "diff_ap_ci_high": 0.0}
    pd.DataFrame([row]).to_csv(diag_dir / "baseline_ablation.csv", index=False)
    write_json(diag_dir / "diagnostic_summary.json", {"scope": "dev"})
    m = {"n": 10, "positive_rate": 0.3, "roc_auc": 0.6, "average_precision": 0.4}
    metrics = {"dev_model": {"train": {"threshold_0.5": {**m, "roc_auc": 0.8}},
                             "validation": {"threshold_0.5": m}},
               "final_model": {"test": {"threshold_0.5": m}}}
    for path in (report_dir / "evaluation_metrics.json", model_dir / "evaluation_metrics.json"):
        write_json(path, metrics)
    original = "step,candidate,best_iteration\n16,baseline_none,14\n"
    (report_dir / "model_comparison.csv").write_text(original, encoding="utf-8")
    write_json(model_dir / "model_metadata.json", {
        "model_version": "v", "num_boost_round": 1,
        "periods": {"final_train": {"base_years": [2020], "label_cutoff_date": "2024-12-31"}}})
    write_json(model_dir / "thresholds.json", {"analysis_threshold": {"value": 0.2}})
    write_json(model_dir / "artifact_manifest.json", {"bundle": {}, "reports": {}})

    for _ in range(2):                                            # 재실행해도 중복 없음
        manifest = link_diagnostics(model_dir, report_dir, diag_dir, tmp_path)
    text = (report_dir / "model_comparison.csv").read_text(encoding="utf-8")
    assert text.startswith(original) and text.count("diagnostics_baseline") == 1
    linked = json.loads((report_dir / "evaluation_metrics.json").read_text(encoding="utf-8"))
    assert linked["dev_model"] == metrics["dev_model"]
    assert linked["development_diagnostics"]["baseline_ablation"][0]["experiment"] == \
        "L2 Logistic"
    guide = (model_dir / "README.md").read_text(encoding="utf-8")
    assert "연구·파일럿용 모델" in guide and "위험 등급은 확정되지 않았다" in guide
    assert "reports/modeling/diagnostics/baseline_ablation.csv" in manifest["reports"]
