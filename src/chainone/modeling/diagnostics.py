"""개발 fold(DEV_2022) 전용 성능 진단: 기준선·Feature 그룹 제거·과적합·분포 변화·Lift.

진단 결과는 기존 최종 모델·임계값·Test 평가를 바꾸지 않는다(architecture §11·§13).
Dummy·L2 Logistic은 성능 기준선이며 서비스 모델 후보가 아니다.
"""

from __future__ import annotations

import math

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.dummy import DummyClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.model_selection import StratifiedKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from chainone.modeling.dataset import MODEL_FEATURES

FEATURE_GROUPS = {
    "contract_X1_X3": MODEL_FEATURES[0:3],
    "customer_X4_X8": MODEL_FEATURES[3:8],
    "correction_X9_X10": MODEL_FEATURES[8:10],
}
LIFT_FRACTIONS = (0.1, 0.2, 0.3)


def dummy_prior(x_train: pd.DataFrame, y_train: np.ndarray):
    return DummyClassifier(strategy="prior").fit(x_train.fillna(0), y_train)


def l2_logistic(x_train: pd.DataFrame, y_train: np.ndarray, seed: int):
    """Train 중앙값 대체(전부 결측 열은 0으로 유지)·표준화·L2(C=1). 기준선 전용."""

    model = make_pipeline(SimpleImputer(strategy="median", keep_empty_features=True),
                          StandardScaler(),
                          LogisticRegression(C=1.0, max_iter=1000, random_state=seed))
    return model.fit(x_train, y_train)


def fit_subset(x: pd.DataFrame, y: np.ndarray, columns: list[str], params: dict,
               rounds: int) -> lgb.Booster:
    data = lgb.Dataset(x[columns], y, feature_name=list(columns), free_raw_data=False)
    return lgb.train(params, data, num_boost_round=rounds)


def lift_at(y: np.ndarray, p: np.ndarray, fraction: float) -> dict:
    """위험 점수 상위 fraction 구간(내림차순, 동률은 입력 순서)의 정밀도·재현율·Lift."""

    y = np.asarray(y).astype(int)
    order = np.argsort(-np.asarray(p, dtype=float), kind="mergesort")
    k = max(1, math.ceil(len(y) * fraction))
    top = y[order[:k]]
    prevalence = y.mean()
    precision = float(top.mean())
    return {"top": fraction, "rows": k, "positives": int(top.sum()), "precision": precision,
            "recall": float(top.sum() / y.sum()) if y.sum() else None,
            "lift": precision / prevalence if prevalence else None}


def score_report(y_train, p_train, y_valid, p_valid) -> dict:
    """ROC-AUC·AP·Gap·Brier·0.5 기준 Precision/Recall·상위 10/20/30% Lift."""

    def scores(y, p):
        return roc_auc_score(y, p), average_precision_score(y, p)

    train_auc, train_ap = scores(y_train, p_train)
    valid_auc, valid_ap = scores(y_valid, p_valid)
    pred = np.asarray(p_valid) >= 0.5
    tp = int((pred & (y_valid == 1)).sum())
    out = {"train_roc_auc": train_auc, "valid_roc_auc": valid_auc,
           "gap_roc_auc": train_auc - valid_auc, "train_ap": train_ap, "valid_ap": valid_ap,
           "gap_ap": train_ap - valid_ap, "valid_ap_baseline": float(np.mean(y_valid)),
           "valid_brier": brier_score_loss(y_valid, p_valid),
           "valid_precision_0_5": tp / pred.sum() if pred.sum() else None,
           "valid_recall_0_5": tp / int(y_valid.sum())}
    for fraction in LIFT_FRACTIONS:
        lift = lift_at(y_valid, p_valid, fraction)
        tag = f"top{int(fraction * 100)}"
        out.update({f"{tag}_precision": lift["precision"], f"{tag}_recall": lift["recall"],
                    f"{tag}_lift": lift["lift"]})
    return out


def paired_bootstrap(y: np.ndarray, p_model: np.ndarray, p_ref: np.ndarray, resamples: int,
                     seed: int) -> dict:
    """같은 재표본에서 (모델 − 기준) ROC-AUC·AP 차이의 95% 구간. validation은 기업당 1행."""

    rng = np.random.default_rng(seed)
    n = len(y)
    diffs = {"roc_auc": [], "ap": []}
    for _ in range(resamples):
        idx = rng.integers(0, n, n)
        if len(np.unique(y[idx])) < 2:
            continue
        diffs["roc_auc"].append(roc_auc_score(y[idx], p_model[idx])
                                - roc_auc_score(y[idx], p_ref[idx]))
        diffs["ap"].append(average_precision_score(y[idx], p_model[idx])
                           - average_precision_score(y[idx], p_ref[idx]))
    return {f"diff_{k}_ci_{side}": float(np.percentile(v, q)) for k, v in diffs.items()
            for side, q in (("low", 2.5), ("high", 97.5))}


def score_bands(y: np.ndarray, p: np.ndarray, bands: int = 10) -> pd.DataFrame:
    """위험 점수(확률×100) 순위 10분위별 실제 양성률(1분위 = 최고 위험)."""

    order = np.argsort(-np.asarray(p, dtype=float), kind="mergesort")
    groups = np.array_split(order, bands)
    rows = []
    for i, idx in enumerate(groups):
        rows.append({"band": i + 1, "rows": len(idx), "score_min": float(p[idx].min() * 100),
                     "score_max": float(p[idx].max() * 100),
                     "mean_score": float(p[idx].mean() * 100),
                     "positive_rate": float(np.asarray(y)[idx].mean()),
                     "lift": float(np.asarray(y)[idx].mean() / np.mean(y))})
    return pd.DataFrame(rows)


def psi(expected: pd.Series, actual: pd.Series, bins: int = 10) -> float:
    """Population Stability Index. 기준 분포 분위 경계 + NULL 별도 구간, 0 구간은 1e-4로 보정."""

    e = expected.astype(float)
    a = actual.astype(float)
    edges = np.unique(np.nanquantile(e.dropna(), np.linspace(0, 1, bins + 1))) \
        if e.notna().any() else np.array([])

    def shares(values):
        counts = [values.isna().sum()]
        if len(edges) > 1:
            cut = pd.cut(values.dropna(), np.r_[-np.inf, edges[1:-1], np.inf])
            counts += list(cut.value_counts(sort=False))
        else:
            counts.append(values.notna().sum())
        share = np.array(counts, dtype=float) / len(values)
        return np.clip(share, 1e-4, None)

    se, sa = shares(e), shares(a)
    return float(np.sum((sa - se) * np.log(sa / se)))


def adversarial_auc(x_a: pd.DataFrame, x_b: pd.DataFrame, params: dict, rounds: int,
                    seed: int, folds: int = 5) -> float:
    """두 연도 표본을 구분하는 교차검증 ROC-AUC(0.5 ≈ 분포 동일)."""

    x = pd.concat([x_a, x_b], ignore_index=True)
    y = np.r_[np.zeros(len(x_a)), np.ones(len(x_b))].astype(int)
    oof = np.zeros(len(x))
    for train_idx, test_idx in StratifiedKFold(folds, shuffle=True, random_state=seed).split(
            x, y):
        booster = fit_subset(x.iloc[train_idx], y[train_idx], MODEL_FEATURES, params, rounds)
        oof[test_idx] = booster.predict(x.iloc[test_idx])
    return float(roc_auc_score(y, oof))
