# Chain-One-AI

> 우리WON 청년 IT 아카데미 프로젝트 **Chain-One**의 AI Repository입니다.

기업 간 계약 및 공급망 금융을 위한 재무위험 예측 시스템입니다. OpenDART 단일판매·공급계약체결 공시와 기업 재무제표를 활용하여 **차기 사업연도 재무위험 예측**, **LightGBM 기반 위험도 산출**, **SHAP 기반 XAI 설명**을 제공하는 것을 목표로 합니다.

현재는 CSV 기반 데이터 통합 및 모델 학습을 우선 개발하며, 이후 백엔드 발주 데이터 연동과 배치 추론으로 확장합니다.

> **위험도 해석 주의**: 예측 대상은 영업 및 유동성 위험의 대리 지표이며 실제 대출 연체·부도확률(PD)이 아닙니다. 위험도는 대출 심사 보조지표로 활용합니다.

---

## 핵심 설계 의도

- **모델: LightGBM** — 기업별 정형 데이터의 비선형 관계와 피처 간 상호작용을 학습하고, 결측값을 유지할 수 있는 이진분류 모델을 사용합니다.
- **XAI: SHAP** — 전체 모델의 주요 피처와 개별 기업의 위험 예측에 대한 피처별 기여도를 분석합니다. SHAP 기여도는 인과관계가 아닌 모델 판단의 설명입니다.
- **계약 버전 관리** — 최초공시와 정정공시를 동일 계약으로 연결하고 기준일까지 확인 가능한 최신 유효 버전을 사용합니다. 정정 이벤트 자체를 분석하는 피처는 개별 정정공시를 집계합니다.
- **시점 일관성** — 기준일 이후 공개된 계약·재무정보와 미래 정보에 의존한 기업명 및 계약 매핑을 학습 피처에 사용하지 않습니다.
- **학습·추론 일관성** — 동일한 피처 산식, 순서 및 결측 처리 정책을 재사용합니다. 신규 발주가 들어올 때마다 모델을 재학습하지 않습니다.
- **역할 분리** — 향후 백엔드가 과거 및 신규 발주 데이터를 제공하고 배치 실행 및 결과 저장을 담당하며, AI는 피처 계산·위험도 추론·설명을 담당하도록 설계합니다.

---

## 프로젝트 구조

```text
Chain-One-AI/
├── .github/                 # GitHub 설정 및 워크플로
├── config/                  # 데이터·학습 설정
├── data/                    # 로컬 데이터 (.gitignore 적용)
│   ├── raw/
│   │   ├── opendart/        # 자체 local data preprocessing 정제 CSV
│   │   └── financials/      # OpenDART 재무데이터
│   ├── interim/             # 통합 CSV
│   ├── features/            # 기업별 피처 스냅샷
│   └── processed/           # 타깃 및 학습 데이터
├── docs/                    # 아키텍처 및 데이터 명세
├── logs/                    # 실행 로그
├── models/                  # 학습 모델 및 산출물
├── notebooks/               # EDA 및 모델 실험
├── pipelines/               # 단계별 실행 흐름
├── reports/                 # 데이터 품질·모델 평가·SHAP 결과
├── src/
│   └── chainone/
│       ├── __init__.py
│       ├── api/             # API 연동 (추후 구현)
│       ├── collection/      # 재무데이터 수집
│       ├── database/        # DB 연동 (추후 구현)
│       ├── preprocessing/   # 데이터 통합 및 검증
│       ├── features/        # 피처 생성
│       ├── modeling/        # 모델 학습·평가
│       ├── targets/         # 타깃 생성 (추가 예정)
│       ├── explainability/  # SHAP 분석 (추가 예정)
│       ├── inference/       # 위험도 추론 (추가 예정)
│       └── utils/           # 공통 유틸리티
├── tests/                   # 테스트
├── .env.example
├── .gitignore
├── .python-version
├── pyproject.toml           # 패키지 및 의존성 관리
└── README.md
```

위 구조는 기존 Repository와 기능별 추가 예정 디렉터리를 함께 나타냅니다. `.venv/`, `.env`는 로컬 환경에서 관리합니다.

---

## 아키텍처 개요

### 모델 학습

