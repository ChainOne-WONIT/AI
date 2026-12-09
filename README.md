# Chain-One-AI

> 우리WON 청년 IT 아카데미 프로젝트 **Chain-One**의 AI Repository입니다.

OpenDART 단일판매·공급계약체결 공시와 공급사 재무제표로 **차기 사업연도 재무위험**을 예측하는 AI 모듈입니다. 계약·고객·정정 기반 Feature 10개(X1~X10)를 만들고, **LightGBM** 이진분류 모델로 위험 확률을 산출하며, **SHAP**으로 Feature별 기여도를 설명합니다.

> **위험도 해석 주의**: 예측 대상은 영업현금흐름·유동성 위험의 대리 지표(Proxy Target)이며 실제 대출 연체·부도확률(PD)이 아닙니다. 확률은 보정하지 않았고 위험 등급은 제공하지 않습니다. 모델은 연구·파일럿용이며 대출 승인·한도·금리 판단 기준으로 사용할 수 없습니다.

---

## 핵심 설계

- **모델: LightGBM** — 결측값을 대체하지 않고 LightGBM 네이티브 결측 처리를 사용하는 이진분류 모델입니다.
- **XAI: SHAP** — Tree SHAP(log-odds 기준)으로 Global 중요도와 기업별 Local 기여도를 계산합니다. 기여도는 모델 판단의 설명이며 인과관계가 아닙니다.
- **계약 버전 관리** — 최초공시와 정정공시를 같은 계약으로 연결하고 기준일까지 공개된 최신 유효 버전만 사용합니다. 정정 Feature(X9·X10)는 개별 정정공시를 집계합니다.
- **시점 일관성** — 기준일 이후 공개된 계약·정정·재무정보와 미래 근거에 의존한 고객 매핑을 Feature에 사용하지 않습니다. 라벨은 학습 cutoff까지 공개된 재무제표로만 만듭니다.
- **학습·추론 일관성** — 추론은 학습과 같은 Feature 계산 함수(`chainone.features`)와 같은 모델 번들을 사용하며, 입력마다 재학습하지 않습니다.
- **NULL과 0 구분** — 관측 불가(NULL)와 실제 0을 구분해 저장하고, 0이나 평균으로 대체하지 않습니다.

---

## 프로젝트 구조

```text
Chain-One-AI/
├── .github/                 # GitHub 설정
├── config/
│   ├── data.yaml            # 통합·시점 적격성·Feature·Target·분할 설정
│   ├── financials.yaml      # OpenDART 수집(재무·기업개황·정기공시·XBRL) 설정
│   └── model.yaml           # LightGBM 학습·튜닝·평가 설정
├── data/                    # 로컬 데이터 (.gitignore 적용)
│   ├── raw/
│   │   ├── opendart/        # 정제 CSV 23개 + 기업개황·정기공시·XBRL 원천
│   │   └── financials/      # OpenDART 재무제표 원천 JSON
│   ├── interim/             # 통합 CSV, 복원 재무 버전
│   ├── features/            # feature_snapshot.csv
│   └── processed/splits/    # 실행별 target_labels.csv, training_dataset.csv
├── docs/                    # 아키텍처 및 데이터·Feature·Target 명세
├── models/                  # 모델 번들 (.gitignore 적용)
├── pipelines/               # 실행 진입점
├── reports/                 # 수집·통합·적격성·Feature·Target·모델 평가·SHAP 보고서 (.gitignore 적용)
├── src/chainone/
│   ├── api/                 # 원천 데이터 JSON 어댑터 및 추론
│   ├── collection/          # OpenDART 수집
│   ├── preprocessing/       # 데이터 통합·검증·재무 버전 복원
│   ├── features/            # 시점 검증·적격성·X1~X10 생성
│   ├── targets/             # Target 라벨 생성
│   ├── modeling/            # 학습 데이터·EDA·학습·평가·예측·번들
│   ├── explainability/      # SHAP 분석
│   ├── database/            # (빈 패키지)
│   └── utils/               # (빈 패키지)
├── tests/                   # pytest
├── .env.example
├── .python-version
└── pyproject.toml
```

---

## 아키텍처

### 학습

