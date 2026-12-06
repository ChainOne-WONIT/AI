"""LightGBM 학습·클래스 가중치·하이퍼파라미터 탐색·임계값 (STEP 16~17).

architecture §11·§13, target_spec §13.2. 입력은 X1~X10(MODEL_FEATURES 순서)뿐이며 NULL은
NaN으로 전달해 LightGBM 네이티브 결측 처리에 맡긴다(0과 구분, 대체·winsorization·SMOTE 없음).
튜닝·가중치·iteration·임계값은 개발 fold(DEV_2022)에서만 결정한다.
"""

from __future__ import annotations

import math

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score

from chainone.modeling.dataset import MODEL_FEATURES

FIXED_PARAMS = {
    "objective": "binary", "boosting_type": "gbdt", "deterministic": True,
    "force_col_wise": True, "use_missing": True, "zero_as_missing": False, "verbosity": -1,
}
EARLY_STOPPING_METRIC = "average_precision"


def feature_matrix(frame: pd.DataFrame) -> pd.DataFrame:
    """X1~X10을 고정 순서의 float 행렬로 변환한다. NULL→NaN, 0은 0 그대로, inf는 거부."""

    missing = [f for f in MODEL_FEATURES if f not in frame.columns]
    if missing:
        raise ValueError(f"missing model features: {missing}")
    matrix = pd.DataFrame(
        {f: frame[f].astype("Float64").to_numpy(dtype=float, na_value=np.nan)
         for f in MODEL_FEATURES}, index=frame.index)
    if np.isinf(matrix.to_numpy()).any():
        raise ValueError("infinite feature value")
    return matrix


def target_vector(frame: pd.DataFrame) -> np.ndarray:
    target = frame["target"]
    if target.isna().any() or not target.isin([0, 1]).all():
        raise ValueError("target must be 0/1 without NULL")
    return target.astype(int).to_numpy()


def class_weight_params(y: np.ndarray, policy: str) -> dict:
    """none: 가중치 없음, balanced: scale_pos_weight = Nneg/Npos (해당 학습 데이터 분포)."""

    if policy == "none":
        return {}
    if policy != "balanced":
        raise ValueError(f"unknown class weight policy: {policy}")
    positives = int(y.sum())
    negatives = len(y) - positives
    if not positives or not negatives:
        raise ValueError("class weight needs both classes")
    return {"scale_pos_weight": negatives / positives}


def lgb_params(params: dict, seed: int, threads: int) -> dict:
    full = {**FIXED_PARAMS, **params, "seed": seed, "bagging_seed": seed,
            "feature_fraction_seed": seed, "data_random_seed": seed, "num_threads": threads}
    if "is_unbalance" in full and "scale_pos_weight" in full:
        raise ValueError("is_unbalance and scale_pos_weight must not be combined")
    if full.get("bagging_fraction", 1.0) < 1.0:
        full.setdefault("bagging_freq", 1)
    return full


def fit(x: pd.DataFrame, y: np.ndarray, params: dict, rounds: int,
        valid: tuple[pd.DataFrame, np.ndarray] | None = None,
        early_stopping: int | None = None) -> lgb.Booster:
    if list(x.columns) != MODEL_FEATURES:
        raise ValueError("feature order mismatch")
    train = lgb.Dataset(x, y, feature_name=MODEL_FEATURES, free_raw_data=False)
    valid_sets, callbacks = [], []
    if valid is not None:
        valid_sets.append(lgb.Dataset(valid[0], valid[1], reference=train))
        if early_stopping:
            callbacks.append(lgb.early_stopping(early_stopping, first_metric_only=True,
                                                verbose=False))
    return lgb.train({**params, "metric": [EARLY_STOPPING_METRIC, "auc"]}, train,
                     num_boost_round=rounds, valid_sets=valid_sets, callbacks=callbacks)


def best_rounds(booster: lgb.Booster) -> int:
    return booster.best_iteration or booster.current_iteration()


def predict(booster: lgb.Booster, x: pd.DataFrame, rounds: int | None = None) -> np.ndarray:
    return booster.predict(x[MODEL_FEATURES], num_iteration=rounds)


def ranking_scores(y: np.ndarray, p: np.ndarray) -> dict:
    two = len(np.unique(y)) == 2
    return {"average_precision": float(average_precision_score(y, p)) if two else None,
            "roc_auc": float(roc_auc_score(y, p)) if two else None}


