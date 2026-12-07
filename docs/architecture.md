# Chain-One AI Architecture

> 설계 기준선 v1.0 | 2026-12-07 | 구현 목표 및 검증 계약. 실측 완료 여부는 실행 보고서로 관리한다. 미확정 외부 의존성과 검증 실패는 차단 조건으로 취급한다. 산식·핵심 스키마는 원본 유지; 새 운영 기본안/enum은 사용자 승인 후 고정한다. 상세 실행 계약이 기존의 일반 설명보다 우선하며 API wire 규격(docs/api)은 AI 모델링 개발 완료 후 작성하며, 작성 전까지 API 관련 서술은 논리 계약이다.


## 1. Project Overview

Chain-One AI는 OpenDART의 단일판매·공급계약체결 공시 및 기업 재무데이터를 활용하여 기업의 미래 재무위험을 예측하는 AI 시스템이다. 계약 규모, 고객사 집중도, 계약금액 정정 이력을 피처로 활용하고 LightGBM으로 위험 발생 확률을 산출하며, SHAP으로 주요 위험 요인을 설명한다.

| 항목 | 설계 내용 |
|---|---|
| 모델 | LightGBM Classifier |
| 학습 방식 | 지도학습, 이진분류 |
| Feature | 계약 3개, 고객 5개, 정정 2개 |
| Target | 차기 사업연도 재무위험 여부 |
| 학습 단위 | 기업 × 기준연도 |
| 설명 가능성 | SHAP |
| 출력 | 위험 확률, 위험 점수, 위험 등급, 주요 위험 요인 |

모델의 예측 대상은 실제 대출 부도 여부가 아닌 정의된 재무위험 발생 여부이며, 대출 심사의 보조 위험지표로 활용한다. 세부 피처 산식과 타깃 판정 조건은 별도 명세에서 확정한다.

## 2. Project Scope

| 현재 구현 범위 | 추후 구현 범위 |
|---|---|
| OpenDART 정제 데이터 활용 및 재무데이터 수집 | Local AI Database 적재·갱신 |
| Data Integration & Validation | AI Server 연동(인프라팀) 및 Model Input/Output 인터페이스 |
| Feature & Target Engineering | 신규 발주 데이터의 Local AI Database 동기화 |
| Training Dataset 생성 | 기업 간 공급망 체인 |
| LightGBM 학습 및 평가 | NetworkX 및 BFS 탐색 |
| SHAP 분석 및 Inference Pipeline | 기업 연결 네트워크 |

## 3. System Architecture

```mermaid
flowchart TD
    A[기존 data_preprocessing 정제 CSV] --> C["data/raw/opendart/"]
    B[OpenDART 재무제표 API] --> D["data/raw/financials/"]
    C --> E[Data Integration & Validation]
    D --> E
    E --> F[integrated_contracts.csv · 26 columns]
    E --> G[integrated_corrections.csv · 11 columns]
    E --> H[integrated_financials.csv · 13 columns]
    F --> I[Feature Engineering]
    G --> I
    H --> I
    H --> J[Target Engineering]
    I --> K[feature_snapshot.csv]
    J --> L[target_labels.csv]
    K --> M[training_dataset.csv]
    L --> M
    M --> N[Temporal Split & EDA]
    N --> O[LightGBM Training & Tuning]
    O --> P[Model Evaluation]
    P --> U[Model Artifacts]
    P --> R[SHAP Analysis]
    U --> Q[Risk Inference · 예정]
    Q --> S[위험 확률·점수·등급·위험 요인 · 예정]
    R --> T[Global / Local SHAP 결과 · 예정]
```

## 4. Data Architecture

기존 `data_preprocessing/data/final/`의 정제 CSV 23개(tables 10개, mappings 6개, quality 7개)를 AI Repository의 입력 데이터로 복사한다. 원본 ZIP 및 HTML은 기존 프로젝트에 보존한다.

| 데이터 구분 | 저장 위치 | 역할 |
|---|---|---|
| Raw Data | `data/raw/` | AI 가공 이전 입력 데이터 |
| Integrated Data | `data/interim/` | JOIN 및 통합 완료 데이터 |
| Feature Data | `data/features/` | 기업별·기준일별 피처 |
| Target / Training Data | `data/processed/splits/{run}/` | 실행(label_cutoff)별 재무위험 라벨 및 학습 데이터 |
| Split Manifest | `reports/split_manifest.csv` | 실행별 fold·학습·검증·테스트 역할 |
| Model Artifacts | `models/` | 학습된 모델 및 설정 |
| Reports | `reports/` | 품질검증·평가·SHAP 결과 |

