"""개발 데이터 EDA (STEP 15). Test는 분할 무결성 검증 외에는 사용하지 않는다.

전처리·Feature 제거·결측 대체·이상치 처리·재표본화를 적용하지 않고 현황만 기록한다.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from chainone.features.eligibility import FEATURES


def class_distribution(datasets: dict[str, pd.DataFrame], frozen: set[str]) -> pd.DataFrame:
    """실행·기준연도별 표본 수와 양성률. 동결(Test) 실행은 건수·클래스 존재만 기록한다."""

    rows = []
    for run, frame in datasets.items():
        for scope, group in [("ALL", frame)] + [(str(y), g) for y, g in
                                                 frame.groupby("base_year")]:
            row = {"run": run, "scope": scope, "rows": len(group),
                   "two_classes": bool(group["target"].nunique() == 2)}
            if run not in frozen:
                positives = int((group["target"] == 1).sum())
                row.update({"positives": positives, "negatives": len(group) - positives,
                            "positive_rate": round(positives / len(group), 4) if len(group)
                            else None})
            rows.append(row)
    return pd.DataFrame(rows)


def auc(values: pd.Series, target: pd.Series) -> float | None:
    """단변량 AUC(순위 기반, 동률 평균 순위). 양·음성 중 하나가 없으면 NULL."""

    positives, negatives = int((target == 1).sum()), int((target == 0).sum())
    if not positives or not negatives:
        return None
    ranks = values.rank(method="average")
    return float((ranks[target == 1].sum() - positives * (positives + 1) / 2)
                 / (positives * negatives))


def feature_target(frame: pd.DataFrame) -> pd.DataFrame:
    """Feature 결측·0 여부별 양성률, 클래스별 중앙값, 단변량 AUC, 분위 구간 양성률."""

    rows = []
    target = frame["target"].astype(int)
    for feature in FEATURES:
        values = frame[feature].astype("Float64")
        present = values.notna()
        observed = values[present].astype(float)
        row = {"feature": feature, "rows": len(frame), "null_rate": round(1 - present.mean(), 4),
               "zero_count": int((observed == 0).sum()),
               "positive_rate_null": rate(target[~present]),
               "positive_rate_present": rate(target[present]),
               "positive_rate_zero": rate(target[present][observed == 0]),
               "median_target0": median(observed[target[present] == 0]),
               "median_target1": median(observed[target[present] == 1]),
               "auc_present": auc(observed, target[present]),
               "spearman_target": spearman(observed, target[present])}
        bins = pd.qcut(observed.rank(method="first"), 4, labels=False) if len(observed) >= 4 \
            else None
        for q in range(4):
            row[f"positive_rate_q{q + 1}"] = rate(target[present][bins == q]) \
                if bins is not None else None
        rows.append(row)
    return pd.DataFrame(rows)


def rate(target: pd.Series) -> float | None:
    return round(float(target.mean()), 4) if len(target) else None


def median(values: pd.Series) -> float | None:
    return float(values.median()) if len(values) else None


def spearman(values: pd.Series, target: pd.Series) -> float | None:
    if len(values) < 3 or values.nunique() < 2:
        return None
    # Spearman = 평균 순위의 Pearson 상관(scipy 의존성 없이 계산)
    left = values.astype(float).rank(method="average")
    right = target.astype(float).rank(method="average")
    return round(float(left.corr(right)), 4)


def correlations(frame: pd.DataFrame) -> pd.DataFrame:
    """Feature 간 Spearman 상관(쌍별 완전 관측), 긴 형식."""

    matrix = frame[FEATURES].astype("Float64").astype(float).corr(method="spearman",
                                                                  min_periods=30)
    pairs = []
    for i, left in enumerate(FEATURES):
        for right in FEATURES[i + 1:]:
            both = frame[[left, right]].notna().all(axis=1).sum()
            value = matrix.loc[left, right]
            pairs.append({"feature_a": left, "feature_b": right, "pair_rows": int(both),
                          "spearman": None if np.isnan(value) else round(float(value), 4)})
    return pd.DataFrame(pairs)


def subgroup_impact(frame: pd.DataFrame, masks: dict[str, pd.Series]) -> pd.DataFrame:
    """이상치·범위 차이 등 하위집단의 규모와 양성률(제거하지 않고 영향만 기록)."""

    target = frame["target"].astype(int)
    rows = []
    for name, mask in masks.items():
        mask = mask.fillna(False).astype(bool)
        rows.append({"subgroup": name, "rows": int(mask.sum()), "positive_rate": rate(target[mask]),
                     "rest_rows": int((~mask).sum()), "rest_positive_rate": rate(target[~mask])})
    return pd.DataFrame(rows)


def spearman_with_without(frame: pd.DataFrame, feature: str, mask: pd.Series) -> dict:
    present = frame[feature].notna()
    full = frame[present]
    trimmed = frame[present & ~mask.fillna(False).astype(bool)]
    return {"feature": feature,
            "spearman_all": spearman(full[feature].astype(float), full["target"]),
            "spearman_without_subgroup": spearman(trimmed[feature].astype(float),
                                                  trimmed["target"]),
            "auc_all": auc(full[feature].astype(float), full["target"].astype(int)),
            "auc_without_subgroup": auc(trimmed[feature].astype(float),
                                        trimmed["target"].astype(int))}
