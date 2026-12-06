"""Feature 사용 가능 여부·Target 학습 적격성 판정 및 품질검증 (STEP 8-7).

Feature 값과 target_labels.csv는 만들지 않는다. 기준일별로 X1~X10의 입력이 시점 규칙과
결측 정책(feature_spec §7·§10·§11) 아래 사용 가능한지(COMPLETE/PARTIAL/NO_EVENTS_CONFIRMED/
UNAVAILABLE)와 Target 판정 가능 여부(target_spec §8.1·§11~§13)를 기록한다.
일부 Feature 결측만으로 스냅샷을 제외하지 않으며 전 피처 UNAVAILABLE일 때만 제외한다.
"""

from __future__ import annotations

import pandas as pd

from chainone.features.contract_features import contract_features, year_contracts
from chainone.features.correction_features import correction_features
from chainone.features.customer_features import customer_features, year_customers
from chainone.features.financial_asof import INVALID_ROW_STATUSES, FinancialAsOf, label_target
from chainone.features.temporal import (  # noqa: F401  (정책 상수 재노출)
    CHAIN_EXCLUDED,
    UNDETERMINED_AMOUNT,
    customer_reason,
    select_contract_versions,
    select_correction_events,
    to_decimal,
    visibility_audit,
)

FEATURES = [
    "max_contract_ratio_3y", "contract_ratio_over_100_count", "annual_revenue_contribution",
    "customer_concentration_hhi", "top_customer_ratio", "customer_count",
    "concentration_change_3y", "new_customer_ratio", "major_contract_correction_count",
    "max_contract_amount_change_rate",
]

AVAILABILITY = ("COMPLETE", "PARTIAL", "NO_EVENTS_CONFIRMED", "UNAVAILABLE")

# STEP 8-8 확정 정책(승인 범위 밖 설정은 거부)
APPROVED_BUYER_CLASSES = {"POINT_IN_TIME_USABLE"}


def validate_policy(settings: dict) -> None:
    """확정 정책: 미래·미확정 고객 매핑 차단, 미연결 정정 제외."""

    if set(settings["buyer_time_classes_usable"]) != APPROVED_BUYER_CLASSES:
        raise ValueError("buyer_time_classes_usable must be ['POINT_IN_TIME_USABLE']")
    if settings["include_unlinked_corrections"]:
        raise ValueError("unlinked corrections are excluded by approved policy")
    if "no_amount_candidate_as_non_amount" in settings:
        raise ValueError("NO_AMOUNT_CANDIDATE is fixed as amount-change undetermined")


def snapshot_features(corp: str, t: int, frames: dict, blank: pd.DataFrame,
                      events: pd.DataFrame, x3: dict) -> list[dict]:
    """X1~X10 값·상태(COMPLETE/PARTIAL/NO_EVENTS_CONFIRMED/UNAVAILABLE)·사유·원천.

    적격성 판정과 Feature 생성이 같은 계산 결과를 사용한다(판정 기준 단일화).
    """

    frame_t = frames[t].get(corp, blank)
    states = {year: year_customers(frames.get(year, {}).get(corp)) for year in range(t - 3, t + 1)}
    return (contract_features(frame_t, x3) + customer_features(states, t)
            + correction_features(events))


def x3_denominator(fin: FinancialAsOf, corp: str, t: int, max_age: int) -> dict:

    snapshot = f"{t}-12-31"
    year = fin.latest_public_year(corp, snapshot, max_age, t)

    if year is None:
        return {"status": "NO_PUBLIC_FINANCIAL", "selection": None}

    selection = fin.select(corp, year, snapshot)
    status = selection["selection_status"]

    if status not in {"HELD", "RESTORED"}:
        return {"status": status, "selection": selection}

    if selection["row_status"] in INVALID_ROW_STATUSES:
        return {"status": "INVALID_FINANCIAL_ROW", "selection": selection}

    revenue = to_decimal(selection["revenue_krw"])

    if revenue is None or revenue <= 0:
        return {"status": "NO_POSITIVE_REVENUE", "selection": selection}

    return {"status": "VALID", "selection": selection}


