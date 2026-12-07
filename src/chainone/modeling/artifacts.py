"""모델 아티팩트 번들 작성 (STEP 20). architecture §12·§14: 동일 버전 디렉터리에 묶어 저장."""

from __future__ import annotations

import importlib.metadata
import json
import platform
import subprocess
from pathlib import Path

import pandas as pd

from chainone.modeling.dataset import MODEL_FEATURES
from chainone.modeling.predict import MODEL_FILE, sha256

BACKSLASH = "\\"
PACKAGES = ["lightgbm", "shap", "scikit-learn", "numpy", "pandas", "matplotlib", "pyyaml",
            "numba", "scipy"]
FEATURE_LABELS = {  # feature_spec.md §1
    "max_contract_ratio_3y": "X1 최대 매출대비 계약 비율(최근 3년)",
    "contract_ratio_over_100_count": "X2 매출대비 100% 이상 계약 건수(최근 3년)",
    "annual_revenue_contribution": "X3 연간 계약 매출 기여도 추정(최근 1년)",
    "customer_concentration_hhi": "X4 고객 집중도 HHI(최근 1년)",
    "top_customer_ratio": "X5 최대 고객사 비중(최근 1년)",
    "customer_count": "X6 고유 고객사 수(최근 1년)",
    "concentration_change_3y": "X7 현재 HHI - 3년 전 HHI",
    "new_customer_ratio": "X8 직전 3년간 관측되지 않은 고객 비중",
    "major_contract_correction_count": "X9 50% 이상 증액·감액 정정 건수(최근 3년)",
    "max_contract_amount_change_rate": "X10 최대 절대 변경률 정정의 부호 있는 변경률(최근 3년)",
}


def write_json(path: Path, payload: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n",
                    encoding="utf-8")
    return path


def environment() -> dict:
    versions = {}
    for name in PACKAGES:
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            versions[name] = None
    return {"python": platform.python_version(), "platform": platform.platform(),
            "packages": versions}


def git_state(root: Path) -> dict:
    def run(*args):
        try:
            return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True,
                                  check=True).stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            return None
    return {"commit": run("rev-parse", "HEAD"), "branch": run("branch", "--show-current"),
            "dirty": bool(run("status", "--porcelain"))}


def feature_schema(train: pd.DataFrame) -> dict:
    features = []
    for i, name in enumerate(MODEL_FEATURES):
        values = train[name]
        features.append({
            "order": i + 1, "id": f"X{i + 1}", "name": name, "label": FEATURE_LABELS[name],
            "dtype": str(values.dtype), "model_dtype": "float64", "nullable": True,
            "null_semantics": "NULL(JSON null/NaN)은 LightGBM 네이티브 결측. "
                              "0과 구분하며 대체 금지",
            "training_min": None if values.dropna().empty else float(values.min()),
            "training_max": None if values.dropna().empty else float(values.max()),
            "training_null_rate": float(values.isna().mean()),
        })
    return {"feature_count": len(features), "features": features,
            "excluded_from_input": ["corp_code", "corp_name", "base_year", "snapshot_date",
                                    "target_year", "target", "품질 상태", "재무계정",
                                    "Target 메타데이터"]}


