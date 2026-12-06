# Chain-One AI Architecture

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
| OpenDART 정제 데이터 활용 및 재무데이터 수집 | MySQL 연동 |
| Data Integration & Validation | 백엔드 배치 처리 및 ERD |
| Feature & Target Engineering | API 및 발주 데이터 연동 |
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
| Target / Training Data | `data/processed/` | 재무위험 라벨 및 학습 데이터 |
| Split Data | `data/processed/splits/` | 학습·검증·테스트 데이터 |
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

위 산출물은 설계된 구현 목표이며 아직 생성되지 않았다. 재무데이터의 물리 자료형 및 계정 매핑은 수집 결과에 따라 검증한다. 추론 결과의 저장 형식과 파일명은 추론 파이프라인 구현 단계에서 확정한다. 계약 통합에서는 최초공시 미연결 행의 식별 정책, 정정 통합에서는 계약 총액 정정항목 선정과 행 중복 방지를 구현 시 검증한다.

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
    A[과거 계약 + 신규 계약 + 정정 및 필요한 재무정보] --> B[Input Validation]
    B --> C[Feature Engineering]
    C --> D[Feature Vector Validation · 1 x 10]
    E["학습된 LightGBM 모델 · models/"] --> F[Prediction & SHAP]
    D --> F
    F --> G[위험 확률 · 점수 · 등급 · 주요 위험 요인]
