# Feature Specification

> 최종본 | Feature 버전 `feature_spec_v1.0` | 모델 `fin_risk_lgbm_v1.0.0`. 구현: `src/chainone/features/`.

## 1. 목적 및 구성

LightGBM 이진분류 모델에 입력하는 계약·고객·정정 기반 Feature 10개를 정의한다. 원천은 통합 계약·정정 CSV와 OpenDART 재무데이터이다. 실제 매출이나 전체 거래처가 아니라 공시에서 관측 가능한 계약을 기반으로 한 추정 지표이다.

![Feature·Target 설계](images/feature_target.png)

| ID | Feature | 설명 | 기간 |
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

## 2. 설계 결정

| 번호 | 항목 | 결정 |
|---|---|---|
| 1 | 계약 상태 | 기준일까지 확인 가능한 최신 유효 계약 버전 |
| 2 | 연간 계약 기여금액 | 계약기간 일수 비례 배분 |
| 3 | 매출액 | 기준일까지 공개된 최근 연간 재무제표 매출액(최대 2년 전) |
| 4 | 고객별 금액 | 연간 배분 계약금액 |
| 5 | 고객 식별 | 식별 가능한 단일 고객 중심 집계 |
| 6 | 집중도 변화 | 현재 HHI − 3년 전 HHI |
| 7 | 신규 고객 | 직전 3년 비교 |
| 8 | 주요 정정 | 증액·감액 모두 포함 |
| 9 | 결측 | NULL과 0을 구분하고 NULL 유지 |

## 3. 공통 관측 및 집계 기준

데이터 단위는 기업 × 기준일이다. 기준일은 기준연도 t의 12월 31일(연말 종료)이며 Target은 t+1 사업연도이다. Feature 기준연도는 2020~2024년이다.

| 구분 | 2024년 기준 예시 |
|---|---|
| 기준일 | 2024-12-31 |
| 최근 3년 | 2022-01-01 ~ 2024-12-31 |
| 최근 1년 | 2024-01-01 ~ 2024-12-31 |
| 3년 전 비교연도 | 2021-01-01 ~ 2021-12-31 |
| 신규 고객 비교기간 | 2021-01-01 ~ 2023-12-31 |
| Target 사업연도 | 2025 |

```mermaid
flowchart TD
    A[통합 계약 CSV] --> D[기준일 공개정보 필터 및 계약 버전 선택]
    B[통합 정정 CSV] --> E[기준일 공개 정정 이벤트 선택]
    C[재무 기준일 금액 버전] --> F[기준일까지 공개된 연간 매출액 선택]
    D --> G[계약 및 고객 피처 X1-X8]
    F --> G
    E --> H[정정 피처 X9-X10]
    G --> I[기업별 Feature Snapshot]
    H --> I
    I --> J[LightGBM 입력 X1-X10]
```

### 3.1 계약 상태 선택

- `supplier_corp_code`와 `original_rcept_no`로 같은 계약을 식별한다. 최초공시와 정정공시를 독립 계약으로 중복 집계하지 않는다.
- `public_date_confirmed`가 기준일 이하인 공시만 사용한다(기준일 당일 포함). 공개일이 불확실한 공시는 제외하고 기록한다.
- 기준일 당시 공개된 연결 버전 중 최신 유효 버전을 선택한다(`temporal.select_contract_versions`). 최초공시가 미공개이거나 순서 미확정·체인 단절·순번 중복이면 그룹을 보류한다.
- 최초공시번호가 NULL인 행들을 같은 계약으로 묶지 않는다. 미연결 정정공시는 X1~X8의 독립 계약으로 편입하지 않는다.
- X9, X10은 계약 상태가 아니라 개별 정정 이벤트(`rcept_no`)를 집계한다.

예: 2022년 최초공시 100억원(50%), 2023년 정정 150억원(75%), 2024년 정정 80억원(40%), 2025년 정정 50억원(25%)인 경우 2024년 말에는 80억원, 40%, 고유 계약 1건을 사용한다.

### 3.2 연간 배분 공통 규칙

X3~X5의 금액은 해당 연도와 계약기간의 중첩 일수에 비례하여 배분한다. X6~X8의 거래 관측에도 해당 연도 계약기간 중첩을 사용한다. 해당 연도 이전에 시작한 장기계약도 중첩되면 포함한다.

