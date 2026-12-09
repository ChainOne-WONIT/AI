# Chain-One AI Architecture

> 최종본 | 모델 `fin_risk_lgbm_v1.0.0` | 설계 기준선 v1.0 기준. 수치는 `reports/`와 `models/`의 실행 산출물 기준이다.

## 1. Project Overview

Chain-One AI는 OpenDART 단일판매·공급계약체결 공시와 공급사 재무데이터로 기업의 차기 사업연도 재무위험을 예측한다. 계약 규모, 고객 집중도, 계약금액 정정 이력을 Feature로 사용하고 LightGBM으로 위험 확률을 산출하며 SHAP으로 Feature별 기여도를 설명한다.

| 항목 | 내용 |
|---|---|
| 모델 | LightGBM Booster (binary) |
| 학습 방식 | 지도학습, 이진분류 |
| Feature | 계약 3개(X1~X3), 고객 5개(X4~X8), 정정 2개(X9~X10) |
| Target | 차기 사업연도 재무위험 대리 Target (R1 OR R2) |
| 학습 단위 | 기업 × 기준연도 (기준일 12월 31일) |
| 설명 가능성 | Tree SHAP (log-odds) |
| 출력 | 위험 확률(미보정), 위험 점수(확률 × 100), 분석용 판정, SHAP 기여도 |

예측 대상은 실제 대출 부도 여부가 아닌 정의된 재무위험 발생 여부이다. 확률은 보정하지 않았고 위험 등급은 제공하지 않으며 실제 부도확률(PD)로 표현하지 않는다. 모델은 연구·파일럿용이며 운영 출시 승인을 받지 않았다.

## 2. Project Scope

| 구현 범위 (이 Repository) | 범위 밖 |
|---|---|
| OpenDART 재무제표·기업개황·정기공시·XBRL 수집 | 추론 API 서버(HTTP) |
| 계약·정정·재무 데이터 통합 및 검증 | DB 적재·동기화 |
| 과거 재무 버전 복원 및 시점 적격성 검증 | 배치 실행 및 결과 저장 |
| X1~X10 Feature 및 Target 생성, 시계열 분할 | 위험 등급, 확률 보정 |
| LightGBM 학습·튜닝·평가, 개발 진단 | 연중(비연말) 기준일 추론 |
| SHAP 분석, 모델 번들 | 공급망 체인 탐색(NetworkX, BFS) |
| 원천 데이터 JSON 어댑터 및 추론 모듈 | |

## 3. System Architecture

```mermaid
flowchart TD
    A[정제 CSV 23개] --> C["data/raw/opendart/"]
    B[OpenDART API] --> D["data/raw/financials/ · company/ · periodic_filings/ · xbrl/"]
    C --> E[Data Integration & Validation]
    D --> E
    E --> F[integrated_contracts.csv · 26열]
    E --> G[integrated_corrections.csv · 11열]
    E --> H[integrated_financials.csv · 13열]
    D --> X[restored_financial_versions.csv · 17열]
    F --> V[시점 검증·학습 적격성]
    G --> V
    H --> V
    X --> V
    V --> I[feature_snapshot.csv · 14열]
    V --> L[target_labels.csv · 14열]
    I --> M[training_dataset.csv · 16열]
    L --> M
    M --> O[LightGBM Training & Tuning]
    O --> P[Model Evaluation]
    P --> U[Model Bundle]
    P --> R[SHAP Analysis]
    U --> Q[Risk Inference]
```

## 4. Data Architecture

| 데이터 구분 | 저장 위치 | 역할 |
|---|---|---|
| Raw Data | `data/raw/` | 정제 CSV 23개, OpenDART 원천 JSON·XBRL |
| Integrated Data | `data/interim/` | 통합 CSV 3개, 복원 재무 버전 |
| Feature Data | `data/features/` | 기업·기준일별 X1~X10 |
| Target / Training Data | `data/processed/splits/{run}/` | 실행(label cutoff)별 라벨 및 학습 데이터 |
| Split Manifest | `reports/split_manifest.csv` | 실행별 fold·역할·cutoff |
| Model Bundle | `models/{version}/` | 모델·스키마·임계값·메타데이터 |
| Reports | `reports/` | 수집·통합·적격성·Feature·Target·평가·SHAP 보고서 |

