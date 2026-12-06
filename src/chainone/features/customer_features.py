"""고객 기반 Feature X4~X8 (STEP 10).

feature_spec §5, §7, §11. 식별 가능한 단일 고객(`buyer_identity_key`)이면서 시점 근거가
확인된 매핑(POINT_IN_TIME_USABLE)만 집계한다. 각 연도는 해당 연도말 계약 선택으로 독립 재현한다.
고객 식별 불가·시점 근거 부족은 실제 고객 부재와 구분하여 NULL 또는 PARTIAL로 기록한다.
"""

from __future__ import annotations

from decimal import Decimal

import pandas as pd

from chainone.features.contract_features import join_reasons, result
from chainone.features.temporal import customer_reason


def year_customers(frame: pd.DataFrame | None) -> dict:
    """공급사·연도의 고객 집합, 고객별 연간 배분 금액, 불확실성."""

    if frame is None or frame.empty:
        return {"keys": frozenset(), "amounts": {}, "overlap": 0, "unknown": 0,
                "restricted": 0, "unidentified": 0, "missing_amount": 0, "sources": []}

    identified = frame[frame["identified"]]
    priced = identified[identified["contribution"].notna()]
    amounts: dict[str, Decimal] = {}
    for key, value in zip(priced["buyer_key"], priced["contribution"], strict=True):
        amounts[key] = amounts.get(key, Decimal(0)) + value

    return {"keys": frozenset(identified["buyer_key"]), "amounts": amounts,
            "overlap": int(frame["overlap"].sum()), "unknown": int(frame["unknown"].sum()),
            "restricted": int(frame["restricted"].sum()),
            "unidentified": int(frame["unidentified"].sum()),
            "missing_amount": len(identified) - len(priced),
            "sources": list(identified["selected_rcept_no"])}


def uncertainty(state: dict) -> str | None:
    return join_reasons(customer_reason(state["restricted"], state["unidentified"]),
                        "PERIOD_OR_HELD_UNKNOWN" if state["unknown"] else None)


def concentration(state: dict) -> tuple[Decimal | None, Decimal | None]:
    """HHI = sum(s_j^2), 최대 비중 = max(s_j). 유효 금액 합계 <= 0이면 NULL."""

    total = sum(state["amounts"].values(), Decimal(0))
    if total <= 0:
        return None, None
    shares = [value / total for value in state["amounts"].values()]
    return sum(share * share for share in shares), max(shares)


def customer_features(states: dict[int, dict], t: int) -> list[dict]:
    """states: 연도 -> year_customers 결과(t-3..t)."""

    out = []
    now = states[t]
    gap = uncertainty(now)
    hhi, top = concentration(now)
    n_priced = len(now["amounts"])

    if hhi is not None:
        partial = gap or ("AMOUNT_MISSING" if now["missing_amount"] else None)
        status = "PARTIAL" if partial else "COMPLETE"
        for feature, value in (("customer_concentration_hhi", hhi), ("top_customer_ratio", top)):
            out.append(result(feature, value, status, n_priced, len(now["keys"]), partial,
                              now["sources"]))
    else:
        if now["overlap"] == 0:
            reason = "PERIOD_OR_HELD_UNKNOWN" if now["unknown"] else "NO_OVERLAP_CONTRACT"
        else:
            reason = gap or "NO_IDENTIFIED_AMOUNT"
        for feature in ("customer_concentration_hhi", "top_customer_ratio"):
            out.append(result(feature, None, "UNAVAILABLE", 0, len(now["keys"]), reason))

    if now["keys"]:
        out.append(result("customer_count", len(now["keys"]), "PARTIAL" if gap else "COMPLETE",
                          len(now["keys"]), now["overlap"], gap, now["sources"]))
    elif now["overlap"] == 0 and now["unknown"] == 0:
        out.append(result("customer_count", 0, "NO_EVENTS_CONFIRMED"))
    else:
        out.append(result("customer_count", None, "UNAVAILABLE", 0, now["overlap"],
                          gap or "NO_IDENTIFIED_CUSTOMER"))

    past = states[t - 3]
    past_hhi, _ = concentration(past)
    if hhi is not None and past_hhi is not None:
        partial = join_reasons(gap, "PAST_" + uncertainty(past) if uncertainty(past) else None)
        out.append(result("concentration_change_3y", hhi - past_hhi,
                          "PARTIAL" if partial else "COMPLETE", 2, 2, partial,
                          now["sources"] + past["sources"]))
    else:
        out.append(result("concentration_change_3y", None, "UNAVAILABLE", 0, 2,
                          "NO_CURRENT_HHI" if hhi is None else "NO_PAST_HHI"))

    if now["keys"]:
        history = [states[year] for year in (t - 1, t - 2, t - 3)]
        seen = frozenset().union(*(state["keys"] for state in history))
        new = now["keys"] - seen
        past_gap = any(uncertainty(state) for state in history)
        partial = join_reasons(gap, "HISTORY_UNCERTAIN" if past_gap else None)
        out.append(result("new_customer_ratio", Decimal(len(new)) / Decimal(len(now["keys"])),
                          "PARTIAL" if partial else "COMPLETE", len(now["keys"]),
                          len(now["keys"]), partial, now["sources"]))
    else:
        out.append(result("new_customer_ratio", None, "UNAVAILABLE", 0, 0,
                          gap or "NO_CURRENT_CUSTOMER"))

    return out