### 핵심 CSV 산출물

| 파일명 | 컬럼 수 | 데이터 단위 | 상태 |
|---|---:|---|---|
| `integrated_contracts.csv` | 26 | 공시 버전별 | 컬럼 설계 확정 |
| `integrated_corrections.csv` | 11 | 정정공시별 | 컬럼 설계 확정 |
| `integrated_financials.csv` | 13 | 기업·사업연도·재무제표 버전별 | 컬럼 설계 확정 |
| `feature_snapshot.csv` | 14 | 기업·기준일별 | 컬럼 설계 확정 |
| `target_labels.csv` | 14 | 기업·기준일별 | 컬럼 설계 확정 |
| `training_dataset.csv` | 16 | 기업·기준일별 | 컬럼 설계 확정 |

계약·정정 통합 산출물은 이전 실행 보고 기준 생성 완료(65,747×26 및 29,508×11)이다. 재무 이후 산출물은 구현 목표이며 이 문서 검토에서 실물 재검증하지 않았다. 재무데이터의 물리 자료형 및 계정 매핑은 수집 결과에 따라 검증한다. 추론 결과의 저장 형식과 파일명은 추론 파이프라인 구현 단계에서 확정한다. 계약 통합에서는 최초공시 미연결 행의 식별 정책, 정정 통합에서는 계약 총액 정정항목 선정과 행 중복 방지를 구현 시 검증한다.

## 5. Training Pipeline

```mermaid
flowchart TD
    A[Data Integration] --> B[Data Validation]
    B --> C[Feature Engineering]
    B --> D[Target Engineering]
    C --> E[Dataset Building]
    D --> E
    E --> F[Temporal Split]
    F --> G[EDA & Preprocessing]
    G --> H[LightGBM Training & Tuning]
    H --> I[Model Evaluation]
    I --> K[Model Serialization]
    I --> J[SHAP Analysis]
```

- Data Integration: 계약·정정·재무 데이터 통합
- Data Validation: 결측·중복·연결·자료형 및 시점 검증
- Feature Engineering: 기업별 10개 위험 피처 생성
- Target Engineering: 차기 사업연도 재무위험 라벨 생성
- Dataset Building: 기업코드와 기준일을 기준으로 피처와 라벨 결합
- Temporal Split: 시간 기반 Train / Validation / Test 분리 및 라벨 관측 기간 검증
- EDA & Preprocessing: 개발 데이터 분포, 결측치, 이상치 및 불균형 분석
- LightGBM Training & Tuning: 모델 학습 및 하이퍼파라미터 최적화
- Model Evaluation: PR-AUC, ROC-AUC, Recall, Precision 및 확률 보정 검증
- SHAP Analysis: Global / Local 위험 요인 분석
- Model Serialization: 모델, 피처 스키마, 설정, 임계값 및 필요한 전처리 산출물 저장

## 6. Inference Pipeline

```mermaid
flowchart TD
    A["Model Input JSON · AI Server가 Local AI DB에서 조회한 계약 버전·정정·재무 이력"] --> B[Input Validation]
    B --> C[Feature Engineering]
    C --> D[Feature Vector Validation · 1 x 10]
    E["학습된 LightGBM 모델 · models/"] --> F[Prediction & SHAP]
    D --> F
    F --> G[위험 확률 · 점수 · 등급 · 주요 위험 요인]
```

추론 단계에서는 저장된 모델을 불러오며 신규 입력마다 재학습하지 않는다. 학습과 동일한 피처 생성 및 전처리 로직을 적용하고, 피처 순서·자료형·결측값을 검증한다. 현재는 CSV 기반으로 구현한다. 서비스 연동 시에는 AI Server가 Local AI Database에서 기업별 원천 이력을 조회해 Model Input JSON으로 전달하고, AI Modeling Module이 이 파이프라인으로 Model Output JSON을 반환한다(§12). API·내부 인터페이스 명세는 모델링 개발 완료 후 작성한다. 연말 기준일만 지원하며 신규 발주 즉시 추론은 지원하지 않는다.

