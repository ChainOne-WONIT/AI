"""Training Dataset 결합·시계열 분할 manifest·분할 검증 (STEP 14~15).

target_spec §8.2·§11~§13. 실행(label_cutoff)별 Feature Snapshot과 Target Labels를
`corp_code + base_year + snapshot_date`로 1:1 결합하고 Target NULL만 제외한다.
Feature NULL·0은 그대로 보존하며 모델 입력은 X1~X10뿐이다.
"""

from __future__ import annotations

import pandas as pd

from chainone.features.eligibility import FEATURES
from chainone.features.snapshot import typed_snapshot

KEY = ["corp_code", "base_year", "snapshot_date"]
TRAINING_COLUMNS = ["corp_code", "corp_name", "base_year", "snapshot_date", "target_year",
                    *FEATURES, "target"]
MODEL_FEATURES = list(FEATURES)
MANIFEST_COLUMNS = [*KEY, "run", "fold_id", "split_role", "training_cutoff_date",
                    "label_cutoff_date", "eligibility_reason"]


def build_training_dataset(snapshot: pd.DataFrame, labels: pd.DataFrame) -> dict:
    """반환: dataset(16열), join(카디널리티·제외 집계 dict)."""

    for name, frame in (("snapshot", snapshot), ("labels", labels)):
        if frame.duplicated(KEY).any() or frame[KEY].isna().any().any():
            raise ValueError(f"{name}: duplicate or null join key")

    run_snapshot = snapshot[snapshot["base_year"].isin(labels["base_year"].unique())]
    merged = run_snapshot.merge(labels[[*KEY, "target_year", "target"]], on=KEY, how="outer",
                                validate="one_to_one", indicator=True)
    matched = merged[merged["_merge"] == "both"]
    all_null = matched[FEATURES].isna().all(axis=1)
    labelled = matched["target"].notna()
    rows = matched[labelled & ~all_null]

    dataset = typed_snapshot(rows[[c for c in TRAINING_COLUMNS
                                   if c not in ("target_year", "target")]].copy())
    keyed = rows.set_index(KEY)
    index = pd.MultiIndex.from_frame(dataset[KEY])
    dataset.insert(4, "target_year", pd.array(keyed.loc[index, "target_year"].astype(int).tolist(),
                                              dtype="Int64"))
    dataset["target"] = pd.array(keyed.loc[index, "target"].astype(int).tolist(), dtype="Int8")

    join = {"snapshot_rows": len(run_snapshot), "label_rows": len(labels),
            "matched": len(matched),
            "snapshot_only": int((merged["_merge"] == "left_only").sum()),
            "label_only": int((merged["_merge"] == "right_only").sum()),
            "target_null_excluded": int((~labelled).sum()),
            "all_features_null_excluded": int((labelled & all_null).sum()),
            "training_rows": len(dataset)}

    return {"dataset": dataset[TRAINING_COLUMNS], "join": join}


def split_manifest(labels: pd.DataFrame, dataset: pd.DataFrame, run: dict, split: dict
                   ) -> pd.DataFrame:
    """data_dictionary §10 split_manifest: 스냅샷 키, fold_id, split_role, cutoff, 적격 사유."""

    eligible = set(map(tuple, dataset[KEY].astype(str).to_numpy()))
    keys = labels[KEY].astype(str)
    reason = ["TRAINING_ELIGIBLE" if tuple(k) in eligible else f"TARGET_{status}"
              for k, status in zip(keys.to_numpy(), labels["target_status"], strict=True)]
    return pd.DataFrame({
        **{k: labels[k] for k in KEY}, "run": run["name"], "fold_id": split["fold_id"],
        "split_role": split["split_role"], "training_cutoff_date": split["training_cutoff_date"],
        "label_cutoff_date": run["label_cutoff_date"], "eligibility_reason": reason,
    })[MANIFEST_COLUMNS]


def three_valued_target(r1, r2):
    if r1 == 1 or r2 == 1:
        return 1
    if r1 == 0 and r2 == 0:
        return 0
    return None