- 전체 계약기간 일수 D = 종료일 − 시작일 + 1.
- 연도 중첩 일수 d = max(0, min(종료일, 연도말) − max(시작일, 연도초) + 1).
- 연간 기여금액 C = 계약금액 A × d / D.
- 일수는 실제 일수(윤년 포함), 금액은 Decimal로 계산한다.
- 날짜 누락, 종료일이 시작일보다 빠른 경우, 유효하지 않은 금액은 추정하지 않는다(§9.1).
- 이 금액은 기간 균등 배분 추정치이며 회계상 실제 매출액과 다르다.

## 4. 계약 피처

X1·X2는 최초공시 공개일이 [t−2년 1월 1일, t년 12월 31일]에 속하는 계약을 선정한 후 기준일까지의 최신 유효 버전 비율을 사용한다.

### X1. max_contract_ratio_3y

- 원천: `integrated_contracts.csv` — `contract_to_revenue_pct`, 계약 식별 및 공개일 컬럼.
- 산식: max(R_i) / 100. R_i는 최근 3년 대상 고유 계약의 최신 유효 매출대비 비율(%).
- 예: 35%, 70%, 150%, 45%, 80% → 1.50.
- 자료형: Float64, 0 이상 또는 NULL. 비율 검증 실패(원천 품질 불일치·단위 이상)는 제외하고, 유효 비율이 없으면 NULL.

### X2. contract_ratio_over_100_count

- 원천: `integrated_contracts.csv` — `contract_to_revenue_pct`, `original_rcept_no`.
- 산식: sum(1[R_i >= 100]). 정확히 100%도 포함한다.
- 예: 35%, 100%, 150%, 45%, 80% → 2건.
- 자료형: Int64, 0 이상의 정수 또는 NULL. 대상 계약이 없음이 확인되면 0, 판정 불가능하면 NULL.

### X3. annual_revenue_contribution

- 원천: `integrated_contracts.csv` — `contract_amount_krw`, `contract_start_date`, `contract_end_date`; 재무 기준일 금액 버전(`eligibility.x3_denominator`).
- 산식: sum(C_i,t) / Revenue_available.
- 분모: 기준일까지 실제 공개된 가장 최근 사업연도 재무제표의 양수 매출액(OFS 우선, 해당 연도 OFS가 없을 때만 CFS). 매출액 사업연도가 기준연도보다 2년 초과 오래되었거나, 선택된 재무제표의 매출액이 무효이면 NULL이며 다른 범위의 계정으로 보충하지 않는다. 12월 결산법인은 기준일에 t년 재무제표가 공개되지 않으므로 일반적으로 t−1년 매출액을 사용한다. 공시상 `supplier_revenue_krw`는 사용하지 않는다.
- 예: 계약금액 300억원, 전체 기간 1,095일, 해당 연도 중첩 365일, 매출액 500억원 → 기여금액 100억원, X3 = 0.20.
- 자료형: Float64, 0 이상(1 초과 가능) 또는 NULL. 양수 분모가 없으면 분자가 0이어도 NULL. 중첩 계약 없음이 확인되면 분자 0.

## 5. 고객 피처

### 5.1 공통 고객 식별 및 금액 집계

`buyer_identity_key`로 유효한 고객을 식별한다. A_j는 해당 연도 고객 j에 귀속 가능한 연간 배분 계약금액 합계, s_j = A_j / sum(A_k)이다. 고객은 기준일 시점 근거가 있는 표기(`POINT_IN_TIME_USABLE`)만 사용하며, 별칭·유사명·사명변경·합병 후속명처럼 미래 근거가 필요한 매핑은 차단한다(`CUSTOMER_TIME_UNCERTAIN`).

| 고객 유형 | X4·X5 금액 | X6·X8 고객 집합 |
|---|---|---|
| 식별 가능한 단일 기업·공공기관·해외기업 | 포함 | 포함 |
| 미공개·설명형·식별 불가 | 제외 | 제외 |
| 복수 고객 | 제외 | 제외 |

수요기관·원발주처 등을 자동으로 계약상대방으로 간주하지 않는다. 복수 고객에게 전체 계약금액을 반복 배정하거나 균등 배분하지 않는다. 식별 불가·복수 고객 계약도 X1~X3에는 사용한다. 고객 피처는 식별 및 금액 귀속이 가능한 공시 계약에 한정된 추정 지표이다.

### X4. customer_concentration_hhi

- 산식: HHI_t = sum(s_j²). 검증된 양수 고객 귀속 금액 기준.
- 자료형: Float64, 0 초과 ~ 1 또는 NULL. 유효 금액 합계가 0 이하이면 NULL.