```

추론 단계에서는 저장된 모델을 불러오며 신규 입력마다 재학습하지 않는다. 학습과 동일한 피처 생성 및 전처리 로직을 적용하고, 피처 순서·자료형·결측값을 검증한다. 현재는 CSV 기반으로 구현하며 추후 백엔드 배치에 연결할 수 있도록 확장한다.

## 7. Technology Stack

| 분류 | 기술 | 활용 목적 |
|---|---|---|
| Language | Python 3.11 | AI 시스템 개발 |
| Packaging | Hatchling | Python 패키지 빌드 |
| Dependency Management | pyproject.toml | 의존성 관리 |
| Data Collection | OpenDART API, HTTPX (후보) | 재무데이터 수집 |
| Data Processing | Pandas, NumPy | 데이터 통합 및 피처 계산 |
| Machine Learning | LightGBM | 위험도 예측 |
| Model Evaluation | Scikit-learn | 평가 및 데이터 분할 |
| Hyperparameter Tuning | Optuna (후보) | 파라미터 최적화 |
| Explainability | SHAP | 모델 결과 설명 |
| Visualization | Matplotlib, Seaborn (후보) | EDA 및 결과 시각화 |
| Configuration | PyYAML | 설정 관리 |
| Serialization | Joblib, LightGBM native format (후보) | 모델 저장 (형식은 학습 파이프라인 구현 단계에서 확정) |
| Testing | Pytest | 테스트 |
| Code Quality | Ruff | 코드 품질 관리 |
| Version Control | Git, GitHub | 형상 및 협업 관리 |
| Storage | CSV, JSON | 데이터 및 결과 저장 |

기능별 구현 시 필요한 라이브러리를 `pyproject.toml`에 추가한다. HTTPX, Optuna, Seaborn 등은 기술 후보이며 실제 도입 여부는 구현 단계에서 결정한다.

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
| 11 | Stateless Inference | 향후 백엔드 연동 시 AI 서버의 발주정보 영구 저장 최소화 |

## 10. Development Roadmap — Issue #3 이후

GitHub에서는 Issue와 PR이 같은 번호 체계를 공유하므로 계획 순서와 실제 Issue 번호가 다르다. 아래 `단계`는 작업 순서를 나타내는 로드맵 번호이며, 실제 번호는 `GitHub Issue` 열에 생성 시점에 기록한다. 다른 문서의 "로드맵 단계 N"은 이 표의 `단계`를 가리킨다. Issue #3(문서 작성)은 완료되었다. 아래 완료 조건은 목표이며 구현 완료를 뜻하지 않는다.

| Phase | 단계 | GitHub Issue | 작업 | 완료 조건 |
|---|---:|---|---|---|
| Data | 4 | #5 (완료) | [FEAT] OpenDART 재무데이터 수집 | 350개 조합 파일럿 완료, 필수 재무계정 5개 전체 수집 및 실패·버전 기록 |
| Data | 5 | #7 (완료) | [FEAT] 계약 데이터 통합 | 26열 CSV, JOIN 검증 |
| Data | 6 | #9 (진행 중) | [FEAT] 정정공시 데이터 통합 | 11열 CSV, 대표 금액 검증 |
| Data | 7 | 미생성 | [FEAT] 재무데이터 통합 | 13열 CSV, 계정 및 공개일 검증 |
| Data | 8 | 미생성 | [TEST] 통합 데이터 품질 검증 | PK 중복·의도하지 않은 행 증식 0건 |
| Feature | 9 | 미생성 | [FEAT] 계약 기반 Feature Engineering | X1~X3 |
| Feature | 10 | 미생성 | [FEAT] 고객 기반 Feature Engineering | X4~X8 |
| Feature | 11 | 미생성 | [FEAT] 정정 기반 Feature Engineering | X9~X10 |
| Feature | 12 | 미생성 | [FEAT] 기업별 Feature Snapshot 생성 | 14열 및 시점 검증 |
| Target | 13 | 미생성 | [FEAT] 재무위험 Target Engineering | 14열, R1/R2 세 값 논리 |
| Dataset | 14 | 미생성 | [FEAT] Training Dataset 생성 | 16열, 라벨 NULL 제외 |
| Model | 15 | 미생성 | [FEAT] 학습 데이터 EDA 및 전처리 | 시계열 분할·라벨 공개일 검증 |
| Model | 16 | 미생성 | [FEAT] LightGBM 모델 학습 | Dummy·L2 Logistic·LightGBM 비교 |
| Model | 17 | 미생성 | [FEAT] 모델 하이퍼파라미터 최적화 | 개발 fold 내 튜닝 |
| Model | 18 | 미생성 | [FEAT] 모델 성능 평가 및 검증 | 독립 Test 평가·확률 보정 검증 |
| XAI | 19 | 미생성 | [FEAT] SHAP 기반 모델 설명 구현 | Global/Local SHAP |
| Model | 20 | 미생성 | [FEAT] 모델 저장 및 버전 관리 | 모델·스키마·설정 재현 |
| Inference | 21 | 미생성 | [FEAT] 기업별 위험도 추론 파이프라인 구현 | CSV 입력 및 성공·실패 JSON |
| Pipeline | 22 | 미생성 | [FEAT] 전체 AI 파이프라인 통합 | 단계별 재실행 가능 |
| Testing | 23 | 미생성 | [TEST] AI 파이프라인 통합 테스트 | 단위·통합·시점·재현성 검증 |
| Docs | 24 | 미생성 | [DOCS] AI Repository 사용 가이드 작성 | 실제 실행 방법 및 성능 한계 기록 |

로드맵 단계 25~30은 API 명세, FastAPI 구현, 발주 데이터 매핑, 백엔드 배치 연동, 연동 테스트, 서버 배포 순의 후속 계획이다. 공급망 그래프는 별도 범위이다.

각 Issue는 단계 요약 → Issue 생성 → Branch 생성 → 개발 코드 작성 → 예상/실제 결과 확인 → Claude Code 검수 프롬프트 → 최종 확인 → Commit → Push → PR → Merge 순으로 수행한다. 브랜치·커밋·PR 양식 및 base 브랜치는 실제 CONTRIBUTING 규칙을 우선한다. 검수 결과와 실행 결과를 확인하기 전에는 완료 처리하지 않는다.

## 11. Model Training & Evaluation Policy

- 시계열 분할은 Feature 기준일뿐 아니라 라벨 공개일과 학습 cutoff를 검증한다(`target_spec.md` §11). Test는 모델 선택, 전처리 학습, 튜닝, 보정, 임계값 결정에 사용하지 않는다.
- Dummy, L2 Logistic, LightGBM을 동일한 평가 표본에서 비교한다. Logistic의 결측 대체·스케일링은 Train에서만 적합한다. XGBoost, Optuna, 클래스 가중치, SMOTE는 개발 데이터 분석 후 선택하며 재표본화는 Train에만 적용한다.
- ROC-AUC, Average Precision(AP), Recall, Precision, F1, 혼동행렬, Brier Score 및 calibration curve를 보고한다. AP 기준선은 평가 표본의 양성 비율이다. 기업 단위 bootstrap(예: 1,000회) 및 연도별 성능을 검토한다.
- 계약·고객·정정 피처 그룹 제거 실험과, 가능하면 기준일 이전 재무정보 단독 모델 대 재무정보+계약정보 모델 비교로 추가 예측 가치를 검증한다. 비교용 재무 피처는 별도 실험이며 확정된 X1~X10 스키마를 바꾸지 않는다.
- 위험 점수·등급 경계 및 확률 보정은 개발 검증 결과로 결정한다. 모델 성능이나 운영 적격성은 문서 설계만으로 보장하지 않는다.
- `training_spec.md`, `validation_spec.md`는 학습 및 검증 단계에서 상세화하고, `inference_spec.md`는 추론 구현 단계에서 확정한다.

## 12. Model Artifacts & Backend Output

| 저장 위치 / 예시 파일 | 목적 |
|---|---|
| models/lightgbm_model.txt | 저장 모델 (형식은 구현 시 확정) |
| models/model_metadata.json | 모델 버전·학습 cutoff·데이터 버전 |
| models/feature_schema.json | X1~X10 순서·자료형 |
| models/thresholds.json | 검증된 위험 점수·등급 정책 |
| models/calibrator.pkl | 확률 보정 적용 시 |
| reports/evaluation_metrics.json | 독립 평가 지표 |
| reports/model_comparison.csv | 기준 모델 비교 |
| reports/test_predictions.csv | 테스트 예측 |
| reports/shap_importance.csv | Global SHAP |
| reports/ | 혼동행렬·ROC/PR·보정·SHAP 그림 |

위 파일명은 구현 목표이며 실제 생성된 파일이 아니다. 백엔드에는 모델 자체나 학습 CSV를 전달하지 않고 기업별 평가 결과를 전달한다.

```mermaid
flowchart LR
    A[Backend 과거 및 신규 발주·정정·재무] --> B[입력 검증]
    B --> C[동일 Feature Engineering]
    C --> D[10개 Feature 검증]
    D --> E[저장 모델 및 Local SHAP]
    E --> F[위험도 JSON]
    F --> G[Backend MySQL 저장 및 Frontend]