| 파일 | 행 × 열 | 데이터 단위 |
|---|---:|---|
| `integrated_contracts.csv` | 65,747 × 26 | 공시 버전 |
| `integrated_corrections.csv` | 29,508 × 11 | 정정공시 |
| `integrated_financials.csv` | 9,618 × 13 | 기업·사업연도·재무제표 버전 |
| `restored_financial_versions.csv` | 366 × 17 | XBRL 복원 재무 버전 |
| `feature_snapshot.csv` | 4,105 × 14 | 기업·기준일 |
| `splits/{run}/target_labels.csv` | 745 / 837 / 2,371 / 875 × 14 | 실행·기업·기준일 |
| `splits/{run}/training_dataset.csv` | 716 / 808 / 2,279 / 848 × 16 | 실행·기업·기준일 |

`{run}` 순서는 `val_train` / `validation` / `final_train` / `test`이다. 실제 데이터, 모델, 보고서는 Git에 포함하지 않는다.

## 5. Training Pipeline

```mermaid
flowchart TD
    A[Data Integration] --> B[Temporal Eligibility]
    B --> C[Feature Engineering]
    B --> D[Target Engineering]
    C --> E[Dataset Building]
    D --> E
    E --> F[Temporal Split & EDA]
    F --> G[Class Weight 비교 · Tuning · Threshold · DEV_2022]
    G --> H[설정 동결 · SHA-256]
    H --> I[Final Train 재학습 · FINAL_2024]
    I --> J[Test 평가 1회]
    I --> K[SHAP Analysis]
    I --> L[Model Bundle]
```

| 단계 | 실행 | 내용 |
|---|---|---|
| Data Integration | `data_pipeline.py --stage contracts/corrections/financials` | 계약·정정·재무 통합 및 품질 보고 |
| Temporal Eligibility | `--stage eligibility` | 기준일별 계약 버전·정정 이벤트·고객·재무 버전 선택, 결산월·학습 적격성 |
| Feature Engineering | `--stage features` | X1~X10 스냅샷, 커버리지·통계·검증 |
| Target·Dataset·Split·EDA | `--stage training` | 실행별 라벨, 1:1 결합, split manifest, 개발 데이터 EDA |
| Modeling | `model_pipeline.py` | 학습·튜닝·임계값·평가·SHAP·번들 |
| Diagnostics | `model_diagnostics.py` | DEV_2022 기준선·Feature 그룹 제거·복잡도·표본 크기 진단 |

## 6. Inference Pipeline

```mermaid
flowchart TD
    A["원천 데이터 JSON · Local AI DB 테이블 7개 행"] --> B["source_adapter.from_json / to_source_tables"]
    B --> C["inference.compute_features · X1~X10"]
    C --> D["inference.score · predict"]
    E["models/fin_risk_lgbm_v1.0.0"] --> D
    D --> F[확률 · 위험 점수 · 분석용 판정 · raw_score · SHAP]
```

- 입력 JSON은 `request`(`corp_code`, `as_of_date`)와 테이블 7개(`ai_company_profile`, `ai_contract_versions`, `ai_correction_events`, `ai_financial_filings`, `ai_financials`, `ai_financial_asof_resolutions`, `ai_customer_name_history`)의 행 배열이다. 정의는 `src/chainone/api/source_adapter.py`의 `DB_COLUMNS`를 따른다. 모르는 컬럼은 거부하고, 정정 공시가 가리키는 원본·직전 공시가 없으면 `MissingSourceError`로 중단한다.
- 어댑터는 JSON을 학습 파이프라인의 CSV 로드 결과와 같은 원천 표 9개로 변환하고, Feature 계산은 학습과 같은 `chainone.features` 함수(`evaluate`, `build_features`)를 호출한다.
- `score`는 전 Feature NULL 행을 제외하고 `chainone.modeling.predict.predict`로 점수화한다. `predict`는 Feature 순서를 검증하고 sigmoid(raw_score)와 확률의 일치(허용오차 1e-9)를 검사한다.
- 연말 기준일만 지원한다. `as_of_date`가 없으면 `config/data.yaml`의 `feature_base_years`(2020~2024) 전체를 계산한다.
- 원천 데이터 JSON에서 계산한 X1~X10이 학습 산출물 `feature_snapshot.csv`와 같음을 확인했다.