```mermaid
flowchart TD
    A[OpenDART 정제 계약 CSV 23개] --> C[데이터 통합·검증]
    B[OpenDART 재무제표·기업개황·정기공시·XBRL] --> C
    C --> D[integrated_contracts.csv]
    C --> E[integrated_corrections.csv]
    C --> F[integrated_financials.csv · restored_financial_versions.csv]
    D --> G[시점 검증·학습 적격성]
    E --> G
    F --> G
    G --> H[feature_snapshot.csv]
    G --> I[target_labels.csv]
    H --> J[training_dataset.csv · 실행별 분할]
    I --> J
    J --> K[LightGBM 학습·튜닝·평가]
    K --> L[모델 번들 fin_risk_lgbm_v1.0.0]
    K --> M[SHAP 분석]
```

### 추론

```mermaid
flowchart LR
    A[원천 데이터 JSON · Local AI DB 테이블 7개 행] --> B[source_adapter · 원천 표 9개]
    B --> C[compute_features · X1~X10]
    C --> D[score · 모델 번들]
    D --> E[위험 확률·위험 점수·분석용 판정·SHAP 기여도]
```

추론 모듈은 `chainone.api.inference`입니다. 추론 API 서버, DB 적재, 배치 실행은 이 Repository에 포함되어 있지 않습니다.

---

## 데이터

### 원천 데이터

| 구분 | 규모 | 용도 |
|---|---:|---|
| 정제 CSV — Tables / Mappings / Quality | 10개 / 6개 / 7개 | 공시·계약·정정·고객 식별, 매핑, 품질 검증 |
| 공시 목록 | 65,753행 | 공시 식별 및 공개일 |
| 계약 본문 | 65,747행 | 계약 규모 및 거래 특성 |
| 정정공시 | 29,508행 | 계약 변경 이력 |
| 재무제표(OpenDART `fnlttSinglAcntAll`) | 공급사 1,900개 × 2019~2025년 = 13,300개 조합, 확보 9,618건 | X3 분모, Target |
| 기업개황(`company.json`) | 1,900개 기업 | 현재 결산월 |
| 정기공시 목록(`list.json`) | 1,900개 기업, 51,104건 | 재무 공개일·버전·사업연도별 결산월 |
| 재무 XBRL(`fnlttXbrl`) | 365건 요청, 358건 수집 | 과거 재무 버전 복원 |

재무제표는 OFS(별도)를 우선하고 OFS가 없을 때만 CFS(연결)를 사용하며 두 재무제표의 계정을 섞지 않습니다. 필수 재무계정은 매출액, 영업이익, 영업활동현금흐름, 유동자산, 유동부채 5개입니다.

### 데이터 산출물

| 파일 | 행 × 열 | 저장 위치 | 데이터 단위 |
|---|---:|---|---|
| `integrated_contracts.csv` | 65,747 × 26 | `data/interim/` | 공시 버전 |
| `integrated_corrections.csv` | 29,508 × 11 | `data/interim/` | 정정공시 |
| `integrated_financials.csv` | 9,618 × 13 | `data/interim/` | 기업·사업연도·재무제표 버전 |
| `restored_financial_versions.csv` | 366 × 17 | `data/interim/` | XBRL 복원 재무 버전 |
| `feature_snapshot.csv` | 4,105 × 14 | `data/features/` | 기업·기준일 |
| `target_labels.csv` | 실행별 × 14 | `data/processed/splits/{run}/` | 실행·기업·기준일 |
| `training_dataset.csv` | 실행별 × 16 | `data/processed/splits/{run}/` | 실행·기업·기준일 |

정정공시 중 정정 전·후 계약 총액이 모두 검증된 공시는 4,546건입니다.

---

## Feature 및 Target

![Feature·Target 설계](docs/images/feature_target.png)

학습 단위는 기업 × 기준연도이며 기준일은 기준연도 12월 31일입니다. 모델 입력은 아래 10개 Feature이고 식별정보는 입력에서 제외합니다.