```

초기 CSV 추론은 연말 기준일만 지원한다. 신규 발주 수시 평가의 기간, 거래 단위, 분포 변화 및 기준일 정책은 백엔드 연동 전에 검증한다. AI는 신규 입력마다 재학습하지 않으며 백엔드가 배치 실행과 운영 결과 저장을 담당한다.

성공 응답의 논리 구성(세부 API 계약은 후속 확정):

| 필드 | 내용 |
|---|---|
| status | SUCCESS / FAILED |
| evaluation_id, company_id, corp_code | 평가 및 기업 식별 |
| as_of_date, target_year, model_version | 관측 시점, 예측 대상, 모델 추적 |
| risk_result | risk_probability, risk_score, risk_grade, risk_level |
| features | X1~X10, 결측은 JSON null |
| shap_result | output_scale, base_value, raw_score, feature_contributions |
| risk_factors | 주요 증가·감소 요인의 피처명, 값, SHAP, 방향, 설명 |
| data_quality | 유효 피처 수, 결측 목록, 커버리지, 경고 |
| error | 실패 시 오류 코드 및 메시지 |

위험 점수는 초기 제안으로 확률 × 100을 사용하며 등급 임계값은 평가 후 확정한다. 확률 보정 시 원래 모델 확률과 보정 확률을 구분하고, SHAP의 log-odds 기여도를 확률 증가분으로 해석하지 않는다. 실패 시 위험 결과는 null이며 0점 또는 정상 등급으로 대체하지 않는다. 실제 부도확률(PD)로 표현하지 않는다.