```mermaid
flowchart TD
    A[OpenDART 정제 계약 CSV 23개] --> C[Data Integration & Validation]
    B[OpenDART 연간 재무제표] --> C
    C --> D[integrated_contracts.csv]
    C --> E[integrated_corrections.csv]
    C --> F[integrated_financials.csv]
    D --> G[Feature Engineering]
    E --> G
    F --> G
    F --> H[Target Engineering]
    G --> I[feature_snapshot.csv]
    H --> J[target_labels.csv]
    I --> K[training_dataset.csv]
    J --> K
    K --> L[Temporal Split & EDA]
    L --> M[LightGBM Training & Tuning]
    M --> N[Model Evaluation]
    N --> O[Model Artifacts]
    N --> P[SHAP Analysis]
```

### 위험도 추론 및 백엔드 연동 (설계)

```mermaid
flowchart LR
    A[과거 계약 + 신규 발주 + 정정·필요 재무정보] --> B[Feature Engineering]
    B --> C[Input Validation]
    C --> D[10개 Feature]
    E[학습된 LightGBM 모델] --> F[Prediction & SHAP]
    D --> F
    F --> G[위험 확률·점수·등급·위험 요인]
    H[Backend / MySQL] -. 향후 입력 제공 .-> A
    G -. 향후 결과 반환 .-> H
```

현재는 CSV 기반 학습과 추론 파이프라인을 개발합니다. API 엔드포인트, MySQL ERD, 배치 주기, 배포 환경은 후속 단계에서 확정합니다. 공급망 체인(NetworkX, BFS)은 추후 별도 구현 범위입니다.

---

## 데이터 구성

### 원천 데이터

자체 local data preprocessing에서 수집·파싱·정제한 OpenDART CSV를 활용합니다.

| 구분 | 규모 | 용도 |
|---|---:|---|
| Tables | 10개 | 공시·계약·정정·기업 및 고객 식별 |
| Mappings | 6개 | 기업명·계약 연결 매핑 |
| Quality | 7개 | 데이터 품질 및 예외 검증 |
| 공시 목록 | 65,753행 | 공시 식별 및 공개 시점 확인 |
| 계약 본문 | 65,747행 | 계약 규모 및 거래 특성 |
| 정정공시 | 29,508행 | 계약 변경 이력 |
| 연간 재무제표 | 수집 예정 | 매출액 및 타깃 생성 |

재무데이터는 공급사 기업코드 약 1,900개를 대상으로 2019~2025년 사업연도를 기본 수집 범위로 설정합니다. OFS(별도재무제표)를 우선하며 미존재 시 CFS(연결재무제표)를 사용합니다. 서로 다른 재무제표의 계정을 혼합하지 않습니다. 필수 재무계정은 매출액, 영업이익, 영업활동현금흐름, 유동자산, 유동부채 5개입니다.

### 데이터 산출물

| 파일 | 컬럼 수 | 저장 위치 | 데이터 단위 |
|---|---:|---|---|
| `integrated_contracts.csv` | 26 | `data/interim/` | 공시 버전 |
| `integrated_corrections.csv` | 11 | `data/interim/` | 정정공시 |
| `integrated_financials.csv` | 13 | `data/interim/` | 기업·사업연도·재무제표 버전 |
| `feature_snapshot.csv` | 14 | `data/features/` | 기업·기준일 |
| `target_labels.csv` | 14 | `data/processed/splits/{run}/` | 실행·기업·기준일 |
| `training_dataset.csv` | 16 | `data/processed/splits/{run}/` | 실행·기업·기준일 |

위 파일들은 설계된 산출물이며 실제 생성 및 품질검증은 이후 수행합니다. 재무데이터의 물리 자료형 및 계정 매핑은 수집 결과에 따라 검증합니다.

---

## 모델 및 Feature

학습 단위는 기업 × 기준연도이며, 모델 입력은 아래 10개 피처입니다. 기업코드·기업명·기준일 등 식별정보는 모델 입력에서 제외합니다.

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

장기계약 금액은 관측연도와 계약기간이 겹치는 일수에 비례해 배분합니다. X3의 분모는 기준일까지 공개된 최근 연간 매출액이며, 고객 집중도 및 최대 고객 비중은 식별·금액 배분이 가능한 고객의 연간 배분 계약금액으로 계산합니다. 이는 공시 계약 기반 추정치이며 실제 전체 매출 또는 거래처 집중도와 동일하지 않습니다.

### Target 정의

차기 사업연도(t+1)에 아래 조건 중 하나라도 충족하면 `target=1`로 분류합니다.