| No. | Feature | 설명 | 기간 |
|---|---|---|---|
| X1 | `max_contract_ratio_3y` | 최대 매출대비 계약 비율 | 최근 3년 |
| X2 | `contract_ratio_over_100_count` | 매출대비 100% 이상 계약 건수 | 최근 3년 |
| X3 | `annual_revenue_contribution` | 연간 계약 매출 기여도 추정 | 최근 1년 |
| X4 | `customer_concentration_hhi` | 고객 집중도(HHI) | 최근 1년 |
| X5 | `top_customer_ratio` | 최대 고객사 비중 | 최근 1년 |
| X6 | `customer_count` | 고유 고객사 수 | 최근 1년 |
| X7 | `concentration_change_3y` | 현재 HHI − 3년 전 HHI | 3년 전 대비 |
| X8 | `new_customer_ratio` | 직전 3년간 관측되지 않은 고객 비중 | 최근 1년 |
| X9 | `major_contract_correction_count` | 50% 이상 증액·감액 정정 건수 | 최근 3년 |
| X10 | `max_contract_amount_change_rate` | 절대 변경률이 가장 큰 정정의 부호 있는 변경률 | 최근 3년 |

장기계약 금액은 해당 연도와 계약기간이 겹치는 일수에 비례해 배분합니다. X3의 분모는 기준일까지 공개된 최근 사업연도(최대 2년 전)의 OFS 우선 재무 매출액입니다. 고객 피처는 식별·금액 귀속이 가능한 단일 고객의 계약만 집계합니다. 모든 값은 공시 계약 기반 추정치이며 실제 전체 매출·거래처 집중도와 같지 않습니다.

### Target 정의

차기 사업연도(t+1)에 아래 조건 중 하나라도 충족하면 `target=1`입니다.

| 조건 | 판정 기준 |
|---|---|
| R1: 영업현금흐름 위험 | 영업이익 < 0 AND 영업활동현금흐름(OCF) < 0 |
| R2: 유동성 위험 | OCF < 0 AND 유동자산 < 유동부채 |

R1·R2와 Target은 세 값 논리(1/0/NULL)로 판정하고, 판정 불가(NULL) 라벨은 학습 데이터에서 제외합니다. 학습 모집단은 사업연도별 결산월이 12월로 확인된 기업입니다.

### 시계열 분할

![시계열 분할](docs/images/temporal_split.png)

| 실행 | Fold | 역할 | Feature 기준연도 | 라벨 cutoff | 학습 행 수 | 양성 비율 |
|---|---|---|---|---|---:|---:|
| `val_train` | DEV_2022 | train | 2020 | 2022-12-31 | 716 | 26.5% |
| `validation` | DEV_2022 | validation | 2022 | 2024-12-31 | 808 | 29.3% |
| `final_train` | FINAL_2024 | train | 2020~2022 | 2024-12-31 | 2,279 | 27.9% |
| `test` | FINAL_2024 | test | 2024 | 2026-12-06(동결일) | 848 | 30.3% |

2023년 기준연도는 학습·튜닝에 사용하지 않습니다. Test는 설정 선택·임계값·전처리에 사용하지 않고 최종 평가에만 사용했습니다.

---

## 모델 결과 (`fin_risk_lgbm_v1.0.0`)

![SHAP 해석·추론](docs/images/shap_inference.png)

- 개발 fold(DEV_2022)에서 클래스 가중치(none/balanced)와 30회 seeded random search를 비교해 Validation AP 최대 설정을 선택했습니다: 클래스 가중치 없음, `learning_rate` 0.04282, `num_leaves` 16, `max_depth` 4, `min_child_samples` 25, 124 iterations.
- 최종 모델은 `final_train`으로 재학습했습니다(seed 42, deterministic).

| 표본 | n | 양성률 | ROC-AUC | AP | Brier |
|---|---:|---:|---:|---:|---:|
| Validation (개발 모델) | 808 | 0.293 | 0.586 | 0.396 | 0.204 |
| Test (최종 모델) | 848 | 0.303 | 0.634 | 0.437 | 0.201 |

- Test 기업 단위 bootstrap 1,000회 95% 구간: ROC-AUC 0.593~0.673, AP 0.380~0.494.
- 개발 진단에서 L2 Logistic(Validation ROC-AUC 0.558) 대비 우위는 통계적으로 불확실하며, Train–Validation ROC-AUC 차이는 0.214입니다.
- Global SHAP(평균 |SHAP|) 상위 Feature: X1 `max_contract_ratio_3y`, X10 `max_contract_amount_change_rate`, X7 `concentration_change_3y`, X3 `annual_revenue_contribution`.

### 추론 출력