def fiscal_status_at(fin: FinancialAsOf, corp: str, t: int, max_age: int) -> str:
    """스냅샷 시점에 공개된 최근 사업연도 기준 결산월 상태(미래 정보 미사용)."""

    year = fin.latest_public_year(corp, f"{t}-12-31", max_age, t)

    if year is None:
        return "FISCAL_UNKNOWN"

    link = fin.links.loc[(corp, str(year))]

    if link["fiscal_month_status"] != "VERIFIED":
        return "FISCAL_MONTH_HOLD"

    return "DECEMBER_CONFIRMED" if int(float(link["report_fiscal_month"])) == 12 \
        else "NON_DECEMBER"


def evaluate(contracts: pd.DataFrame, corrections_classified: pd.DataFrame,
             buyer_class: pd.Series, fin: FinancialAsOf, settings: dict) -> dict:
    """기준연도·실행별 적격성 판정. 반환: 산출 DataFrame 사전."""

    base_years = list(settings["feature_base_years"])
    max_age = int(settings["x3_max_age"])
    validate_policy(settings)
    usable = set(settings["buyer_time_classes_usable"])
    include_unlinked = bool(settings["include_unlinked_corrections"])

    years = sorted({year for t in base_years for year in range(t - 3, t + 1)})
    selections, frames, audits = {}, {}, []

    for year in years:
        as_of = f"{year}-12-31"
        selections[year] = select_contract_versions(contracts, as_of)
        frame = year_contracts(selections[year], contracts, buyer_class, year, usable)
        frames[year] = dict(tuple(frame.groupby("supplier_corp_code")))
        audits.append({"as_of_date": as_of, **visibility_audit(contracts, as_of)})
    blank = year_contracts(select_contract_versions(contracts.iloc[0:0], "1900-12-31"),
                           contracts, buyer_class, 1900, usable)

    snapshots, availability, events_all, x3_rows, results = [], [], [], [], []

    for t in base_years:
        snapshot = f"{t}-12-31"
        window_start = f"{t - 2}-01-01"
        events = select_correction_events(corrections_classified, contracts, window_start,
                                          snapshot, include_unlinked)
        events_all.append(events.assign(base_year=t, snapshot_date=snapshot))
        by_supplier = dict(tuple(events.groupby("supplier_corp_code")))
        no_events = events.iloc[0:0]

        observed = {corp for corp, frame in frames[t].items()
                    if (frame["in_window"] | frame["overlap"]).any()}
        population = sorted(observed | set(events["supplier_corp_code"]))

        for corp in population:
            x3 = x3_denominator(fin, corp, t, max_age)
            fiscal = fiscal_status_at(fin, corp, t, max_age)
            rows = snapshot_features(corp, t, frames, blank, by_supplier.get(corp, no_events),
                                     x3)
            available = sum(r["status"] != "UNAVAILABLE" for r in rows)

            if fiscal != "DECEMBER_CONFIRMED":
                reason = fiscal
            elif available == 0:
                reason = "ALL_FEATURES_UNAVAILABLE"
            else:
                reason = None

            snapshots.append({"corp_code": corp, "base_year": t, "snapshot_date": snapshot,
                              "fiscal_status": fiscal, "features_available": available,
                              "feature_eligible": reason is None, "exclusion_reason": reason})
            key = {"corp_code": corp, "base_year": t, "snapshot_date": snapshot}
            availability.extend({**key, "feature": r["feature"],
                                 "availability_status": r["status"], "n_valid": r["n_valid"],
                                 "n_total": r["n_total"], "reason": r["reason"]} for r in rows)
            results.extend({**key, **r} for r in rows)

            selection = x3["selection"] or {}
            x3_rows.append({"usage": "X3_DENOMINATOR", "corp_code": corp, "base_year": t,
                            "as_of_date": snapshot, "x3_status": x3["status"],
                            **{k: selection.get(k) for k in (
                                "bsns_year", "selection_status", "fs_div", "amount_rcept_no",
                                "amount_public_date", "first_public_date")}})

    snapshot_frame = pd.DataFrame(snapshots)
    target_rows = []

    for run in settings["target_runs"]:
        cutoff = run["label_cutoff_date"]
        eligible = snapshot_frame[snapshot_frame["base_year"].isin(run["base_years"])]

        for snap in eligible.itertuples():
            selection = fin.select(snap.corp_code, snap.base_year + 1, cutoff)
            status = selection["selection_status"]
            labels = {"operating_cashflow_risk_flag": None, "liquidity_risk_flag": None,
                      "target": None}

            if status == "FINANCIAL_NOT_FOUND":
                target_status, reason = "FINANCIAL_NOT_FOUND", "FINANCIAL_NOT_FOUND"
            elif status == "NOT_PUBLIC":
                target_status, reason = "FINANCIAL_NOT_FOUND", "LABEL_NOT_PUBLIC_BY_CUTOFF"
            elif status in {"FISCAL_MONTH_HOLD", "NON_DECEMBER"}:
                target_status, reason = "INVALID_FINANCIAL_DATA", status
            elif status in {"UNRESOLVED", "RESOLUTION_MISSING"}:
                target_status, reason = "INVALID_FINANCIAL_DATA", f"VERSION_{status}"
            elif selection["row_status"] in INVALID_ROW_STATUSES:
                target_status, reason = "INVALID_FINANCIAL_DATA", selection["row_status"]
            else:
                labels = label_target(selection)
                target_status = labels.pop("target_status")
                reason = None if labels["target"] is not None else "INSUFFICIENT_DATA"

            if reason is None and not snap.feature_eligible:
                reason = f"FEATURE_{snap.exclusion_reason}"

            target_rows.append({
                "run": run["name"], "corp_code": snap.corp_code, "base_year": snap.base_year,
                "snapshot_date": snap.snapshot_date, "target_year": snap.base_year + 1,
                "label_cutoff_date": cutoff, "selection_status": status,
                "amount_rcept_no": selection["amount_rcept_no"],
                "amount_public_date": selection["amount_public_date"],
                "fs_div": selection["fs_div"], **labels, "target_status": target_status,
                "training_eligible": reason is None, "exclusion_reason": reason,
            })

    selection_frames = [frame.assign(as_of_date=f"{year}-12-31")
                        for year, frame in selections.items()]

    return {
        "contract_selection": pd.concat(selection_frames, ignore_index=True),
        "contract_visibility": pd.DataFrame(audits),
        "correction_events": pd.concat(events_all, ignore_index=True),
        "snapshots": snapshot_frame,
        "feature_availability": pd.DataFrame(availability),
        "x3_selection": pd.DataFrame(x3_rows),
        "targets": pd.DataFrame(target_rows),
        "feature_results": pd.DataFrame(results),   # 값·원천 포함(Feature 단계 재사용)
        "year_frames": frames,                       # 연도별 계약 관측(커버리지 산출용)
    }


