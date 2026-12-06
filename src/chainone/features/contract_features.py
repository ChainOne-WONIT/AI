"""계약 기반 Feature X1~X3 및 연도별 계약 관측 프레임 (STEP 9).

feature_spec §3~§4, §7, §10~§11. 계약 버전은 STEP 8 `select_contract_versions` 결과
(기준일 y-12-31)를 그대로 사용하며 금액·비율은 Decimal로 계산한다.
"""

from __future__ import annotations

from decimal import Decimal

import pandas as pd

from chainone.features.temporal import VALID_RATIO, to_decimal

HUNDRED = Decimal(100)

FEATURE_RESULT_KEYS = ("feature", "value", "status", "n_valid", "n_total", "reason", "sources")


def result(feature, value, status, n_valid=0, n_total=0, reason=None, sources=()) -> dict:
    return {"feature": feature, "value": value, "status": status, "n_valid": int(n_valid),
            "n_total": int(n_total), "reason": reason,
            "sources": "|".join(sorted(set(sources))) or None}


def join_reasons(*parts) -> str | None:
    return "|".join(p for p in parts if p) or None


def year_contracts(selection: pd.DataFrame, contracts: pd.DataFrame, buyer_class: pd.Series,
                   year: int, usable_classes: set[str]) -> pd.DataFrame:
    """기준일 year-12-31의 계약 그룹별 관측 프레임(연도 year 중첩·배분·고객).

    - overlap: SELECTED이고 기간이 유효하며 연도와 중첩.
    - unknown: 중첩 여부를 판정할 수 없는 대상(기간 무효·결측 SELECTED 계약 중 알려진 날짜로
      중첩 가능하고 최초공시가 최근 3년 창에 있는 경우, 또는 보류 그룹). 중첩 없음 확인을 막는다.
    """

    columns = ["contract_start_date", "contract_end_date", "contract_amount_krw",
               "contract_to_revenue_pct", "contract_ratio_quality_status", "buyer_identity_key"]
    info = contracts.set_index("rcept_no")[columns]
    sel = selection.reset_index(drop=True)
    selected = (sel["selection_status"] == "SELECTED").astype(bool)
    version = sel["selected_rcept_no"].where(selected, sel["original_rcept_no"])
    frame = pd.concat([sel[["supplier_corp_code", "original_rcept_no", "root_public_date",
                            "selection_status", "selected_rcept_no"]],
                       info.reindex(version).reset_index(drop=True)], axis=1)

    lo, hi = pd.Timestamp(year, 1, 1), pd.Timestamp(year, 12, 31)
    start = pd.to_datetime(frame["contract_start_date"], errors="coerce")
    end = pd.to_datetime(frame["contract_end_date"], errors="coerce")
    period_valid = start.notna() & end.notna() & (start <= end)
    total_days = ((end - start).dt.days + 1).where(period_valid)
    overlap_days = ((end.clip(upper=hi) - start.clip(lower=lo)).dt.days + 1).clip(lower=0) \
        .where(period_valid)

    in_window = (frame["root_public_date"] >= f"{year - 2}-01-01").astype(bool)
    could_overlap = (start.isna() | (start <= hi)) & (end.isna() | (end >= lo))
    overlap = selected & period_valid & (overlap_days > 0)
    unknown = (selected & ~period_valid & could_overlap & in_window) \
        | (~selected & (in_window | (period_valid & (overlap_days > 0))))

    amount = frame["contract_amount_krw"].map(to_decimal)
    amount_valid = overlap & amount.map(lambda v: v is not None and v >= 0).astype(bool)
    contribution = [a * Decimal(int(d)) / Decimal(int(n)) if ok else None
                    for a, d, n, ok in zip(amount, overlap_days, total_days, amount_valid,
                                           strict=True)]
    ratio = frame["contract_to_revenue_pct"].map(to_decimal).where(
        selected & frame["contract_ratio_quality_status"].isin(VALID_RATIO))

    key = frame["buyer_identity_key"].where(selected)
    usable = buyer_class.reindex(frame["selected_rcept_no"]).isin(usable_classes).to_numpy()

    frame = frame.assign(
        selected=selected, in_window=in_window, period_valid=period_valid,
        overlap_days=overlap_days, total_days=total_days, overlap=overlap, unknown=unknown,
        amount=amount, amount_valid=amount_valid, contribution=contribution, ratio=ratio,
        buyer_key=key, identified=overlap & key.notna() & usable,
        restricted=overlap & key.notna() & ~usable, unidentified=overlap & key.isna(),
    )

    return frame


def contract_features(frame: pd.DataFrame, x3: dict) -> list[dict]:
    """공급사 1곳·기준연도 t의 X1~X3. frame은 year_contracts(t)의 해당 공급사 행."""

    out = []
    window = frame[frame["in_window"]]
    valid = window[window["ratio"].notna()]
    total = len(window)

    if len(valid):
        best = valid.assign(r=valid["ratio"]).sort_values(
            ["root_public_date", "selected_rcept_no"])
        top = max(best["r"])
        status = "COMPLETE" if len(valid) == total else "PARTIAL"
        reason = None if status == "COMPLETE" else "INVALID_OR_HELD_RATIO_EXCLUDED"
        out.append(result("max_contract_ratio_3y", top / HUNDRED, status, len(valid), total,
                          reason, best.loc[best["r"] == top, "selected_rcept_no"].iloc[:1]))
        over = valid[valid["ratio"] >= HUNDRED]
        out.append(result("contract_ratio_over_100_count", len(over), status, len(valid), total,
                          reason, over["selected_rcept_no"]))
    else:
        reason = "NO_WINDOW_CONTRACT" if total == 0 else "NO_VALID_RATIO"
        out.append(result("max_contract_ratio_3y", None, "UNAVAILABLE", 0, total, reason))
        if total == 0:
            out.append(result("contract_ratio_over_100_count", 0, "NO_EVENTS_CONFIRMED"))
        else:
            out.append(result("contract_ratio_over_100_count", None, "UNAVAILABLE", 0, total,
                              reason))

    overlap = frame[frame["overlap"]]
    amounts = overlap[overlap["amount_valid"]]
    n_unknown = int(frame["unknown"].sum())
    n_target = len(overlap) + n_unknown
    gaps = join_reasons("AMOUNT_INVALID" if len(amounts) < len(overlap) else None,
                        "PERIOD_OR_HELD_UNKNOWN" if n_unknown else None)
    feature = "annual_revenue_contribution"

    if x3["status"] != "VALID":
        out.append(result(feature, None, "UNAVAILABLE", len(amounts), n_target, x3["status"]))
    elif n_target == 0:
        out.append(result(feature, Decimal(0), "NO_EVENTS_CONFIRMED", 0, 0, None,
                          [x3["selection"]["amount_rcept_no"]]))
    elif amounts.empty:
        out.append(result(feature, None, "UNAVAILABLE", 0, n_target,
                          gaps or "NO_VALID_AMOUNT_PERIOD"))
    else:
        revenue = to_decimal(x3["selection"]["revenue_krw"])
        value = sum(amounts["contribution"], Decimal(0)) / revenue
        out.append(result(feature, value, "PARTIAL" if gaps else "COMPLETE", len(amounts),
                          n_target, gaps,
                          [*amounts["selected_rcept_no"], x3["selection"]["amount_rcept_no"]]))

    return out