## 7. Technology Stack

| 분류 | 기술 | 활용 목적 |
|---|---|---|
| Language | Python 3.11 | AI 시스템 개발 |
| Packaging | Hatchling | Python 패키지 빌드 |
| Dependency Management | pyproject.toml | 의존성 관리 |
| Data Collection | OpenDART API, HTTPX | 재무데이터 수집 |
| Data Processing | Pandas, NumPy | 데이터 통합 및 피처 계산 |
| Machine Learning | LightGBM | 위험도 예측 |
| Model Evaluation | Scikit-learn | 평가 및 데이터 분할 |
| Hyperparameter Tuning | Optuna (후보) | 파라미터 최적화 |
| Explainability | SHAP | 모델 결과 설명 |
| Visualization | Matplotlib, Seaborn (후보) | EDA 및 결과 시각화 |
| Configuration | PyYAML | 설정 관리 |
| Serialization | LightGBM native format, Joblib(필요 시 보정기) | 모델 저장 |
| Testing | Pytest | 테스트 |
| Code Quality | Ruff | 코드 품질 관리 |
| Version Control | Git, GitHub | 형상 및 협업 관리 |
| Storage | CSV, JSON | 데이터 및 결과 저장 |

기능별 구현 시 필요한 라이브러리를 `pyproject.toml`에 추가한다. HTTPX는 기존 수집 코드에서 사용한다. Optuna·Seaborn은 선택적 도구이며 도입 여부와 버전을 pyproject.toml에 기록한다.

## 8. Repository Structure

```text
Chain-One-AI/
├── .github/
├── .venv/
├── config/
├── data/
│   ├── raw/
│   │   ├── opendart/
│   │   └── financials/
│   ├── interim/
│   ├── processed/
│   └── features/
├── docs/
├── logs/
├── models/
├── notebooks/
├── pipelines/
├── reports/
├── src/
│   └── chainone/
│       ├── __init__.py
│       ├── api/
│       ├── collection/
│       ├── database/
│       ├── features/
│       ├── modeling/
│       ├── preprocessing/
│       ├── targets/           # 신규 예정
│       ├── explainability/    # 신규 예정
│       ├── inference/         # 신규 예정
│       └── utils/
├── tests/
├── .env
├── .env.example
├── .gitignore
├── .python-version
├── pyproject.toml
└── README.md
```

| 신규 패키지 | 역할 |
|---|---|
| `targets/` | 재무위험 조건 및 Target 생성 |
| `explainability/` | SHAP 기반 모델 설명 |
| `inference/` | 저장된 모델을 활용한 위험도 추론 |

기존 구조를 유지하고 필요한 패키지를 기능 구현 단계에서 추가한다. `api/`, `database/`는 추후 구현을 위해 유지한다. 루트 `models/`는 모델 산출물, `src/chainone/modeling/`은 모델링 코드, `pipelines/`는 실행 흐름을 관리한다.

## 9. Design Principles

| No. | 설계 원칙 | 내용 |
|---:|---|---|
| 1 | Raw Data Preservation | 기존 정제 CSV 및 원본 데이터 보존 |
| 2 | CSV First | DB 연동 이전에 CSV 기반 AI 구현 |
| 3 | Point-in-Time Correctness | 기준일 이후 공개된 정보 및 미래 정보에 의존한 매핑 사용 방지 |
| 4 | Contract Deduplication | 최초·정정공시의 동일 계약 중복 집계 방지 |
| 5 | Missing Value Handling | 결측값과 실제 0 구분 |
| 6 | Feature Consistency | 학습과 추론에 동일한 피처 생성 로직 적용 |
| 7 | Model Explainability | SHAP 기반 위험 판단 근거 제공 |
| 8 | Reproducibility | 설정, 데이터 버전, 모델 버전 관리 |
| 9 | Modular Architecture | 기능별 독립적인 Python 모듈 구성 |
| 10 | Data Security | API Key, 실제 데이터 및 모델 파일 Git 제외 |
| 11 | Separated Data Stores | 평가용 원천 이력은 AI팀이 관리하는 Local AI Database에 두고, 평가 결과는 Backend RDS에 저장한다. AI Server·AI Modeling Module은 평가 결과를 영구 저장하지 않는다(멱등 캐시 제외) |

