"""분류·확률 평가 지표, 신뢰성(calibration), 기업 단위 bootstrap (STEP 18).

architecture §11·§13. 판정 불가능한 지표는 None과 사유로 남긴다. 확률 보정 모델은 적용하지 않는다.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.metrics import (
    auc,
    average_precision_score,
    brier_score_loss,
    log_loss,
    precision_recall_curve,
    roc_auc_score,
)


def classification_metrics(y: np.ndarray, p: np.ndarray, threshold: float) -> dict:
    y = np.asarray(y).astype(int)
    p = np.asarray(p, dtype=float)
    if ((p < 0) | (p > 1) | np.isnan(p)).any():
        raise ValueError("probability out of [0, 1]")
    pred = (p >= threshold).astype(int)
    tp = int(((pred == 1) & (y == 1)).sum())
    fp = int(((pred == 1) & (y == 0)).sum())
    tn = int(((pred == 0) & (y == 0)).sum())
    fn = int(((pred == 0) & (y == 1)).sum())
    two = len(np.unique(y)) == 2
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    f1 = (2 * precision * recall / (precision + recall)
          if precision is not None and recall is not None and precision + recall else
          (0.0 if precision is not None or recall is not None else None))
    if two:
        curve_precision, curve_recall, _ = precision_recall_curve(y, p)
        pr_auc = float(auc(curve_recall, curve_precision))
    return {
        "n": len(y), "positives": int(y.sum()), "positive_rate": float(y.mean()),
        "threshold": float(threshold),
        "roc_auc": float(roc_auc_score(y, p)) if two else None,
        "pr_auc": pr_auc if two else None,
        "average_precision": float(average_precision_score(y, p)) if two else None,
        "accuracy": (tp + tn) / len(y), "precision": precision, "recall": recall, "f1": f1,
        "specificity": tn / (tn + fp) if tn + fp else None,
        "brier": float(brier_score_loss(y, p)),
        "log_loss": float(log_loss(y, p, labels=[0, 1])),
        "tn": tn, "fp": fp, "fn": fn, "tp": tp,
        "note": None if two else "single class: ranking metrics undefined",
    }


def calibration_table(y: np.ndarray, p: np.ndarray, bins: int = 10) -> pd.DataFrame:
    """균등 폭 확률 구간별 평균 예측과 실제 양성률(신뢰성 곡선)."""

    y = np.asarray(y).astype(int)
    p = np.asarray(p, dtype=float)
    edges = np.linspace(0, 1, bins + 1)
    index = np.clip(np.digitize(p, edges[1:-1], right=False), 0, bins - 1)
    rows = []
    for b in range(bins):
        mask = index == b
        rows.append({"bin": b, "lower": edges[b], "upper": edges[b + 1], "n": int(mask.sum()),
                     "mean_predicted": float(p[mask].mean()) if mask.any() else None,
                     "observed_rate": float(y[mask].mean()) if mask.any() else None})
    return pd.DataFrame(rows)


def expected_calibration_error(table: pd.DataFrame) -> float:
    used = table[table["n"] > 0]
    weights = used["n"] / used["n"].sum()
    return float((weights * (used["mean_predicted"] - used["observed_rate"]).abs()).sum())


def bootstrap_ci(groups: pd.Series, y: np.ndarray, p: np.ndarray, resamples: int,
                 seed: int) -> dict:
    """기업(corp_code) 단위 재표본 AP·ROC-AUC 95% 백분위 구간. 단일 클래스 표본은 건너뛴다."""

    rng = np.random.default_rng(seed)
    codes = pd.Series(groups).astype(str).to_numpy()
    unique = np.unique(codes)
    rows_by_code = {c: np.flatnonzero(codes == c) for c in unique}
    y = np.asarray(y).astype(int)
    p = np.asarray(p, dtype=float)
    stats = {"average_precision": [], "roc_auc": []}
    skipped = 0
    for _ in range(resamples):
        drawn = rng.choice(unique, size=len(unique), replace=True)
        idx = np.concatenate([rows_by_code[c] for c in drawn])
        if len(np.unique(y[idx])) < 2:
            skipped += 1
            continue
        stats["average_precision"].append(average_precision_score(y[idx], p[idx]))
        stats["roc_auc"].append(roc_auc_score(y[idx], p[idx]))
    out = {"resamples": resamples, "skipped": skipped, "unit": "corp_code",
           "clusters": len(unique)}
    for name, values in stats.items():
        out[f"{name}_ci_low"] = float(np.percentile(values, 2.5)) if values else None
        out[f"{name}_ci_high"] = float(np.percentile(values, 97.5)) if values else None
    return out