## 7. Technology Stack

| 분류 | 기술 | 활용 목적 |
|---|---|---|
| Language | Python 3.11 | AI 시스템 개발 |
| Packaging | Hatchling, pyproject.toml | 패키지 빌드·의존성 관리 |
| Data Collection | OpenDART API, HTTPX, python-dotenv | 재무·기업개황·정기공시·XBRL 수집 |
| Data Processing | pandas, NumPy | 통합 및 Feature 계산 |
| Machine Learning | LightGBM 4.7 | 위험도 예측 |
| Model Evaluation | scikit-learn 1.9 | 지표 계산, L2 Logistic 기준선 |
| Hyperparameter Tuning | seeded random search (자체 구현) | 파라미터 탐색 |
| Explainability | SHAP 0.51, LightGBM `pred_contrib` | 모델 설명 |
| Visualization | Matplotlib | 평가·SHAP 그림 |
| Configuration | PyYAML | 설정 관리 |
| Serialization | LightGBM native format, JSON | 모델 번들 |
| Testing / Code Quality | pytest, Ruff | 테스트·정적 검사 |
| Storage | CSV(UTF-8-SIG), JSON | 데이터 및 결과 저장 |

학습 환경: Python 3.11.9, lightgbm 4.7.0, shap 0.51.0, scikit-learn 1.9.1, numpy 2.4.6, pandas 3.1.2, matplotlib 3.11.2 (`environment.json`).

## 8. Repository Structure

```text
Chain-One-AI/
├── config/          # data.yaml, financials.yaml, model.yaml
├── data/            # raw/, interim/, features/, processed/ (Git 제외)
├── docs/
├── models/          # 모델 번들 (Git 제외)
├── pipelines/       # collect_*.py, restore_financials_xbrl.py, data_pipeline.py, model_pipeline.py, model_diagnostics.py
├── reports/         # 실행 보고서 (Git 제외)
├── src/chainone/
│   ├── api/             # source_adapter.py, inference.py
│   ├── collection/      # opendart_client, financial/company/periodic_filing/xbrl 수집, financial_audit
│   ├── preprocessing/   # loader, contract/correction/financial_integration, filing_link, xbrl_restoration, validation
│   ├── features/        # temporal, financial_asof, eligibility, contract/customer/correction_features, snapshot
│   ├── targets/         # labeling.py
│   ├── modeling/        # dataset, eda, train, evaluate, diagnostics, plots, artifacts, predict
│   ├── explainability/  # shap_analysis.py
│   ├── database/        # 빈 패키지
│   └── utils/           # 빈 패키지
└── tests/           # 12개 테스트 모듈
```

`src/chainone/`은 순수 계산 로직, `pipelines/`는 실행 진입점, `config/`는 설정을 둔다.

## 9. Design Principles

