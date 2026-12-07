"""모델 번들 로드 및 X1~X10 예측·SHAP 기여도 (STEP 20).

입력은 Feature Snapshot과 같은 X1~X10(NULL 허용)이다. 원천 계약·재무 데이터로부터의
Feature 생성은 `chainone.features`(snapshot.build_features 등) 기존 구현을 사용한다.
위험 점수 = 미보정 예측 확률 × 100. 실제 부도확률(PD)·위험 등급이 아니다.
SHAP 기여도는 LightGBM 내장 Tree SHAP(pred_contrib, log-odds 공간)으로 계산한다.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

from chainone.modeling.train import feature_matrix

MODEL_FILE = "lightgbm_model.txt"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_bundle(model_dir: str | Path, verify: bool = True) -> dict:
    """신뢰된 자체 번들만 로드한다. verify=True면 모델 파일 SHA-256을 metadata와 대조한다."""

    model_dir = Path(model_dir)
    read = lambda name: json.loads((model_dir / name).read_text(encoding="utf-8"))  # noqa: E731
    metadata = read("model_metadata.json")
    schema = read("feature_schema.json")
    thresholds = read("thresholds.json")
    if verify and sha256(model_dir / MODEL_FILE) != metadata["model_file_sha256"]:
        raise ValueError("model file SHA-256 mismatch")
    booster = lgb.Booster(model_file=str(model_dir / MODEL_FILE))
    features = [f["name"] for f in sorted(schema["features"], key=lambda f: f["order"])]
    if booster.feature_name() != features:
        raise ValueError("model feature order differs from feature_schema.json")
    return {"booster": booster, "metadata": metadata, "schema": schema,
            "thresholds": thresholds, "features": features, "dir": model_dir}


def predict(bundle: dict, frame: pd.DataFrame) -> pd.DataFrame:
    """행별 확률·위험 점수·분석용 분류·raw_score·SHAP 기여도. 전 Feature NULL 행은 거부한다."""

    x = feature_matrix(frame)
    if list(x.columns) != bundle["features"]:
        raise ValueError("feature order mismatch")
    if x.isna().all(axis=1).any():
        raise ValueError("rows with all features NULL cannot be scored")
    booster = bundle["booster"]
    probability = booster.predict(x)
    contrib = booster.predict(x, pred_contrib=True)
    threshold = bundle["thresholds"]["analysis_threshold"]["value"]
    out = pd.DataFrame({
        "probability": probability,
        "risk_score": probability * 100,
        "predicted_label": (probability >= threshold).astype(int),
        "raw_score": contrib.sum(axis=1),
        "shap_base_value": contrib[:, -1],
    }, index=frame.index)
    for i, feature in enumerate(bundle["features"]):
        out[f"shap_{feature}"] = contrib[:, i]
    out["model_version"] = bundle["metadata"]["model_version"]
    if not np.allclose(1 / (1 + np.exp(-out["raw_score"])), probability, atol=1e-9):
        raise ValueError("SHAP additivity check failed")
    return out
