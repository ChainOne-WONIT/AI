# Target Specification

> 설계 기준선 v1.0 | 2026-12-07 | 구현 목표 및 검증 계약. 실측 완료 여부는 실행 보고서로 관리한다. 미확정 외부 의존성과 검증 실패는 차단 조건으로 취급한다. 산식·핵심 스키마는 원본 유지; 새 운영 기본안/enum은 사용자 승인 후 고정한다. 상세 실행 계약이 기존의 일반 설명보다 우선하며 API wire 규격(docs/api)은 AI 모델링 개발 완료 후 작성하며, 작성 전까지 API 관련 서술은 논리 계약이다.


## 1. Target Overview

Chain-One AI는 계약·고객·정정 기반 Feature 10개를 이용해 차기 사업연도의 재무위험 상태를 예측한다. LightGBM 이진분류 모델의 학습 단위는 기업 × 기준연도이며, Target은 영업 및 유동성 위험의 대리 지표(Proxy Target)이다. 따라서 예측 확률을 실제 대출 부도확률(PD)로 해석하지 않는다.

| 항목 | 확정 기준 |
|---|---|
| Feature | X1~X10 |
| 관측 기준일 | t년 12월 31일 |
| Target 사업연도 | t+1 |
| 위험 조건 | R1 OR R2 |
| Target | 0, 1, NULL (판정 불가) |
| Feature 기준연도 | 2020~2024 |
| Target 사업연도 | 2021~2025 |

## 2. Target Rules

### 2.1 R1 — 영업현금흐름 위험

- `operating_cashflow_risk_flag`: t+1년 영업이익과 영업활동현금흐름(OCF)이 모두 음수인 경우 1.
- R1 산식: `operating_profit_krw < 0 AND operating_cash_flow_krw < 0`.
- 영업이익 또는 OCF가 실제 0이면 해당 하위 조건은 0이다. 계정이 결측이거나 검증에 실패하면 해당 하위 조건은 NULL이다.
- AND의 세 값 논리를 적용한다. 하위 조건 하나가 확실히 거짓이면 다른 조건이 NULL이어도 R1=0이다. 둘 다 참이면 1, 나머지는 NULL이다.

| 영업이익 | OCF | R1 |
|---:|---:|---:|
| 200 | -100 | 0 |
| -50 | -100 | 1 |
| 0 | -100 | 0 |
| -50 | 0 | 0 |
| NULL | 100 | 0 |
| NULL | -100 | NULL |

### 2.2 R2 — 현금흐름 및 유동성 위험

- `liquidity_risk_flag`: t+1년 OCF가 음수이고 유동비율이 100% 미만인 경우 1.
- `current_ratio = current_assets_krw / current_liabilities_krw` (유동부채 양수 기준).
- `R2 = 1` if `operating_cash_flow_krw < 0 AND current_assets_krw < current_liabilities_krw`.
- OCF 적자 **상태**를 사용하며 적자 전환만을 요구하지 않는다. 지속적 적자도 포함한다.
- OCF=0 또는 유동비율=100%는 해당 조건을 충족하지 않는다.
- 실제 유동부채가 0이고 유동자산이 유효한 비음수이면 유동성 하위 조건은 0, 유동비율은 NULL이다.
- 유동자산·유동부채 음수 등 비정상 값은 검증 후 판정한다. 검증되지 않은 조건은 NULL이다.
- AND의 세 값 논리를 적용한다. 하위 조건 하나가 확실히 거짓이면 다른 조건이 NULL이어도 R2=0이다. 둘 다 참이면 1, 나머지는 NULL이다.

부채비율 및 당좌비율을 이용한 R3는 이번 Target 정의에 포함하지 않는다.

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

Target=0은 정의한 위험 조건의 미충족을 의미하며 기업의 전반적인 재무 안전성을 보장하지 않는다.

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

계정 ID, 계정명, 계정 상세정보, 당기 값 및 통화를 검증한다. 영업손실 및 음수 OCF는 실제 재무 값으로 보존한다. 계정의 미존재를 0으로 간주하지 않는다. 통화와 단위를 확인하고 KRW 환산 근거가 없는 값은 KRW로 저장하지 않는다.

통합 재무 CSV는 위 필수 재무계정 5개를 포함해 13개 컬럼으로 구성한다. `corp_code`, `corp_name`, `bsns_year`, `fs_div`, `rcept_no`, `financial_public_date`, `revenue_krw`, `operating_profit_krw`, `operating_cash_flow_krw`, `current_assets_krw`, `current_liabilities_krw`, `currency_code`, `financial_data_status`.

