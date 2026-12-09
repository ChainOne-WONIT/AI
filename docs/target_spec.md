# Target Specification

> 최종본 | Target 버전 `target_spec_v1.0` | 모델 `fin_risk_lgbm_v1.0.0`. 구현: `src/chainone/features/financial_asof.py`(`label_target`), `src/chainone/targets/labeling.py`.

## 1. Target Overview

계약·고객·정정 기반 Feature 10개로 차기 사업연도의 재무위험 상태를 예측한다. 학습 단위는 기업 × 기준연도이며, Target은 영업현금흐름 및 유동성 위험의 대리 지표(Proxy Target)이다. 예측 확률을 실제 대출 부도확률(PD)로 해석하지 않는다.

| 항목 | 기준 |
|---|---|
| Feature | X1~X10 |
| 관측 기준일 | t년 12월 31일 |
| Target 사업연도 | t+1 |
| 위험 조건 | R1 OR R2 |
| Target | 1, 0, NULL(판정 불가) |
| Feature 기준연도 | 2020~2024 |
| Target 사업연도 | 2021~2025 |
| 모집단 | 사업연도별 결산월이 12월로 확인된 기업 |

## 2. Target Rules

### 2.1 R1 — 영업현금흐름 위험

- `operating_cashflow_risk_flag`: t+1년 영업이익과 영업활동현금흐름(OCF)이 모두 음수이면 1.
- 산식: `operating_profit_krw < 0 AND operating_cash_flow_krw < 0`.
- 영업이익 또는 OCF가 실제 0이면 해당 하위 조건은 거짓이다. 계정이 결측이면 해당 하위 조건은 NULL이다.
- AND의 세 값 논리: 하위 조건 하나가 확실히 거짓이면 R1=0, 둘 다 참이면 1, 나머지는 NULL.

| 영업이익 | OCF | R1 |
|---:|---:|---:|
| 200 | -100 | 0 |
| -50 | -100 | 1 |
| 0 | -100 | 0 |
| -50 | 0 | 0 |
| NULL | 100 | 0 |
| NULL | -100 | NULL |

### 2.2 R2 — 유동성 위험

- `liquidity_risk_flag`: t+1년 OCF가 음수이고 유동자산이 유동부채보다 작으면 1.
- 산식: `operating_cash_flow_krw < 0 AND current_assets_krw < current_liabilities_krw`.
- OCF 적자 상태를 사용하며 적자 전환을 요구하지 않는다.
- OCF=0 또는 유동자산=유동부채는 해당 조건을 충족하지 않는다.
- 유동부채가 0이고 유동자산이 비음수이면 유동성 하위 조건은 거짓이다.
- 유동자산 또는 유동부채가 결측이거나 음수이면 유동성 하위 조건은 NULL이다.
- AND의 세 값 논리를 R1과 같이 적용한다.

부채비율 및 당좌비율을 이용한 조건(R3)은 Target에 포함하지 않는다.

## 3. Target Labeling

```mermaid
flowchart TD
    A[차기 사업연도 재무제표] --> B[R1: 영업이익 음수 AND OCF 음수]
    A --> C[R2: OCF 음수 AND 유동자산이 유동부채 미만]
    B --> D{하나 이상 1?}
    C --> D
    D -->|Yes| E[Target = 1]
    D -->|No| F{모두 0?}
    F -->|Yes| G[Target = 0]
    F -->|No| H[Target = NULL]
```

| R1 | R2 | Target |
|---|---|---|
| 0 | 0 | 0 |
| 0 | 1 | 1 |
| 1 | 0 | 1 |
| 1 | 1 | 1 |
| 1 | NULL | 1 |
| NULL | 1 | 1 |
| 0 | NULL | NULL |
| NULL | 0 | NULL |
| NULL | NULL | NULL |

Target=0은 정의한 위험 조건의 미충족을 뜻하며 기업의 전반적인 재무 안전성을 보장하지 않는다.

### 계산 예시 (가상 데이터, 억원)

