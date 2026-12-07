"""원천 표 9개 → X1~X10 → 예측 호출.

흐름: source_adapter(JSON → 원천 표 9개) → compute_features(기존 Feature 코드) → score(기존 predict)
Feature 산식·모델은 chainone.features·chainone.modeling 기존 구현을 그대로 호출한다.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import yaml

from chainone.api.source_adapter import (
    from_json,
    parse_payload,
    request_base_years,
    to_source_tables,
)

ROOT = Path(__file__).resolve().parents[3]
CONFIG_PATH = ROOT / "config" / "data.yaml"
MODEL_DIR = ROOT / "models" / "fin_risk_lgbm_v1.0.0"


def load_settings(base_years=None, config_path: Path | None = None) -> dict:
    cfg = yaml.safe_load((config_path or CONFIG_PATH).read_text(encoding="utf-8"))
    settings = dict(cfg["eligibility"])
    if base_years is not None:
        settings["feature_base_years"] = list(base_years)
    return settings


def compute_features(src: dict, base_years=None, settings: dict | None = None) -> pd.DataFrame:
    """원천 표 9개 → feature_snapshot과 같은 형태.

    열: corp_code, corp_name, base_year, snapshot_date, X1~X10.
    """

    from chainone.features.eligibility import evaluate
    from chainone.features.financial_asof import FinancialAsOf
    from chainone.features.snapshot import build_features
    from chainone.features.temporal import classify_buyer_time, classify_corrections

    settings = settings or load_settings(base_years)
    buyer_class = classify_buyer_time(
        src["contracts"], src["buyer_identity"], src["rename_targets"]
    )
    classified = classify_corrections(src["corrections"], src["receipt_quality"])
    fin = FinancialAsOf(
        src["financials"], src["links"], src["filings"], src["resolution"], src["restored_versions"]
    )
    result = evaluate(src["contracts"], classified, buyer_class, fin, settings)
    return build_features(result, src["contracts"])["snapshot"]


def score(snapshot: pd.DataFrame, model_dir: Path | None = None) -> pd.DataFrame:
    """X1~X10 → 기존 predict(확률·위험 점수·판정·SHAP).

    전 Feature NULL 행은 모델이 거부하므로 제외한다.
    """

    from chainone.modeling.predict import load_bundle, predict

    bundle = load_bundle(model_dir or MODEL_DIR)
    rows = snapshot[snapshot[bundle["features"]].notna().any(axis=1)]
    out = predict(bundle, rows)
    return pd.concat(
        [rows[["corp_code", "corp_name", "base_year", "snapshot_date"] + bundle["features"]], out],
        axis=1,
    )


def run(payload, base_years=None, model_dir: Path | None = None) -> pd.DataFrame:
    """원천 데이터 JSON → 예측 결과.

    base_years 미지정 시 request.as_of_date 연도, 그것도 없으면 config 값.
    """

    payload = parse_payload(payload)
    base_years = base_years or request_base_years(payload)
    snapshot = compute_features(to_source_tables(from_json(payload)), base_years)
    return score(snapshot, model_dir)