## 5. Financial Statement Policy

OFS(별도재무제표)를 우선 사용하고, OFS가 존재하지 않는 경우에만 CFS(연결재무제표)를 사용한다. 이는 공급사 법인 자체의 위험 평가를 우선하기 위함이다.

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

- 하나의 기업·사업연도·재무제표 버전에서 계정의 범위를 통일한다.
- OFS 일부 계정 결측을 CFS 계정으로 개별 보충하지 않는다.
- API 요청 실패와 재무제표 미존재를 구분한다.
- X3와 Target 각각 동일한 선택 우선순위를 적용한다. 시점별로 선택된 `fs_div`가 다를 수 있으므로 범위 차이를 기록·검증한다.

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
    C --> D[2026 재무제표 공개 후 라벨 생성]
```

- X3는 기준일까지 실제 공개된 최근 연간 매출액을 사용한다. 12월 결산법인의 t년 재무제표는 t+1년에 공개되므로 2024-12-31 기준일에는 일반적으로 2023년 매출액을 사용하고, 2023년 재무제표도 미공개이면 feature_spec.md §10의 최대 경과기간 내 이전 공개 재무제표를 검토한다.
- 재무제표 정정 버전 및 공개일을 검증하고, 기준일 이후 공개된 정보를 Feature에 사용하지 않는다.
- Target은 차기 사업연도 재무제표에서 생성한다. 실제 학습 시점까지 공개된 라벨만 학습에 사용한다.
- Target 정정 버전 선택 및 라벨 확정 기준일은 §11 정책을 적용한다. 과거 학습 재현 시 그 시점에 미공개된 라벨 정정본을 사용하지 않는다.
- 2025년 Feature에 대응하는 2026년 연간 Target은 현 수집 계획에서 제외한다.

### 6.1 수집 범위

| 데이터 | 범위 |
|---|---|
| 계약 | 확보된 전체 과거 계약데이터 (2017년 이전 체결 장기계약 포함 가능) |
| X7·X8 과거 비교 | 최소 2017년부터 |
| X3 매출액 | 2019~2024년 기본 수집 |
| Target 계정 | 2021~2025년 |
| 전체 재무데이터 | 2019~2025년 (7개 사업연도) |
| 기업 | 공급사 기업코드만 수집 |

공급사 약 1,900개를 기준으로 약 13,300개 기업·연도 조합이 예상되며, 조합당 필수 재무 값 5개를 기준으로 이론상 66,500개다. 실제 요청 수 및 확보 건수는 기업코드 고유성, 재무제표 존재 여부, OFS/CFS 요청, 재시도 및 캐시에 따라 달라진다. 고객사 재무제표 및 전체 기업 마스터 일괄 수집은 현재 범위에 포함하지 않는다.

## 7. Missing Value Policy

- 위험 조건 하나라도 확실히 충족되면 Target=1이다.
- 모든 위험 조건이 미충족으로 확정된 경우에만 Target=0이다.
- 판정할 수 없는 경우 NULL로 유지하며 최종 학습 데이터에서만 제외한다.
- 결측값을 0 또는 평균으로 대체하여 Target을 만들지 않는다.
- 판정 불가 및 검증 실패 원인을 별도 품질검증 결과에 기록한다.

### 7.1 클래스 불균형

실제 Target 분포 분석 후 처리 여부를 결정한다. 시간 기반 Train/Validation/Test 분리 후 Train의 클래스 비율을 확인하고 기본 학습과 클래스 가중치를 개발 fold에서 검토한다. SMOTE는 기본 미적용이며 별도 승인 시에만 Train에서 검토한다. 재표본화는 적용할 경우 Train에만 수행하고 Validation/Test의 실제 분포를 유지한다. 결측 라벨은 불균형 처리 대상이 아니다.

## 8. Target Output Schema

파일: `data/processed/splits/{run}/target_labels.csv` (실행별 기업 × 기준일당 1행, 14개 컬럼)

`{run}`은 `val_train`, `validation`, `final_train`, `test`이며 실행마다 label_cutoff_date와 Target을 분리 저장한다(§13). 단일 경로 `data/processed/target_labels.csv`는 생성하지 않는다.

복합 식별키: `corp_code + base_year + snapshot_date`.

| No. | Column | Type | NULL 허용 | 설명 |
|---:|---|---|:---:|---|
| 1 | `corp_code` | String | N | 기업코드 (8자리) |
| 2 | `base_year` | Integer | N | Feature 기준연도 |
| 3 | `snapshot_date` | Date | N | 관측 기준일 |
| 4 | `target_year` | Integer | N | 예측 대상 사업연도 |
| 5 | `target_financial_public_date` | Date | Y | 사용한 재무제표 공개일 |
| 6 | `fs_div` | String | Y | OFS/CFS |
| 7 | `operating_profit_krw` | Decimal | Y | 영업이익 |
| 8 | `operating_cash_flow_krw` | Decimal | Y | 영업활동현금흐름 |
| 9 | `current_assets_krw` | Decimal | Y | 유동자산 |
| 10 | `current_liabilities_krw` | Decimal | Y | 유동부채 |
| 11 | `operating_cashflow_risk_flag` | Int8 | Y | R1 |
| 12 | `liquidity_risk_flag` | Int8 | Y | R2 |
| 13 | `target` | Int8 | Y | 최종 재무위험 여부 |
| 14 | `target_status` | String | N | 판정 상태 |

유동비율은 Python에서 계산하며 별도 컬럼으로 저장하지 않는다. 재무금액은 data_dictionary의 Decimal 직렬화 계약을 따른다.

### 8.1 Target Status

| 상태 | 의미 |
|---|---|
| `CONFIRMED_NORMAL` | R1과 R2 모두 0 |
| `CONFIRMED_RISK` | 위험 판정 확정, 양쪽 위험 조건 판정 가능 |
| `PARTIAL_CONFIRMED_RISK` | 일부 필요한 정보 결측에도 위험 확정 |
| `INSUFFICIENT_DATA` | 정보 부족으로 판정 불가 |
| `FINANCIAL_NOT_FOUND` | 재무제표 미확보 |
| `INVALID_FINANCIAL_DATA` | 재무데이터 검증 실패로 판정 불가 |

유효한 위험 조건이 확정된 경우 다른 조건의 결측으로 위험 라벨을 삭제하지 않는다. 검증 실패의 세부 원인은 품질검증 결과에서 보존한다.

### 8.2 Feature와 Target JOIN

```mermaid
flowchart TD
    A[feature_snapshot.csv: 14 columns] --> C[1:1 JOIN]
    B[target_labels.csv: 14 columns] --> C
    C --> D[Target NULL 제외]
    D --> E[training_dataset.csv: 16 columns]