| 기업 | 영업이익 | OCF | 유동자산 | 유동부채 | R1 | R2 | Target |
|---|---:|---:|---:|---:|---:|---:|---:|
| A | 200 | 100 | 300 | 200 | 0 | 0 | 0 |
| B | -30 | -100 | 300 | 200 | 1 | 0 | 1 |
| C | 200 | -100 | 100 | 200 | 0 | 1 | 1 |
| D | -30 | -100 | 100 | 200 | 1 | 1 | 1 |
| E | 200 | -100 | 300 | 200 | 0 | 0 | 0 |
| F | NULL | -100 | 300 | 200 | NULL | 0 | NULL |

## 4. Financial Data Requirements

| 재무계정 | 컬럼명 | 재무제표 | 활용 |
|---|---|---|---|
| 매출액 | `revenue_krw` | IS/CIS | X3 |
| 영업이익 | `operating_profit_krw` | IS/CIS | R1 |
| 영업활동현금흐름 | `operating_cash_flow_krw` | CF | R1, R2 |
| 유동자산 | `current_assets_krw` | BS | R2 |
| 유동부채 | `current_liabilities_krw` | BS | R2 |

계정 ID, 계정명, 계정 상세정보, 당기 값 및 통화를 검증한다(data_mapping.md §4.1). 영업손실과 음수 OCF는 실제 값으로 보존한다. 계정 미존재를 0으로 간주하지 않는다. 비원화 금액은 KRW로 저장하지 않는다.

## 5. Financial Statement Policy

OFS(별도재무제표)를 우선 사용하고 OFS가 없을 때만 CFS(연결재무제표)를 사용한다. 공급사 법인 자체의 위험을 평가하기 위함이다.

```mermaid
flowchart TD
    A[기업별 연간 재무데이터] --> B{OFS 존재?}
    B -->|Yes| C[OFS 사용]
    B -->|No| D{CFS 존재?}
    D -->|Yes| E[CFS 사용]
    D -->|No| F[재무제표 미확보]
    C --> G[fs_div 보존 및 계정 검증]
    E --> G
```

- 하나의 기업·사업연도·재무제표 버전 안에서 계정 범위를 통일한다.
- OFS 일부 계정 결측을 CFS 계정으로 보충하지 않는다.
- API 요청 실패와 재무제표 미존재를 구분한다.
- X3와 Target에 같은 선택 우선순위를 적용한다.

## 6. Temporal Policy

| Feature 기준연도 | Snapshot Date | Target 사업연도 | X7 비교연도 |
|---:|---|---:|---:|
| 2020 | 2020-12-31 | 2021 | 2017 |
| 2021 | 2021-12-31 | 2022 | 2018 |
| 2022 | 2022-12-31 | 2023 | 2019 |
| 2023 | 2023-12-31 | 2024 | 2020 |
| 2024 | 2024-12-31 | 2025 | 2021 |

```mermaid
flowchart LR
    A[과거 계약 및 공개 재무정보] --> B[2024-12-31 Snapshot]
    B --> C[2025 사업연도 Target]
    C --> D[라벨 동결일 2026-12-06까지 공개된 재무제표로 판정]
```

- Feature에는 기준일 이후 공개된 재무정보를 사용하지 않는다. 12월 결산법인의 t년 재무제표는 t+1년에 공개되므로 2024-12-31 기준일에는 일반적으로 2023년 매출액을 사용한다.
- Target은 `label_cutoff_date`까지 공개된 t+1 사업연도 재무 버전으로 생성한다. cutoff 이후 공개된 정정본을 소급 사용하지 않는다.
- 재무 버전과 공개일은 정기공시 목록 매칭과 XBRL 기준일 금액 버전 판정(HELD/RESTORED)으로 결정한다. UNRESOLVED는 사용하지 않는다.

### 6.1 수집 범위

| 데이터 | 범위 |
|---|---|
| 계약 | 원천 전체 공시(공개일 2006-01-13 ~ 2026-11-24) |
| 재무데이터 | 공급사 1,900개 × 2019~2025 사업연도 = 13,300개 조합, 재무제표 확보 9,618건 |
| 기업 | 공급사 기업코드만 수집(고객사 재무제표 미수집) |

## 7. Missing Value Policy

- 위험 조건 하나라도 확실히 충족되면 Target=1이다.
- 모든 위험 조건이 미충족으로 확정된 경우에만 Target=0이다.
- 판정할 수 없으면 NULL로 유지하며 학습 데이터에서만 제외한다.
- 결측값을 0 또는 평균으로 대체하여 Target을 만들지 않는다.
- 판정 불가 및 검증 실패 원인은 `reports/targets/target_provenance_{run}.csv`에 기록한다.