## 10. Development Roadmap — Issue #3 이후

GitHub에서는 Issue와 PR이 같은 번호 체계를 공유하므로 계획 순서와 실제 Issue 번호가 다르다. 아래 `단계`는 작업 순서를 나타내는 로드맵 번호이며, 실제 번호는 `GitHub Issue` 열에 생성 시점에 기록한다. 다른 문서의 "로드맵 단계 N"은 이 표의 `단계`를 가리킨다. Issue #3(문서 작성)은 완료되었다. 아래 완료 조건은 목표이며 구현 완료를 뜻하지 않는다.

| Phase | 단계 | GitHub Issue | 작업 | 완료 조건 |
|---|---:|---|---|---|
| Data | 4 | #5 (완료) | [FEAT] OpenDART 재무데이터 수집 | 350개 조합 파일럿 완료, 필수 재무계정 5개 전체 수집 및 실패·버전 기록 |
| Data | 5 | #7 (완료) | [FEAT] 계약 데이터 통합 | 26열 CSV, JOIN 검증 |
| Data | 6 | #9 (완료, 사용자 보고 기준) | [FEAT] 정정공시 데이터 통합 | 11열 CSV, 대표 금액 검증 |
| Data | 7 | 미생성 | [FEAT] 재무데이터 통합 | 13열 CSV, 계정·공개일 검증 및 결산월 근거 확보 계획 |
| Data | 8 | 미생성 | [TEST] 통합 데이터 품질 검증 | PK·JOIN·시점 검증 및 결산월/공개일 근거 확보 게이트 |
| Feature | 9 | 미생성 | [FEAT] 계약 기반 Feature Engineering | X1~X3 |
| Feature | 10 | 미생성 | [FEAT] 고객 기반 Feature Engineering | X4~X8 |
| Feature | 11 | 미생성 | [FEAT] 정정 기반 Feature Engineering | X9~X10 |
| Feature | 12 | 미생성 | [FEAT] 기업별 Feature Snapshot 생성 | 14열 및 시점 검증 |
| Target | 13 | 미생성 | [FEAT] 재무위험 Target Engineering | 14열, R1/R2 세 값 논리 |
| Dataset | 14 | 미생성 | [FEAT] Training Dataset 생성 | 16열, 라벨 NULL 제외 |
| Model | 15 | 미생성 | [FEAT] 학습 데이터 EDA 및 전처리 | 시계열 분할·라벨 공개일 검증 |
| Model | 16 | 미생성 | [FEAT] LightGBM 모델 학습 | LightGBM 학습, Dummy·L2 Logistic 기준선 검증 |
| Model | 17 | 미생성 | [FEAT] 모델 하이퍼파라미터 최적화 | 개발 fold 내 튜닝 |
| Model | 18 | 미생성 | [FEAT] 모델 성능 평가 및 검증 | 독립 Test 평가·확률 보정 검증 |
| XAI | 19 | 미생성 | [FEAT] SHAP 기반 모델 설명 구현 | Global/Local SHAP |
| Model | 20 | 미생성 | [FEAT] 모델 저장 및 버전 관리 | 모델·스키마·설정 재현 |
| Inference | 21 | 미생성 | [FEAT] 기업별 위험도 추론 파이프라인 구현 | CSV 입력 및 성공·실패 JSON |
| Pipeline | 22 | 미생성 | [FEAT] 전체 AI 파이프라인 통합 | 단계별 재실행 가능 |
| Testing | 23 | 미생성 | [TEST] AI 파이프라인 통합 테스트 | 단위·통합·시점·재현성 검증 |
| Docs | 24 | 미생성 | [DOCS] AI Repository 사용 가이드 작성 | 실제 실행 방법 및 성능 한계 기록 |

로드맵 단계 25~30은 API·내부 인터페이스 명세(모델링 완료 후 `docs/api/`에 작성 예정), AI Modeling Module 인터페이스 구현, Local AI Database 적재, AI Server 연동(인프라팀), 연동 테스트, 서버 배포 순의 후속 계획이다. 공급망 그래프는 별도 범위이다.