def summarize(result: dict) -> pd.DataFrame:
    """기준연도별 Feature 사용 가능 수·Target 판정 가능 수·양성률."""

    rows = []
    snaps, avail, targets = result["snapshots"], result["feature_availability"], result["targets"]

    for t, group in snaps.groupby("base_year"):
        rows.append({"section": "snapshot", "run": None, "base_year": t, "metric": "population",
                     "value": len(group)})
        rows.append({"section": "snapshot", "run": None, "base_year": t,
                     "metric": "feature_eligible", "value": int(group["feature_eligible"].sum())})
        for reason, count in group["exclusion_reason"].value_counts().items():
            rows.append({"section": "snapshot", "run": None, "base_year": t,
                         "metric": f"excluded_{reason}", "value": int(count)})

    eligible_keys = snaps[snaps["feature_eligible"]][["corp_code", "base_year"]]
    usable = avail.merge(eligible_keys)
    for (t, feature), group in usable.groupby(["base_year", "feature"]):
        rows.append({"section": "feature", "run": None, "base_year": t,
                     "metric": f"{feature}_usable",
                     "value": int((group["availability_status"] != "UNAVAILABLE").sum())})

    for (run, t), group in targets.groupby(["run", "base_year"]):
        labelled = group[group["target"].notna()]
        train = group[group["training_eligible"]]
        rows.extend([
            {"section": "target", "run": run, "base_year": t, "metric": "snapshots",
             "value": len(group)},
            {"section": "target", "run": run, "base_year": t, "metric": "target_determinable",
             "value": len(labelled)},
            {"section": "target", "run": run, "base_year": t, "metric": "training_eligible",
             "value": len(train)},
            {"section": "target", "run": run, "base_year": t, "metric": "positives",
             "value": int((train["target"] == 1).sum())},
            {"section": "target", "run": run, "base_year": t, "metric": "positive_rate_pct",
             "value": round(100 * float((train["target"] == 1).mean()), 2) if len(train)
             else None},
        ])
        for reason, count in group["exclusion_reason"].value_counts().items():
            rows.append({"section": "target", "run": run, "base_year": t,
                         "metric": f"excluded_{reason}", "value": int(count)})

    return pd.DataFrame(rows)