EXAMPLE_CODE = '''"""모델 로드 및 예측 예제 (lightgbm, pandas, numpy만 필요).

사용: python predict_example.py input.csv
input.csv는 X1~X10 컬럼(feature_schema.json 이름)을 포함하고 결측은 빈 칸이다.
"""

import json
import sys
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
schema = json.loads((HERE / "feature_schema.json").read_text(encoding="utf-8"))
thresholds = json.loads((HERE / "thresholds.json").read_text(encoding="utf-8"))
metadata = json.loads((HERE / "model_metadata.json").read_text(encoding="utf-8"))
features = [f["name"] for f in sorted(schema["features"], key=lambda f: f["order"])]
booster = lgb.Booster(model_file=str(HERE / "lightgbm_model.txt"))
assert booster.feature_name() == features

frame = pd.read_csv(sys.argv[1])
x = frame[features].apply(pd.to_numeric, errors="raise").astype(float)   # NULL -> NaN, 0 유지
if x.isna().all(axis=1).any():
    raise ValueError("all-NULL feature rows cannot be scored")

probability = booster.predict(x)                       # 미보정 재무위험 proxy 확률
contrib = booster.predict(x, pred_contrib=True)        # Tree SHAP, log-odds 공간 (+ 마지막 열 base)
out = pd.DataFrame({
    "probability": probability,
    "risk_score": probability * 100,
    "predicted_label": (probability >= thresholds["analysis_threshold"]["value"]).astype(int),
    "raw_score": contrib.sum(axis=1),
    "shap_base_value": contrib[:, -1],
    **{f"shap_{f}": contrib[:, i] for i, f in enumerate(features)},
    "model_version": metadata["model_version"],
})
assert np.allclose(1 / (1 + np.exp(-out["raw_score"])), probability)
print(out.to_csv(index=False))
'''


def write_guide(path: Path, metadata: dict, thresholds: dict, metrics: dict,
                diagnostics: dict | None = None) -> Path:
    test = metrics["final_model"]["test"]["threshold_0.5"]
    valid = metrics["dev_model"]["validation"]["threshold_0.5"]
    cut = thresholds["analysis_threshold"]["value"]

    def row(label: str, m: dict) -> str:
        return (f"| {label} | {m['n']} | {m['positive_rate']:.3f} | {m['roc_auc']:.3f} | "
                f"{m['average_precision']:.3f} |")

    features = "\n".join(f"| {i + 1} | `{name}` | {FEATURE_LABELS[name]} |"
                          for i, name in enumerate(MODEL_FEATURES))
    gap = (metrics["dev_model"]["train"]["threshold_0.5"]["roc_auc"]
           - metrics["dev_model"]["validation"]["threshold_0.5"]["roc_auc"])
    diagnostics_text = diagnostics_section(diagnostics) if diagnostics else ""
    text = f"""# {metadata['model_version']} 모델 사용 가이드 (인프라팀 전달용)

LightGBM 이진분류 모델. 출력은 차기 사업연도 **재무위험 대리 Target**(R1 OR R2) 확률이며
실제 부도확률(PD)이 아니다. 확률 보정은 적용하지 않았고 위험 등급은 제공하지 않는다.

## 사용 제한 (필독)

- **연구·파일럿용 모델**이다. 운영 출시 승인을 받지 않았다.
- **실제 부도확률(PD) 예측 모델이 아니다.** 출력은 재무위험 대리 Target(R1 OR R2) 확률이다.
- **실제 여신 판단(대출 승인·한도·금리) 기준으로 사용할 수 없다.**
  분석용 임계값도 대출 기준이 아니다.
- **일반화 성능이 낮고 과적합 한계가 있다.** Validation ROC-AUC {valid['roc_auc']:.3f},
  Test ROC-AUC {test['roc_auc']:.3f}, 개발 Train–Validation ROC-AUC Gap {gap:.3f}.
  위험 점수 구간별 실제 양성률이 단조 증가하지 않는다.
- **위험 등급은 확정되지 않았다**(`thresholds.json`의 `grade_policy` = null).
  점수를 등급으로 변환하지 않는다.

## 번들 구성

| 파일 | 내용 |
|---|---|
| `{MODEL_FILE}` | LightGBM native Booster ({metadata['num_boost_round']} iterations) |
| `best_params.json` | 학습 파라미터(고정·탐색 결과) |
| `feature_schema.json` | X1~X10 이름·순서·자료형·학습 범위 |
| `thresholds.json` | 분석용 임계값과 산정 근거, 0.5 기준, 위험 점수 정의 |
| `model_metadata.json` | 버전, seed, 기간, 데이터·모델 SHA-256, Git, 정책 |
| `environment.json` | Python·라이브러리 버전 |
| `evaluation_metrics.json` | Train/Validation/Test 지표 |
| `predict_example.py` | 로드·예측·SHAP 예제(lightgbm·pandas·numpy만 사용) |
| `README.md` | 본 사용 가이드 |
| `artifact_manifest.json` | 번들·보고서 파일 SHA-256 |

## 입력 (X1~X10, 순서 고정)

| 순서 | 컬럼 | 설명 |
|---:|---|---|
{features}

- 결측은 JSON `null`/CSV 빈 칸(NaN)으로 전달한다. 0으로 대체하지 않는다(0과 NULL은 의미가 다름).
- 전 Feature NULL 행은 점수화하지 않는다(실패 처리, 0점 반환 금지).
- 식별자·날짜·품질 상태·재무계정·Target 메타데이터는 모델 입력이 아니다.
- 원천 계약·정정·재무 이력에서 X1~X10을 만드는 로직은 Repository의 `src/chainone/features/`
  (`snapshot.build_features`, `contract_features`, `customer_features`, `correction_features`)를
  함께 전달·사용한다. Feature 산식을 재구현하지 않는다.

## 출력

| 필드 | 정의 |
|---|---|
| `probability` | 미보정 모델 확률 = sigmoid(raw_score) |
| `risk_score` | probability × 100 (잠정, 미보정) |
| `predicted_label` | probability ≥ {cut:.6f} (분석용, 대출 승인 기준 아님) |
| `raw_score` | log-odds = shap_base_value + Σ shap_X |
| `shap_<feature>` | Tree SHAP 기여도(log-odds). 확률 변화량·인과효과가 아님 |
| `model_version` | `{metadata['model_version']}` |

## 실행

```powershell
python predict_example.py input.csv
```

Repository 안에서는 `chainone.modeling.predict.load_bundle` / `predict`를 사용한다.
SHAP 기여도는 예측 시 LightGBM 내장 Tree SHAP(`pred_contrib=True`)으로 계산하며, 전역·로컬
분석은 `chainone.explainability.shap_analysis`(shap.TreeExplainer, 가산성 검증)를 사용한다.
의존성 버전은 `environment.json`과 Repository `pyproject.toml`을 따른다.

## 성능 요약 (0.5 기준 외 지표는 thresholds·evaluation_metrics.json 참조)

| 표본 | n | 양성률 | ROC-AUC | AP |
|---|---:|---:|---:|---:|
{row('Validation (개발 모델)', valid)}
{row('Test (최종 모델, 동결)', test)}
{diagnostics_text}
## 제약

- 연말 기준일 스냅샷만 지원. 학습 범위: 기준연도 {metadata['periods']['final_train']['base_years']},
  라벨 cutoff {metadata['periods']['final_train']['label_cutoff_date']}.
- 운영 출시·등급 정책·확률 보정은 별도 승인 대상이다. AI Server API·DB 적재·배치는 범위 밖이다.
"""
    path.write_text(text, encoding="utf-8")
    return path


