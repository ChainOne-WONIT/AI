"""Target 라벨 생성 (STEP 13).

target_spec §2·§3·§8·§11·§13. 재무위험 대리 Target(실제 부도확률 아님):
R1 = 영업이익 < 0 AND 영업활동현금흐름 < 0, R2 = 영업활동현금흐름 < 0 AND 유동자산 < 유동부채,
Target = R1 OR R2 (세 값 논리). target_year = base_year + 1 재무제표를 label_cutoff_date까지
공개된 금액 버전(STEP 8 `FinancialAsOf`: 보유·복원 버전, 이후 정정본 금지)으로 판정한다.
실행(label_cutoff)마다 별도 파일로 저장하며 판정 불가는 NULL로 유지한다.
"""

from __future__ import annotations

import pandas as pd

from chainone.features.financial_asof import INVALID_ROW_STATUSES, FinancialAsOf, label_target

TARGET_COLUMNS = [
    "corp_code", "base_year", "snapshot_date", "target_year", "target_financial_public_date",
    "fs_div", "operating_profit_krw", "operating_cash_flow_krw", "current_assets_krw",
    "current_liabilities_krw", "operating_cashflow_risk_flag", "liquidity_risk_flag", "target",
    "target_status",
]
LABEL_ACCOUNTS = TARGET_COLUMNS[6:10]
PROVENANCE_COLUMNS = [
    "run", "corp_code", "base_year", "snapshot_date", "target_year", "rcept_no", "fs_div",
    "public_date", "first_public_date", "label_cutoff_date", "selection_status", "row_status",
    "target_status", "selection_reason",
]


def label_snapshot(fin: FinancialAsOf, corp: str, base_year: int, cutoff: str) -> dict:
    """스냅샷 1건의 라벨. 반환: 선택 버전·계정(판정에 사용한 경우만)·R1/R2/Target·상태·사유."""

    selection = fin.select(corp, base_year + 1, cutoff)
    status = selection["selection_status"]
    labels = {"operating_cashflow_risk_flag": None, "liquidity_risk_flag": None, "target": None}
    accounts = dict.fromkeys(LABEL_ACCOUNTS)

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
        accounts = {a: selection[a] for a in LABEL_ACCOUNTS}

    return {"selection_status": status, "amount_rcept_no": selection["amount_rcept_no"],
            "amount_public_date": selection["amount_public_date"],
            "first_public_date": selection["first_public_date"], "fs_div": selection["fs_div"],
            "row_status": selection["row_status"], **accounts, **labels,
            "target_status": target_status, "label_reason": reason}


def build_target_labels(snapshot: pd.DataFrame, fin: FinancialAsOf, run: dict) -> dict:
    """실행 1개(base_years, label_cutoff_date)의 14열 라벨과 provenance."""

    cutoff = run["label_cutoff_date"]
    keys = snapshot[snapshot["base_year"].isin(run["base_years"])]
    rows, provenance = [], []

    for corp, base_year, snapshot_date in zip(keys["corp_code"], keys["base_year"],
                                               keys["snapshot_date"], strict=True):
        label = label_snapshot(fin, corp, int(base_year), cutoff)
        key = {"corp_code": corp, "base_year": int(base_year), "snapshot_date": snapshot_date,
               "target_year": int(base_year) + 1}
        public = label["amount_public_date"] if label["amount_rcept_no"] else None
        rows.append({**key, "target_financial_public_date": public, "fs_div": label["fs_div"],
                     **{a: label[a] for a in LABEL_ACCOUNTS},
                     "operating_cashflow_risk_flag": label["operating_cashflow_risk_flag"],
                     "liquidity_risk_flag": label["liquidity_risk_flag"],
                     "target": label["target"], "target_status": label["target_status"]})
        provenance.append({"run": run["name"], **key, "rcept_no": label["amount_rcept_no"],
                           "fs_div": label["fs_div"], "public_date": public,
                           "first_public_date": label["first_public_date"],
                           "label_cutoff_date": cutoff,
                           "selection_status": label["selection_status"],
                           "row_status": label["row_status"],
                           "target_status": label["target_status"],
                           "selection_reason": label["label_reason"]
                           or f"LABELLED_{label['selection_status']}"})

    return {"labels": typed_labels(pd.DataFrame(rows, columns=TARGET_COLUMNS)),
            "provenance": pd.DataFrame(provenance, columns=PROVENANCE_COLUMNS)}


def typed_labels(frame: pd.DataFrame) -> pd.DataFrame:
    """data_dictionary §6 자료형. 재무금액은 Decimal 평문 문자열 그대로 보존."""

    frame = frame.sort_values(["base_year", "corp_code"]).reset_index(drop=True)
    for column in ("corp_code", "snapshot_date", "target_financial_public_date", "fs_div",
                   "target_status", *LABEL_ACCOUNTS):
        frame[column] = frame[column].astype("string")
    for column in ("base_year", "target_year"):
        frame[column] = frame[column].astype("Int64")
    for column in ("operating_cashflow_risk_flag", "liquidity_risk_flag", "target"):
        frame[column] = pd.array(frame[column].tolist(), dtype="Int8")
    return frame[TARGET_COLUMNS]
