"""STEP 16~20 모델 성능 진단(DEV_2022 전용) 실행 진입점.

사용: python pipelines/model_diagnostics.py [--link-only]
기준선(Dummy·L2 Logistic)·Feature 그룹 제거·과적합 원인·Lift를 val_train→validation에서만
평가한다. 동결 Test 파일은 읽지 않으며 기존 모델·임계값·예측·Test 지표를 변경하지 않는다.
실험 후(또는 --link-only) 진단 결과를 evaluation_metrics.json·model_comparison.csv·사용 가이드·
manifest에 추가 연결한다.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from model_pipeline import load_split

from chainone.modeling.artifacts import link_diagnostics, write_json
from chainone.modeling.dataset import MODEL_FEATURES
from chainone.modeling.diagnostics import (
    FEATURE_GROUPS,
    adversarial_auc,
    dummy_prior,
    fit_subset,
    l2_logistic,
    paired_bootstrap,
    psi,
    score_bands,
    score_report,
)
from chainone.modeling.eda import auc, correlations
from chainone.modeling.predict import sha256
from chainone.modeling.train import feature_matrix, fit, lgb_params, target_vector
from chainone.preprocessing.loader import load_config

ROOT = Path(__file__).resolve().parents[1]


def tree_hashes(*dirs: Path) -> dict:
    return {str(p.relative_to(ROOT)): sha256(p) for d in dirs for p in sorted(d.rglob("*"))
            if p.is_file() and "diagnostics" not in p.parts}


def main() -> None:
    cfg = load_config(ROOT / "config/model.yaml")
    seed, threads = cfg["model"]["seed"], cfg["model"]["num_threads"]
    null_token = cfg["model"]["null_token"]
    split_dir = ROOT / cfg["data"]["split_dir"]
    dev_fold = cfg["data"]["dev_fold"]
    resamples = cfg["evaluation"]["bootstrap_resamples"]
    out_dir = ROOT / cfg["output"]["modeling_dir"] / "diagnostics"
    out_dir.mkdir(parents=True, exist_ok=True)
    model_dir = ROOT / cfg["output"]["model_dir"] / cfg["model"]["version"]
    protected = [model_dir, ROOT / cfg["output"]["modeling_dir"]]
    protected_files = [ROOT / "reports" / n for n in (
        "evaluation_metrics.json", "model_comparison.csv", "test_predictions.csv",
        "shap_importance.csv")]
    before = {**tree_hashes(*protected), **{str(p): sha256(p) for p in protected_files}}
    data_paths = {r: split_dir / r / "training_dataset.csv"
                  for r in (dev_fold["train"], dev_fold["validation"], "final_train")}
    data_before = {r: sha256(p) for r, p in data_paths.items()}

    selection = json.loads((ROOT / cfg["output"]["modeling_dir"] / "frozen_selection.json")
                           .read_text(encoding="utf-8"))
    rounds = selection["num_boost_round"]
    params = lgb_params(selection["params"], seed, threads)   # class_weight none (선택 결과)

    train = load_split(data_paths[dev_fold["train"]], null_token)
    valid = load_split(data_paths[dev_fold["validation"]], null_token)
    final_train = load_split(data_paths["final_train"], null_token)
    x_tr, y_tr = feature_matrix(train), target_vector(train)
    x_va, y_va = feature_matrix(valid), target_vector(valid)
    print("=== DEV_2022 diagnostics (Test not loaded) ===", len(train), len(valid))

    # ------------------------------------------------------------- 1·2 기준선·그룹 제거
    preds = {}
    dummy = dummy_prior(x_tr, y_tr)
    preds["Dummy (prior)"] = (dummy.predict_proba(x_tr.fillna(0))[:, 1],
                              dummy.predict_proba(x_va.fillna(0))[:, 1], "baseline")
    logit = l2_logistic(x_tr, y_tr, seed)
    preds["L2 Logistic"] = (logit.predict_proba(x_tr)[:, 1], logit.predict_proba(x_va)[:, 1],
                            "baseline")
    existing = fit(x_tr, y_tr, params, rounds)
    preds["LightGBM (existing, X1~X10)"] = (existing.predict(x_tr), existing.predict(x_va),
                                            "existing")
    for group, columns in FEATURE_GROUPS.items():
        kept = [f for f in MODEL_FEATURES if f not in columns]
        booster = fit_subset(x_tr, y_tr, kept, params, rounds)
        preds[f"LightGBM without {group}"] = (booster.predict(x_tr[kept]),
                                              booster.predict(x_va[kept]), "ablation")
    kept = [f for f in MODEL_FEATURES if f not in ("top_customer_ratio", "customer_count")]
    booster = fit_subset(x_tr, y_tr, kept, params, rounds)
    preds["LightGBM without X5,X6 (corr. with X4)"] = (booster.predict(x_tr[kept]),
                                                       booster.predict(x_va[kept]), "ablation")

    reference = preds["LightGBM (existing, X1~X10)"][1]
    rows = []
    for name, (p_tr, p_va, role) in preds.items():
        row = {"experiment": name, "role": role, **score_report(y_tr, p_tr, y_va, p_va)}
        if role != "existing":
            row.update(paired_bootstrap(y_va, p_va, reference, resamples, seed))
        rows.append(row)
    comparison = pd.DataFrame(rows)
    comparison.to_csv(out_dir / "baseline_ablation.csv", index=False)
    bands = pd.concat([score_bands(y_va, p, 10).assign(experiment=name)
                       for name, (_, p, _) in preds.items() if "Dummy" not in name])
    bands.to_csv(out_dir / "score_bands_validation.csv", index=False)

    # ------------------------------------------------------------- 3 과적합 원인
    curve_model = fit(x_tr, y_tr, params, 400)
    curve = []
    for k in (10, 25, 50, 75, 100, rounds, 200, 300, 400):
        r = score_report(y_tr, curve_model.predict(x_tr, num_iteration=k), y_va,
                         curve_model.predict(x_va, num_iteration=k))
        curve.append({"iterations": k, **{c: r[c] for c in (
            "train_roc_auc", "valid_roc_auc", "gap_roc_auc", "train_ap", "valid_ap",
            "valid_brier")}})
    pd.DataFrame(curve).to_csv(out_dir / "iteration_curve.csv", index=False)

    complexity = []
    grid = {
        "existing (depth4, leaves16, mcs25)": {},
        "stumps (depth1)": {"max_depth": 1, "num_leaves": 2},
        "depth2": {"max_depth": 2, "num_leaves": 4},
        "depth3, mcs50": {"max_depth": 3, "num_leaves": 8, "min_child_samples": 50},
        "depth4, mcs100": {"min_child_samples": 100},
        "LightGBM default (leaves31, lr0.1)": {"max_depth": -1, "num_leaves": 31,
                                               "learning_rate": 0.1, "min_child_samples": 20,
                                               "lambda_l1": 0.0, "lambda_l2": 0.0,
                                               "feature_fraction": 1.0,
                                               "bagging_fraction": 1.0},
    }
    for name, change in grid.items():
        cand = lgb_params({**selection["params"], **change}, seed, threads)
        booster = fit(x_tr, y_tr, cand, rounds)
        r = score_report(y_tr, booster.predict(x_tr), y_va, booster.predict(x_va))
        complexity.append({"config": name, "iterations": rounds, **{c: r[c] for c in (
            "train_roc_auc", "valid_roc_auc", "gap_roc_auc", "train_ap", "valid_ap",
            "valid_brier")}})
    pd.DataFrame(complexity).to_csv(out_dir / "complexity.csv", index=False)

    rng = np.random.default_rng(seed)
    sizes = []
    for fraction in (0.25, 0.5, 0.75, 1.0):
        for rep in range(5 if fraction < 1 else 1):
            idx = np.sort(np.r_[
                rng.choice(np.flatnonzero(y_tr == 1), round((y_tr == 1).sum() * fraction),
                           replace=False),
                rng.choice(np.flatnonzero(y_tr == 0), round((y_tr == 0).sum() * fraction),
                           replace=False)])
            booster = fit(x_tr.iloc[idx], y_tr[idx], params, rounds)
            r = score_report(y_tr[idx], booster.predict(x_tr.iloc[idx]), y_va,
                             booster.predict(x_va))
            sizes.append({"fraction": fraction, "rep": rep, "rows": len(idx),
                          **{c: r[c] for c in ("train_roc_auc", "valid_roc_auc", "valid_ap")}})
    size_frame = pd.DataFrame(sizes)
    size_frame.to_csv(out_dir / "sample_size.csv", index=False)

    years = {int(y): g for y, g in final_train.groupby("base_year")}
    missing, relation, shift = [], [], []
    for f in MODEL_FEATURES:
        row = {"feature": f}
        for name, frame in (("val_train_2020", train), ("validation_2022", valid)):
            present = frame[f].notna()
            t = frame["target"].astype(int)
            row[f"{name}_null_rate"] = float(1 - present.mean())
            row[f"{name}_pos_rate_null"] = float(t[~present].mean()) if (~present).any() else None
            row[f"{name}_pos_rate_present"] = float(t[present].mean())
        missing.append(row)
        rel = {"feature": f}
        for name, frame in (("val_train_2020", train), ("validation_2022", valid),
                            *((f"final_train_{y}", g) for y, g in years.items())):
            present = frame[f].notna()
            rel[f"auc_{name}"] = auc(frame.loc[present, f].astype(float),
                                     frame.loc[present, "target"].astype(int))
        relation.append(rel)
        shift.append({"feature": f, "psi_2020_vs_2022": psi(train[f], valid[f]),
                      "psi_2020_vs_2021": psi(years[2020][f], years[2021][f]),
                      "psi_2021_vs_2022": psi(years[2021][f], years[2022][f])})
    pd.DataFrame(missing).to_csv(out_dir / "missingness.csv", index=False)
    relation_frame = pd.DataFrame(relation)
    relation_frame.to_csv(out_dir / "feature_target_by_year.csv", index=False)
    shift_frame = pd.DataFrame(shift)
    adversarial = adversarial_auc(x_tr, x_va, lgb_params({"num_leaves": 7, "max_depth": 3,
                                                          "learning_rate": 0.05}, seed,
                                                         threads), 100, seed)
    shift_frame.to_csv(out_dir / "year_shift.csv", index=False)
    corr = correlations(train)
    corr[corr["spearman"].abs() >= 0.7].to_csv(out_dir / "high_correlation_val_train.csv",
                                               index=False)

    summary = {
        "scope": "DEV_2022 only (val_train -> validation); frozen Test not loaded",
        "positive_rate": {"val_train": float(y_tr.mean()), "validation": float(y_va.mean()),
                          **{f"final_train_{y}": float(g["target"].astype(int).mean())
                             for y, g in years.items()}},
        "adversarial_auc_2020_vs_2022": adversarial,
        "sample_size_mean_valid_auc": size_frame.groupby("fraction")["valid_roc_auc"].mean()
        .round(4).to_dict(),
        "univariate_auc_sign_flips": int(sum(
            (r["auc_val_train_2020"] - 0.5) * (r["auc_validation_2022"] - 0.5) < 0
            for r in relation if r["auc_val_train_2020"] and r["auc_validation_2022"])),
    }
    write_json(out_dir / "diagnostic_summary.json", summary)

    after = {**tree_hashes(*protected), **{str(p): sha256(p) for p in protected_files}}
    checks = pd.DataFrame([
        {"check": "existing_artifacts_unchanged", "violations": sum(
            before.get(k) != v for k, v in after.items()) + len(set(before) ^ set(after))},
        {"check": "training_data_unchanged", "violations": sum(
            sha256(p) != data_before[r] for r, p in data_paths.items())},
        {"check": "existing_model_reproduced", "violations": int(not np.allclose(
            reference, json_free_validation(ROOT / cfg["output"]["modeling_dir"]), atol=1e-12))},
    ]).assign(result=lambda f: np.where(f["violations"] == 0, "PASS", "FAIL"))
    checks.to_csv(out_dir / "diagnostics_checks.csv", index=False)

    with pd.option_context("display.width", 250, "display.max_columns", 40):
        print(comparison[["experiment", "train_roc_auc", "valid_roc_auc", "gap_roc_auc",
                          "valid_ap", "valid_brier", "valid_precision_0_5", "valid_recall_0_5",
                          "top10_lift", "top20_lift", "top30_lift", "diff_roc_auc_ci_low",
                          "diff_roc_auc_ci_high"]].round(4).to_string(index=False))
        for name in ("iteration_curve", "complexity"):
            print(pd.read_csv(out_dir / f"{name}.csv").round(4).to_string(index=False))
        print(size_frame.groupby("fraction")[["rows", "train_roc_auc", "valid_roc_auc",
                                              "valid_ap"]].mean().round(4).to_string())
        print(pd.DataFrame(missing).round(3).to_string(index=False))
        print(relation_frame.round(3).to_string(index=False))
        print(shift_frame.round(3).to_string(index=False))
        print(bands[bands["experiment"].str.startswith("LightGBM (existing")].round(3)
              .to_string(index=False))
        print(json.dumps(summary, indent=1))
        print(checks.to_string(index=False))
    if (checks["result"] == "FAIL").any():
        raise SystemExit("diagnostic checks failed")


def json_free_validation(modeling_dir: Path) -> np.ndarray:
    """기존 파이프라인이 저장한 개발 모델 validation 예측(재현 대조용)."""

    frame = pd.read_csv(modeling_dir / "development_predictions.csv", dtype={"corp_code": str})
    return frame[frame["sample"] == "validation"]["probability"].to_numpy()


def link() -> dict:
    """저장된 진단 결과를 평가 산출물·가이드·manifest에 연결(학습·Test 평가 없음)."""

    cfg = load_config(ROOT / "config/model.yaml")
    model_dir = ROOT / cfg["output"]["model_dir"] / cfg["model"]["version"]
    return link_diagnostics(model_dir, ROOT / cfg["output"]["report_dir"],
                            ROOT / cfg["output"]["modeling_dir"] / "diagnostics", ROOT)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--link-only", action="store_true",
                        help="실험을 다시 실행하지 않고 저장된 진단 결과만 연결")
    if not parser.parse_args().link_only:
        main()
    link()
