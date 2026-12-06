"""STEP 16~20 LightGBM 학습·튜닝·평가·SHAP·아티팩트 실행 진입점.

사용: python pipelines/model_pipeline.py
순서: 개발 fold(val_train→validation)에서 기본 학습·가중치 비교·튜닝·iteration·임계값을 확정하고
설정을 동결(SHA-256)한 뒤에만 Test를 로드·평가한다. Test 결과로 어떤 설정도 바꾸지 않는다.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
from data_pipeline import load_asof_inputs, x3_scope_ratio
from data_pipeline import resolve_config as resolve_data_config

from chainone.explainability.shap_analysis import (
    OUTPUT_SPACE,
    additivity,
    global_importance,
    local_contributions,
    tree_shap,
)
from chainone.features.eligibility import FEATURES
from chainone.features.snapshot import typed_snapshot
from chainone.modeling import plots
from chainone.modeling.artifacts import (
    EXAMPLE_CODE,
    environment,
    feature_schema,
    git_state,
    write_guide,
    write_json,
    write_manifest,
)
from chainone.modeling.dataset import KEY, MODEL_FEATURES, TRAINING_COLUMNS
from chainone.modeling.evaluate import (
    bootstrap_ci,
    calibration_table,
    classification_metrics,
    expected_calibration_error,
)
from chainone.modeling.predict import MODEL_FILE, load_bundle, sha256
from chainone.modeling.predict import predict as bundle_predict
from chainone.modeling.train import (
    evaluate_candidate,
    f1_threshold,
    feature_matrix,
    fit,
    lgb_params,
    predict,
    select_trial,
    target_vector,
    tune,
)
from chainone.preprocessing.loader import load_config

ROOT = Path(__file__).resolve().parents[1]


def load_split(path: Path, null_token: str) -> pd.DataFrame:
    """training_dataset.csv를 data_dictionary §7 자료형으로 재로드(STEP 14 roundtrip과 동일)."""

    raw = pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[null_token, ""])
    frame = typed_snapshot(raw.drop(columns=["target_year", "target"]).assign(
        **{f: pd.to_numeric(raw[f]) for f in FEATURES}, base_year=raw["base_year"].astype(int)))
    frame.insert(4, "target_year", raw["target_year"].astype(int).astype("Int64"))
    frame["target"] = pd.array(raw["target"].astype(int).tolist(), dtype="Int8")
    return frame[TRAINING_COLUMNS]


def json_hash(payload: dict) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


def key_hash(frame: pd.DataFrame) -> str:
    keys = frame[KEY].astype(str).agg("|".join, axis=1).sort_values()
    return hashlib.sha256("\n".join(keys).encode()).hexdigest()


def both_thresholds(y, p, threshold) -> dict:
    return {"threshold_0.5": classification_metrics(y, p, 0.5),
            "threshold_analysis": classification_metrics(y, p, threshold)}


def add_check(checks: list, name: str, violations: int, note: str | None = None) -> None:
    checks.append({"check": name, "violations": int(violations),
                   "result": "PASS" if violations == 0 else "FAIL", "note": note})


def temporal_checks(cfg: dict, data_cfg: dict, frames: dict, manifest: pd.DataFrame,
                    checks: list) -> None:
    runs = {r["name"]: r for r in data_cfg["eligibility"]["target_runs"]}
    for fold in (cfg["data"]["dev_fold"], cfg["data"]["final_fold"]):
        train_name, eval_name = fold["train"], fold.get("validation") or fold.get("test")
        train, evaluation = frames[train_name], frames[eval_name]
        add_check(checks, f"{fold['fold_id']}_base_year_order",
                  int(train["base_year"].max() >= evaluation["base_year"].min()))
        add_check(checks, f"{fold['fold_id']}_key_overlap",
                  len(train[KEY].merge(evaluation[KEY])))
        add_check(checks, f"{fold['fold_id']}_train_label_cutoff_before_eval_snapshot",
                  int(runs[train_name]["label_cutoff_date"]
                      > str(evaluation["snapshot_date"].min())),
                  "train labels public by evaluation snapshot date")
    for name, frame in frames.items():
        eligible = manifest[(manifest["run"] == name)
                            & (manifest["eligibility_reason"] == "TRAINING_ELIGIBLE")]
        add_check(checks, f"{name}_manifest_keys_match",
                  int(key_hash(eligible) != key_hash(frame)))
        add_check(checks, f"{name}_base_2023_used", int((frame["base_year"] == 2023).sum()))
    add_check(checks, "test_label_cutoff_is_freeze_date",
              int(runs[cfg["data"]["final_fold"]["test"]]["label_cutoff_date"]
                  != cfg["data"]["test_freeze_date"]))
    step15 = pd.read_csv(ROOT / "reports/targets/training_checks.csv")
    add_check(checks, "step15_split_checks_pass", int((step15["result"] != "PASS").sum()),
              "label public date / cutoff / isolation checks from STEP 15")


def sensitivity(dev: dict, params: dict, rounds: int, masks_train: dict, masks_valid: dict,
                seed: int, threads: int) -> pd.DataFrame:
    """개발 fold 민감도(진단 전용, 모델 변경 없음): 하위집단 성능과 제외 재학습 시 validation AP."""

    y_valid, p_valid = dev["y_valid"], dev["p_valid"]
    rows = []
    for name, mask_valid in masks_valid.items():
        mask_valid = mask_valid.fillna(False).astype(bool).to_numpy()
        mask_train = masks_train[name].fillna(False).astype(bool).to_numpy()
        sub = classification_metrics(y_valid[mask_valid], p_valid[mask_valid], 0.5) \
            if mask_valid.any() else None
        rest = classification_metrics(y_valid[~mask_valid], p_valid[~mask_valid], 0.5)
        retrained = fit(dev["x_train"][~mask_train], dev["y_train"][~mask_train], params, rounds)
        p_retrained = predict(retrained, dev["x_valid"])
        full = classification_metrics(y_valid, p_valid, 0.5)
        alt = classification_metrics(y_valid, p_retrained, 0.5)
        rows.append({
            "subgroup": name, "train_rows": int(mask_train.sum()),
            "valid_rows": int(mask_valid.sum()),
            "valid_positive_rate": sub["positive_rate"] if sub else None,
            "valid_ap_subgroup": sub["average_precision"] if sub else None,
            "valid_auc_subgroup": sub["roc_auc"] if sub else None,
            "valid_ap_rest": rest["average_precision"], "valid_auc_rest": rest["roc_auc"],
            "valid_ap_model": full["average_precision"], "valid_auc_model": full["roc_auc"],
            "valid_ap_retrained_without_subgroup": alt["average_precision"],
            "valid_auc_retrained_without_subgroup": alt["roc_auc"],
        })
    return pd.DataFrame(rows)


def subgroup_masks(frame: pd.DataFrame, scope: pd.Series) -> dict:
    nulls = frame[MODEL_FEATURES].isna().sum(axis=1)
    return {
        "x1_over_10": frame["max_contract_ratio_3y"] > 10,
        "x3_over_10": frame["annual_revenue_contribution"] > 10,
        "x3_scope_gap_ge5": scope >= 5,
        "x9_x10_null": frame["major_contract_correction_count"].isna(),
        "customer_features_null": frame["customer_count"].isna(),
        "null_count_0": nulls == 0,
        "null_count_1_3": nulls.between(1, 3),
        "null_count_ge4": nulls >= 4,
    }


def main() -> None:
    cfg = load_config(ROOT / "config/model.yaml")
    data_cfg = resolve_data_config()
    seed, threads = cfg["model"]["seed"], cfg["model"]["num_threads"]
    version = cfg["model"]["version"]
    null_token = cfg["model"]["null_token"]
    split_dir = ROOT / cfg["data"]["split_dir"]
    dev_fold, final_fold = cfg["data"]["dev_fold"], cfg["data"]["final_fold"]
    tuning = cfg["tuning"]
    out = cfg["output"]
    report_dir, modeling_dir = ROOT / out["report_dir"], ROOT / out["modeling_dir"]
    figure_dir = ROOT / out["figure_dir"]
    model_dir = ROOT / out["model_dir"] / version
    for d in (modeling_dir, figure_dir, model_dir):
        d.mkdir(parents=True, exist_ok=True)
    checks: list[dict] = []

    print("=== STEP 16~20 LightGBM + SHAP ===")
    paths = {r: split_dir / r / "training_dataset.csv"
             for r in (dev_fold["train"], dev_fold["validation"], final_fold["train"],
                       final_fold["test"])}
    data_hash_before = {r: sha256(p) for r, p in paths.items()}

    # ------------------------------------------------------------------ 개발 데이터만 로드
    frames = {r: load_split(paths[r], null_token)
              for r in (dev_fold["train"], dev_fold["validation"], final_fold["train"])}
    val_train, validation = frames[dev_fold["train"]], frames[dev_fold["validation"]]
    final_train = frames[final_fold["train"]]
    dev = {"x_train": feature_matrix(val_train), "y_train": target_vector(val_train),
           "x_valid": feature_matrix(validation), "y_valid": target_vector(validation)}
    print({r: len(f) for r, f in frames.items()})

    # ------------------------------------------------------------------ STEP 16 기본 학습
    comparison = []
    for weight in ("none", "balanced"):
        row = evaluate_candidate(f"baseline_{weight}", cfg["baseline_params"], weight, dev, seed,
                                 threads, tuning["max_rounds"], tuning["early_stopping_rounds"])
        row.pop("_valid_p")
        comparison.append({"step": 16, **row})

    # ------------------------------------------------------------------ STEP 17 튜닝
    trials = tune(dev, tuning["space"], tuning["trials"], seed, threads, tuning["max_rounds"],
                  tuning["early_stopping_rounds"])
    best = select_trial(trials, "valid_" + tuning["selection_metric"])
    best_params = {k.removeprefix("param_"): (v.item() if hasattr(v, "item") else v)
                   for k, v in best.items() if k.startswith("param_") and pd.notna(v)}
    best_rounds = int(best["best_iteration"])
    class_weight = best["class_weight"]
    threshold = f1_threshold(dev["y_valid"], best["_valid_p"])
    comparison.append({"step": 17, **{k: v for k, v in best.items() if k != "_valid_p"}})
    save_trials = trials.drop(columns=["_valid_p"])
    save_trials.to_csv(modeling_dir / "tuning_trials.csv", index=False)
    pd.DataFrame(comparison).to_csv(report_dir / "model_comparison.csv", index=False)

    # 개발 모델 재학습(선택 iteration 고정) → validation 예측 재현 확인
    dev_weights = ({"scale_pos_weight": float(best["scale_pos_weight"])}
                   if class_weight == "balanced" else {})
    dev_params = lgb_params({**best_params, **dev_weights}, seed, threads)
    dev_model = fit(dev["x_train"], dev["y_train"], dev_params, best_rounds)
    dev["p_train"] = predict(dev_model, dev["x_train"])
    dev["p_valid"] = predict(dev_model, dev["x_valid"])
    add_check(checks, "dev_refit_matches_tuning_prediction",
              int(not np.allclose(dev["p_valid"], best["_valid_p"], atol=1e-12)))

    selection = {
        "model_version": version, "params": best_params, "class_weight_policy": class_weight,
        "num_boost_round": best_rounds, "selected_trial": int(best["trial"]),
        "selection_metric": f"validation {tuning['selection_metric']} (DEV_2022)",
        "analysis_threshold": threshold["threshold"], "reference_threshold": cfg["threshold"]
        ["reference"], "seed": seed,
    }
    selection_hash = json_hash(selection)
    write_json(modeling_dir / "frozen_selection.json", {**selection, "sha256": selection_hash})
    print("selected:", selection)

    # 민감도(개발 fold 전용)
    asof = load_asof_inputs(data_cfg)
    feature_provenance = pd.read_csv(report_dir / "features" / "feature_provenance.csv",
                                     dtype=str, keep_default_na=False,
                                     na_values=[null_token, ""])
    max_age = int(data_cfg["eligibility"]["x3_max_age"])
    scopes = {name: x3_scope_ratio(frame, asof["contracts"], asof["fin"], max_age,
                                   feature_provenance) for name, frame in
              ((dev_fold["train"], val_train), (dev_fold["validation"], validation))}
    sens = sensitivity(dev, dev_params, best_rounds,
                       subgroup_masks(val_train, scopes[dev_fold["train"]]),
                       subgroup_masks(validation, scopes[dev_fold["validation"]]), seed, threads)
    sens.to_csv(modeling_dir / "sensitivity_dev.csv", index=False)

    # ------------------------------------------------------------------ STEP 18 최종 학습
    x_final, y_final = feature_matrix(final_train), target_vector(final_train)
    final_weights = ({"scale_pos_weight": (len(y_final) - y_final.sum()) / y_final.sum()}
                     if class_weight == "balanced" else {})
    final_params = lgb_params({**best_params, **final_weights}, seed, threads)
    final_model = fit(x_final, y_final, final_params, best_rounds)
    again = fit(x_final, y_final, final_params, best_rounds)
    add_check(checks, "final_training_reproducible",
              int(final_model.model_to_string() != again.model_to_string()))
    add_check(checks, "feature_order_exact", int(final_model.feature_name() != MODEL_FEATURES))
    add_check(checks, "leakage_columns_in_model",
              len(set(final_model.feature_name()) - set(MODEL_FEATURES)))
    add_check(checks, "final_iterations_fixed",
              int(final_model.current_iteration() != best_rounds))
    final_model.save_model(str(model_dir / MODEL_FILE))
    p_final_train = predict(final_model, x_final)

    # ------------------------------------------------------------------ Test(동결) 평가
    add_check(checks, "selection_frozen_before_test", int(json_hash(selection) != selection_hash))
    test = load_split(paths[final_fold["test"]], null_token)
    frames[final_fold["test"]] = test
    x_test, y_test = feature_matrix(test), target_vector(test)
    add_check(checks, "test_keys_absent_from_tuning",
              len(test[KEY].merge(pd.concat([val_train[KEY], validation[KEY]]))))
    p_test = predict(final_model, x_test)
    manifest = pd.read_csv(ROOT / cfg["data"]["manifest"], dtype=str, keep_default_na=False,
                           na_values=[null_token, ""])
    temporal_checks(cfg, data_cfg, frames, manifest, checks)

    t = threshold["threshold"]
    resamples = cfg["evaluation"]["bootstrap_resamples"]
    bins = cfg["evaluation"]["calibration_bins"]
    calibration = {"validation (dev model)": calibration_table(dev["y_valid"], dev["p_valid"],
                                                                bins),
                   "test (final model)": calibration_table(y_test, p_test, bins)}
    metrics = {
        "model_version": version, "probability": "uncalibrated LightGBM probability",
        "analysis_threshold": t, "reference_threshold": 0.5,
        "dev_model": {
            "train": both_thresholds(dev["y_train"], dev["p_train"], t),
            "validation": both_thresholds(dev["y_valid"], dev["p_valid"], t),
            "validation_bootstrap": bootstrap_ci(validation["corp_code"], dev["y_valid"],
                                                 dev["p_valid"], resamples, seed),
            "validation_ece": expected_calibration_error(calibration["validation (dev model)"]),
        },
        "final_model": {
            "train": both_thresholds(y_final, p_final_train, t),
            "test": both_thresholds(y_test, p_test, t),
            "test_bootstrap": bootstrap_ci(test["corp_code"], y_test, p_test, resamples, seed),
            "test_ece": expected_calibration_error(calibration["test (final model)"]),
            "train_by_year": {str(y): classification_metrics(
                y_final[(final_train["base_year"] == y).to_numpy()],
                p_final_train[(final_train["base_year"] == y).to_numpy()], t)
                for y in sorted(final_train["base_year"].unique())},
        },
        "ap_baseline_positive_rate": {"validation": float(dev["y_valid"].mean()),
                                      "test": float(y_test.mean())},
    }
    add_check(checks, "probability_range",
              int(sum(((p < 0) | (p > 1) | np.isnan(p)).sum()
                      for p in (dev["p_valid"], p_final_train, p_test))))
    write_json(report_dir / "evaluation_metrics.json", metrics)
    pd.concat([tab.assign(sample=name) for name, tab in calibration.items()]) \
        .to_csv(modeling_dir / "calibration.csv", index=False)

    # 예측 CSV
    def prediction_frame(frame, p, model, sample):
        raw = np.log(p / (1 - p))
        return frame[[*KEY, "corp_name", "target_year", "target"]].assign(
            sample=sample, model=model, probability=p, risk_score=p * 100, raw_score=raw,
            predicted_label_0_5=(p >= 0.5).astype(int),
            predicted_label_analysis=(p >= t).astype(int), model_version=version)

    prediction_frame(test, p_test, "final", "test").to_csv(
        report_dir / "test_predictions.csv", index=False)
    pd.concat([prediction_frame(validation, dev["p_valid"], "dev", "validation"),
               prediction_frame(final_train, p_final_train, "final", "final_train")]).to_csv(
        modeling_dir / "development_predictions.csv", index=False)

    # ------------------------------------------------------------------ STEP 19 SHAP
    shap_tables, additivity_rows = [], []
    explanations = {}
    for sample, x in (("final_train", x_final), ("test", x_test)):
        explanation = tree_shap(final_model, x)
        explanations[sample] = explanation
        add = additivity(final_model, x, explanation)
        additivity_rows.append({"sample": sample, **add})
        shap_tables.append(global_importance(explanation.values, x).assign(sample=sample))
        add_check(checks, f"shap_additivity_{sample}",
                  int(not (add["additivity_pass"] and add["sigmoid_pass"]
                           and add["pred_contrib_pass"])),
                  f"max error {add['max_abs_additivity_error']:.2e}")
    importance = pd.concat(shap_tables, ignore_index=True)
    importance.to_csv(report_dir / "shap_importance.csv", index=False)
    pd.DataFrame(additivity_rows).to_csv(modeling_dir / "shap_additivity.csv", index=False)

    test_explanation = explanations["test"]
    raw_test = final_model.predict(x_test, raw_score=True)
    local = local_contributions(test[[*KEY, "corp_name", "target"]], x_test,
                                test_explanation.values,
                                float(np.asarray(test_explanation.base_values).reshape(-1)[0]),
                                raw_test, p_test)
    local.to_csv(modeling_dir / "shap_local_test.csv", index=False)

    ranked = local.assign(_i=range(len(local)))
    risk_case = ranked[ranked["target"] == 1].sort_values(
        ["probability", "corp_code"], ascending=[False, True]).iloc[0]
    normal_case = ranked[ranked["target"] == 0].sort_values(
        ["probability", "corp_code"], ascending=[True, True]).iloc[0]
    cases = pd.DataFrame([
        {"case": "risk (target=1, highest prob)", **risk_case.drop("_i").to_dict()},
        {"case": "non-risk (target=0, lowest prob)", **normal_case.drop("_i").to_dict()}])
    cases.to_csv(modeling_dir / "shap_representative_cases.csv", index=False)

    figures = [
        plots.shap_bar(test_explanation, figure_dir / "shap_importance_bar.png",
                       "Test: mean |SHAP| (log-odds)"),
        plots.shap_beeswarm(test_explanation, figure_dir / "shap_beeswarm.png",
                            "Test: SHAP values (log-odds)"),
        plots.shap_waterfall(test_explanation[int(risk_case["_i"])],
                             figure_dir / "shap_waterfall_risk.png",
                             f"Risk case {risk_case['corp_code']} "
                             f"(p={risk_case['probability']:.3f})"),
        plots.shap_waterfall(test_explanation[int(normal_case["_i"])],
                             figure_dir / "shap_waterfall_nonrisk.png",
                             f"Non-risk case {normal_case['corp_code']} "
                             f"(p={normal_case['probability']:.3f})"),
        plots.roc_plot({
            "validation (dev)": (dev["y_valid"], dev["p_valid"],
                                 metrics["dev_model"]["validation"]["threshold_0.5"]["roc_auc"]),
            "test (final)": (y_test, p_test,
                             metrics["final_model"]["test"]["threshold_0.5"]["roc_auc"])},
            figure_dir / "roc_curve.png"),
        plots.pr_plot({
            "validation (dev)": (dev["y_valid"], dev["p_valid"], metrics["dev_model"]
                                 ["validation"]["threshold_0.5"]["average_precision"]),
            "test (final)": (y_test, p_test, metrics["final_model"]["test"]["threshold_0.5"]
                             ["average_precision"])},
            figure_dir / "pr_curve.png"),
        plots.confusion_plot({
            "test @0.5": metrics["final_model"]["test"]["threshold_0.5"],
            f"test @{t:.3f} (val F1)": metrics["final_model"]["test"]["threshold_analysis"]},
            figure_dir / "confusion_matrix.png"),
        plots.calibration_plot(calibration, figure_dir / "calibration_curve.png"),
    ]

    # ------------------------------------------------------------------ STEP 20 아티팩트
    params_payload = {"model_version": version, "lightgbm_params": final_params,
                      "num_boost_round": best_rounds, "tuned_params": best_params,
                      "class_weight_policy": class_weight,
                      "scale_pos_weight": final_weights.get("scale_pos_weight"),
                      "selected_trial": int(best["trial"]),
                      "search": {"method": "seeded random search (Optuna not adopted)",
                                 "trials": tuning["trials"], "seed": seed,
                                 "space": tuning["space"],
                                 "selection": "max validation AP -> ROC-AUC -> trial id",
                                 "early_stopping_rounds": tuning["early_stopping_rounds"],
                                 "max_rounds": tuning["max_rounds"]}}
    write_json(model_dir / "best_params.json", params_payload)
    write_json(model_dir / "feature_schema.json", feature_schema(final_train))
    thresholds = {
        "analysis_threshold": {
            "value": t, "policy": "validation F1 max (tie: higher recall, then lower threshold)",
            "source": "DEV_2022 validation predictions of dev model (val_train fit)",
            "validation_f1": threshold["f1"], "validation_precision": threshold["precision"],
            "validation_recall": threshold["recall"],
            "note": "분석용 임계값. 실제 대출 승인 기준이 아니며 Test로 조정하지 않음"},
        "reference_threshold": {"value": 0.5},
        "risk_score": {"formula": "probability * 100", "calibrated": False},
        "grade_policy": None,
        "grade_policy_note": "검증되지 않은 위험 등급·실제 부도확률(PD)은 제공하지 않음",
    }
    write_json(model_dir / "thresholds.json", thresholds)
    write_json(model_dir / "environment.json", environment())
    write_json(model_dir / "evaluation_metrics.json", metrics)
    (model_dir / "predict_example.py").write_text(EXAMPLE_CODE, encoding="utf-8")

    runs = {r["name"]: r for r in data_cfg["eligibility"]["target_runs"]}
    metadata = {
        "model_version": version, "feature_version": cfg["model"]["feature_version"],
        "target_version": cfg["model"]["target_version"], "grade_policy_version": None,
        "created_on": date.today().isoformat(), "model_type": "LightGBM Booster (binary)",
        "model_file": MODEL_FILE, "model_file_sha256": sha256(model_dir / MODEL_FILE),
        "num_boost_round": best_rounds, "seed": seed, "num_threads": threads,
        "feature_order": MODEL_FEATURES,
        "target_definition": "재무위험 대리 Target(실제 부도 아님): target_year=base_year+1, "
                             "R1=영업이익<0 AND 영업CF<0, R2=영업CF<0 AND 유동자산<유동부채, "
                             "Target=R1 OR R2 (세 값 논리, NULL 제외)",
        "output": {"probability": "uncalibrated", "risk_score": "probability*100",
                   "shap_output_space": OUTPUT_SPACE},
        "class_weight_policy": {"selected": class_weight,
                                "rule": "balanced = scale_pos_weight Nneg/Npos of the "
                                        "training data; is_unbalance not used",
                                "final_scale_pos_weight": final_weights.get("scale_pos_weight")},
        "threshold": {"analysis": t, "reference": 0.5,
                      "basis": thresholds["analysis_threshold"]["policy"]},
        "periods": {name: {"base_years": runs[name]["base_years"],
                           "label_cutoff_date": runs[name]["label_cutoff_date"],
                           "rows": len(frames[name]), "positives": int(frames[name]["target"]
                                                                       .sum()),
                           "key_sha256": key_hash(frames[name])}
                    for name in frames},
        "test_freeze_date": cfg["data"]["test_freeze_date"],
        "training_data_sha256": data_hash_before,
        "config_sha256": {"config/model.yaml": sha256(ROOT / "config/model.yaml"),
                          "config/data.yaml": sha256(ROOT / "config/data.yaml")},
        "selection_sha256": selection_hash,
        "git": git_state(ROOT), "environment": environment(),
        "feature_generation": "src/chainone/features (snapshot.build_features 등) 기존 구현을 "
                              "함께 전달한다",
        "not_included": ["probability calibration", "risk grades", "AI Server API",
                         "DB load", "batch update"],
    }
    write_json(model_dir / "model_metadata.json", metadata)
    write_guide(model_dir / "README.md", metadata, thresholds, metrics)

    # 재로드 예측 일치
    bundle = load_bundle(model_dir)
    reloaded = bundle_predict(bundle, test)
    add_check(checks, "reload_prediction_equal",
              int(not np.allclose(reloaded["probability"].to_numpy(), p_test, atol=1e-12)))
    add_check(checks, "reload_shap_matches_shap_package",
              int(not np.allclose(reloaded[[f"shap_{f}" for f in MODEL_FEATURES]].to_numpy(),
                                  test_explanation.values, atol=1e-6)))
    null_x = x_test.isna()
    add_check(checks, "feature_null_preserved_as_nan",
              int((null_x.to_numpy() != test[MODEL_FEATURES].isna().to_numpy()).sum()))
    add_check(checks, "training_data_unchanged",
              sum(sha256(p) != data_hash_before[r] for r, p in paths.items()))

    report_files = [report_dir / "evaluation_metrics.json", report_dir / "model_comparison.csv",
                    report_dir / "test_predictions.csv", report_dir / "shap_importance.csv",
                    *sorted(p for p in modeling_dir.iterdir() if p.is_file()), *figures]
    manifest_payload = write_manifest(model_dir, report_files, ROOT)
    required = ["lightgbm_model.txt", "best_params.json", "feature_schema.json",
                "thresholds.json", "model_metadata.json", "environment.json",
                "evaluation_metrics.json", "predict_example.py", "README.md"]
    add_check(checks, "artifacts_missing",
              sum(name not in manifest_payload["bundle"] for name in required)
              + sum(not p.exists() for p in report_files))

    check_frame = pd.DataFrame(checks)
    check_frame.to_csv(modeling_dir / "model_checks.csv", index=False)
    write_manifest(model_dir, report_files + [modeling_dir / "model_checks.csv"], ROOT)

    table = []
    for label, block in (("dev train (val_train)", metrics["dev_model"]["train"]),
                         ("validation", metrics["dev_model"]["validation"]),
                         ("final train", metrics["final_model"]["train"]),
                         ("test", metrics["final_model"]["test"])):
        for key, m in block.items():
            table.append({"sample": label, "cut": key, **{k: m[k] for k in (
                "n", "positive_rate", "roc_auc", "average_precision", "pr_auc", "accuracy",
                "precision", "recall", "f1", "specificity", "brier", "log_loss", "tn", "fp",
                "fn", "tp")}})
    pd.DataFrame(table).to_csv(modeling_dir / "metrics_summary.csv", index=False)
    with pd.option_context("display.width", 200, "display.max_columns", 30):
        print(pd.DataFrame(table).round(4).to_string(index=False))
        print(importance[importance["sample"] == "test"][
            ["rank", "feature", "mean_abs_shap", "direction"]].to_string(index=False))
        print(sens.round(4).to_string(index=False))
    failed = check_frame[check_frame["result"] == "FAIL"]
    print(failed.to_string(index=False) if len(failed) else f"Checks: {len(check_frame)} PASS")
    print(f"Model: {model_dir} | Reports: {report_dir}, {modeling_dir}")
    if len(failed):
        raise SystemExit("model checks failed")


if __name__ == "__main__":
    main()