각 STEP은 ChatGPT의 목표·완료 조건·Issue 본문·Claude Code 구현 프롬프트 작성 → 사용자 Issue/Branch 생성 → Claude Code 구현·실행·테스트·결과 보고 → ChatGPT 결과 검수 → Claude Code 수정 및 재검증 → 사용자 Commit/Push/PR/Merge 순으로 수행한다. 설계 변경은 별도 승인 후 적용하고 일상 진행 상황은 실행 보고서/PR에 남긴다. 브랜치·커밋·PR 양식 및 base 브랜치는 실제 CONTRIBUTING 규칙을 우선한다. 검수 결과와 실행 결과를 확인하기 전에는 완료 처리하지 않는다.

## 11. Model Training & Evaluation Policy

- 시계열 분할은 Feature 기준일뿐 아니라 라벨 공개일과 학습 cutoff를 검증한다(`target_spec.md` §11). Test는 모델 선택, 전처리 학습, 튜닝, 보정, 임계값 결정에 사용하지 않는다.
- Dummy, L2 Logistic, LightGBM을 동일한 평가 표본에서 비교한다. Logistic의 결측 대체·스케일링은 Train에서만 적합한다. 운영 모델 후보는 LightGBM으로 한정한다. Dummy/L2는 비교 기준선이며 XGBoost는 범위 밖이다. 튜닝 및 클래스 가중치 선택은 개발 fold에서 수행한다. SMOTE는 기본 미적용이며 도입 시 별도 승인 및 Train 전용 검증이 필요하다.
- ROC-AUC, Average Precision(AP), Recall, Precision, F1, 혼동행렬, Brier Score 및 calibration curve를 보고한다. AP 기준선은 평가 표본의 양성 비율이다. 기업 단위 bootstrap(예: 1,000회) 및 연도별 성능을 검토한다.
- 계약·고객·정정 피처 그룹 제거 실험과, 가능하면 기준일 이전 재무정보 단독 모델 대 재무정보+계약정보 모델 비교로 추가 예측 가치를 검증한다. 비교용 재무 피처는 별도 실험이며 확정된 X1~X10 스키마를 바꾸지 않는다.
- 위험 점수·등급 경계 및 확률 보정은 개발 검증 결과로 결정한다. 모델 성능이나 운영 적격성은 문서 설계만으로 보장하지 않는다.
- 학습·검증·추론 구현 기준은 본 문서 §13~15와 feature_spec.md·target_spec.md를 따른다. 추가 문서는 필요 시 기존 명세에서 파생하며 독립 정책을 만들지 않는다.

## 12. Model Artifacts & Service Integration

| 저장 위치 / 예시 파일 | 목적 |
|---|---|
| models/{version}/lightgbm_model.txt | LightGBM native Booster 저장 모델 |
| models/{version}/model_metadata.json | 모델 버전·학습 cutoff·데이터·모델 SHA-256·seed·Git |
| models/{version}/feature_schema.json | X1~X10 순서·자료형 |
| models/{version}/best_params.json | 확정 파라미터·boosting iteration·탐색 설정 |
| models/{version}/thresholds.json | 분석용 임계값·위험 점수 정의(등급 정책 null) |
| models/{version}/environment.json, artifact_manifest.json | 실행 환경, 번들·보고서 SHA-256 |
| models/{version}/predict_example.py, README.md | 로드·예측 예제, 인프라 전달용 사용 가이드 |
| models/{version}/calibrator.pkl | 확률 보정 적용 시(현재 미적용) |
| reports/evaluation_metrics.json | Train/Validation/독립 Test 평가 지표 |
| reports/model_comparison.csv | 클래스 가중치 비교·튜닝 선택 결과 |
| reports/test_predictions.csv | 테스트 예측 |
| reports/shap_importance.csv | Global SHAP |
| reports/modeling/ | 튜닝 trial, 민감도, 보정표, SHAP 로컬·가산성, 검증 결과, figures/ 그림 |

실행: `python pipelines/model_pipeline.py` (설정 `config/model.yaml`, `{version}` = `model.version`). Dummy·L2 Logistic 기준선 비교는 STEP 16~20 지시에 따라 수행하지 않았으며 AP 기준선은 평가 표본 양성률로 보고한다. Backend에는 모델 자체나 학습 CSV를 전달하지 않고 기업별 평가 결과를 전달한다.

### 12.1 서비스 연동 구조