| 조건 | 판정 기준 |
|---|---|
| R1: 영업현금흐름 위험 | 영업이익 < 0 AND 영업활동현금흐름(OCF) < 0 |
| R2: 유동성 위험 | 영업활동현금흐름(OCF) < 0 AND 유동자산 < 유동부채 |

- `1`: R1 또는 R2 충족
- `0`: R1과 R2 모두 미충족
- `NULL`: 어느 조건도 충족이 확인되지 않고 최종 판정 불가

판정 불가 라벨은 최종 학습 데이터에서 제외합니다. R1과 R2는 각각 AND의 세 값 논리를 적용합니다. 하위 조건 중 하나가 확실히 거짓이면 해당 위험 조건은 미충족으로 판정합니다. R2는 OCF 적자 상태를 평가합니다.

Feature 기준연도는 2020~2024년, Target 사업연도는 2021~2025년입니다. 학습·검증·테스트는 시간 순서로 분리하며 학습 시점까지 공개된 라벨만 사용합니다. 클래스 가중치 및 SMOTE 적용 여부는 학습 데이터의 실제 클래스 분포 분석 후 결정합니다.

### 추론 결과 (예정)

| 결과 | 설명 |
|---|---|
| 위험 확률 | 정의된 재무위험 클래스(1)의 예측 확률 |
| 위험 점수·등급 | 위험 확률을 기반으로 변환할 심사 보조지표 (산식 및 경계 미확정) |
| SHAP 기여도 | 개별 피처의 위험 예측 기여도 |
| 주요 위험 요인 | SHAP 분석을 기반으로 선정한 주요 피처 |

Global SHAP으로 모델 전반의 중요도를, Local SHAP으로 기업별 위험 판단을 분석합니다. SHAP의 출력 척도 및 기준값은 설명 결과에 명시합니다.

---

## 환경 설정

### 사전 요구사항

- Python 3.11
- Git
- OpenDART API 키 (재무데이터 수집 시)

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
python -m pip install -e .
```

의존성은 `pyproject.toml`에서 관리합니다. 기능별 라이브러리는 해당 기능을 구현하면서 추가하며 별도의 `requirements.txt`를 사용하지 않습니다.

### 3. 환경변수 (`.env`)

프로젝트 루트에 `.env` 파일을 생성합니다. 수집용 환경변수 예시는 다음과 같습니다.

```dotenv
OPENDART_API_KEY=your_opendart_api_key
```

실제 환경변수 이름은 수집 모듈 및 `.env.example`과 일치시켜 관리합니다. API 키를 소스코드에 직접 작성하거나 Git에 커밋하지 않습니다.

### 4. 데이터 준비

자체 local data preprocessing에서 생성한 `tables/`, `mappings/`, `quality/` 폴더를 `data/raw/opendart/` 아래에 복사합니다. 원천 파일은 수정하지 않으며 원본 공시 ZIP·HTML은 별도로 보존합니다.

```text
data/raw/opendart/
├── tables/      # 10개 CSV
├── mappings/    # 6개 CSV
└── quality/     # 7개 CSV
```

### 5. 파이프라인 실행

프로젝트 루트에서 실행합니다. 재무데이터 수집은 `.env`의 `OPENDART_API_KEY`가 필요하며, 수집한 응답을 `data/raw/financials/`에 캐시하므로 중단 후 다시 실행하면 이어서 수집합니다.

```bash
# 재무데이터 수집 (smoke: 5개 기업·1개 연도, pilot: 50개 기업·7개 연도, full: 전체 공급사)
python pipelines/collect_financials.py --mode smoke

# 계약 데이터 통합
python pipelines/data_pipeline.py --stage contracts

# 정정공시 통합 (계약 통합 CSV가 먼저 필요)
python pipelines/data_pipeline.py --stage corrections