### X5. top_customer_ratio

- 산식: max(s_j). 집계 금액은 X4와 같다.
- 자료형: Float64, 0 초과 ~ 1 또는 NULL.

### X6. customer_count

- 산식: |B_t| (해당 연도 계약기간이 중첩되는 식별된 단일 고객 집합의 크기).
- 금액 결측은 고객 수 제외 사유가 아니다.
- 자료형: Int64, 0 이상의 정수 또는 NULL.

**X4~X6 예시:** 고객별 연간 배분 금액이 60억, 30억, 10억원이면 HHI = 0.46, 최대 고객 비중 = 0.60, 고객 수 = 3이다.

### X7. concentration_change_3y

- 산식: HHI_t − HHI_(t−3). 각 연도의 HHI는 해당 연도말에 공개된 데이터로 독립 계산한다.
- 예: 2021년 HHI 0.25, 2024년 HHI 0.65 → +0.40.
- 자료형: Float64, −1 ~ 1 또는 NULL. 어느 한 연도의 HHI라도 계산 불가하면 NULL.

### X8. new_customer_ratio

- B_t는 현재 연도 고객 집합, B_history는 직전 3개 연도 각 연도말 독립 관측의 합집합이다. 각 연도의 관측 기준은 X6과 같다.
- 산식: |B_t \ B_history| / |B_t|.
- 예: 2024년 고객 4곳 중 2021~2023년에 관측되지 않은 고객 2곳 → 0.50.
- 자료형: Float64, 0 ~ 1 또는 NULL. 현재 고객이 없거나 과거 관측을 확인할 수 없으면 NULL.
- 실제 최초 거래 고객이 아니라 직전 3년간 공시에서 관측되지 않은 고객이다.

## 6. 정정 피처

기준일까지 공개된 최근 3년 정정 이벤트 중 연결되어 있고 정정 전·후 계약 총액이 검증된 이벤트(`AMOUNT_VERIFIED`, `event_usage=USED`)를 집계한다(`temporal.select_correction_events`).

공통 변경률: r_i = (정정 후 계약 총액 − 정정 전 계약 총액) / 정정 전 계약 총액.

정정 전 금액 > 0, 정정 후 금액 ≥ 0이어야 한다. 정정 후 0원이 검증된 경우 −1이다. 미연결 정정(`EXCLUDED_UNLINKED`), 원본·직전 공시가 기준일에 미공개인 정정, 동일 사건 재공시(`DUPLICATE_REDISCLOSURE`)는 집계하지 않는다. 정정 전 금액을 검증할 수 없는 `UNVERIFIED` 후보는 통합 CSV에 금액이 없으므로 포함되지 않는다.

### X9. major_contract_correction_count

- 산식: sum(1[abs(r_i) >= 0.5]). 증액·감액 모두, 정확히 50%도 포함한다. 정정공시당 최대 1건.
- 자료형: Int64, 0 이상의 정수 또는 NULL.

### X10. max_contract_amount_change_rate

- 산식: i* = argmax(abs(r_i)), X10 = r_i*. 원래 부호를 유지한다.
- 절대 변경률 동률 시 감액을 우선하고, 같은 부호·값이면 공개일 및 접수번호 순으로 결정론적으로 선택한다.
- 자료형: Float64, −1 이상, 상한 없음, 또는 NULL.

| 정정 전(억원) | 정정 후(억원) | 변경률 |
|---:|---:|---:|
| 100 | 120 | +20% |
| 100 | 40 | −60% |
| 200 | 300 | +50% |
| 100 | 30 | −70% |

예시 결과: X9 = 3, X10 = −0.70.

## 7. 결측 및 예외 처리

| ID | 0의 의미 | NULL의 의미 |
|---|---|---|
| X1 | 확인된 최대 계약 비율 0 | 유효 비율 없음 |
| X2 | 100% 이상 계약 없음 확인 | 비율 판정 불가 |
| X3 | 연간 기여금액 없음 확인 | 금액·기간·매출액 계산 불가 |
| X4 | 해당 없음 | 집중도 계산 불가 |
| X5 | 해당 없음 | 최대 비중 계산 불가 |
| X6 | 관측된 고객 없음 확인 | 고객 식별 불가 |
| X7 | HHI 변화 없음 | 비교 HHI 계산 불가 |
| X8 | 신규 고객 없음 확인 | 현재 고객 없음 또는 이력 확인 불가 |
| X9 | 주요 금액 정정 없음 확인 | 변경률 판정 불가 |
| X10 | 금액 변경 없음 확인 | 정정금액 판정 불가 |