```

JOIN Key: `corp_code + base_year + snapshot_date`. 각 데이터셋에서 복합 키의 고유성을 확인하고, Feature 관측 모집단을 기준으로 라벨 미매칭 건을 기록한 후 판정 불가 행을 제외한다. 최종 학습 CSV는 식별정보 5개, Feature 10개, Target 1개로 구성한다. t+1 재무계정, 위험 플래그, 공개일 및 라벨 상태는 모델 입력에서 제외한다.

## 9. Target Validation

| No. | 검증 항목 | 완료 기준 |
|---:|---|---|
| 1 | Target 자료형 | 0, 1 또는 NULL |
| 2 | 복합 키 | 중복·결측 0건 |
| 3 | Target 사업연도 | base_year + 1 |
| 4 | R1 | 영업이익 < 0 AND OCF < 0 및 세 값 논리 일치 |
| 5 | R2 | OCF < 0 AND 유동자산 < 유동부채 및 세 값 논리 일치 |
| 6 | Target 논리 | R1 OR R2 및 세 값 논리 일치 |
| 7 | 결측값 | 실제 0과 구분 |
| 8 | 재무제표 | OFS/CFS 계정 혼합 없음 |
| 9 | 계정·통화 | 매핑 및 단위 검증 |
| 10 | Feature 시점 | 미래 재무정보 유입 없음 |
| 11 | JOIN | 의도하지 않은 행 증식 0건 |
| 12 | 학습 데이터 | Target NULL 0건 |
| 13 | 클래스 분포 | 전체 및 연도별 비율 산출 |
| 14 | 재무데이터 확보율 | 기업·연도·계정별 확인 |
| 15 | 재현성 | 동일 입력 및 설정으로 동일 라벨 |
| 16 | 학습 시점 | 미공개 라벨 사용 금지 |

## 10. Implementation Notes

§1의 7개 주요 설계 결정은 확정되었으며, 관련 설계 문서(architecture, data_inventory, data_dictionary, data_mapping, feature_spec)에 동기화하였다. 다음 사항은 실제 재무데이터 수집·검증 과정에서 확인한다.

- 전체 수집에서 OpenDART API의 필수 재무계정 5개 확보율과 변경된 Target의 판정 가능률 및 분포.
- 과거 시점 재무제표 버전 및 공개일 재현 가능성, Target 정정본 선택 기준.
- 초기 12월 결산법인 제한의 실제 적용 가능성 및 제외 규모.
- 2019년 이전 추가 수집 필요성 및 feature_spec.md §10의 최대 경과기간 정책 검증.
- 실제 공급사 기업 수, 계정 확보율, Target 분포 및 불균형 처리 필요성.

Issue #5(로드맵 단계 4) 파일럿 실측 결과를 반영해 R1과 필수 재무계정을 변경했다. 파일럿의 판정 가능 236건 중 양성은 53건(22.46%)이었다. R2 단독 양성이 0건이므로 전체 수집 후 R2의 독립적인 기여와 조건별 분포를 재검증한다. [파일럿 실측 결과](data_inventory.md#8-수집-및-개발-단계별-산출물)

## 11. 라벨 시점 및 모집단 정책 (로드맵 단계 13~15)

- 초기 모델은 12월 결산법인으로 제한한다. 결산월을 확인할 수 없거나 비12월 결산인 경우 별도 기록 후 제외한다. 결산월·회계기간 근거는 보조 보고서에 보존한다.
- Feature 모집단은 feature_spec.md §10을 따른다. 대상 스냅샷마다 라벨 행을 생성하고, 미확보 및 판정 불가는 NULL로 기록한다.
- 학습 또는 검증 시점별 `label_cutoff_date`를 설정한다. 해당 일자까지 공개된 차기 사업연도 재무제표 중 OFS 우선 및 동일 범위 내 최신 확인 버전을 사용한다. 이후 정정본을 소급 사용하지 않는다. 최종 Test 정답은 별도로 고정한 평가 데이터 동결일 기준으로 생성한다.
- `reports/targets/target_provenance_{run}.csv`에 스냅샷 키, target_year, 선택 rcept_no, fs_div, 공개일, label_cutoff_date, 제외 및 선택 근거를 보존한다. 복합키 중복을 방지하고 실행별 보고서를 분리한다.
- 16열 training_dataset.csv 자체에는 공개일이 없으므로 시계열 분할 시 target_labels.csv 및 provenance를 키로 연결하여 학습 가능 여부를 판정한다. 모델 입력에는 해당 보조정보를 넣지 않는다.
- 2024년 말 Test 예측의 예시: 2020~2022년 Feature에 대응하는 라벨 중 2024-12-31까지 공개된 값만 최종 학습 후보로 허용한다. 2023년 Feature의 2024년 Target은 일반적으로 2025년에 공개되므로 2024년 말 튜닝에 사용하지 않는다. 실제 공개일을 반드시 검사한다.
- 모델 선택 및 튜닝은 이전 시점의 expanding-window 검증에서만 수행하며, 구체적인 fold 및 평가 가능성은 로드맵 단계 15에서 데이터 확보 결과로 확정한다. 검증 표본이 부족하면 성능의 불확실성을 명시하고 Test를 튜닝에 사용하지 않는다.

## 12. 초기 시계열 평가 계획 (로드맵 단계 15에서 실측 확정)

| 역할 | Feature 기준연도 | 시점 제약 |
|---|---|---|
| 검증용 Train | 2020 | 2022-12-31까지 공개된 라벨만 |
| Validation | 2022 | 2024-12-31까지 공개된 평가 라벨만 |
| 최종 Train | 2020~2022 | 2024-12-31까지 공개된 라벨만 |
| Test | 2024 | 별도 평가 동결일까지 공개된 2025년 라벨 |

2023년 Feature 라벨은 2024년 말 모델의 학습·튜닝에서 제외한다. 위 연도는 후보이며 실제 공개일, 양성 수, 검증 가능성을 확인한다. 검증 예측은 해당 기준일에 학습 가능한 정보만 사용한다. 보정·등급 경계는 Test와 분리한 개발 데이터에서만 결정하며 표본이 부족하면 보정 또는 등급 정책의 검증 부족을 명시한다.


## 13. 최종 라벨 생성·평가 실행 계약

1. 스냅샷 모집단과 동일 키를 사용하고 `target_year=base_year+1`로 고정한다. 결산월·회계기간을 확인한 12월 결산법인만 적격이다. 미확정/비12월 결산을 임의로 12월로 대체하지 않는다.
2. label_cutoff_date까지 공개된 target_year의 재무 버전 중 OFS 우선, 같은 범위 최신 검증 버전을 선택한다. 존재하지만 일부 계정 결측인 OFS를 CFS로 대체하지 않는다. 공개일 미확정/이후 공개 버전은 사용할 수 없다. 타깃 계정 자체의 결측과 재무제표 미확보를 구분한다.
3. 계정 유효성 검사 후 R1, R2에 세 값 논리를 적용한다. 영업이익과 OCF 음수는 실제 값으로 인정하고 유동자산/부채 음수 또는 외화/단위 미확정은 해당 조건 NULL 처리한다. OCF가 비음수로 확인되면 R1=R2=0(다른 계정 NULL 가능).
4. 상태 우선순위: 재무제표 미확보 FINANCIAL_NOT_FOUND; 선택 불가/검증 실패로 판정 불능 INVALID_FINANCIAL_DATA; 선택 가능한 재무에서 R1/R2 결과 모두 확정 및 Target=0 CONFIRMED_NORMAL, Target=1 CONFIRMED_RISK; 하나의 조건 NULL이나 Target=1이면 PARTIAL_CONFIRMED_RISK; 나머지 INSUFFICIENT_DATA. 라벨이 확정되는 경우 오류/결측만으로 삭제하지 않으며 원인을 provenance에 기록한다.
5. 14열 target_labels는 스냅샷마다 한 행. 실제 라벨 cutoffs가 다른 실행은 별도 경로/manifest로 저장한다. 16열 학습 CSV는 해당 실행의 적격 Feature/Target 1:1 키 JOIN 후 target NULL 및 전 피처 NULL 제외. 누락·제외 수를 연도별 보고한다.
6. 시계열 기본 계획은 §12를 따른다. 검증 2022-12-31 예측 시 학습 라벨 cutoff=2022-12-31; Validation 정답 평가 동결일=2024-12-31. 최종 2024-12-31 모델 학습 라벨 cutoff=2024-12-31. Test 정답 동결일은 실제 확보된 시점 근거를 바탕으로 Test 평가 전 고정한다(제안 기본 2026-12-06, 실제 데이터 및 승인 확인 필요). 검증용 라벨과 최종 학습 라벨을 동일 파일에 덮어쓰지 않는다. 저장 경로는 `data/processed/splits/{run}/`이며 실행 목록은 `reports/split_manifest.csv`에 기록한다.
7. 2023 기준연도는 2024년 말 평가의 학습/튜닝에 사용하지 않는다. 실측 공개일·양성 수에 의해 fold 불가능하면 개발 범위에서 대안을 검토하고 Test는 그대로 격리한다. 최소 2개 클래스 미확보는 학습/평가 중단 또는 지표 미정 사유로 보고한다.
8. 최종 모델(역사적 Test 예측 모델)과 향후 배포용 재학습 모델은 버전 및 성능 근거를 구별한다. Test 이후 배포 모델 재학습은 별도 승인·새 평가 계획이 필요하다. 데이터 확대는 기존 Test의 반복 튜닝 수단으로 사용하지 않는다.

### 13.1 학습 차단 및 증거 보존

현재 원천 수집 보고는 결산월 및 버전별 공개일의 완전한 확인을 보장하지 않는다. STEP 7은 금액 통합을 수행하되 STEP 8에서 결산월·공개일 근거를 검증/보완한다. 근거 부재로 적격 표본이 부족하면 모델 학습을 강행하지 않고 차단 사유와 필요한 추가 수집 범위를 제시한다. 실제 PD, 대출 상환 여부, 연중 실시간 위험도는 이번 타깃이 아니다.

### 13.2 모델링 적용 조건 (STEP 16 이후)

STEP 13~15 EDA 결과를 반영한 다음 STEP의 적용 조건이다. 본 단계에서는 학습·튜닝을 수행하지 않는다.

1. Feature는 X1~X10 전체를 유지한다. EDA 결과(단변량 AUC 등)만으로 Feature를 제거하지 않는다.
2. 결측은 대체하지 않고 LightGBM 네이티브 결측 처리를 사용한다. Feature NULL과 0의 구분을 유지한다.
3. 이상치 제거·winsorization 및 SMOTE 등 재표본화는 적용하지 않는다.
4. 클래스 가중치는 개발 fold `DEV_2022`(val_train → validation)에서만 기본 학습과 비교한다. Test로 선택하지 않는다.
5. 상관성이 높은 Feature(예: X4–X5, X4–X6)는 제거하지 않고 유지한다.
6. X3 매출 범위 차이(계약 금액과 매출 범위 불일치)는 품질 진단에만 활용하며 Feature 값 보정·행 제외에 사용하지 않는다.
7. Test(`test`, FINAL_2024, 라벨 동결일 2026-12-06)는 동결을 유지한다. 전처리·Feature 선택·하이퍼파라미터·임계값·보정 결정에 사용하지 않고 최종 평가 1회에만 사용한다.