### 7.1 클래스 불균형

개발 fold(DEV_2022)에서 기본 학습(none)과 Train 내 양성 가중치(balanced = Nneg/Npos)를 비교해 클래스 가중치 없음을 선택했다. SMOTE 등 재표본화는 적용하지 않았다. Validation/Test는 실제 분포를 유지한다.

## 8. Target Output Schema

파일: `data/processed/splits/{run}/target_labels.csv` (실행별 기업 × 기준일당 1행, 14열). `{run}`은 `val_train`, `validation`, `final_train`, `test`이며 실행마다 label_cutoff_date와 라벨을 분리 저장한다. 복합 식별키: `corp_code + base_year + snapshot_date`.

| No. | Column | Type | NULL 허용 | 설명 |
|---:|---|---|:---:|---|
| 1 | `corp_code` | String | N | 기업코드 (8자리) |
| 2 | `base_year` | Integer | N | Feature 기준연도 |
| 3 | `snapshot_date` | Date | N | 관측 기준일 |
| 4 | `target_year` | Integer | N | 예측 대상 사업연도 |
| 5 | `target_financial_public_date` | Date | Y | 사용한 재무 금액 버전 공개일 |
| 6 | `fs_div` | String | Y | OFS/CFS |
| 7 | `operating_profit_krw` | Decimal | Y | 영업이익 |
| 8 | `operating_cash_flow_krw` | Decimal | Y | 영업활동현금흐름 |
| 9 | `current_assets_krw` | Decimal | Y | 유동자산 |
| 10 | `current_liabilities_krw` | Decimal | Y | 유동부채 |
| 11 | `operating_cashflow_risk_flag` | Int8 | Y | R1 |
| 12 | `liquidity_risk_flag` | Int8 | Y | R2 |
| 13 | `target` | Int8 | Y | 최종 재무위험 여부 |
| 14 | `target_status` | String | N | 판정 상태 |

유동비율은 별도 컬럼으로 저장하지 않는다. 재무금액은 data_dictionary의 Decimal 직렬화 규칙을 따른다.

### 8.1 Target Status

| 상태 | 조건 |
|---|---|
| `FINANCIAL_NOT_FOUND` | 재무제표 미확보, 또는 cutoff까지 미공개(`LABEL_NOT_PUBLIC_BY_CUTOFF`) |
| `INVALID_FINANCIAL_DATA` | 결산월 보류·비12월, 금액 버전 UNRESOLVED·판정 없음, 재무 행 검증 실패(UNUSABLE 등) |
| `CONFIRMED_NORMAL` | R1과 R2 모두 0 |
| `CONFIRMED_RISK` | Target=1이고 R1·R2 모두 판정 가능 |
| `PARTIAL_CONFIRMED_RISK` | Target=1이고 R1·R2 중 하나가 NULL |
| `INSUFFICIENT_DATA` | 그 밖의 판정 불가 |

위험 조건이 확정된 경우 다른 조건의 결측으로 위험 라벨을 삭제하지 않는다.

### 8.2 Feature와 Target JOIN

```mermaid
flowchart TD
    A[feature_snapshot.csv: 14열] --> C[실행별 1:1 JOIN]
    B[target_labels.csv: 14열] --> C
    C --> D[Target NULL · 전 Feature NULL 제외]
    D --> E[training_dataset.csv: 16열]
```

JOIN Key: `corp_code + base_year + snapshot_date`(`validate=one_to_one`). 학습 CSV는 식별정보 5개, Feature 10개, Target 1개이다. t+1 재무계정, 위험 플래그, 공개일, 라벨 상태는 모델 입력에서 제외한다.

## 9. 라벨 결과

| 실행 | 라벨 행 | CONFIRMED_NORMAL | CONFIRMED_RISK | FINANCIAL_NOT_FOUND | INVALID_FINANCIAL_DATA | INSUFFICIENT_DATA | 학습 행 | 양성 비율 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `val_train` | 745 | 526 | 190 | 19 | 4 | 6 | 716 | 26.5% |
| `validation` | 837 | 571 | 237 | 19 | 7 | 3 | 808 | 29.3% |
| `final_train` | 2,371 | 1,643 | 636 | 61 | 16 | 15 | 2,279 | 27.9% |
| `test` | 875 | 591 | 257 | 17 | 6 | 4 | 848 | 30.3% |