- `__DART_NULL__`은 결측값으로 변환한다. 0 또는 평균으로 대체하지 않는다.
- 0은 관측 범위 안에서 해당 이벤트가 없음을 확인한 경우(`NO_EVENTS_CONFIRMED`, `n_total=0`) 또는 계산된 값일 때만 사용한다.
- 정정 이벤트가 하나도 없는 것이 확인되면 X9=0, X10=0이다. 유효 금액 이벤트가 0개이고 금액 미확정 정정(`AMOUNT_CHANGE_UNDETERMINED`)이 있으면 둘 다 NULL이다.
- 유효 부분집합으로 계산 가능한 Feature는 값과 PARTIAL 상태를 반환하고, 유효 부분집합이 없거나 분모·필수 과거 범위가 불명확하면 NULL이다.
- 원천 이상치는 제거·Winsorization하지 않는다.
- 전 Feature NULL인 스냅샷은 학습·추론 대상에서 제외한다.

## 8. Feature Snapshot 스키마

파일: `data/features/feature_snapshot.csv` (4,105행 × 14열, 기업 × 기준일당 1행)

| 순서 | 컬럼 | 논리 자료형 | 역할 | NULL 허용 |
|---:|---|---|---|---|
| 1 | corp_code | String | 기업 식별 | N |
| 2 | corp_name | String | 기업명 | Y |
| 3 | base_year | Integer | 기준연도 | N |
| 4 | snapshot_date | Date | 관측 기준일 | N |
| 5 | max_contract_ratio_3y | Float | X1 | Y |
| 6 | contract_ratio_over_100_count | Integer | X2 | Y |
| 7 | annual_revenue_contribution | Float | X3 | Y |
| 8 | customer_concentration_hhi | Float | X4 | Y |
| 9 | top_customer_ratio | Float | X5 | Y |
| 10 | customer_count | Integer | X6 | Y |
| 11 | concentration_change_3y | Float | X7 | Y |
| 12 | new_customer_ratio | Float | X8 | Y |
| 13 | major_contract_correction_count | Integer | X9 | Y |
| 14 | max_contract_amount_change_rate | Float | X10 | Y |

복합 식별키: `corp_code + base_year + snapshot_date` (`target_labels.csv`와의 JOIN 키). `base_year`와 기준일의 연도가 일치한다. LightGBM 입력은 X1~X10만 사용한다.

### 8.1 모집단

기준일까지 공급사로 확인되고 최근 3년 공개 이벤트 또는 해당 연도 중첩 계약이 관측된 기업 중, 사업연도별 결산월이 12월로 확인된 기업이다. 후보 4,405개 중 결산월 미확인 232, 비12월 51, 결산월 보류 10, 전 Feature NULL 7을 제외해 4,105개이다.

| 기준연도 | 2020 | 2021 | 2022 | 2023 | 2024 |
|---|---:|---:|---:|---:|---:|
| 스냅샷 수 | 745 | 789 | 837 | 859 | 875 |

### 8.2 Feature 분포 (전체 4,105행)

| Feature | 유효 | NULL 비율 | 0 건수 | 최소 | 중앙값 | 최대 |
|---|---:|---:|---:|---:|---:|---:|
| X1 | 3,539 | 13.8% | 0 | 0.0005 | 0.244 | 121.31 |
| X2 | 4,024 | 2.0% | 3,625 | 0 | 0 | 123 |
| X3 | 3,845 | 6.3% | 482 | 0 | 0.170 | 1,185.36 |
| X4 | 2,233 | 45.6% | 0 | 0.068 | 0.858 | 1.0 |
| X5 | 2,233 | 45.6% | 0 | 0.106 | 0.923 | 1.0 |
| X6 | 2,769 | 32.6% | 507 | 0 | 1 | 36 |
| X7 | 1,404 | 65.8% | 370 | −0.897 | 0 | 0.913 |
| X8 | 2,262 | 44.9% | 1,195 | 0 | 0 | 1.0 |
| X9 | 1,779 | 56.7% | 1,644 | 0 | 0 | 7 |
| X10 | 1,779 | 56.7% | 1,242 | −0.926 | 0 | 4.338 |