Backend는 기업 식별정보와 기준일만 보낸다. `corp_code`(OpenDART 고유번호 8자리)는 필수이고, `company_id`는 Backend 요청 추적용 선택값이다. company_id만 보낸 요청은 거부한다(400). AI Server(인프라팀)는 Local AI Database(AI팀 적재)에서 원천 이력을 조회해 AI Modeling Module(AI팀)을 호출한다. 통신 규격은 모델링 개발 완료 후 `docs/api/`에 작성하며, 작성 후에는 그 명세가 우선한다.

```mermaid
flowchart TB
    FE[Frontend] <-->|기존 Backend API| BE[Backend · Spring Boot]
    BE -->|"외부 API: corp_code + as_of_date"| SV[AI Server · Infra Team]
    SV -->|기업별 조회| LDB[(Local AI Database)]
    LDB -->|계약·정정·재무 원천 이력| SV
    SV -->|Model Input JSON| AM["AI Modeling Module · AI Team<br/>검증 → X1~X10 → LightGBM → SHAP"]
    AM -->|Model Output JSON| SV
    SV -->|외부 Response JSON| BE
    BE -->|평가 결과 저장| RDS[(Backend RDS)]
    OD[OpenDART 수집·정제·통합 · AI팀] -.->|적재·갱신| LDB
```

| 주체 | 책임 |
|---|---|
| Frontend | Backend API로 위험도·위험요인 조회. AI Server·Local AI DB 직접 접근 금지 |
| Backend | 평가 요청·배치 실행, corp_code 확보·전달(company_id ↔ corp_code 매핑 책임), 결과 RDS 저장·제공. 원천 이력을 조회·전송하지 않음 |
| AI Server (인프라팀) | 요청 수신, 기업 식별, Local AI DB 조회, Model Input 조립, Modeling 호출, 외부 Response 조립, 인증·멱등성·통신 오류 처리 |
| AI Modeling Module (AI팀) | 입력 검증, 정정 후보 최종 판정, Feature Engineering, 추론, SHAP, Model Output 생성 |
| Local AI Database (AI팀 적재) | 기업 식별, 계약 버전, 고객 식별·관계, 정정 원문·검증 근거, 재무제표 이력 |
| Backend RDS (Backend) | 기존 서비스 데이터와 AI 평가 결과 |

Backend RDS에 AI 원천 데이터용 보조 테이블을 추가하지 않는다. Local AI Database의 논리 구조와 협의 사항(배포 위치, 접속, 권한, 스냅샷, 호출 방식)은 API 명세 작성 시 정리한다. company_id와 corp_code의 일치는 검증 가능한 매핑 정보가 확보된 경우에만 검증한다. AI 측 매핑 동기화는 현재 범위에서 제외한다. 실제 DB 생성과 적재는 아직 하지 않았다.

초기 추론은 연말 기준일만 지원한다. 신규 발주를 추론에 반영하려면 Backend 운영 데이터를 Local AI Database로 동기화하는 방식이 별도로 필요하다. 이 기능은 미설계·미구현이다. AI는 신규 입력마다 재학습하지 않는다.

### 12.2 평가 응답 구성

성공·실패의 실제 필드명, 필수 여부, 자료형 및 오류 규격은 모델링 완료 후 작성할 `docs/api/` JSON Schema와 검증된 예시로 확정한다. 아래는 논리 계약이며 별도 응답 스키마가 아니다.

| 구분 | 논리 필드 |
|---|---|
| 공통 | request_id, corp_code, status, as_of_date, target_year, model_version, feature_version, grade_policy_version, processing_time_ms |
| 결과 | result: 재무위험 proxy 확률, 원시 확률, 보정 여부, 점수, 검증된 경우에만 등급 |
| 설명 | explanation: SHAP log-odds 기준값, raw_score, 주요 피처별 기여도 |
| 입력 요약 | features: X1~X10; 결측 JSON null |
| 품질/실패 | data_quality, error; INSUFFICIENT_DATA는 가능한 실제 품질 정보를 반환 |
| 외부 응답 추가 | api_version, batch_id, company_id, evaluation_id, evaluated_at, data_snapshot_id (실제 필수성은 Schema 확인) |