| 필드 | 정의 |
|---|---|
| `probability` | 미보정 모델 확률 = sigmoid(raw_score) |
| `risk_score` | probability × 100 (미보정) |
| `predicted_label` | probability ≥ 0.155370 (Validation F1 최대 분석용 임계값, 대출 기준 아님) |
| `raw_score`, `shap_base_value` | log-odds, Tree SHAP 기준값 |
| `shap_<feature>` | Feature별 log-odds 기여도 |
| `model_version` | `fin_risk_lgbm_v1.0.0` |

전 Feature가 NULL인 행은 점수화하지 않습니다. 위험 등급(`grade_policy`)은 없습니다.

---

## 환경 설정

### 사전 요구사항

- Python 3.11
- Git
- OpenDART API 키 (수집 파이프라인 실행 시)

### 1. 클론 및 가상환경

```bash
git clone https://github.com/ChainOne-WONIT/AI.git
cd AI
```

Windows PowerShell:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

macOS / Linux:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
```

### 2. 패키지 설치

```bash
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

의존성은 `pyproject.toml`에서 관리합니다. 별도의 `requirements.txt`는 사용하지 않습니다.

### 3. 환경변수 (`.env`)

`.env.example`을 참고해 프로젝트 루트에 `.env`를 만듭니다. API 키는 Git에 커밋하지 않습니다.

```dotenv
OPENDART_API_KEY=your_opendart_api_key
```

### 4. 데이터 준비

자체 local data preprocessing에서 생성한 `tables/`, `mappings/`, `quality/` 폴더를 `data/raw/opendart/` 아래에 복사합니다. 원천 파일은 수정하지 않습니다.

```text
data/raw/opendart/
├── tables/      # 10개 CSV
├── mappings/    # 6개 CSV
└── quality/     # 7개 CSV
```

### 5. 파이프라인 실행

프로젝트 루트에서 아래 순서로 실행합니다. 수집 단계는 `.env`의 `OPENDART_API_KEY`가 필요하며 응답을 캐시하므로 중단 후 다시 실행하면 이어서 수집합니다. `--refresh`는 캐시를 무시합니다.

```bash
# 1) OpenDART 수집 (smoke/pilot/full)
python pipelines/collect_financials.py --mode full
python pipelines/collect_company.py --mode full --confirm-full
python pipelines/collect_periodic_filings.py --mode full --confirm-full
python pipelines/restore_financials_xbrl.py --mode full --confirm-full

# 2) 데이터 통합 → 시점 적격성 → Feature → Target·학습 데이터
python pipelines/data_pipeline.py --stage contracts
python pipelines/data_pipeline.py --stage corrections
python pipelines/data_pipeline.py --stage financials
python pipelines/data_pipeline.py --stage eligibility
python pipelines/data_pipeline.py --stage features
python pipelines/data_pipeline.py --stage training

# 3) LightGBM 학습·튜닝·평가·SHAP·모델 번들 (설정 config/model.yaml)
python pipelines/model_pipeline.py

# 4) 개발 fold 성능 진단 (기준선·Feature 그룹 제거 실험)
python pipelines/model_diagnostics.py
```

| 단계 | 주요 출력 |
|---|---|
| 재무 수집 | `data/raw/financials/{corp_code}/{bsns_year}/11011_{fs_div}.json`, `reports/financial_collection/` |
| 기업개황·정기공시·XBRL | `data/raw/opendart/{company,periodic_filings,xbrl}/`, `reports/{company_collection,periodic_filings,xbrl_restoration}/`, `data/interim/restored_financial_versions.csv` |
| `contracts` / `corrections` / `financials` | `data/interim/integrated_*.csv`, `reports/integration_quality.csv` 외 단계별 보고서 |
| `eligibility` | `reports/eligibility/` |
| `features` | `data/features/feature_snapshot.csv`, `reports/feature_quality.csv`, `reports/features/` |
| `training` | `data/processed/splits/{run}/`, `reports/split_manifest.csv`, `reports/targets/`, `reports/eda/` |
| `model_pipeline.py` | `models/fin_risk_lgbm_v1.0.0/`, `reports/evaluation_metrics.json`, `reports/model_comparison.csv`, `reports/test_predictions.csv`, `reports/shap_importance.csv`, `reports/modeling/` |

### 6. 추론