| No. | 설계 원칙 | 내용 |
|---:|---|---|
| 1 | Raw Data Preservation | 정제 CSV와 OpenDART 원천 응답을 수정하지 않고 보존. 재수집 시 기존 파일은 `history/`에 보존 |
| 2 | CSV First | 학습 파이프라인은 CSV 기반 |
| 3 | Point-in-Time Correctness | 기준일 이후 공개 정보와 미래 근거 매핑을 Feature·라벨에 사용하지 않음 |
| 4 | Contract Deduplication | 최초·정정공시를 같은 계약으로 한 번만 집계 |
| 5 | Missing Value Handling | NULL과 실제 0을 구분, 대체하지 않음 |
| 6 | Feature Consistency | 학습과 추론에 같은 Feature 함수와 순서 사용 |
| 7 | Model Explainability | Tree SHAP 기여도와 가산성 검증 |
| 8 | Reproducibility | seed 42, deterministic, 단일 스레드, 데이터·설정·모델 SHA-256 기록 |
| 9 | Modular Architecture | 기능별 독립 Python 모듈 |
| 10 | Data Security | API Key, 실제 데이터, 모델 파일 Git 제외. 원천 JSON에 API Key 미저장 |

## 10. Development History

| GitHub Issue | 작업 | 결과 |
|---|---|---|
| #1 | Repository 초기 설정 | 패키지 구조, pyproject.toml |
| #3 | 아키텍처·데이터 명세 | docs 6종 |
| #5 | OpenDART 재무데이터 수집 | 13,300개 조합, 재무제표 확보 9,618건. 파일럿 결과로 필수 계정 5개 및 R1 정의 조정 |
| #7 | 계약 데이터 통합 | 65,747 × 26 |
| #9 | 정정공시 데이터 통합 | 29,508 × 11, 검증된 정정 금액쌍 4,546건 |
| #11 | 재무데이터 통합, 설계 기준선 v1.0 | 9,618 × 13 |
| #13 | 기업개황·정기공시 수집, XBRL 재무 버전 복원, 시점 적격성 검증 | 적격 스냅샷 4,105개, 검증 30항목 PASS |
| #15 | X1~X10 Feature Engineering | `feature_snapshot.csv` 4,105행, 검증 53항목 PASS |
| #17 | Target 생성, 학습 데이터, 시계열 분할, EDA | 실행 4개, 검증 63항목 PASS |
| #19 | LightGBM 학습·튜닝·평가, SHAP, 모델 번들, 개발 진단 | `fin_risk_lgbm_v1.0.0`, 검증 31항목 PASS |
| #21 | 원천 데이터 어댑터 및 추론 모듈 | `chainone.api` |

## 11. Model Training & Evaluation Policy

- 모델 입력은 X1~X10만 사용한다(data_dictionary 순서). LightGBM binary objective, gbdt, CPU 단일 스레드, `deterministic=True`, `force_col_wise=True`, `use_missing=True`, `zero_as_missing=False`, seed 42.
- 결측 대체·스케일링·이상치 제거·Winsorization·SMOTE 등 재표본화는 적용하지 않는다. 상관성이 높은 Feature도 제거하지 않는다.
- 시계열 분할은 `target_spec.md` §11을 따른다. Test(`test`, 라벨 동결일 2026-12-06)는 모델 선택·튜닝·임계값·보정에 사용하지 않고, 개발 설정을 SHA-256으로 동결한 뒤 최종 평가 1회에만 사용했다.
- 개발 fold DEV_2022(val_train → validation)에서 다음을 결정했다.
  - 클래스 가중치: 기본 학습(none)과 Train 내 양성 가중치(balanced = Nneg/Npos)를 비교. 선택 결과 none.
  - 튜닝: seeded random search 30 trials(seed 42), Validation AP 최대화(동률 시 ROC-AUC, trial 번호), early stopping 50 rounds, 최대 1,000 rounds. 탐색 공간은 `config/model.yaml`의 `tuning.space`.
  - 선택: trial 2 — `learning_rate` 0.04282, `num_leaves` 16, `max_depth` 4, `min_child_samples` 25, `feature_fraction` 0.8218, `bagging_fraction` 0.7774, `lambda_l1` 0.6382, `lambda_l2` 8.2763, 124 iterations.
  - 분석용 임계값: Validation F1 최대(동률 시 높은 Recall, 이후 낮은 임계값) = 0.155370. 운영 대출 기준이 아니다.