위험 점수는 초기 제안으로 확률 × 100을 사용하며 등급 임계값은 평가 후 확정한다. 확률 보정 시 원래 모델 확률과 보정 확률을 구분하고, SHAP의 log-odds 기여도를 확률 증가분으로 해석하지 않는다. 실패 시 위험 결과는 null이며 0점 또는 정상 등급으로 대체하지 않는다. 실제 부도확률(PD)로 표현하지 않는다.


## 13. 최종 구현 계약 — 학습 및 평가

- Python 3.11, 기존 패키지 구조 유지. `src/chainone/`에 순수 계산 로직, `pipelines/`에 실행 진입점, `config/`에 설정을 둔다. 노트북은 탐색용이며 운영 계산을 복제하지 않는다.
- 학습 입력은 data_dictionary의 순서대로 X1~X10만 사용한다. LightGBM binary objective, CPU, native missing 처리, 재현용 seed 기본 42(설계 제안), deterministic=True, force_col_wise=True. 의존성 버전·스레드·seed 기록. 수치형 변환은 마지막에 수행하며 infinity를 허용하지 않는다.
- 기준선 Dummy(prior), L2 Logistic(Train 중앙값 대체 및 스케일링; 전부 결측 열 처리 명시)을 같은 관측 행에서 평가한다. 운영 모델 선택은 LightGBM 내부 설정에 한정한다.
- 시계열 분할은 target_spec §12. 각 fold의 학습 cutoff에서 관측 가능한 라벨만 사용한다. 검증용 Train 2020 / Validation 2022, 최종 개발 Train 2020~2022 / Test 2024는 초기 계획이다. Test 2024는 설정 선택·보정·임계값 산출·전처리 적합에 절대 사용하지 않는다.
- 튜닝 기본안(승인 대상): 개발 AP 최대화, 동일 fold·seed, 최대 30 trials; learning_rate 0.01~0.1, num_leaves 7~63, max_depth 3~8 또는 -1, min_child_samples 10~100, feature_fraction 0.6~1, lambda_l1/l2 0~10, n_estimators 최대 1000. 개발 fold early stopping 50 rounds, 최종 재학습은 선택된 iteration 수 고정. 표본/클래스 부족 시 튜닝 중단 및 기준 설정 보고; Test로 보완 금지.
- 불균형은 무가중치와 Train 내 양성 가중치(Nneg/Npos) 후보를 개발 AP 및 보정 품질로 비교한다. SMOTE는 기본 제외. 클래스가 하나뿐이면 해당 fold를 유효 성능 검증으로 간주하지 않는다.
- AP를 주지표로, ROC-AUC, Precision, Recall, F1, confusion matrix, Brier score, calibration curve 및 양성 비율을 보고한다. 판정 불가능한 지표는 null과 이유 기록. 기업 단위 bootstrap 1,000회(가능한 경우) 및 표본 수를 기록한다.
- 보정은 시간상 적격이고 학습에 사용하지 않은 개발 예측만 이용한다. 기본은 raw probability; 독립 개발 표본이 충분하고 Brier 개선이 검증된 경우에만 sigmoid 보정을 승인한다. 불충분하면 미보정 상태를 명시한다.
- 이진 판정 임계값과 위험 등급은 구분한다. 개발 검증의 F1 최대 임계값(동률이면 높은 Recall, 이후 낮은 임계값)은 연구 평가 기본안이며 운영 대출 기준이 아니다. 등급 정책은 승인 전 null. 점수는 확률×100(잠정). 실제 PD 및 기존 Backend 4%/8% 부도 등급으로 매핑하지 않는다.
- 최소 성능 목표치는 임의 지정하지 않는다. AP 기준선 대비 개선 여부, 데이터 누수·커버리지·불확실성, 검증 표본 수를 보고하고 운영 출시 승인은 별도로 받는다. 실패 시 Test 재튜닝 금지.

## 14. 최종 구현 계약 — 설명·아티팩트·추론