def quality_checks(result: dict, contracts: pd.DataFrame, fin: FinancialAsOf,
                   suppliers: set[str], split_pairs: list | None = None) -> pd.DataFrame:
    """필수 검증(미래 정보 유입, 버전 선택, 중복, 경계, PK/FK). value=위반 건수."""

    checks = []

    def add(name, violations, note=None):
        checks.append({"check": name, "violations": int(violations),
                       "result": "PASS" if violations == 0 else "FAIL", "note": note})

    sel = result["contract_selection"]
    chosen = sel[sel["selection_status"] == "SELECTED"]
    add("contract_future_version_used",
        (chosen["selected_public_date"] > chosen["as_of_date"]).sum())
    add("contract_root_not_public", (sel["root_public_date"] > sel["as_of_date"]).sum())
    add("contract_group_duplicate", sel.duplicated(["as_of_date", "original_rcept_no"]).sum())
    add("contract_selected_rcept_duplicate",
        chosen.duplicated(["as_of_date", "selected_rcept_no"]).sum())

    seq = contracts.assign(seq=pd.to_numeric(contracts["version_seq"], errors="coerce"))
    wrong = 0
    for as_of, group in chosen.groupby("as_of_date"):
        visible = seq[seq["public_date_confirmed"].notna()
                      & (seq["public_date_confirmed"] <= as_of)
                      & seq["original_rcept_no"].isin(group["original_rcept_no"])]
        latest = visible.groupby("original_rcept_no")["seq"].max()
        wrong += int((group.set_index("original_rcept_no")["selected_version_seq"]
                      != latest.reindex(group["original_rcept_no"]).to_numpy()).sum())
    add("contract_not_latest_visible_version", wrong)
    add("contract_boundary_same_day_included",
        0, f"{int((chosen['selected_public_date'] == chosen['as_of_date']).sum())} rows "
           "selected with public date == as_of")

    events = result["correction_events"]
    add("correction_future_event",
        (events["public_date_confirmed"] > events["snapshot_date"]).sum())
    add("correction_before_window",
        (events["public_date_confirmed"] < (events["base_year"] - 2).astype(str) + "-01-01")
        .sum())
    add("correction_event_duplicate", events.duplicated(["base_year", "rcept_no"]).sum())
    same_pair = events.get("same_pair_status", pd.Series(index=events.index, dtype=object))
    add("correction_same_event_double_counted",
        ((same_pair == "CONFIRMED_SAME_EVENT") & (events["event_usage"] == "USED")).sum(),
        f"{int((same_pair == 'DISTINCT_EVENT_KEPT').sum())} same-pair events kept as distinct "
        "(state change not confirmed)")
    add("correction_unlinked_used",
        ((events["event_usage"] == "USED") & ~events["is_linked"].astype(bool)).sum(),
        f"{int((events['event_usage'] == 'EXCLUDED_UNLINKED').sum())} unlinked events "
        "excluded and recorded as incomplete")
    termination = events.get("termination_status", pd.Series(index=events.index, dtype=object))
    after_zero = events["after_amount_candidate"].map(to_decimal).map(lambda v: v == 0)
    add("termination_zero_without_evidence",
        (events["mentions_termination"].astype(bool) & after_zero
         & (termination != "CONFIRMED_BY_VERIFIED_AMOUNT")).sum())

    financial = pd.concat([
        result["x3_selection"].rename(columns={"selection_status": "status"})[
            ["as_of_date", "status", "amount_rcept_no", "amount_public_date", "corp_code",
             "bsns_year"]],
        result["targets"].assign(as_of_date=result["targets"]["label_cutoff_date"],
                                 bsns_year=result["targets"]["target_year"].astype(str))
        .rename(columns={"selection_status": "status"})[
            ["as_of_date", "status", "amount_rcept_no", "amount_public_date", "corp_code",
             "bsns_year"]],
    ], ignore_index=True)
    used = financial[financial["status"].isin(["HELD", "RESTORED"])]
    add("financial_future_version_used",
        (used["amount_public_date"] > used["as_of_date"]).sum())

    wrong_fin = 0
    for row in used.itertuples():
        link = fin.links.loc[(row.corp_code, str(row.bsns_year))]
        required = fin.required_version(row.corp_code, link["period_ym"], row.as_of_date)
        if row.amount_rcept_no != required:
            key = (row.corp_code, str(row.bsns_year), row.as_of_date)
            res = fin.resolution.loc[key] if key in fin.resolution.index else None
            if res is None or pd.isna(res["skipped_attachment_rcept_nos"]) \
                    or required not in str(res["skipped_attachment_rcept_nos"]).split("|"):
                wrong_fin += 1
    add("financial_wrong_version", wrong_fin,
        "amount version must equal latest public version or an evidenced attachment skip")
    add("financial_resolution_missing", (financial["status"] == "RESOLUTION_MISSING").sum())

    snaps = result["snapshots"]
    add("snapshot_pk_duplicate", snaps.duplicated(["corp_code", "base_year", "snapshot_date"])
        .sum())
    add("snapshot_year_mismatch",
        (snaps["snapshot_date"].str[:4].astype(int) != snaps["base_year"]).sum())
    add("snapshot_supplier_fk", (~snaps["corp_code"].isin(suppliers)).sum())
    add("availability_pk_duplicate",
        result["feature_availability"].duplicated(["corp_code", "base_year", "feature"]).sum())
    targets = result["targets"]
    add("target_pk_duplicate", targets.duplicated(["run", "corp_code", "base_year"]).sum())
    add("target_snapshot_fk",
        len(targets.merge(snaps[["corp_code", "base_year"]], how="left", indicator=True)
            .query("_merge == 'left_only'")))
    add("target_label_after_cutoff",
        (targets["amount_public_date"].notna()
         & (targets["amount_public_date"] > targets["label_cutoff_date"])).sum())
    add("training_row_without_label",
        (targets["training_eligible"] & targets["target"].isna()).sum())

    # NULL과 실제 0의 구분
    add("target_zero_not_confirmed",
        ((targets["target"] == 0) & (targets["target_status"] != "CONFIRMED_NORMAL")).sum())
    add("target_one_not_confirmed",
        ((targets["target"] == 1) & ~targets["target_status"].isin(
            ["CONFIRMED_RISK", "PARTIAL_CONFIRMED_RISK"])).sum())
    add("target_null_with_confirmed_status",
        (targets["target"].isna() & targets["target_status"].isin(
            ["CONFIRMED_NORMAL", "CONFIRMED_RISK", "PARTIAL_CONFIRMED_RISK"])).sum())
    avail = result["feature_availability"]
    add("zero_claimed_with_observations",
        ((avail["availability_status"] == "NO_EVENTS_CONFIRMED") & (avail["n_total"] > 0)).sum(),
        "NO_EVENTS_CONFIRMED(실제 0)은 관측 대상이 없을 때만 허용")
    customer = avail["feature"].isin(FEATURES[3:8])
    add("customer_uncertain_as_absent",
        (customer & (avail["availability_status"] == "NO_EVENTS_CONFIRMED")
         & avail["reason"].fillna("").str.contains("CUSTOMER_")).sum())

    # 분할 시점 정합성: 학습 라벨은 평가 스냅샷까지 공개, 학습 기준연도 < 평가 기준연도
    for train_run, eval_run in split_pairs or []:
        train = targets[(targets["run"] == train_run) & targets["training_eligible"]]
        evaluation = targets[targets["run"] == eval_run]
        if evaluation.empty:
            add(f"split_{train_run}_vs_{eval_run}", 1, "evaluation run missing")
            continue
        snapshot = evaluation["snapshot_date"].min()
        add(f"split_{train_run}_vs_{eval_run}",
            ((train["amount_public_date"] > snapshot)
             | (train["label_cutoff_date"] > snapshot)
             | (train["base_year"] >= evaluation["base_year"].min())).sum(),
            f"train cutoff {train['label_cutoff_date'].max()} <= eval snapshot {snapshot}")

    return pd.DataFrame(checks)