```python
from chainone.api.inference import run

result = run(payload)  # payload: {"request": {"corp_code": "...", "as_of_date": "YYYY-12-31"}, "ai_company_profile": [...], ...}
```

입력 JSON 형식은 `src/chainone/api/source_adapter.py`의 모듈 설명을 따릅니다. 연말 기준일만 지원하며, `as_of_date`가 없으면 `config/data.yaml`의 기준연도 전체(2020~2024)를 계산합니다.

### 7. 테스트

```bash
python -m pytest
python -m ruff check .
```

---

## 모델 파일 관리

`models/`와 실제 데이터는 Git에 포함하지 않습니다. 모델 번들 `models/fin_risk_lgbm_v1.0.0/`의 구성은 다음과 같습니다.

| 파일 | 내용 |
|---|---|
| `lightgbm_model.txt` | LightGBM native Booster |
| `best_params.json` | 학습 파라미터 및 탐색 설정 |
| `feature_schema.json` | X1~X10 이름·순서·자료형 |
| `thresholds.json` | 분석용 임계값, 위험 점수 정의(`grade_policy` = null) |
| `model_metadata.json` | 버전, seed, 기간, 데이터·설정·모델 SHA-256, Git 정보 |
| `environment.json` | Python·라이브러리 버전 |
| `evaluation_metrics.json` | Train/Validation/Test 지표 |
| `artifact_manifest.json` | 번들·보고서 SHA-256 |
| `predict_example.py`, `README.md` | 로드·예측 예제, 사용 가이드 |

`chainone.modeling.predict.load_bundle`은 로드 시 모델 파일의 SHA-256을 `model_metadata.json`과 대조합니다. 신뢰할 수 있는 출처의 번들만 로드합니다.

---

## 기술 스택

| 영역 | 기술 |
|---|---|
| Language | Python 3.11 |
| Packaging | Hatchling, pyproject.toml |
| Data Collection | OpenDART API, HTTPX, python-dotenv |
| Data Processing | pandas, NumPy |
| ML | LightGBM 4.7, scikit-learn 1.9 |
| XAI | SHAP 0.51 |
| Visualization | Matplotlib |
| Configuration | PyYAML |
| Testing / Lint | pytest, Ruff |
| Storage | CSV, JSON |

---

## 상세 문서

| 문서 | 설명 |
|---|---|
| [Architecture](docs/architecture.md) | 시스템·학습·추론 구조, 평가 정책, 모델 번들 |
| [Data Inventory](docs/data_inventory.md) | 원천 데이터, 수집 결과, 산출물 목록 |
| [Data Dictionary](docs/data_dictionary.md) | 핵심 CSV 및 보고서 스키마 |
| [Data Mapping](docs/data_mapping.md) | 원천 매핑, JOIN, 수집·복원·시점 검증 규칙 |
| [Feature Specification](docs/feature_spec.md) | X1~X10 산식 및 NULL·커버리지 정책 |
| [Target Specification](docs/target_spec.md) | 재무위험 판정, 라벨 시점, 시계열 분할 |

---

## 개발 현황

| 단계 | 결과 |
|---|---|
| Repository 초기 설정 | 완료(#1) |
| 아키텍처·데이터·Feature·Target 명세 | 완료(#3), 설계 기준선 v1.0(#11) |
| 재무데이터 수집 | 완료(#5): 13,300개 조합 수집, 재무제표 확보 9,618건 |
| 계약·정정·재무 통합 | 완료: 계약 65,747행(#7), 정정 29,508행(#9), 재무 9,618행(#11) |
| 기업개황·정기공시 수집, XBRL 복원, 시점 적격성 검증 | 완료(#13) |
| X1~X10 Feature 스냅샷 | 완료(#15): 4,105행 |
| Target 생성 및 시계열 분할 | 완료(#17) |
| LightGBM 학습·평가 및 SHAP 분석 | 완료(#19): `fin_risk_lgbm_v1.0.0` |
| 원천 데이터 어댑터 및 추론 모듈 | 완료(#21): `chainone.api.inference` |
| 테스트 | pytest 346개 통과, Ruff 통과 |

추론 API 서버, DB 적재, 배치 실행, CI/CD, 공급망 체인 탐색은 이 Repository에 구현되어 있지 않습니다.