# LightGBM 학습·튜닝·평가·SHAP·모델 번들 (training 단계 산출물 필요, 설정 config/model.yaml)
python pipelines/model_pipeline.py
```

| 단계 | 출력 |
|---|---|
| 재무데이터 수집 | `data/raw/financials/{corp_code}/{bsns_year}/11011_{fs_div}.json`, `reports/financial_collection/{mode}_*.csv` |
| 계약 데이터 통합 | `data/interim/integrated_contracts.csv`, `reports/contract_integration/*.csv`, `reports/integration_quality.csv` |
| 정정공시 통합 | `data/interim/integrated_corrections.csv`, `reports/correction_amount_audit.csv`, `reports/correction_integration/*.csv`, `reports/integration_quality.csv` |

`--refresh`는 캐시를 무시하고 전체를 다시 요청하므로 full 모드에서는 API 일일 한도에 유의합니다. 정정공시·재무 통합, 학습 및 추론 실행 명령은 각 파이프라인 구현 및 검증 이후 추가합니다.

---

## 모델 파일 관리

학습된 모델 및 모델 관련 설정은 `models/`에 저장하며 실제 데이터와 모델 바이너리는 Git에 포함하지 않습니다.

- 모델 버전별로 학습 설정, 피처 순서, 평가 지표, 데이터 버전 및 적용한 임계값을 관리합니다.
- 모델 번들은 `models/{version}/`(LightGBM native 모델, 파라미터·Feature 스키마·임계값·메타데이터·환경 JSON, 예측 예제, 사용 가이드)에 저장합니다.
- 직렬화된 모델은 신뢰할 수 있는 출처에서만 로드하고 `model_metadata.json`의 SHA-256으로 무결성을 검증합니다.
- 공개 모델 다운로드 링크는 없으며 확률은 미보정 재무위험 대리 확률입니다(실제 부도확률 아님).

---

## 기술 스택

| 영역 | 기술 |
|---|---|
| Language | Python 3.11 |
| Packaging | Hatchling, pyproject.toml |
| Data Collection | OpenDART API, HTTPX (후보) |
| Data Processing | pandas, NumPy |
| ML / XAI | LightGBM, SHAP, scikit-learn |
| Hyperparameter Tuning | Optuna (후보) |
| Visualization | Matplotlib, Seaborn (후보 포함) |
| Configuration | PyYAML |
| Testing / Lint | pytest, Ruff |
| Storage | CSV, JSON |
| Version Control | Git, GitHub |
| Backend Integration | MySQL, API, 백엔드 배치 (추후 구현) |

위 기술은 개발 설계 기준이며 모든 라이브러리가 현재 설치되었거나 구현 완료되었다는 의미는 아닙니다.

---

## 상세 문서

| 문서 | 설명 |
|---|---|
| [Architecture](docs/architecture.md) | 전체 시스템 및 학습·추론 아키텍처 |
| [Data Inventory](docs/data_inventory.md) | 원천 데이터 및 산출물 목록 |
| [Data Dictionary](docs/data_dictionary.md) | 컬럼·자료형·결측값 명세 |
| [Data Mapping](docs/data_mapping.md) | 원천 컬럼 매핑 및 JOIN 정책 |
| [Feature Specification](docs/feature_spec.md) | 10개 피처 산식 및 집계 정책 |
| [Target Specification](docs/target_spec.md) | 재무위험 판정 및 라벨 생성 정책 |

---

## 개발 현황

| 단계 | 상태 |
|---|---|
| Repository 초기 설정 | 완료 |
| 아키텍처·데이터·Feature·Target 명세 | 작성 완료, 전체 정합성 검토 예정 |
| 재무데이터 수집 및 계정 검증 | Issue #5 완료: 전체 13,300개 조합 수집(재무제표 확보 9,618건). 계정 매핑 보완 및 Target 분포는 재무 통합 단계에서 재검증 ([파일럿 결과](docs/data_inventory.md#8-수집-및-개발-단계별-산출물)) |
| 데이터 통합 및 품질검증 | 계약 데이터 통합 완료(Issue #7, 65,747행 × 26열). 정정공시 통합 구현(Issue #9, 29,508행 × 11열, 검증된 정정금액 4,546건). 재무 통합 및 품질검증 예정 |
| Feature·Target 및 학습 데이터 생성 | 예정 |
| LightGBM 학습·평가 및 SHAP 분석 | 예정 |
| CSV 기반 추론 파이프라인 | 예정 |
| 백엔드·MySQL·API·배치 및 배포 | 추후 구현 |
| 공급망 체인 탐색 | 추후 구현 |

재무계정 확보율, 과거 시점 재현 가능성, 비12월 결산법인 처리, 일부 피처의 세부 집계 기준은 구현 과정에서 검증합니다. CI/CD 및 운영 배포 절차도 해당 구현 이후 문서화합니다.