- 최종 모델은 final_train(2020~2022)으로 선택된 설정과 iteration 수를 고정해 재학습했다.
- 확률 보정은 적용하지 않았다(`risk_score.calibrated = false`). 위험 등급 정책은 없다(`grade_policy = null`).
- 보고 지표: ROC-AUC, AP, PR-AUC, Precision, Recall, F1, Specificity, 혼동행렬, Brier, Log loss, ECE, calibration 표, 기업 단위 bootstrap 1,000회 신뢰구간, 연도별 성능.

### 11.1 평가 결과

| 표본 | n | 양성률 | ROC-AUC | AP | Brier | ECE |
|---|---:|---:|---:|---:|---:|---:|
| Dev Train (val_train) | 716 | 0.265 | 0.800 | 0.613 | 0.160 | — |
| Validation | 808 | 0.293 | 0.586 | 0.396 | 0.204 | 0.062 |
| Final Train (final_train) | 2,279 | 0.279 | 0.752 | 0.551 | 0.174 | — |
| Test | 848 | 0.303 | 0.634 | 0.437 | 0.201 | 0.026 |

| 표본 | 임계값 | Precision | Recall | F1 | TP / FP / FN / TN |
|---|---:|---:|---:|---:|---|
| Validation | 0.155370 | 0.313 | 0.941 | 0.469 | 223 / 490 / 14 / 81 |
| Test | 0.155370 | 0.319 | 0.969 | 0.480 | 249 / 532 / 8 / 59 |
| Test | 0.5 | 0.700 | 0.054 | 0.101 | 14 / 6 / 243 / 585 |

- Bootstrap 95% 구간(기업 단위 1,000회): Validation ROC-AUC 0.541~0.631, AP 0.338~0.457; Test ROC-AUC 0.593~0.673, AP 0.380~0.494.
- AP 기준선(평가 표본 양성률): Validation 0.293, Test 0.303.

### 11.2 개발 진단 (DEV_2022 전용, Test 미사용)

| 실험 | Train AUC | Val AUC | Gap | Val AP | Brier |
|---|---:|---:|---:|---:|---:|
| Dummy (prior) | 0.500 | 0.500 | 0.000 | 0.293 | 0.208 |
| L2 Logistic | 0.586 | 0.558 | 0.028 | 0.372 | 0.204 |
| LightGBM (X1~X10) | 0.800 | 0.586 | 0.214 | 0.396 | 0.204 |
| LightGBM without X1~X3 | 0.669 | 0.552 | 0.117 | 0.336 | 0.208 |
| LightGBM without X4~X8 | 0.774 | 0.575 | 0.199 | 0.385 | 0.204 |
| LightGBM without X9~X10 | 0.789 | 0.572 | 0.217 | 0.384 | 0.206 |
| LightGBM without X5, X6 | 0.800 | 0.585 | 0.215 | 0.397 | 0.204 |

결론: LightGBM v1.0.0을 유지한다. L2 Logistic 대비 우위는 통계적으로 불확실하고, 계약 Feature(X1~X3) 제거 시 성능 저하가 가장 크다. 위험 점수 구간별 실제 양성률은 단조 증가하지 않는다. Dummy·L2 Logistic은 비교 기준선이며 서비스 모델 후보가 아니다. 상세는 `reports/modeling/diagnostics/`.

## 12. Model Artifacts

