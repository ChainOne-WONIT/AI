"""정정 기반 Feature X9~X10 (STEP 11).

feature_spec §6, §7, §11. STEP 8 `select_correction_events` 결과에서 시점 적격(USED)이고
정정 전·후 총액이 검증된(AMOUNT_VERIFIED) 정정공시만 사용한다. 동일 사건 재공시는 이미
DUPLICATE_REDISCLOSURE로 제외되어 있다. 금액 변경 미확정·미연결 제외·공개 체인 미충족이
있으면 실제 정정 없음(0)으로 보지 않는다.
"""

from __future__ import annotations

from decimal import Decimal

import pandas as pd

from chainone.features.contract_features import join_reasons, result
from chainone.features.temporal import CHAIN_EXCLUDED, UNDETERMINED_AMOUNT

MAJOR_THRESHOLD = Decimal("0.5")


def pick_max_change(verified: pd.DataFrame) -> pd.Series:
    """절대 변경률 최대, 동률은 감액 우선, 이후 공개일·접수번호 오름차순."""

    ranked = verified.assign(
        abs_rate=verified["change_rate"].map(abs),
        increase=verified["change_rate"].map(lambda r: r > 0),
    )
    ordered = sorted(ranked.itertuples(), key=lambda r: (-r.abs_rate, r.increase,
                                                          r.public_date_confirmed, r.rcept_no))
    return ordered[0]


def correction_features(events: pd.DataFrame) -> list[dict]:
    """공급사 1곳·기준연도 t의 창 [t-2-01-01, t-12-31] 정정 이벤트로 X9·X10을 계산한다."""

    used = events["event_usage"] == "USED"
    verified = events[used & (events["correction_class"] == "AMOUNT_VERIFIED")]
    gaps = join_reasons(
        "AMOUNT_CHANGE_UNDETERMINED"
        if (used & events["correction_class"].isin(UNDETERMINED_AMOUNT)).any() else None,
        "UNLINKED_CORRECTIONS_EXCLUDED"
        if (events["event_usage"] == "EXCLUDED_UNLINKED").any() else None,
        "CHAIN_NOT_PUBLIC_EXCLUDED" if events["event_usage"].isin(CHAIN_EXCLUDED).any()
        else None,
    )
    n_events = len(events)

    if len(verified):
        status = "PARTIAL" if gaps else "COMPLETE"
        major = verified[verified["change_rate"].map(lambda r: abs(r) >= MAJOR_THRESHOLD)]
        best = pick_max_change(verified)
        return [
            result("major_contract_correction_count", len(major), status, len(verified),
                   n_events, gaps, major["rcept_no"]),
            result("max_contract_amount_change_rate", best.change_rate, status, len(verified),
                   n_events, gaps, [best.rcept_no]),
        ]

    if gaps:
        return [result(feature, None, "UNAVAILABLE", 0, n_events, gaps)
                for feature in ("major_contract_correction_count",
                                "max_contract_amount_change_rate")]

    return [result("major_contract_correction_count", 0, "NO_EVENTS_CONFIRMED"),
            result("max_contract_amount_change_rate", Decimal(0), "NO_EVENTS_CONFIRMED")]