def diagnostics_section(diagnostics: dict) -> str:
    rows = "\n".join(
        f"| {r['experiment']} | {r['train_roc_auc']:.3f} | {r['valid_roc_auc']:.3f} | "
        f"{r['gap_roc_auc']:.3f} | {r['valid_ap']:.3f} | {r['valid_brier']:.3f} |"
        for r in diagnostics["baseline_ablation"])
    return f"""
## 개발 진단 (DEV_2022 전용, Test 미사용)

기준선(Dummy·L2 Logistic)은 성능 비교용이며 서비스 모델 후보가 아니다. Feature 그룹 제거는
기존 설정·iteration으로 재학습한 진단 실험이다. 상세: `evaluation_metrics.json`의
`development_diagnostics`, `reports/modeling/diagnostics/`.

| 실험 | Train AUC | Val AUC | Gap | Val AP | Brier |
|---|---:|---:|---:|---:|---:|
{rows}

결론: {diagnostics['conclusion']}
"""


def link_diagnostics(model_dir: Path, report_dir: Path, diag_dir: Path, root: Path) -> dict:
    """저장된 DEV_2022 진단 결과를 평가 산출물에 연결한다(재학습·Test 재평가 없음).

    evaluation_metrics.json(보고서·번들)에 `development_diagnostics`를 추가하고
    model_comparison.csv에 진단 행을 덧붙이며, 사용 가이드와 manifest를 갱신한다.
    기존 키·행은 변경하지 않는다.
    """

    ablation = pd.read_csv(diag_dir / "baseline_ablation.csv")
    summary = json.loads((diag_dir / "diagnostic_summary.json").read_text(encoding="utf-8"))
    files = sorted(p for p in diag_dir.iterdir() if p.is_file())
    columns = ["experiment", "role", "train_roc_auc", "valid_roc_auc", "gap_roc_auc",
               "train_ap", "valid_ap", "gap_ap", "valid_brier", "valid_precision_0_5",
               "valid_recall_0_5", "top10_lift", "top20_lift", "top30_lift",
               "diff_roc_auc_ci_low", "diff_roc_auc_ci_high", "diff_ap_ci_low",
               "diff_ap_ci_high"]
    records = json.loads(ablation[columns].to_json(orient="records"))
    diagnostics = {
        "scope": "DEV_2022 (val_train -> validation); frozen Test not used",
        "baseline_note": "Dummy·L2 Logistic은 기준선 전용(서비스 모델 후보 아님)",
        "baseline_ablation": records,
        "summary": summary,
        "conclusion": "기존 LightGBM v1.0.0 유지. L2 Logistic 대비 우위는 통계적으로 불확실하고 "
                      "계약 X1~X3 제거 시 성능 저하가 가장 크다. 복잡도·iteration 조정으로 "
                      "Validation ROC-AUC가 0.57~0.59를 넘지 못해 개선 여지가 작다.",
        "source_files": {str(p.relative_to(root)).replace(BACKSLASH, "/"): sha256(p)
                         for p in files},
    }

    for path in (report_dir / "evaluation_metrics.json", model_dir / "evaluation_metrics.json"):
        metrics = json.loads(path.read_text(encoding="utf-8"))
        metrics["development_diagnostics"] = diagnostics
        write_json(path, metrics)

    comparison_path = report_dir / "model_comparison.csv"
    # 기존 행은 원문 그대로 두고(서식 보존) 진단 행만 다시 덧붙인다. step = diagnostics_<role>
    lines = comparison_path.read_text(encoding="utf-8").splitlines()
    header = lines[0].split(",")
    kept = [line for line in lines[1:] if not line.startswith("diagnostics")]
    extra = ablation.rename(columns={"experiment": "candidate", "train_ap":
                                     "train_average_precision", "valid_ap":
                                     "valid_average_precision", "gap_ap":
                                     "gap_average_precision"})
    extra = extra.assign(step="diagnostics_" + extra["role"]).reindex(columns=header)
    appended = extra.to_csv(index=False, header=False, lineterminator="\n").splitlines()
    comparison_path.write_text("\n".join([lines[0], *kept, *appended]) + "\n", encoding="utf-8")

    metadata = json.loads((model_dir / "model_metadata.json").read_text(encoding="utf-8"))
    thresholds = json.loads((model_dir / "thresholds.json").read_text(encoding="utf-8"))
    metrics = json.loads((model_dir / "evaluation_metrics.json").read_text(encoding="utf-8"))
    write_guide(model_dir / "README.md", metadata, thresholds, metrics, diagnostics)

    manifest = json.loads((model_dir / "artifact_manifest.json").read_text(encoding="utf-8"))
    reports = [root / name for name in manifest["reports"]]
    reports += [p for p in files if p not in reports]
    return write_manifest(model_dir, reports, root)


def write_manifest(model_dir: Path, extra: list[Path], root: Path) -> dict:
    files = sorted(p for p in model_dir.iterdir()
                   if p.is_file() and p.name != "artifact_manifest.json")
    payload = {
        "bundle": {p.name: sha256(p) for p in files},
        "reports": {str(p.relative_to(root)).replace("\\", "/"): sha256(p) for p in extra},
    }
    write_json(model_dir / "artifact_manifest.json", payload)
    return payload
