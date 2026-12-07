"""Feature Snapshot 생성·품질 보고 (STEP 12).

STEP 8 `evaluate` 결과(연도말 계약 선택, 정정 이벤트, 스냅샷 모집단·결산월)를 재사용하여
X1~X10을 계산하고 14열 `feature_snapshot.csv`와 상태·커버리지·원천 추적·통계를 만든다.
Target·학습 데이터는 만들지 않는다.
"""

from __future__ import annotations

from decimal import Decimal

import pandas as pd

from chainone.features.eligibility import FEATURES

SNAPSHOT_COLUMNS = ["corp_code", "corp_name", "base_year", "snapshot_date", *FEATURES]
INTEGER_FEATURES = {"contract_ratio_over_100_count", "customer_count",
                    "major_contract_correction_count"}
RANGES = {
    "max_contract_ratio_3y": (0, None, True), "contract_ratio_over_100_count": (0, None, True),
    "annual_revenue_contribution": (0, None, True),
    "customer_concentration_hhi": (0, 1, False), "top_customer_ratio": (0, 1, False),
    "customer_count": (0, None, True), "concentration_change_3y": (-1, 1, True),
    "new_customer_ratio": (0, 1, True), "major_contract_correction_count": (0, None, True),
    "max_contract_amount_change_rate": (-1, None, True),
}  # (하한, 상한, 하한 포함 여부)


def supplier_names(contracts: pd.DataFrame, snapshot: str) -> pd.Series:
    """기준일까지 공개된 최신 공시의 공급사명(미래 사명 미사용)."""

    visible = contracts[contracts["public_date_confirmed"].notna()
                        & (contracts["public_date_confirmed"] <= snapshot)]
    latest = visible.sort_values(["public_date_confirmed", "rcept_no"]) \
        .groupby("supplier_corp_code").tail(1)
    return latest.set_index("supplier_corp_code")["supplier_name"]


def to_number(value):
    if value is None:
        return None
    return float(value) if isinstance(value, Decimal) else value


def build_features(result: dict, contracts: pd.DataFrame) -> dict:
    """evaluate()의 X1~X10 계산 결과로 14열 Snapshot·상태·커버리지·제외 목록을 만든다.

    모집단은 결산월 12월 확인 스냅샷이며 전 피처 NULL(전 피처 UNAVAILABLE)만 제외한다.
    """

    features = result["feature_results"]
    events = result["correction_events"]
    frames = result["year_frames"]
    population = result["snapshots"]
    december = population[population["fiscal_status"] == "DECEMBER_CONFIRMED"]
    keep = december[["corp_code", "base_year"]]
    features = features.merge(keep, on=["corp_code", "base_year"])
    statuses = features.assign(value=features["value"].map(to_number))

    wide = statuses.pivot(index=["corp_code", "base_year", "snapshot_date"],
                          columns="feature", values="value").reset_index()
    wide.columns.name = None
    all_null = wide[FEATURES].isna().all(axis=1)
    names = {t: supplier_names(contracts, f"{t}-12-31") for t in wide["base_year"].unique()}
    wide["corp_name"] = [names[t].get(c) for c, t in zip(wide["corp_code"], wide["base_year"],
                                                          strict=True)]

    quality = []
    for (corp, t, snapshot), group in features.groupby(["corp_code", "base_year",
                                                        "snapshot_date"]):
        frame = frames[t].get(corp)
        corp_events = events[(events["base_year"] == t) & (events["supplier_corp_code"] == corp)]
        quality.append({"corp_code": corp, "base_year": t, "snapshot_date": snapshot,
                        **coverage(frame, corp_events, group.to_dict("records"))})

    excluded = pd.concat([
        wide.loc[all_null, ["corp_code", "base_year", "snapshot_date"]]
        .assign(exclusion_reason="ALL_FEATURES_NULL"),
        population[population["fiscal_status"] != "DECEMBER_CONFIRMED"]
        .assign(exclusion_reason=lambda f: f["fiscal_status"])[
            ["corp_code", "base_year", "snapshot_date", "exclusion_reason"]],
    ], ignore_index=True)

    return {"snapshot": typed_snapshot(wide[~all_null].reindex(columns=SNAPSHOT_COLUMNS)),
            "status": statuses, "quality": pd.DataFrame(quality), "excluded": excluded}