X1이 10을 넘는 값은 원천 공시 비율과 계약금액/공시 매출이 일치하는 실제 값이다. X3이 10을 넘는 값은 주로 공시 매출(연결 기준 등)보다 OFS 매출이 작은 범위 차이와 매출 규모가 작은 기업에서 나온다.

## 9. 커버리지 및 상태

Feature별 상태(`reports/features/feature_status.csv`): COMPLETE / PARTIAL / NO_EVENTS_CONFIRMED / UNAVAILABLE. 스냅샷 단위 커버리지(`reports/feature_quality.csv`):

| 지표 | 산식 |
|---|---|
| buyer_count_coverage | 식별 가능한 고객이 있는 대상 계약 수 / 고객 집계 대상 계약 수 |
| buyer_amount_coverage | 고객에게 귀속 가능한 연간 배분 금액 / 전체 유효 연간 배분 금액 |
| contract_ratio_coverage | 유효 비율 계약 수 / X1·X2 대상 계약 수 |
| contract_period_coverage | 유효 기간 계약 수 / 기간 검증 대상 계약 수 |
| correction_amount_coverage | 유효 금액 변경 이벤트 수 / 금액 변경 검토 대상 이벤트 수 |
| coverage_status | COMPLETE 68 / PARTIAL 4,037 / UNAVAILABLE 7 |

분모가 0이면 커버리지는 NULL이다. 커버리지 지표는 모델 Feature로 추가하지 않으며 커버리지 임계값으로 스냅샷을 제외하지 않는다.

### 9.1 계약기간 불확실성

- 기준일에 SELECTED인 계약 중 시작·종료일이 결측이거나 종료일이 시작일보다 빠른 계약은, 알려진 날짜로 해당 연도와 중첩될 수 있고 최초공시가 최근 3년 창에 있으면 '중첩 판정 불가'로 본다. 기준일에 보류된 계약 그룹은 최초공시가 같은 창에 있거나 최초공시 기간이 해당 연도와 중첩되면 '중첩 판정 불가'로 본다.
- '중첩 판정 불가' 계약이 있으면 X3·X6의 실제 0을 확정하지 않는다. 유효 중첩 계약이 있으면 그 부분집합으로 계산하고 PARTIAL(`PERIOD_OR_HELD_UNKNOWN`), 없으면 NULL이다. X4·X5·X7·X8도 같은 사유를 PARTIAL로 기록한다.
- 실제 중첩 없음(유효 기간 계약이 모두 연도 밖이고 판정 불가 계약 없음)은 X3=0, X6=0(NO_EVENTS_CONFIRMED)이다.
- 적격성 단계(`feature_availability.csv`)와 Feature 생성(`feature_status.csv`)은 같은 함수(`eligibility.snapshot_features`)의 상태를 사용한다.

## 10. 학습·추론 일관성

- 학습(`data_pipeline.py --stage features`)과 추론(`chainone.api.inference.compute_features`)은 같은 함수(`eligibility.evaluate` → `snapshot.build_features`)로 Feature를 계산한다. 원천 데이터 JSON에서 계산한 X1~X10이 `feature_snapshot.csv`와 같음을 확인했다.
- 연말 기준일만 지원한다.

## 11. 검증

`reports/features/feature_checks.csv` 53항목 PASS: 스키마·컬럼 순서, PK 중복·결측, 값 범위, NULL·0과 상태 일치, 원천 공개일 ≤ 기준일, 계약·정정 중복 집계, 시점 검증(`asof_` 접두).

산식 기준 사례:

| 사례 | 기대값 |
|---|---|
| 원천 비율 99.9, 100, 150% | X1=1.5, X2=2 |
| 동일 계약 최초 100억→80억→기준일 이후 50억 | 기준일 80억 1건 |
| 당일 계약 1일, 해당 연도 포함 | 기여금액=전체 계약금액 |
| 고객 금액 60/30/10 | HHI=0.46, 최대=0.6, 고객수=3 |
| HHI 0.65와 3년 전 0.25 | X7=0.40 |
| 현재 고객 4곳, 과거 미관측 2곳 | X8=0.5 |
| 정정률 +0.5, −0.5, +0.2 | X9=2, X10=−0.5 |
| 정정 전 100→후 0 | X9=1, X10=−1 |
| 재무 매출 공개일이 기준일 이후 | 해당 버전 사용 금지 |
| 미래 합병/별칭/정정 추가 | 기존 과거 Feature 불변 |