- SHAP TreeExplainer는 LightGBM raw margin(log-odds) 기준. base + 10개 SHAP 합 = raw_score를 수치 허용오차(기본 1e-6, 상대 1e-6) 내 검증하고 sigmoid(raw_score)와 raw_probability를 대조한다. 보정 확률에는 SHAP을 직접 합산하지 않는다. Global은 고정 개발/평가 표본별 mean(abs(SHAP)); Local은 절대값 내림차순, 동률은 X 순서. 부호는 모델 위험 방향이지 인과효과가 아니다.
- 모델·feature_schema.json·model_metadata.json·thresholds.json 및 필요 시 calibrator를 동일 버전 디렉터리에 묶어 저장한다. metadata에는 model/feature/target/grade 정책 버전, 학습/라벨 cutoff, 원천·설정·파일 SHA-256, Git commit, Python/라이브러리 버전, seed, 평가 표본 키 해시를 기록한다. 신뢰된 자체 아티팩트만 로드한다.
- CSV 추론 및 Model Input JSON은 같은 feature 계산 함수를 호출한다. 입력 정정 원문과 비교 상태 3개를 재검증하여 통합 CSV의 후보/공시 대표금액 정책을 재현한다. DB 직접 접근과 HTTP 서버 구현은 AI Modeling Module 범위 밖이다.
- 추론 시 스키마·기준일·결산월·기업 일치·이력 범위·피처 범위·모델 버전 검사. 전 피처 NULL 또는 모집단 미충족이면 실패. SHAP 오류는 MODEL_INFERENCE_ERROR 정책에 따른다. 성공처럼 0점 반환하지 않는다. 실제 처리시간은 측정 전 확정하지 않는다.
- 외부 POST 경로/오류/retryable/JSON 규격은 모델링 완료 후 작성할 docs/api 검증본으로 확정한다. corp_code 필수, company_id 선택; 매핑 없이 일치 보장 금지. 신규 발주 동기화와 연중 추론은 후속 범위. API/DB 명세는 아직 작성하지 않았으므로 호환성은 연동 전 검증 필수.

## 15. STEP별 개발 완료 계약

| STEP | 구현 진입점/산출물 (신규 이름은 제안) | 검수 게이트 |
|---|---|---|
| 7 | financial_integration.py, data_pipeline --stage financials, financial_provenance/account audit | 수집 manifest 대조, 13열, 정밀도·PK·재로드 |
| 8 | source_inventory, integration_quality, as-of audit, fiscal evidence | 공개일/결산월 근거, 미래 변경 불변 테스트, 적격 표본 수 |
| 9 | features/contract_features.py | X1~3 경계·기간·매출 cutoff |
| 10 | features/customer_features.py | X4~8 집합·귀속·과거 독립 재현 |
| 11 | features/correction_features.py | X9~10 경계·중복·부호·대표금액 |
| 12 | features/snapshot.py, feature_snapshot.csv, feature_quality.csv | 14열, 키·커버리지·재현성 |
| 13 | targets/labeling.py, target_labels.csv, target_provenance.csv | 세 값 논리·재무 버전·cutoff |
| 14 | dataset builder, training_dataset.csv | 16열, 적격 키 1:1, 라벨 NULL 제외 |
| 15 | split/EDA pipeline, split manifest | label availability, test 격리, 연도·클래스 분포 |
| 16–17 | modeling/train.py, tuning reports | 기준선, fold별 학습 cutoff, 선택 설정 고정 |
| 18 | evaluation_metrics.json, test_predictions.csv | 독립 Test, AP/보정/불확실성 |
| 19 | explainability 모듈, shap_importance.csv | additivity, 순서, 부호, 로컬 출력 |
| 20 | models/ version bundle | 해시·재로드 예측 일치 |
| 21 | inference 모듈, 성공/실패 JSON | CSV/JSON parity, 입력 및 오류 검증 |
| 22–23 | 통합 pipeline, tests | 단계별 재실행, 고정 fixture, end-to-end, Ruff/pytest |
| 24 | 실행 가이드 | 실제 명령·성능·한계·재현 방법 |
| 25–30 | API 계약·Local AI DB·Infra 연동 | 별도 연동 승인; 미구현 기능을 완료로 표기 금지 |

모든 STEP은 변경 파일, 실행 명령, 실제 행 수/오류/경고, pytest/Ruff 결과, 원천 보존 여부, git diff/status를 보고한다. FAIL은 커밋/병합 전 수정; WARNING은 영향·차단 범위와 승인 기록 필수. 설계 기준선 변경은 기존 산식/스키마/API 영향, 대안, 테스트와 사용자 승인을 남기고 관련 문서를 함께 버전 갱신한다. 단순 실행 수치는 설계 문서에 반복 갱신하지 않고 reports와 PR에서 관리한다.