def sample_params(rng: np.random.Generator, space: dict) -> dict:
    """탐색 공간 1회 표본. 키 정렬 순서로 뽑아 재현한다. num_leaves ≤ 2^max_depth로 제한."""

    params = {}
    for name in sorted(space):
        spec = space[name]
        kind = spec["type"]
        if kind == "int":
            value = int(rng.integers(spec["low"], spec["high"] + 1))
        elif kind == "uniform":
            value = round(float(rng.uniform(spec["low"], spec["high"])), 4)
        elif kind == "loguniform":
            value = round(float(math.exp(rng.uniform(math.log(spec["low"]),
                                                      math.log(spec["high"])))), 5)
        elif kind == "choice":
            value = spec["values"][int(rng.integers(len(spec["values"])))]
        else:
            raise ValueError(f"unknown space type: {kind}")
        params[name] = value
    if params.get("max_depth", -1) > 0 and "num_leaves" in params:
        params["num_leaves"] = min(params["num_leaves"], 2 ** params["max_depth"])
    return params


def evaluate_candidate(name: str, params: dict, class_weight: str, dev: dict, seed: int,
                       threads: int, max_rounds: int, early_stopping: int) -> dict:
    """개발 fold 1회 학습: val_train 학습, validation early stopping·평가."""

    weights = class_weight_params(dev["y_train"], class_weight)
    booster = fit(dev["x_train"], dev["y_train"], lgb_params({**params, **weights}, seed, threads),
                  max_rounds, (dev["x_valid"], dev["y_valid"]), early_stopping)
    rounds = best_rounds(booster)
    train_scores = ranking_scores(dev["y_train"], predict(booster, dev["x_train"], rounds))
    valid_p = predict(booster, dev["x_valid"], rounds)
    valid_scores = ranking_scores(dev["y_valid"], valid_p)
    return {
        "candidate": name, "class_weight": class_weight,
        "scale_pos_weight": weights.get("scale_pos_weight"), "best_iteration": rounds,
        "train_average_precision": train_scores["average_precision"],
        "train_roc_auc": train_scores["roc_auc"],
        "valid_average_precision": valid_scores["average_precision"],
        "valid_roc_auc": valid_scores["roc_auc"],
        "gap_average_precision": train_scores["average_precision"]
        - valid_scores["average_precision"],
        "gap_roc_auc": train_scores["roc_auc"] - valid_scores["roc_auc"],
        "valid_brier": float(np.mean((valid_p - dev["y_valid"]) ** 2)),
        **{f"param_{k}": v for k, v in params.items()},
        "_valid_p": valid_p,
    }


def tune(dev: dict, space: dict, trials: int, seed: int, threads: int, max_rounds: int,
         early_stopping: int) -> pd.DataFrame:
    """재현 가능한 제한적 무작위 탐색(Optuna 미도입). class_weight도 탐색 차원이다."""

    rng = np.random.default_rng(seed)
    rows = []
    for trial in range(trials):
        sampled = sample_params(rng, space)
        class_weight = sampled.pop("class_weight", "none")
        row = evaluate_candidate(f"trial_{trial:02d}", sampled, class_weight, dev, seed,
                                 threads, max_rounds, early_stopping)
        rows.append({"trial": trial, **row})
    return pd.DataFrame(rows)


def select_trial(trials: pd.DataFrame, metric: str = "valid_average_precision") -> pd.Series:
    """개발 AP 최대 → ROC-AUC 최대 → trial 번호 최소."""

    ranked = trials.sort_values([metric, "valid_roc_auc", "trial"],
                                ascending=[False, False, True], kind="mergesort")
    return ranked.iloc[0]


def f1_threshold(y: np.ndarray, p: np.ndarray) -> dict:
    """F1 최대 임계값(pred = p >= t). 동률이면 높은 Recall, 이후 낮은 임계값."""

    positives = int(y.sum())
    best = None
    for t in np.unique(p):
        pred = p >= t
        tp = int((pred & (y == 1)).sum())
        predicted = int(pred.sum())
        precision = tp / predicted if predicted else 0.0
        recall = tp / positives if positives else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        key = (round(f1, 12), round(recall, 12), -float(t))
        if best is None or key > best[0]:
            best = (key, {"threshold": float(t), "f1": f1, "precision": precision,
                          "recall": recall})
    return best[1]