def ratio(numerator, denominator):
    return None if not denominator else float(Decimal(numerator) / Decimal(denominator))


def coverage(frame: pd.DataFrame | None, events: pd.DataFrame, features: list[dict]) -> dict:
    """feature_spec §10 커버리지 지표(분모 0이면 NULL)와 스냅샷 coverage_status."""

    if frame is None:
        frame = pd.DataFrame(columns=["overlap", "contribution", "identified", "in_window",
                                      "ratio", "unknown"])

    overlap = frame[frame["overlap"]]
    valid_amount = overlap[overlap["contribution"].notna()]
    identified_amount = valid_amount[valid_amount["identified"]]
    window = frame[frame["in_window"]]
    used = events[events["event_usage"].isin(["USED", "EXCLUDED_UNLINKED",
                                              "EXCLUDED_ROOT_NOT_PUBLIC",
                                              "EXCLUDED_PREVIOUS_NOT_PUBLIC"])]
    verified = used[(used["event_usage"] == "USED")
                    & (used["correction_class"] == "AMOUNT_VERIFIED")]
    statuses = {f["status"] for f in features}

    if statuses == {"UNAVAILABLE"}:
        status = "UNAVAILABLE"
    elif statuses & {"PARTIAL", "UNAVAILABLE"}:
        status = "PARTIAL"
    elif statuses == {"NO_EVENTS_CONFIRMED"}:
        status = "NO_EVENTS_CONFIRMED"
    else:
        status = "COMPLETE"

    return {
        "buyer_count_coverage": ratio(int(overlap["identified"].sum()), len(overlap)),
        "buyer_amount_coverage": ratio(sum(identified_amount["contribution"], Decimal(0)),
                                       sum(valid_amount["contribution"], Decimal(0))),
        "contract_ratio_coverage": ratio(int(window["ratio"].notna().sum()), len(window)),
        "contract_period_coverage": ratio(len(overlap), len(overlap) + int(frame["unknown"].sum())),
        "correction_amount_coverage": ratio(len(verified), len(used)),
        "coverage_status": status,
        "partial_features": "|".join(f["feature"] for f in features
                                     if f["status"] == "PARTIAL") or None,
        "null_features": "|".join(f["feature"] for f in features
                                  if f["status"] == "UNAVAILABLE") or None,
    }


def typed_snapshot(frame: pd.DataFrame) -> pd.DataFrame:
    """data_dictionary §5 자료형: string / Int64 / Float64, 날짜는 ISO 문자열."""

    frame = frame.sort_values(["base_year", "corp_code"]).reset_index(drop=True)
    frame["corp_code"] = frame["corp_code"].astype("string")
    frame["corp_name"] = frame["corp_name"].astype("string")
    frame["base_year"] = frame["base_year"].astype("Int64")
    frame["snapshot_date"] = frame["snapshot_date"].astype("string")
    for feature in FEATURES:
        frame[feature] = pd.array(frame[feature].tolist(), dtype="Int64"
                                  if feature in INTEGER_FEATURES else "Float64")
    return frame[SNAPSHOT_COLUMNS]


def feature_statistics(snapshot: pd.DataFrame) -> pd.DataFrame:
    """Feature별·연도별 유효·NULL·0·분포·이상치(IQR 1.5배)·상수 여부."""

    rows = []
    groups = [("ALL", snapshot)] + [(str(y), g) for y, g in snapshot.groupby("base_year")]

    for scope, group in groups:
        for feature in FEATURES:
            values = group[feature].dropna().astype(float)
            row = {"scope": scope, "feature": feature, "rows": len(group),
                   "valid": len(values), "null": int(group[feature].isna().sum()),
                   "null_rate": round(float(group[feature].isna().mean()), 4) if len(group)
                   else None,
                   "zeros": int((values == 0).sum())}
            if len(values):
                q = values.quantile([0.01, 0.05, 0.25, 0.5, 0.75, 0.95, 0.99])
                iqr = q[0.75] - q[0.25]
                row.update({
                    "min": values.min(), "p01": q[0.01], "p05": q[0.05], "p25": q[0.25],
                    "median": q[0.5], "p75": q[0.75], "p95": q[0.95], "p99": q[0.99],
                    "max": values.max(), "mean": values.mean(),
                    "outliers_iqr": int(((values < q[0.25] - 1.5 * iqr)
                                         | (values > q[0.75] + 1.5 * iqr)).sum()),
                    "constant": bool(values.nunique() <= 1),
                })
            rows.append(row)

    return pd.DataFrame(rows)