def split_checks(outputs: dict, snapshot: pd.DataFrame, splits: list[dict],
                 runs: dict) -> pd.DataFrame:
    """outputs[run] = {labels, provenance, dataset}. violations=0이면 PASS."""

    checks = []

    def add(name, violations, note=None):
        checks.append({"check": name, "violations": int(violations),
                       "result": "PASS" if violations == 0 else "FAIL", "note": note})

    features = snapshot.set_index(KEY)[FEATURES]

    for name, out in outputs.items():
        labels, provenance, dataset = out["labels"], out["provenance"], out["dataset"]
        cutoff = runs[name]["label_cutoff_date"]
        add(f"{name}_labels_pk", labels.duplicated(KEY).sum() + labels[KEY].isna().sum().sum())
        add(f"{name}_target_year", (labels["target_year"] != labels["base_year"] + 1).sum())
        add(f"{name}_target_domain", (~labels["target"].isin([0, 1]) & labels["target"].notna())
            .sum())
        add(f"{name}_three_valued_logic", sum(
            three_valued_target(None if pd.isna(a) else int(a), None if pd.isna(b) else int(b))
            != (None if pd.isna(t) else int(t))
            for a, b, t in zip(labels["operating_cashflow_risk_flag"],
                               labels["liquidity_risk_flag"], labels["target"], strict=True)))
        add(f"{name}_status_target_consistency",
            ((labels["target"] == 0) & (labels["target_status"] != "CONFIRMED_NORMAL")).sum()
            + ((labels["target"] == 1) & ~labels["target_status"].isin(
                ["CONFIRMED_RISK", "PARTIAL_CONFIRMED_RISK"])).sum()
            + (labels["target"].isna() & labels["target_status"].isin(
                ["CONFIRMED_NORMAL", "CONFIRMED_RISK", "PARTIAL_CONFIRMED_RISK"])).sum())
        add(f"{name}_label_after_cutoff",
            (labels["target_financial_public_date"].notna()
             & (labels["target_financial_public_date"] > cutoff)).sum())
        add(f"{name}_single_label_cutoff", int(provenance["label_cutoff_date"].nunique() != 1))
        add(f"{name}_columns", int(list(dataset.columns) != TRAINING_COLUMNS))
        add(f"{name}_target_null", dataset["target"].isna().sum())
        add(f"{name}_dataset_pk", dataset.duplicated(KEY).sum())
        joined = dataset.merge(labels[[*KEY, "target"]], on=KEY, suffixes=("", "_label"))
        add(f"{name}_label_mixing",
            (len(joined) != len(dataset)) + (joined["target"] != joined["target_label"]).sum(),
            "dataset target equals this run's label file")
        same = features.loc[pd.MultiIndex.from_frame(dataset[KEY])].reset_index(drop=True)
        mismatch = sum(int(((same[f].isna() != dataset[f].isna())
                            | (same[f].fillna(-999) != dataset[f].fillna(-999))).sum())
                       for f in FEATURES)
        add(f"{name}_feature_preserved", mismatch, "NULL and 0 kept as in feature_snapshot")
        add(f"{name}_base_2023_used", (dataset["base_year"] == 2023).sum())

    for fold in sorted({s["fold_id"] for s in splits}):
        roles = {s["split_role"]: s["run"] for s in splits if s["fold_id"] == fold}
        train = outputs[roles["train"]]
        for role in ("validation", "test"):
            if role not in roles:
                continue
            evaluation = outputs[roles[role]]["dataset"]
            snapshot_date = evaluation["snapshot_date"].min()
            used = train["provenance"].merge(train["dataset"][KEY].astype({"base_year": int}),
                                             on=KEY)
            add(f"{fold}_{role}_train_label_public_after_eval_snapshot",
                (used["public_date"] > snapshot_date).sum(),
                f"train labels public <= {snapshot_date}")
            add(f"{fold}_{role}_train_cutoff_after_eval_snapshot",
                int(runs[roles["train"]]["label_cutoff_date"] > snapshot_date))
            add(f"{fold}_{role}_base_year_order",
                int(train["dataset"]["base_year"].max() >= evaluation["base_year"].min()))
            add(f"{fold}_{role}_key_overlap",
                len(train["dataset"][KEY].merge(evaluation[KEY])))

    test_runs = [s["run"] for s in splits if s["split_role"] == "test"]
    other = [s["run"] for s in splits if s["split_role"] != "test"]
    for test in test_runs:
        test_keys = outputs[test]["dataset"][KEY]
        add(f"{test}_isolated", sum(len(test_keys.merge(outputs[r]["dataset"][KEY]))
                                    for r in other), "test keys absent from dev/train runs")
        add(f"{test}_two_classes", int(outputs[test]["dataset"]["target"].nunique() < 2))

    return pd.DataFrame(checks)
