"""Feature 사용 가능 여부·Target 학습 적격성 판정 및 품질검증 (STEP 8-7).

Feature 값과 target_labels.csv는 만들지 않는다. 기준일별로 X1~X10의 입력이 시점 규칙과
결측 정책(feature_spec §7·§10·§11) 아래 사용 가능한지(COMPLETE/PARTIAL/NO_EVENTS_CONFIRMED/
UNAVAILABLE)와 Target 판정 가능 여부(target_spec §8.1·§11~§13)를 기록한다.
일부 Feature 결측만으로 스냅샷을 제외하지 않으며 전 피처 UNAVAILABLE일 때만 제외한다.
"""

from __future__ import annotations

import pandas as pd

from chainone.features.financial_asof import INVALID_ROW_STATUSES, FinancialAsOf, label_target
from chainone.features.temporal import (
    VALID_RATIO,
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
UNDETERMINED_AMOUNT = {"NO_AMOUNT_CANDIDATE", "AMOUNT_UNDETERMINED", "AMOUNT_INVALID"}
CHAIN_EXCLUDED = {"EXCLUDED_ROOT_NOT_PUBLIC", "EXCLUDED_PREVIOUS_NOT_PUBLIC"}


def validate_policy(settings: dict) -> None:
    """확정 정책: 미래·미확정 고객 매핑 차단, 미연결 정정 제외."""

    if set(settings["buyer_time_classes_usable"]) != APPROVED_BUYER_CLASSES:
        raise ValueError("buyer_time_classes_usable must be ['POINT_IN_TIME_USABLE']")
    if settings["include_unlinked_corrections"]:
        raise ValueError("unlinked corrections are excluded by approved policy")
    if "no_amount_candidate_as_non_amount" in settings:
        raise ValueError("NO_AMOUNT_CANDIDATE is fixed as amount-change undetermined")


def contract_attributes(contracts: pd.DataFrame, buyer_class: pd.Series) -> pd.DataFrame:
    """선택 버전에 붙일 계약 속성(금액·기간·비율·고객)."""

    attr = contracts.set_index("rcept_no")[[
        "contract_amount_krw", "contract_start_date", "contract_end_date",
        "contract_to_revenue_pct", "contract_ratio_quality_status", "buyer_identity_key",
    ]].copy()
    amount = attr["contract_amount_krw"].map(to_decimal)
    attr["amount_valid"] = amount.map(lambda v: v is not None and v >= 0)
    attr["amount_positive"] = amount.map(lambda v: v is not None and v > 0)
    start, end = attr["contract_start_date"], attr["contract_end_date"]
    attr["period_valid"] = start.notna() & end.notna() & (start <= end)
    attr["ratio_valid"] = (attr["contract_ratio_quality_status"].isin(VALID_RATIO)
                           & attr["contract_to_revenue_pct"].map(to_decimal).notna())
    attr["buyer_class"] = buyer_class.reindex(attr.index)

    return attr


def year_state(selection: pd.DataFrame, attr: pd.DataFrame, year: int,
               usable_classes: set[str]) -> pd.DataFrame:
    """기준연도 year의 공급사별 계약·고객 집계(시점 선택 결과 기준)."""

    sel = selection.join(attr, on="selected_rcept_no")
    selected = sel["selection_status"] == "SELECTED"
    lo, hi = f"{year}-01-01", f"{year}-12-31"
    overlap = (selected & sel["period_valid"].fillna(False).astype(bool)
               & (sel["contract_start_date"] <= hi) & (sel["contract_end_date"] >= lo))
    identified = (overlap & sel["buyer_identity_key"].notna()
                  & sel["buyer_class"].isin(usable_classes))
    restricted = overlap & sel["buyer_identity_key"].notna() & ~identified
    window = sel["root_public_date"] >= f"{year - 2}-01-01"

    frame = pd.DataFrame({
        "supplier_corp_code": sel["supplier_corp_code"],
        "x12_total": window,
        "x12_valid": window & selected & sel["ratio_valid"].fillna(False).astype(bool),
        "held": ~selected,
        "overlap": overlap,
        "overlap_amount_valid": overlap & sel["amount_valid"].fillna(False).astype(bool),
        "identified": identified,
        "identified_amount": identified & sel["amount_positive"].fillna(False).astype(bool),
        "restricted": restricted,
        "unidentified_overlap": overlap & sel["buyer_identity_key"].isna(),
    })
    state = frame.groupby("supplier_corp_code").sum()
    customers = sel[identified].groupby("supplier_corp_code")["buyer_identity_key"] \
        .agg(lambda s: frozenset(s))
    state["customers"] = customers.reindex(state.index)

    return state


CORRECTION_STATE_COLUMNS = ["n_events", "n_verified", "n_undetermined", "n_unlinked_excluded",
                            "n_chain_excluded"]


def correction_state(events: pd.DataFrame) -> pd.DataFrame:
    """공급사별 X9·X10 입력 집계.

    금액 후보 없음·판정 불가·무효 금액은 '금액 변경 미확정'(실제 정정 없음과 구분),
    미연결 정정은 제외하되 불완전성으로 기록한다.
    """

    if events.empty:
        return pd.DataFrame(columns=CORRECTION_STATE_COLUMNS)

    used = events["event_usage"] == "USED"
    frame = pd.DataFrame({
        "supplier_corp_code": events["supplier_corp_code"], "n_events": 1,
        "n_verified": used & (events["correction_class"] == "AMOUNT_VERIFIED"),
        "n_undetermined": used & events["correction_class"].isin(UNDETERMINED_AMOUNT),
        "n_unlinked_excluded": events["event_usage"] == "EXCLUDED_UNLINKED",
        "n_chain_excluded": events["event_usage"].isin(CHAIN_EXCLUDED),
    })

    return frame.groupby("supplier_corp_code").sum()


def customer_reason(restricted: int, unidentified: int) -> str | None:
    """고객 정보 불확실성(시점 근거 부족·식별 불가)을 실제 고객 부재와 구분한다."""

    parts = (["CUSTOMER_TIME_UNCERTAIN"] if restricted else []) \
        + (["CUSTOMER_NOT_IDENTIFIABLE"] if unidentified else [])
    return "|".join(parts) or None


def grade(valid: int, total: int, empty_status: str = "UNAVAILABLE") -> str:
    if total == 0:
        return empty_status
    if valid == 0:
        return "UNAVAILABLE"
    return "COMPLETE" if valid == total else "PARTIAL"


def feature_availability(supplier: str, t: int, states: dict, corrections: pd.DataFrame,
                         x3: dict) -> list[dict]:
    """X1~X10 사용 가능 여부(값은 계산하지 않음)."""

    def get(year: int, column: str, default=0):
        frame = states[year]
        return frame.at[supplier, column] if supplier in frame.index else default

    x12_total, x12_valid = get(t, "x12_total"), get(t, "x12_valid")
    overlap, overlap_valid = get(t, "overlap"), get(t, "overlap_amount_valid")
    held = get(t, "held")
    identified, identified_amount = get(t, "identified"), get(t, "identified_amount")
    restricted, unidentified = get(t, "restricted"), get(t, "unidentified_overlap")
    unknown_buyers = restricted + unidentified
    buyer_reason = customer_reason(restricted, unidentified)
    customers = get(t, "customers", None)

    out = []

    def add(feature, status, valid, total, reason=None):
        out.append({"feature": feature, "availability_status": status, "n_valid": int(valid),
                    "n_total": int(total), "reason": reason})

    add(FEATURES[0], grade(x12_valid, x12_total), x12_valid, x12_total,
        None if x12_valid else ("NO_WINDOW_CONTRACT" if x12_total == 0 else "NO_VALID_RATIO"))
    add(FEATURES[1], grade(x12_valid, x12_total, "NO_EVENTS_CONFIRMED"), x12_valid, x12_total,
        None if x12_valid or x12_total == 0 else "NO_VALID_RATIO")

    if x3["status"] != "VALID":
        add(FEATURES[2], "UNAVAILABLE", overlap_valid, overlap, x3["status"])
    elif overlap == 0 and held == 0:
        add(FEATURES[2], "NO_EVENTS_CONFIRMED", 0, 0)
    else:
        status = grade(overlap_valid, overlap + held)
        add(FEATURES[2], status, overlap_valid, overlap + held,
            "HELD_CONTRACTS" if held and status != "UNAVAILABLE" else
            (None if status != "UNAVAILABLE" else "NO_VALID_AMOUNT_PERIOD"))

    hhi_status = grade(identified_amount, overlap) if identified_amount else "UNAVAILABLE"
    if hhi_status == "COMPLETE" and unknown_buyers:
        hhi_status = "PARTIAL"
    if overlap == 0:
        hhi_reason = "HELD_CONTRACTS" if held else "NO_OVERLAP_CONTRACT"
    elif identified_amount:
        hhi_reason = buyer_reason
    else:
        hhi_reason = buyer_reason or "NO_IDENTIFIED_AMOUNT"
    for feature in FEATURES[3:5]:
        add(feature, hhi_status, identified_amount, overlap, hhi_reason)

    if overlap == 0 and held == 0:
        add(FEATURES[5], "NO_EVENTS_CONFIRMED", 0, 0)
    else:
        add(FEATURES[5], grade(identified, overlap + held), identified, overlap + held,
            buyer_reason or (None if identified else "NO_IDENTIFIED_CUSTOMER"))

    past_amount = get(t - 3, "identified_amount") if (t - 3) in states else 0
    if identified_amount and past_amount:
        past_partial = get(t - 3, "restricted") + get(t - 3, "unidentified_overlap")
        add(FEATURES[6], "PARTIAL" if hhi_status == "PARTIAL" or past_partial else "COMPLETE",
            1, 1)
    else:
        add(FEATURES[6], "UNAVAILABLE", 0, 1,
            "NO_CURRENT_HHI" if not identified_amount else "NO_PAST_HHI")

    history_years = [t - 1, t - 2, t - 3]
    if customers is None or (isinstance(customers, float) and pd.isna(customers)):
        add(FEATURES[7], "UNAVAILABLE", 0, 0, "NO_CURRENT_CUSTOMER")
    elif not all(year in states for year in history_years):
        add(FEATURES[7], "UNAVAILABLE", len(customers), len(customers), "HISTORY_NOT_REPRODUCED")
    else:
        partial = unknown_buyers or any(
            get(year, "restricted") + get(year, "unidentified_overlap") for year in history_years)
        add(FEATURES[7], "PARTIAL" if partial else "COMPLETE", len(customers), len(customers))

    row = corrections.loc[supplier] if supplier in corrections.index else None
    count = {c: 0 if row is None else int(row[c]) for c in CORRECTION_STATE_COLUMNS}
    parts = [name for name, column in (("AMOUNT_CHANGE_UNDETERMINED", "n_undetermined"),
                                       ("UNLINKED_CORRECTIONS_EXCLUDED", "n_unlinked_excluded"),
                                       ("CHAIN_NOT_PUBLIC_EXCLUDED", "n_chain_excluded"))
             if count[column]]
    reason = "|".join(parts) or None

    if count["n_verified"]:
        status = "PARTIAL" if parts else "COMPLETE"
    elif parts:
        status = "UNAVAILABLE"
    else:
        status = "NO_EVENTS_CONFIRMED"       # 공개 정정 이벤트 없음이 확인된 경우만 0
    for feature in FEATURES[8:]:
        add(feature, status, count["n_verified"], count["n_events"], reason)

    return out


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

    attr = contract_attributes(contracts, buyer_class)
    years = sorted({year for t in base_years for year in range(t - 3, t + 1)})
    selections, states, audits = {}, {}, []

    for year in years:
        as_of = f"{year}-12-31"
        selections[year] = select_contract_versions(contracts, as_of)
        states[year] = year_state(selections[year], attr, year, usable)
        audits.append({"as_of_date": as_of, **visibility_audit(contracts, as_of)})

    snapshots, availability, events_all, x3_rows = [], [], [], []

    for t in base_years:
        snapshot = f"{t}-12-31"
        window_start = f"{t - 2}-01-01"
        events = select_correction_events(corrections_classified, contracts, window_start,
                                          snapshot, include_unlinked)
        events_all.append(events.assign(base_year=t, snapshot_date=snapshot))
        corr = correction_state(events)

        state = states[t]
        x12_or_overlap = set(state.index[(state["x12_total"] > 0) | (state["overlap"] > 0)])
        population = sorted(x12_or_overlap | set(events["supplier_corp_code"]))

        for corp in population:
            x3 = x3_denominator(fin, corp, t, max_age)
            fiscal = fiscal_status_at(fin, corp, t, max_age)
            rows = feature_availability(corp, t, states, corr, x3)
            available = sum(r["availability_status"] != "UNAVAILABLE" for r in rows)

            if fiscal != "DECEMBER_CONFIRMED":
                reason = fiscal
            elif available == 0:
                reason = "ALL_FEATURES_UNAVAILABLE"
            else:
                reason = None

            snapshots.append({"corp_code": corp, "base_year": t, "snapshot_date": snapshot,
                              "fiscal_status": fiscal, "features_available": available,
                              "feature_eligible": reason is None, "exclusion_reason": reason})
            availability.extend({"corp_code": corp, "base_year": t, "snapshot_date": snapshot,
                                 **r} for r in rows)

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