def feature_checks(snapshot: pd.DataFrame, status: pd.DataFrame, contracts: pd.DataFrame,
                   events: pd.DataFrame, x3_public: pd.Series) -> pd.DataFrame:
    """스키마·PK·범위·NULL/0 구분·미래 정보·중복 집계 검증(violations=0이면 PASS)."""

    checks = []

    def add(name, violations, note=None):
        checks.append({"check": name, "violations": int(violations),
                       "result": "PASS" if violations == 0 else "FAIL", "note": note})

    add("schema_columns", int(list(snapshot.columns) != SNAPSHOT_COLUMNS), "14 columns, order")
    add("pk_duplicate", snapshot.duplicated(["corp_code", "base_year", "snapshot_date"]).sum())
    add("pk_null", snapshot[["corp_code", "base_year", "snapshot_date"]].isna().any(axis=1).sum())
    add("snapshot_year_mismatch",
        (snapshot["snapshot_date"].str[:4].astype(int) != snapshot["base_year"]).sum())
    add("all_features_null", snapshot[FEATURES].isna().all(axis=1).sum())

    for feature, (low, high, inclusive) in RANGES.items():
        values = snapshot[feature].dropna().astype(float)
        bad = (values < low) if inclusive else (values <= low)
        if high is not None:
            bad |= values > high
        add(f"range_{feature}", bad.sum())

    add("top_ratio_below_hhi",
        (snapshot["top_customer_ratio"] + 1e-12 < snapshot["customer_concentration_hhi"])
        .fillna(False).sum())
    add("x9_x10_null_mismatch", (snapshot["major_contract_correction_count"].isna()
                                 != snapshot["max_contract_amount_change_rate"].isna()).sum())

    merged = status.merge(snapshot[["corp_code", "base_year"]], on=["corp_code", "base_year"])
    null = merged["value"].isna()
    add("null_without_unavailable", (null & (merged["status"] != "UNAVAILABLE")).sum())
    add("value_with_unavailable", (~null & (merged["status"] == "UNAVAILABLE")).sum())
    add("zero_claimed_with_observations",
        ((merged["status"] == "NO_EVENTS_CONFIRMED") & (merged["n_total"] > 0)).sum())
    add("no_events_nonzero",
        ((merged["status"] == "NO_EVENTS_CONFIRMED") & ~null
         & (merged["value"].astype(float) != 0)).sum())

    public = contracts.set_index("rcept_no")["public_date_confirmed"]
    event_public = events.drop_duplicates("rcept_no").set_index("rcept_no")[
        "public_date_confirmed"]
    leaks = 0
    for row in merged[merged["sources"].notna()].itertuples():
        for source in row.sources.split("|"):
            date = public.get(source)
            if date is None or pd.isna(date):
                date = event_public.get(source, x3_public.get((row.corp_code, row.base_year)))
            if date is None or pd.isna(date) or date > row.snapshot_date:
                leaks += 1
    add("future_source_used", leaks, "every source rcept public <= snapshot_date")

    window_events = events[events["event_usage"] == "USED"]
    add("correction_event_duplicate", window_events.duplicated(["base_year", "rcept_no"]).sum())
    add("correction_window_violation",
        ((window_events["public_date_confirmed"] > window_events["snapshot_date"])
         | (window_events["public_date_confirmed"]
            < (window_events["base_year"] - 2).astype(str) + "-01-01")).sum())

    return pd.DataFrame(checks)