`PARTIAL_CONFIRMED_RISK`는 모든 실행에서 0건이다. 양성 중 조건별 구성:

| 실행 | R1만 | R2만 | R1·R2 모두 |
|---|---:|---:|---:|
| `val_train` | 126 | 18 | 46 |
| `validation` | 156 | 11 | 70 |
| `final_train` | 404 | 61 | 171 |
| `test` | 155 | 24 | 78 |

`final_train` 연도별 양성 비율: 2020 26.6%, 2021 27.6%, 2022 29.3%.

## 10. Target Validation

`reports/targets/training_checks.csv` 63항목 PASS:

| No. | 검증 항목 | 기준 |
|---:|---|---|
| 1 | Target 자료형 | 0, 1 또는 NULL |
| 2 | 복합 키 | 중복·결측 0건 |
| 3 | Target 사업연도 | base_year + 1 |
| 4 | R1·R2·Target | 세 값 논리 및 상태 일치 |
| 5 | 라벨 cutoff | 사용한 재무 버전 공개일 ≤ label_cutoff_date, 실행별 단일 cutoff |
| 6 | 실행 간 라벨 | 혼합 없음 |
| 7 | JOIN | 의도하지 않은 행 증식 0건, Feature 값 보존 |
| 8 | 학습 데이터 | Target NULL 0건, 16열 스키마 |
| 9 | 분할 | 학습 라벨 공개일·cutoff ≤ 평가 스냅샷, 학습 기준연도 < 평가 기준연도, 학습·평가 키 중복 0, 2023 기준연도 미사용, Test 격리·두 클래스 존재 |
| 10 | 저장 | CSV 재로드 일치 |

## 11. 시계열 분할

![시계열 분할](images/temporal_split.png)

| 실행 | Fold | 역할 | Feature 기준연도 | 라벨 cutoff |
|---|---|---|---|---|
| `val_train` | DEV_2022 | train | 2020 | 2022-12-31 |
| `validation` | DEV_2022 | validation | 2022 | 2024-12-31 |
| `final_train` | FINAL_2024 | train | 2020~2022 | 2024-12-31 |
| `test` | FINAL_2024 | test | 2024 | 2026-12-06 (동결일) |

- 학습 라벨 cutoff는 평가 스냅샷 이하이고 학습 기준연도는 평가 기준연도보다 앞선다.
- 2023년 기준연도의 2024년 Target은 일반적으로 2025년에 공개되므로 2024년 말 모델의 학습·튜닝에 사용하지 않는다.
- 실행 목록과 역할은 `reports/split_manifest.csv`에 기록하고, 검증용 라벨과 최종 학습 라벨은 서로 다른 경로에 저장한다.
- 라벨 근거는 `reports/targets/target_provenance_{run}.csv`에 스냅샷 키, target_year, 선택 rcept_no, fs_div, 공개일, label_cutoff_date, 선택·제외 근거로 보존한다.

## 12. 모델링 적용 조건

`fin_risk_lgbm_v1.0.0` 학습에 적용한 조건이다.

1. Feature는 X1~X10 전체를 유지한다. EDA 결과(단변량 AUC 등)만으로 Feature를 제거하지 않는다.
2. 결측은 대체하지 않고 LightGBM 네이티브 결측 처리를 사용한다. Feature NULL과 0을 구분한다.
3. 이상치 제거·Winsorization 및 SMOTE 등 재표본화는 적용하지 않는다.
4. 클래스 가중치는 개발 fold `DEV_2022`(val_train → validation)에서만 비교했다.
5. 상관성이 높은 Feature(예: X4–X5, X4–X6)는 제거하지 않는다.
6. X3 매출 범위 차이(공시 매출과 OFS 매출 범위 불일치)는 품질 진단에만 사용하며 Feature 값 보정·행 제외에 사용하지 않는다.
7. Test(`test`, FINAL_2024, 라벨 동결일 2026-12-06)는 전처리·Feature 선택·하이퍼파라미터·임계값·보정 결정에 사용하지 않고 최종 평가 1회에만 사용했다.

실제 PD, 대출 상환 여부, 연중 실시간 위험도는 이 Target의 대상이 아니다.