| 저장 위치 / 파일 | 목적 |
|---|---|
| `models/{version}/lightgbm_model.txt` | LightGBM native Booster (124 iterations) |
| `models/{version}/best_params.json` | 확정 파라미터·iteration·탐색 설정 |
| `models/{version}/feature_schema.json` | X1~X10 순서·자료형·학습 범위 |
| `models/{version}/thresholds.json` | 분석용 임계값·0.5 기준·위험 점수 정의, `grade_policy` null |
| `models/{version}/model_metadata.json` | 모델/Feature/Target 버전, 기간, seed, 학습 데이터·설정·모델 SHA-256, Git |
| `models/{version}/environment.json` | Python·라이브러리 버전 |
| `models/{version}/evaluation_metrics.json` | Train/Validation/Test 지표 |
| `models/{version}/artifact_manifest.json` | 번들·보고서 SHA-256 |
| `models/{version}/predict_example.py`, `README.md` | 로드·예측 예제(lightgbm·pandas·numpy만 사용), 사용 가이드 |
| `reports/evaluation_metrics.json` | 전체 지표, bootstrap, 개발 진단 |
| `reports/model_comparison.csv` | 클래스 가중치·튜닝·기준선·제거 실험 비교 |
| `reports/test_predictions.csv` | Test 예측 |
| `reports/shap_importance.csv` | Global SHAP (final_train, test) |
| `reports/modeling/` | tuning_trials, calibration, sensitivity_dev, shap_local_test, shap_additivity, shap_representative_cases, model_checks, frozen_selection, figures/ |

`{version}` = `fin_risk_lgbm_v1.0.0`. `load_bundle`은 로드 시 모델 파일 SHA-256을 검증한다.

## 13. Explainability

- `chainone.explainability.shap_analysis`는 `shap.TreeExplainer`로 LightGBM raw margin(log-odds) 기준 SHAP을 계산한다. base + 10개 SHAP 합 = raw_score 가산성과 sigmoid(raw_score) = 확률을 검증한다(`reports/modeling/shap_additivity.csv`).
- 추론 시 SHAP은 LightGBM 내장 Tree SHAP(`pred_contrib=True`)으로 계산하므로 추론 경로에는 shap 패키지가 필요 없다.
- Global 중요도는 표본별 mean(|SHAP|)이다. Local 기여도는 절대값 내림차순, 동률은 X 순서로 정렬한다. 부호는 모델의 위험 방향이며 인과효과가 아니고, log-odds 기여도를 확률 증가분으로 해석하지 않는다.

![SHAP 해석·추론](images/shap_inference.png)

| 순위 | Feature | mean(\|SHAP\|) final_train | mean(\|SHAP\|) test |
|---:|---|---:|---:|
| 1 | X1 `max_contract_ratio_3y` | 0.207 | 0.188 |
| 2 | X10 `max_contract_amount_change_rate` | 0.143 | 0.141 |
| 3 | X7 `concentration_change_3y` | 0.130 | 0.126 |
| 4 | X3 `annual_revenue_contribution` | 0.099 | 0.097 |
| 5 | X2 `contract_ratio_over_100_count` | 0.049 | 0.051 |
| 6 | X8 `new_customer_ratio` | 0.048 | 0.043 |
| 7 | X6 `customer_count` | 0.038 | 0.038 |
| 8 | X5 `top_customer_ratio` | 0.036 | 0.034 |
| 9 | X4 `customer_concentration_hhi` | 0.023 | 0.021 |
| 10 | X9 `major_contract_correction_count` | 0.016 | 0.015 |

## 14. Inference Contract

- 추론은 저장된 번들을 불러오며 입력마다 재학습하지 않는다. Feature 순서가 번들과 다르면 오류, 전 Feature NULL 행은 점수화하지 않는다(0점 반환 없음).
- 출력 필드: `probability`(미보정), `risk_score`(= probability × 100), `predicted_label`(probability ≥ 0.155370, 분석용), `raw_score`, `shap_base_value`, `shap_<feature>` 10개, `model_version`.
- 결측은 JSON `null` 또는 CSV 빈 칸으로 전달하며 0으로 대체하지 않는다. 식별자·날짜·품질 상태·재무계정은 모델 입력이 아니다.
- 학습 범위는 기준연도 2020~2022(라벨 cutoff 2024-12-31), Test는 2024년이다. 2023년 기준연도는 학습·평가에 사용하지 않았다.
- 2024년 기준 공급사 1,900개 중 점수화 가능 기업은 875개이다(`reports/inference_scope/profile_status_2024.csv`: ASSESSABLE 875, NO_SNAPSHOT_POPULATION 971, FISCAL_UNKNOWN 43, NON_DECEMBER 10, ALL_FEATURES_NULL 1).
