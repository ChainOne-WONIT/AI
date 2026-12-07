"""LightGBM Tree SHAP 분석 (STEP 19).

architecture §14. 출력 공간은 LightGBM raw margin(log-odds)이다.
base_value + Σ SHAP = raw_score, sigmoid(raw_score) = 예측 확률을 검증한다.
SHAP은 확률 변화량이 아니며, 부호는 모델의 위험 방향이지 인과효과가 아니다.
"""

from __future__ import annotations

import lightgbm as lgb
import numpy as np
import pandas as pd
import shap

from chainone.modeling.dataset import MODEL_FEATURES

OUTPUT_SPACE = "raw margin (log-odds) of LightGBM binary objective"


def sigmoid(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-x))


def tree_shap(booster: lgb.Booster, x: pd.DataFrame) -> shap.Explanation:
    explainer = shap.TreeExplainer(booster, model_output="raw")
    explanation = explainer(x[MODEL_FEATURES])
    explanation.feature_names = list(MODEL_FEATURES)
    return explanation


def additivity(booster: lgb.Booster, x: pd.DataFrame, explanation: shap.Explanation,
               atol: float = 1e-6, rtol: float = 1e-6) -> dict:
    """SHAP 가산성·sigmoid 일치, LightGBM 내장 TreeSHAP(pred_contrib)과의 교차 확인."""

    raw = booster.predict(x[MODEL_FEATURES], raw_score=True)
    prob = booster.predict(x[MODEL_FEATURES])
    base = np.asarray(explanation.base_values, dtype=float).reshape(-1)
    total = base + explanation.values.sum(axis=1)
    contrib = booster.predict(x[MODEL_FEATURES], pred_contrib=True)
    return {
        "rows": len(x), "output_space": OUTPUT_SPACE,
        "max_abs_additivity_error": float(np.max(np.abs(total - raw))),
        "additivity_pass": bool(np.allclose(total, raw, atol=atol, rtol=rtol)),
        "max_abs_sigmoid_error": float(np.max(np.abs(sigmoid(raw) - prob))),
        "sigmoid_pass": bool(np.allclose(sigmoid(raw), prob, atol=atol, rtol=rtol)),
        "max_abs_diff_vs_lightgbm_pred_contrib": float(np.max(np.abs(
            contrib[:, :-1] - explanation.values))),
        "pred_contrib_pass": bool(np.allclose(contrib[:, :-1], explanation.values,
                                              atol=atol, rtol=rtol)),
        "base_value": float(base[0]),
    }


def global_importance(values: np.ndarray, x: pd.DataFrame) -> pd.DataFrame:
    """mean(|SHAP|) 순위(동률은 X 순서), 방향(값과 SHAP의 Spearman), 결측 영향."""

    rows = []
    for i, feature in enumerate(MODEL_FEATURES):
        shap_values = values[:, i]
        observed = x[feature].to_numpy()
        present = ~np.isnan(observed)
        corr = None
        if present.sum() >= 3 and len(np.unique(observed[present])) > 1:
            left = pd.Series(observed[present]).rank()
            right = pd.Series(shap_values[present]).rank()
            corr = float(left.corr(right))
        if corr is None or np.isnan(corr):
            direction = "undetermined"
        elif corr >= 0.1:
            direction = "higher value -> higher risk (log-odds)"
        elif corr <= -0.1:
            direction = "higher value -> lower risk (log-odds)"
        else:
            direction = "non-monotonic / weak"
        zero = present & (observed == 0)
        rows.append({
            "feature_order": i + 1, "feature": feature,
            "mean_abs_shap": float(np.abs(shap_values).mean()),
            "mean_shap": float(shap_values.mean()),
            "value_shap_spearman": corr, "direction": direction,
            "null_rows": int((~present).sum()),
            "mean_shap_when_null": float(shap_values[~present].mean()) if (~present).any()
            else None,
            "mean_abs_shap_when_null": float(np.abs(shap_values[~present]).mean())
            if (~present).any() else None,
            "mean_shap_when_present": float(shap_values[present].mean()) if present.any()
            else None,
            "zero_rows": int(zero.sum()),
            "mean_shap_when_zero": float(shap_values[zero].mean()) if zero.any() else None,
        })
    frame = pd.DataFrame(rows).sort_values(["mean_abs_shap", "feature_order"],
                                           ascending=[False, True], kind="mergesort")
    frame.insert(0, "rank", range(1, len(frame) + 1))
    return frame.reset_index(drop=True)


def local_contributions(keys: pd.DataFrame, x: pd.DataFrame, values: np.ndarray,
                        base: float, raw: np.ndarray, prob: np.ndarray,
                        top: int = 3) -> pd.DataFrame:
    """기업별 SHAP 기여도(wide)와 절대값 상위 기여 Feature(동률은 X 순서)."""

    frame = keys.reset_index(drop=True).copy()
    for i, feature in enumerate(MODEL_FEATURES):
        frame[f"value_{feature}"] = x[feature].to_numpy()
        frame[f"shap_{feature}"] = values[:, i]
    frame["base_value"] = base
    frame["raw_score"] = raw
    frame["probability"] = prob
    order = np.lexsort((np.tile(np.arange(len(MODEL_FEATURES)), (len(values), 1)),
                        -np.abs(values)), axis=1) if len(values) else None
    for k in range(top):
        frame[f"top{k + 1}_feature"] = [MODEL_FEATURES[o[k]] for o in order] if order is not None \
            else []
        frame[f"top{k + 1}_shap"] = [values[r, o[k]] for r, o in enumerate(order)] \
            if order is not None else []
    return frame
