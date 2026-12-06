"""STEP 16~20 LightGBM 학습·튜닝·평가·SHAP·아티팩트 테스트(합성 데이터)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from chainone.explainability.shap_analysis import additivity, global_importance, tree_shap
from chainone.modeling.artifacts import EXAMPLE_CODE, feature_schema, write_json
from chainone.modeling.dataset import MODEL_FEATURES
from chainone.modeling.evaluate import (
    bootstrap_ci,
    calibration_table,
    classification_metrics,
    expected_calibration_error,
)
from chainone.modeling.predict import MODEL_FILE, load_bundle, predict, sha256
from chainone.modeling.train import (
    class_weight_params,
    f1_threshold,
    feature_matrix,
    fit,
    lgb_params,
    sample_params,
    select_trial,
    target_vector,
    tune,
)


def synthetic(n: int = 300, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    frame = pd.DataFrame({f: rng.normal(size=n) for f in MODEL_FEATURES})
    frame.loc[rng.random(n) < 0.3, "major_contract_correction_count"] = np.nan
    frame.loc[: n // 10, "customer_count"] = 0.0
    logit = 1.5 * frame["max_contract_ratio_3y"] - frame["top_customer_ratio"]
    frame["target"] = (rng.random(n) < 1 / (1 + np.exp(-logit))).astype(int)
    frame["corp_code"] = [f"C{i % (n // 2):04d}" for i in range(n)]
    frame["base_year"] = 2020
    frame["snapshot_date"] = "2020-12-31"
    for f in MODEL_FEATURES:
        frame[f] = frame[f].astype("Float64")
    return frame


PARAMS = {"learning_rate": 0.1, "num_leaves": 7, "min_child_samples": 10}


def test_feature_matrix_order_null_zero_and_inf():
    frame = synthetic()
    shuffled = frame[list(reversed(frame.columns))]
    x = feature_matrix(shuffled)
    assert list(x.columns) == MODEL_FEATURES
    assert x["major_contract_correction_count"].isna().sum() == \
        frame["major_contract_correction_count"].isna().sum()
    assert (x["customer_count"] == 0).sum() == (frame["customer_count"] == 0).sum()
    bad = frame.copy()
    bad["max_contract_ratio_3y"] = bad["max_contract_ratio_3y"].astype(float)
    bad.loc[0, "max_contract_ratio_3y"] = np.inf
    with pytest.raises(ValueError):
        feature_matrix(bad)
    with pytest.raises(ValueError):
        feature_matrix(frame.drop(columns=["customer_count"]))


def test_class_weight_and_param_guard():
    y = np.array([1, 0, 0, 0])
    assert class_weight_params(y, "balanced") == {"scale_pos_weight": 3.0}
    assert class_weight_params(y, "none") == {}
    with pytest.raises(ValueError):
        lgb_params({"is_unbalance": True, "scale_pos_weight": 2.0}, 42, 1)
    params = lgb_params({"bagging_fraction": 0.8}, 42, 1)
    assert params["bagging_freq"] == 1 and params["deterministic"] and params["seed"] == 42
    assert params["zero_as_missing"] is False


def test_sample_params_reproducible_and_depth_limited():
    space = {"num_leaves": {"type": "int", "low": 7, "high": 63},
             "max_depth": {"type": "choice", "values": [3]},
             "learning_rate": {"type": "loguniform", "low": 0.01, "high": 0.1}}
    a = sample_params(np.random.default_rng(42), space)
    b = sample_params(np.random.default_rng(42), space)
    assert a == b and a["num_leaves"] <= 8 and 0.01 <= a["learning_rate"] <= 0.1


def test_tuning_uses_only_dev_and_selects_deterministically():
    train, valid = synthetic(300, 1), synthetic(200, 2)
    dev = {"x_train": feature_matrix(train), "y_train": target_vector(train),
           "x_valid": feature_matrix(valid), "y_valid": target_vector(valid)}
    space = {"num_leaves": {"type": "int", "low": 3, "high": 7},
             "class_weight": {"type": "choice", "values": ["none", "balanced"]}}
    first = tune(dev, space, 3, 42, 1, 50, 10)
    second = tune(dev, space, 3, 42, 1, 50, 10)
    cols = ["valid_average_precision", "best_iteration", "class_weight"]
    pd.testing.assert_frame_equal(first[cols], second[cols])
    best = select_trial(first)
    assert best["valid_average_precision"] == first["valid_average_precision"].max()


def test_f1_threshold_tie_breaks():
    y = np.array([1, 0, 1, 0])
    p = np.array([0.9, 0.8, 0.7, 0.1])
    result = f1_threshold(y, p)
    assert result["threshold"] == 0.7 and result["recall"] == 1.0
    assert result["f1"] == pytest.approx(0.8)


def test_classification_metrics_and_calibration():
    y = np.array([0, 0, 1, 1])
    p = np.array([0.1, 0.6, 0.4, 0.9])
    m = classification_metrics(y, p, 0.5)
    assert (m["tn"], m["fp"], m["fn"], m["tp"]) == (1, 1, 1, 1)
    assert m["roc_auc"] == 0.75 and m["specificity"] == 0.5 and m["f1"] == 0.5
    assert m["brier"] == pytest.approx(np.mean((p - y) ** 2))
    single = classification_metrics(np.array([1, 1]), np.array([0.2, 0.8]), 0.5)
    assert single["roc_auc"] is None and single["note"]
    with pytest.raises(ValueError):
        classification_metrics(y, np.array([0.1, 1.2, 0.3, 0.4]), 0.5)
    table = calibration_table(y, p, bins=2)
    assert table["n"].sum() == 4
    assert expected_calibration_error(table) == pytest.approx(0.25)
    ci = bootstrap_ci(pd.Series(["a", "b", "c", "d"]), y, p, 50, 0)
    assert ci["clusters"] == 4 and ci["roc_auc_ci_low"] <= ci["roc_auc_ci_high"]


def test_shap_additivity_and_null_impact():
    frame = synthetic()
    x, y = feature_matrix(frame), target_vector(frame)
    booster = fit(x, y, lgb_params(PARAMS, 42, 1), 30)
    explanation = tree_shap(booster, x)
    check = additivity(booster, x, explanation)
    assert check["additivity_pass"] and check["sigmoid_pass"] and check["pred_contrib_pass"]
    importance = global_importance(explanation.values, x)
    assert list(importance["rank"]) == list(range(1, 11))
    assert importance.iloc[0]["feature"] == "max_contract_ratio_3y"
    row = importance.set_index("feature").loc["major_contract_correction_count"]
    assert row["null_rows"] == int(x["major_contract_correction_count"].isna().sum())


def test_training_reproducible_and_bundle_reload(tmp_path):
    frame = synthetic()
    x, y = feature_matrix(frame), target_vector(frame)
    params = lgb_params(PARAMS, 42, 1)
    booster = fit(x, y, params, 30)
    assert booster.model_to_string() == fit(x, y, params, 30).model_to_string()
    assert booster.feature_name() == MODEL_FEATURES

    booster.save_model(str(tmp_path / MODEL_FILE))
    write_json(tmp_path / "feature_schema.json", feature_schema(frame))
    write_json(tmp_path / "thresholds.json", {"analysis_threshold": {"value": 0.4}})
    write_json(tmp_path / "model_metadata.json",
               {"model_version": "t", "model_file_sha256": sha256(tmp_path / MODEL_FILE)})
    bundle = load_bundle(tmp_path)
    out = predict(bundle, frame)
    assert np.allclose(out["probability"], booster.predict(x))
    assert ((out["probability"] >= 0) & (out["probability"] <= 1)).all()
    assert (out["predicted_label"] == (out["probability"] >= 0.4)).all()
    assert np.allclose(out["risk_score"], out["probability"] * 100)

    all_null = frame.head(1).copy()
    all_null[MODEL_FEATURES] = pd.NA
    with pytest.raises(ValueError):
        predict(bundle, all_null)

    (tmp_path / MODEL_FILE).write_text(booster.model_to_string() + "\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_bundle(tmp_path)
    assert "pred_contrib=True" in EXAMPLE_CODE
