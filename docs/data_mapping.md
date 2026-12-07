# Data Mapping

> 설계 기준선 v1.0 | 2026-12-07 | 구현 목표 및 검증 계약. 실측 완료 여부는 실행 보고서로 관리한다. 미확정 외부 의존성과 검증 실패는 차단 조건으로 취급한다. 산식·핵심 스키마는 원본 유지; 새 운영 기본안/enum은 사용자 승인 후 고정한다. 상세 실행 계약이 기존의 일반 설명보다 우선하며 API wire 규격(docs/api)은 AI 모델링 개발 완료 후 작성하며, 작성 전까지 API 관련 서술은 논리 계약이다.


Chain-One-AI | 데이터 통합 명세

## 1. Data Integration Overview

자체 local data preprocessing에서 확보한 정제 CSV 23개(Tables 10개, Mappings 6개, Quality 7개)를 입력 데이터로 보존한다. 계약·정정 통합에는 9개 고유 원천 CSV를 직접 활용하고 재무 기업명 JOIN에 기업 마스터 1개를 추가 활용한다. 재무 원천은 기존 OpenDART JSON 수집 결과를 사용한다.

```mermaid
flowchart TD
    A[자체 local data preprocessing] --> B[Contract Integration]
    A --> C[Correction Integration]
    D[OpenDART 재무데이터] --> E[Financial Integration]
    B --> F[integrated_contracts.csv - 26 columns]
    C --> G[integrated_corrections.csv - 11 columns]
    E --> H[integrated_financials.csv - 13 columns]
    F --> I[Data Integration Validation]
    G --> I
    H --> I
    I --> J[Feature and Target Engineering]
```

계약·정정·재무 통합 CSV의 컬럼 구성은 확정된 설계이며, 재무데이터의 실제 API 계정 매핑과 물리 자료형은 수집 결과에 따라 검증한다. 계약·정정 통합은 이전 실행 보고 기준 완료이며 재무 통합 이후는 구현 대상이다.

## 2. Integrated Contracts Mapping

- 출력 경로: `data/interim/integrated_contracts.csv`
- 기준 테이블: `contract_versions.csv`
- PK: `rcept_no`
- 데이터 단위: 공시 버전당 1행
- 예상 규모: 65,747행 × 26열 (본문 미존재 6행 제외)

### 2.1. 컬럼 매핑

| No. | 출력 컬럼 | 원천 CSV | 원천 컬럼 |
|---:|---|---|---|
| 1 | rcept_no | contract_versions | rcept_no |
| 2 | original_rcept_no | contract_versions | original_rcept_no |
| 3 | previous_version_rcept_no | contract_versions | previous_version_rcept_no |
| 4 | supplier_corp_code | contract_versions | supplier_corp_code |
| 5 | supplier_name | disclosure_list | corp_name |
| 6 | report_nm | disclosure_list | report_nm |
| 7 | filing_role | contract_versions | filing_role |
| 8 | version_seq | contract_versions | version_seq |
| 9 | previous_version_status | contract_versions | previous_version_status |
| 10 | link_status | contract_versions | link_status |
| 11 | public_date_confirmed | contract_versions | public_date_confirmed |
| 12 | public_date_status | contract_versions | public_date_status |
| 13 | item_name | contract_text | item_name |
| 14 | contract_date | contract_text | contract_date |
| 15 | contract_start_date | contract_versions | contract_start_date |
| 16 | contract_end_date | contract_versions | contract_end_date |
| 17 | contract_amount_krw | contract_versions | contract_amount_krw |
| 18 | supplier_revenue_krw | contract_text | supplier_revenue_krw |
| 19 | contract_to_revenue_pct | contract_text | contract_to_revenue_pct |
| 20 | contract_ratio_quality_status | contract_text | contract_ratio_quality_status |
| 21 | buyer_name_raw | buyer_identity | buyer_name_raw |
| 22 | buyer_name_canonical | buyer_identity | buyer_name_canonical |
| 23 | buyer_type | buyer_identity | buyer_type |
| 24 | relationship_status | buyer_identity | relationship_status |
| 25 | buyer_identity_key | 신규 생성 | 고객사 표준명 및 식별정보 |
| 26 | buyer_relationships_json | contract_buyer_mapping | 관계정보 사전 집계 |

### 2.2. JOIN 명세

| 기준 CSV | 연결 CSV | JOIN Key | 방식 | 관계 |
|---|---|---|---|---|
| contract_versions | disclosure_list | rcept_no | LEFT JOIN | 1:1 |
| contract_versions | contract_text | rcept_no | LEFT JOIN | 본문 필터 후 1:1 (필수 매칭 검사) |
| contract_versions | buyer_identity | rcept_no | LEFT JOIN | 1:0..1 |
| contract_versions | contract_buyer_mapping | rcept_no | 사전 집계 후 LEFT JOIN | 1:N → 1:0..1 |

```mermaid
flowchart TD
    A[contract_versions - 65,753행] --> B[has_contract_body = 1]
    B --> C[disclosure_list LEFT JOIN]
    C --> D[contract_text LEFT JOIN]
    D --> E[buyer_identity LEFT JOIN 및 식별키 생성]
    E --> F[contract_buyer_mapping 사전 집계 후 LEFT JOIN]
    F --> G[integrated_contracts - 예상 65,747행 26열]
```

각 JOIN 전 키의 고유성 및 결측 여부를 검사한다. 본문 미존재 공시는 통합 계약 CSV에서 제외하되 원천 데이터는 보존한다.

### 2.3. buyer_identity_key 생성

1. `buyer_identity.csv`의 고객사 식별 상태를 확인한다.
2. 미공개·설명형·식별 불가 및 단일 고객으로 확정할 수 없는 복수 고객사를 구분한다.
3. `buyer_identity_status=name_identifiable`이고 `buyer_identity_name`이 존재하며 canonical 문자열이 유효할 때 `buyer_name_canonical`을 집계용 식별키로 사용한다. 시점별 사용은 feature_spec의 별도 검증을 적용한다.
4. 식별 불가능한 경우 식별키를 NULL로 처리한다.
5. 고객사 식별 실패만을 이유로 계약 행 전체를 삭제하지 않는다.

| buyer_name_raw | buyer_name_canonical | buyer_identity_key |
|---|---|---|
| 삼성전자(주) | 삼성전자 | 삼성전자 |
| 주식회사 삼성전자 | 삼성전자 | 삼성전자 |
| 삼성물산 주식회사 | 삼성물산 | 삼성물산 |
| 계약상대방 미공개 | 계약상대방 미공개 | NULL |

### 2.4. buyer_relationships_json 생성

`contract_buyer_mapping.csv`를 `rcept_no`별로 그룹화하고 `buyer_seq` 순서로 관계정보를 JSON 배열로 집계한 후 JOIN한다. 관계정보가 없음을 확인하면 빈 배열 `[]`로 저장하고 확인 불가이면 NULL로 저장한다.

예시(가상 데이터):

```json
[
  {
    "buyer_seq": 1,
    "related_name_raw": "기업 A",
    "buyer_role": "계약상대방"
  },
  {
    "buyer_seq": 2,
    "related_name_raw": "기관 B",
    "buyer_role": "수요기관"
  }
]
```

실제 구현에서는 `role_evidence`, `relationship_status`도 보존한다. 모든 관계자를 고객사로 간주하지 않으며, 금액 배분 근거 없이 복수 고객사에 전체 계약금액을 중복 배정하지 않는다.

## 3. Integrated Corrections Mapping

- 출력 경로: `data/interim/integrated_corrections.csv`
- 기준 테이블: `contract_correction.csv`
- PK: `rcept_no`
- 데이터 단위: 정정공시당 1행
- 예상 규모: 29,508행 × 11열

### 3.1. 컬럼 매핑

| No. | 출력 컬럼 | 원천 CSV | 원천 컬럼 |
|---:|---|---|---|
| 1 | rcept_no | contract_correction | rcept_no |
| 2 | original_rcept_no | contract_versions | original_rcept_no |
| 3 | supplier_corp_code | contract_versions | supplier_corp_code |
| 4 | correction_date | contract_correction | correction_date |
| 5 | public_date_confirmed | contract_versions | public_date_confirmed |
| 6 | public_date_status | contract_versions | public_date_status |
| 7 | correction_reason_raw | contract_correction | correction_reason_raw |
| 8 | previous_version_rcept_no | contract_versions | previous_version_rcept_no |
| 9 | link_status | contract_correction_links | link_status |
| 10 | before_amount_candidate | contract_version_amount_checks | before_amount_candidate |
| 11 | after_amount_candidate | contract_version_amount_checks | after_amount_candidate |

`link_status`는 `contract_correction_links` 기준이며 계약 통합의 `link_status`(contract_versions 기준)와 다를 수 있으므로 구현 시 일치 여부를 검증한다. `original_rcept_no`는 contract_versions의 C3 연결 판단값을 사용한다.

### 3.2. JOIN 명세

| 기준 CSV | 연결 CSV | JOIN Key | 방식 | 관계 |
|---|---|---|---|---|
| contract_correction | contract_versions | rcept_no | LEFT JOIN | 1:1 (양측 PK 고유성 검증) |
| contract_correction | contract_correction_links | rcept_no | LEFT JOIN | 1:1 |
| contract_correction | contract_version_amount_checks | rcept_no | 대표 항목 선정 후 LEFT JOIN | 1:N → 1:0..1 |
| contract_version_amount_checks | contract_correction_item | rcept_no + item_seq | 원문 대조 JOIN | N:1 (복합키 고유성 검증) |

### 3.3. 정정금액 대표 항목 선정

```mermaid
flowchart TD
    A[contract_version_amount_checks - 13,969행] --> B[corrected_field_raw 확인]
    B --> C[계약 총액 정정항목 선정]
    C --> D[정정 전후 금액 및 단위 확인]
    D --> E[공시별 최대 1행으로 정리]
    E --> F[contract_correction에 LEFT JOIN]
    G[contract_versions] --> F
    H[contract_correction_links] --> F
    F --> I[integrated_corrections - 예상 29,508행 11열]
```

| rcept_no | 정정항목 | 정정 전 | 정정 후 | 처리 |
|---|---|---:|---:|---|
| A001 | 계약금액 총액 | 100억 | 40억 | 채택 |
| A001 | 국내 공급분 | 60억 | 30억 | 제외 |
| A001 | 해외 공급분 | 40억 | 10억 | 제외 |

출력 예시(원 단위):

| rcept_no | before_amount_candidate | after_amount_candidate |
|---|---:|---:|
| A001 | 10000000000 | 4000000000 |

검증된 금액 후보를 사용하며, 단위 미확정 또는 대표 총액을 유일하게 선정할 수 없는 경우 임의로 첫 번째 항목을 채택하지 않고 NULL 처리 및 품질검증 기록을 남긴다. 기존 status 컬럼은 원천 CSV에 보존하고 출력에는 포함하지 않는다. 정정금액 변경률과 50% 이상 변경 여부는 Feature Engineering에서 계산한다.

후보 상태는 다음과 같이 구분한다. 출력 금액은 `ELIGIBLE` 후보에서만 선택하며, 모든 후보는 `reports/correction_amount_audit.csv`에 원천 컬럼과 함께 보존한다.

| 후보 상태 | 조건 | 출력 금액 |
|---|---|---|
| `ELIGIBLE` | 계약 총액 항목, 원화 단위 확인, 정정 후 금액이 해당 공시 금액과 일치, 정정 전 금액이 직전·직접 대상 공시 금액과 일치 | 선택 가능 |
| `UNVERIFIED` | 위 조건 중 정정 전 금액의 비교 공시가 없음(원문에는 원화 금액 명시) | NULL. 확정 정정 이벤트로 간주하지 않음 |
| `HELD` | 금액 해석 불가, 단위 미확정, 비교 충돌, 이상 플래그 등 | NULL |
| `EXCLUDED` | 계약 총액이 아닌 정정항목 | NULL |

공시 단위 상태(`reports/correction_integration/receipt_amount_quality.csv`)는 `SELECTED`, `UNVERIFIED_CANDIDATE_ONLY`, `CONFLICTING_CANDIDATES`, `UNRESOLVED_TOTAL_CANDIDATE`, `NO_VALID_CANDIDATE`, `NO_SOURCE_CANDIDATE`이다. 선택된 쌍과 다른 금액을 가진 `HELD`·`UNVERIFIED` 후보가 있으면 대표값을 정하지 않는다. 단, 금액을 해석할 수 없는 후보와 정정 전·후가 비교 금액과 모두 불일치한 후보(예: 매출액 대비 비율이 금액 항목으로 기재된 경우)는 경쟁 후보로 보지 않고 `held_contradicted_by_comparison`으로 기록한다.

**후속 과제(원문 금액 재해석):** 단위 미명시(1,510건), 금액 후보 미생성 원문(1,123건), `확정계약금액` 항목(590건) 중 정정 전·후 금액이 계약 버전 금액과 수치상 일치하는 공시 약 2,822건은 원문 파싱 규칙 확정 후 추가 확보를 검토한다. 금액과 매출액 대비 비율이 붙어 기재된 혼합 항목(902행)은 분리 규칙의 오류 위험을 검증한 뒤 판단한다. 현재 단계에서는 원천 CSV와 11열 스키마를 유지하고 임의로 채택하지 않는다.

## 4. Integrated Financials Mapping

**설계 확정:** 필수 재무계정 5개를 포함한 13개 컬럼 구성은 `target_spec.md`를 따르며, 실제 API 계정명과 확보율은 수집 과정에서 검증한다.

- 출력 경로: `data/interim/integrated_financials.csv`
- 데이터 단위: 기업별·사업연도별 재무제표 버전
- 복합 식별키: `corp_code + bsns_year + fs_div + rcept_no`

| No. | 출력 컬럼 | 원천 정보 |
|---:|---|---|
| 1 | corp_code | 기업 고유번호 |
| 2 | corp_name | 기업 마스터 |
| 3 | bsns_year | 사업연도 |
| 4 | fs_div | 재무제표 구분 (OFS/CFS) |
| 5 | rcept_no | 재무제표 접수번호 |
| 6 | financial_public_date | 재무제표 공개일 |
| 7 | revenue_krw | 손익계산서 매출액 |
| 8 | operating_profit_krw | 손익계산서 영업이익 |
| 9 | operating_cash_flow_krw | 현금흐름표 영업활동현금흐름 |
| 10 | current_assets_krw | 재무상태표 유동자산 |
| 11 | current_liabilities_krw | 재무상태표 유동부채 |
| 12 | currency_code | 재무제표 통화정보 |
| 13 | financial_data_status | 수집 및 검증 결과 |

수집 범위는 공급사 기업코드 약 1,900개, 2019~2025년 사업연도이다. OFS(별도재무제표)를 우선하고 미존재 시 CFS(연결재무제표)를 사용하며, OFS 일부 계정 결측을 CFS 계정으로 보충하지 않는다. 실제 API 계정명은 재무데이터 수집 과정에서 검증한다.

## 5. Cross-Dataset Relationships

| 연결 대상 | 연결 기준 | 목적 |
|---|---|---|
| Contracts ↔ Corrections | rcept_no | 공시별 정정정보 |
| Contracts ↔ Contracts | original_rcept_no | 동일 계약 그룹 식별 |
| Contracts ↔ Contracts | previous_version_rcept_no | 직전 계약 버전 추적 |
| Contracts ↔ Financials | supplier_corp_code = corp_code | 공급사 재무정보 연결 |
| Corrections ↔ Financials | supplier_corp_code = corp_code | 기업별 정정정보 집계 |

```mermaid
flowchart LR
    A[integrated_contracts] ---|rcept_no| B[integrated_corrections]
    A ---|기업코드 및 관측 시점| C[integrated_financials]
    A --> D[기업별 기준일별 집계]
    B --> D
    C --> D
```

`original_rcept_no`는 중복 가능한 그룹 식별자이므로 해당 컬럼만으로 두 통합 CSV를 직접 JOIN하지 않는다. NULL끼리 동일 계약으로 묶지 않는다. `contract_id` 삭제 전 원천의 최초공시번호와 행별 대응 관계를 검증하고, 미연결 계약은 별도 처리한다. 본문 미존재 공시 6개를 제외하므로 일부 참조는 원천 CSV를 통해 확인해야 한다. 재무정보는 기업코드뿐 아니라 사업연도, 재무제표 구분 및 공개일을 고려하여 선택하며 다중 버전을 그대로 JOIN하지 않는다.

### 5.1. 시점별 계약 상태 선택

동일 계약의 최초공시와 정정공시를 별도 계약으로 집계하지 않는다. 기준일 이후 공개된 공시를 제외하고 기준일에 확인 가능한 최신 계약 상태를 선택한다.

```mermaid
flowchart LR
    A[2022.03 최초공시 100억원] --> B[2023.06 정정 80억원]
    B --> C[2024.12.31 기준일]
    C -. 미래 정보 제외 .-> D[2025.02 정정 50억원]
```

위 가상 예시에서 2024년 말 기준 계약금액은 80억원이고 계약 건수는 1건이다. 공개일이 미확정인 공시, 버전 순서가 불확실한 계약 및 미래 정보를 활용해 확정된 계약 연결·고객사 매핑은 원천 감사 자료를 참조하여 별도로 검증한다. 날짜 필터만으로 시점 적합성이 보장되지는 않는다.

## 6. Data Transformation

| No. | 처리 대상 | 변환 방식 |
|---:|---|---|
| 1 | `__DART_NULL__` | Python 결측값으로 변환 |
| 2 | rcept_no | 14자리 문자열 유지 |
| 3 | corp_code | 8자리 문자열 유지 |
| 4 | 계약 및 정정금액 | Decimal 기반 변환, 원 단위 및 소수점 보존 |
| 5 | 공급사 매출액 | Nullable Integer |
| 6 | 계약 비율 | 원천 퍼센트 단위 유지 |
| 7 | 날짜 | YYYY-MM-DD 형식 표준화 |
| 8 | 본문 미존재 계약 | 통합 계약 CSV에서 제외 |
| 9 | 고객사 식별키 | 식별 가능 여부 확인 후 생성 |
| 10 | 복수 관계자 정보 | JSON 배열로 사전 집계 |
| 11 | 정정금액 | 계약 총액 대표 항목 선정 |
| 12 | 최초공시번호 결측 | NULL끼리 동일 계약으로 묶지 않음 |

### 6.1. 파생 데이터 생성 시점

| 파생 데이터 | 생성 단계 | 통합 CSV 저장 |
|---|---|---|
| buyer_identity_key | Data Integration | O |
| buyer_relationships_json | Data Integration | O |
| 계약금액 변경률 | Feature Engineering | X |
| 50% 이상 변경 여부 | Feature Engineering | X |
| 고객사별 계약금액 비중 | Feature Engineering | X |
| HHI | Feature Engineering | X |
| 연간 계약 기여금액 | Feature Engineering | X |
| 재무위험 여부 | Target Engineering | X |

정정금액 변경률은 정정 전 금액이 양수이고 정정 후 금액이 유효할 때 `(after - before) / before`로 계산한다. 결측 또는 계산 불가 값을 0으로 대체하지 않는다. 실제 LightGBM 학습에는 Feature와 Target을 결합한 `training_dataset.csv`를 사용한다.

## 7. Integration Validation

| No. | 검증 항목 | 완료 기준 |
|---:|---|---|
| 1 | 출력 컬럼 수 | Contracts 26개, Corrections 11개, Financials 13개 |
| 2 | PK 중복 | 0건 |
| 3 | PK 결측 | 0건 |
| 4 | 계약 통합 행 수 | 예상 65,747행 |
| 5 | 정정 통합 행 수 | 예상 29,508행 |
| 6 | JOIN 행 증식 | 0건 |
| 7 | 기업코드 | 앞자리 0 보존 |
| 8 | 금액 변환 | 소수점 및 원천 금액 보존 |
| 9 | 결측값 표준화 | 로드 후 실제 문자열 `__DART_NULL__` 잔존 0건 (CSV 저장 시 NULL 토큰 허용) |
| 10 | 계약 연결 | 최초공시 및 직전공시 참조 검증 |
| 11 | 정정금액 | 공시별 대표 계약 총액 선정 |
| 12 | 고객사 JSON | 유효한 JSON 형식 |
| 13 | 시계열 검증 | 미래 정보 유입 방지 |
| 14 | CSV 재로드 | 저장 후 정상 로드 |
| 15 | 원천 데이터 보존 | 원천 CSV 수정 및 삭제 없음 |

검증 실패 및 처리 불가능한 데이터는 별도 품질검증 결과에 기록한다. 위 기준은 검수 계약이다. 기존 실행 수치는 data_inventory를 참조하고 새 실행에서 재검증한다.

## 8. 구현 파일 구성

```text
Chain-One-AI/
├── config/
│   └── data.yaml
├── src/
│   └── chainone/
│       └── preprocessing/
│           ├── loader.py
│           ├── contract_integration.py
│           ├── correction_integration.py
│           ├── financial_integration.py
│           └── validation.py
├── pipelines/
│   └── data_pipeline.py
├── tests/
│   ├── test_contract_integration.py
│   ├── test_correction_integration.py
│   ├── test_financial_collection.py
│   └── test_financial_integration.py   # 신규 예정
└── data/
    └── interim/
        ├── integrated_contracts.csv
        ├── integrated_corrections.csv
        └── integrated_financials.csv
```

기존 계약·정정 모듈을 유지하고 재무 통합 및 테스트를 추가한다. 문서 작성은 코드 구현 완료를 의미하지 않는다.

관련 문서: [Architecture](architecture.md), [Data Inventory](data_inventory.md), [Data Dictionary](data_dictionary.md).

## 9. 구현 및 감사 정책 (로드맵 단계 5~8)

- 원천 JOIN의 1:1 및 사전 집계 카디널리티를 실행 전 검사한다. 필수 참조 실패는 원인을 기록하고 성공 산출물로 확정하지 않는다. 본문 미존재 6건의 참조는 원천 contract_versions에서 검증한다.
- 최초공시 미연결 정정공시를 독립 계약으로 생성하지 않는다. 과거 시점 연결·고객명 매핑에 미래 근거가 포함되면 당시 근거로 복원하거나 해당 피처 집계를 보류한다.
- 고객 식별키의 동명이인 충돌을 검증한다. 관계 JSON의 실제 계약상대방 여부와 금액 귀속 근거를 확인하며, 관계 정보 없음은 `[]`, 추출 실패·불명확은 NULL로 구분한다.
- `reports/integration_quality.csv` 및 `reports/correction_amount_audit.csv`에 원천 파일·키, 대표 정정항목 선정 근거, 단위, 원천 상태, 채택 여부, 제외 사유를 기록한다. 정정 전후 후보는 검증된 원화 총액만 출력하며 비금액 정정과 판정 불가를 구별한다. 두 link_status는 원천별 의미를 대조하며 문자열 동일성만으로 연결을 확정하지 않는다.
- 재무 데이터는 수집 manifest가 선택한 fs_div(OFS 우선, OFS 013일 때만 CFS)의 최신본을 복합키별로 보존한다. 추가 버전이 확보되기 전에는 관측 시점별 버전 재선택을 수행하지 않는다. 수집 실패를 미존재로 간주하지 않는다. 계정 ID·명칭·통화·단위·회계기간·공개일·버전 근거는 `reports/financial_provenance.csv`에 보존한다.
- 통합 CSV 행 수는 원천 기준 예상치이며 제외 및 오류 발생 시 차이를 보고한다. 실패한 검증은 은폐하지 않는다. 시점별 Feature·Target 정책은 각 spec의 최신 추가 절을 따른다.

현재 재무 원천은 수집 단계에서 OFS 우선(OFS 013일 때만 CFS)으로 선택된 기업·사업연도별 최신 보고서 1건이며 과거 버전(history)은 없다. 따라서 STEP 7은 수집 manifest 선택본만 통합하고, 과거 버전·공개일 근거가 승인된 수집으로 확보되면 버전을 보존하여 Feature/Target 시점에 공개된 버전을 선택하도록 확장한다. 초기 학습은 12월 결산법인으로 제한한다(`target_spec.md` §11).

## 10. As-of 검증 체크리스트

로드맵 단계 5~8에서 각 기준일에 공개된 원천만 남겨 연결과 고객 식별을 재구성하고 전체기간 매핑을 단순 필터한 결과와 비교한다. 차이가 있는 계약은 근거를 기록하고 당시 상태가 확인되지 않으면 보류한다. 기존 replay audit 4행은 전체 검증을 대신하지 않는다. 미래 정정·합병·별칭을 추가해도 과거 Feature가 변하지 않는 회귀 테스트를 작성한다. 재무 버전은 원본과 정정본의 접수번호·공개일을 대조한다. 공개 시각은 미검증이므로 초기에는 날짜 단위 연말 종료 시점만 지원한다.


## 11. STEP 7 재무 통합 실행 계약

1. `full_collection.csv`의 (corp_code, bsns_year) 유일성, 전체 기업×연도 집합, 상태, fs_div, account_count, receipt_numbers(JSON 배열)를 검증한다. SUCCESS에 기록된 현재 파일만 기본 입력으로 선택한다. NO_DATA는 OFS/CFS 013 근거를 검증하며 ERROR/미조회와 구별한다.
2. 경로·request·계정별 corp_code/bsns_year/reprt_code 및 response.status=000, 배열 행 수/접수번호 집합을 manifest와 대조한다. 불일치는 FAIL 및 산출물 게시 차단. 서로 다른 접수번호가 섞이면 버전별 분리 후 각 계정 독립 판정; 서로 다른 사업연도의 동일 접수번호는 보류 근거를 기록한다.
3. 기업 마스터를 corp_code로 N:1 JOIN; PK 중복 금지, 미매칭은 별도 품질기록 및 적격 판단. 현재 기업명은 모델 피처가 아니다.
4. 기존 financial_audit.py의 ACCOUNT_RULES/find_account_candidates를 재사용하고 실제 규칙과 후보 분포를 STEP 7 사전검증에서 고정한다. 기본 표준 ID: ifrs-full_Revenue(IS/CIS), dart_OperatingIncomeLoss(IS/CIS), ifrs-full_CashFlowsFromUsedInOperatingActivities(CF), ifrs-full_CurrentAssets(BS), ifrs-full_CurrentLiabilities(BS). 실제 기존 규칙의 추가 허용 ID/정확 계정명도 검증된 경우 유지한다. 이름 substring만으로 하위 계정을 합산하지 않는다.
5. 동일 버전·범위 내 총액 계정, account_detail, ID/명칭의 의미, KRW 및 thstrm_amount를 검사한다. 전기/전전기/누적 값 대체 금지. Decimal finite 검증, 실제 0과 음수 보존(유동자산/부채 음수는 검증 보류). 동일 의미·금액만 중복 제거; 의미/금액 충돌은 NULL. 표준 ID와 이름이 충돌하거나 미확정 경쟁 후보가 있으면 임의 선택 금지. 계정 단위 감사 상태(`financial_account_audit.csv`의 `selection_status`)는 SELECTED/DEDUPLICATED/CONFLICT/NOT_FOUND/MISSING_AMOUNT/INVALID_AMOUNT/CURRENCY_REVIEW로 기록한다(제안 enum). 통합 CSV의 행 단위 `financial_data_status`는 data_dictionary §11의 enum(COMPLETE/PARTIAL/UNUSABLE/FISCAL_YEAR_MISMATCH/UNIT_ANOMALY_REVIEW)을 따른다.
6. 수집된 current JSON과 history를 구별한다. 기본 산출물은 manifest 선택본; 실제 history가 있으면 키·계정·공개일 근거를 검토하고 승인된 버전만 추가한다. 동일 복합키·값 동일은 중복 제거, 동일 키 값 충돌은 보류. 현재 스냅샷 행 수 목표는 9,618 성공 조합에 대응하나 고유 접수번호 분포 및 오류에 따라 실제 행 수가 달라질 수 있다.
7. rcept_no 앞 8자리는 접수일 후보. 해당 버전의 사업보고서/정정 공개일 및 회계기간을 독립 근거로 검증하고, 검증 전 financial_public_date=NULL. collected_at은 수집 시각이며 공개일이 아니다. 공개일과 결산월 누락은 계정 금액 통합 자체를 막지 않지만 학습/추론 적격성을 차단한다.
8. 저장 전 PK/스키마/금액/날짜/통화 검증, 임시 파일 저장 및 재로드 일치 확인 후 atomic replace. 기존 계약·정정 CSV 및 원천은 해시 동일 유지. 오류 시 성공 보고 금지. `reports/financial_account_audit.csv`, `financial_provenance.csv`, `financial_integration/{financial_quality,null_report,status_distribution,receipt_date_review}.csv`, 공유 integration_quality.csv를 생성한다. 기존 단계 보고서를 삭제하지 않는다.

### 11.1 설정 및 테스트

`config/data.yaml`에 raw_financials, financial_collection 경로 및 financials 섹션(기간 2019~2025, reprt_code 11011, expected_success=9618, expected_columns=13, null_token, output)을 추가한다. 실제 config 키는 기존 구조와 맞추고 테스트에서 고정한다. `financial_integration.py`는 데이터 로드/후보 선정/통합/검증을 분리하고 `data_pipeline.py --stage financials`는 실행·출력·품질 보고만 담당한다. 수집 코드는 변경하지 않는다. 테스트는 manifest 불일치, OFS 우선/013 fallback, 복수 접수번호, 중복/충돌, 외화, 0/음수/결측, Decimal 정밀도, 공개일 미확정, 기업코드 앞자리 0, 13열 재로드를 포함한다.

## 12. 정정 및 시점 복원 검수

정정 재검증의 기준은 이미 구현된 correction_integration.py이다. 원문 키(rcept_no,item_seq), before_vs_previous_status, before_vs_direct_target_status, after_vs_current_status 및 단위·이상 플래그를 보존한다. `provisional_numeric_match`를 확정 match로 간주하지 않는다. 후보 상태 13,969건 및 공시 대표 선택 4,546건(이전 보고 기준)을 독립적으로 대조한다. 실제 일치하지 않으면 원인을 보고하고 기존 판정 로직을 임의 변경하지 않는다. 후보가 선택됐더라도 과거 시점 근거와 동일 이벤트 재공시 여부는 Feature 단계에서 추가 검사한다.

STEP 8에서 과거 연결/고객 식별의 증거 시점, 실제 공시 수집 범위, 결산월 및 재무 공개일 근거를 검증한다. 현재 전체기간 매핑을 날짜만 필터링하여 과거 상태로 간주하지 않는다. 근거 부족 범위는 명시적 보류 처리하고 엄격한 평가에서는 제외/NULL로 처리한다.

## 13. STEP 8-2 기업개황(결산월) 수집 계약

- 대상: `contract_versions.csv`의 공급사 기업코드(8자리, 1,900개). API `company.json`(요청 `corp_code`), 기업당 1회.
- 구현: `src/chainone/collection/company_collector.py`, 실행 `pipelines/collect_company.py`(pilot은 `--corp-codes` 최대 10개, full은 `--confirm-full` 필수), 설정 `config/financials.yaml`의 `opendart.endpoints.company`, `paths.raw_company`, `company_collection`. 기존 `OpenDartClient`의 공통 요청·재시도·제한 처리를 재사용한다.
- 원천 및 결과 스키마, 상태값은 data_dictionary §10을 따른다. 원천 응답 전체를 보존하고 API Key는 저장·출력하지 않는다.
- 유효 캐시(요청 endpoint·corp_code 일치, 000/013 응답)가 있으면 API를 호출하지 않는다. 손상·불일치 캐시만 재조회한다. 020·429·인증 오류는 즉시 중단하며 재실행 시 캐시가 없는 기업부터 이어서 수집한다. 5xx·800·900은 재시도하고 실패 시 ERROR로 기록한다.
- 검증: corp_code PK 중복·NULL 0, 기업 마스터 FK, 응답 corp_code 일치, 원천 JSON 해시·내용과 결과 CSV 일치, acc_mt 유효성·분포, 12월/비12월 집계, 실제 HTTP 요청 수·재시도 수·캐시 적중 수.
- 사용 제한: acc_mt는 현재 결산월이다. 과거 사업연도별 결산월은 연도별 근거(예: 정기공시 목록의 보고서 결산기)와 교차 검증되기 전까지 UNVERIFIED이며, 12월 결산법인 적격 판정(target_spec §11·§13)에 단독으로 사용하지 않는다.

## 14. STEP 8-3 정기공시 목록(공개일·정정 이력·결산월) 수집 계약

- 대상: 공급사 1,900개. API `list.json`(`corp_code`, `bgn_de=20190101`, `end_de=20261207`, `pblntf_ty=A`, `pblntf_detail_ty=A001`, `last_reprt_at=N`, `page_count=100`, 전 페이지). 최초·정정 공시를 모두 보존한다.
- 구현: `src/chainone/collection/periodic_filing_collector.py`(페이지 캐시·재개·history·원자적 저장·건수 정합 검증), `src/chainone/preprocessing/filing_link.py`(보고서명 파싱·버전 구분·재무 매칭·결산월 검증·복원 대상 선별), 실행 `pipelines/collect_periodic_filings.py`(pilot 최대 10개, full은 `--confirm-full`). 설정 `opendart.endpoints.list`, `periodic_filings`.
- 스키마·상태값·판정 규칙은 data_dictionary §10을 따른다.
- 사용 제한: 공시목록만으로 과거 재무 금액을 복원하지 않는다. 복원 대상 표시는 별도 승인된 버전별 금액 수집(fnlttXbrl 등) 전까지 해당 기준일에서 보유 금액을 사용할 수 없다는 뜻이다. 결산월은 사업연도별 보고 기간 근거로만 확정하며 근거 부족·충돌은 UNVERIFIED로 유지하고 현재 acc_mt를 소급하지 않는다. 기존 통합 CSV(`integrated_financials.csv`)의 `financial_public_date`는 변경하지 않으며 링크 결과는 보조 산출물로만 제공한다.

## 15. STEP 8-4 과거 재무 버전 복원(XBRL) 계약

- 대상: STEP 8-3 복원 대상 중 사업연도 결산월 VERIFIED·12월 행의 기준일 사용처. Feature 스냅샷(t-12-31, X3 최대 경과 2년)과 label cutoff(2022-12-31, 2024-12-31, Test 동결일 2026-12-06)는 변경하지 않는다.
- 구현: `src/chainone/collection/xbrl_collector.py`(zip 원문·메타 캐시), `src/chainone/preprocessing/xbrl_restoration.py`(계정 추출·검증, 기준일 금액 버전 판정, 버전 CSV), 실행 `pipelines/restore_financials_xbrl.py`(pilot 최대 10건, full은 `--confirm-full`; 판정에 필요한 버전만 라운드별 수집). 설정 `opendart.endpoints.xbrl`, `xbrl_restoration`.
- 스키마·판정 규칙은 data_dictionary §10을 따른다.
- 사용 제한: 복원 금액은 `restored_financial_versions.csv`와 판정 보고서로만 제공하고 `integrated_financials.csv`를 수정하지 않는다. UNRESOLVED 사용처는 해당 기준일 Feature·Target에서 제외하며 최신본으로 대체하지 않는다. Feature·Target 산출 단계는 판정 결과를 기준일별로 조인해 사용한다.

## 16. STEP 8-5~8-8 시점 검증 및 학습 적격성 계약

- 구현: `src/chainone/features/temporal.py`(계약 버전·정정 이벤트·고객 시점 근거), `financial_asof.py`(재무 기준일 버전·Target R1/R2), `eligibility.py`(Feature 사용 가능 여부·Target 적격성·품질검증), 실행 `data_pipeline.py --stage eligibility`, 설정 `config/data.yaml`의 `eligibility`. 스키마는 data_dictionary §10.
- 계약: 기준일까지 공개된 연결 버전 중 최신 유효 버전. 최초공시가 미공개이거나 순서 미확정·체인 단절·순번 중복이면 그룹 보류. 미래 버전은 제외 건수만 기록한다.
- 재무: 기준일까지 공개된 최신 비철회 사업보고서 버전이 보유 버전이면 HELD, 아니면 STEP 8-4 판정(HELD/RESTORED)만 사용. UNRESOLVED는 제외하고, 결산월 미검증은 보류, 비12월은 제외, 복원 미추출 계정은 NULL 유지.
- 분할: val_train(2020, cutoff 2022-12-31), validation(2022, 2024-12-31), final_train(2020~2022, 2024-12-31), test(2024, 동결일 2026-12-06 확정). 학습 라벨 cutoff는 평가 스냅샷 이하이고 학습 기준연도는 평가 기준연도보다 앞서야 한다.
- 일부 Feature 결측만으로 스냅샷을 제외하지 않는다. 전 피처 UNAVAILABLE이거나 결산월이 12월로 확인되지 않은 경우만 제외한다.

확정 정책(STEP 8-8 승인, 코드 `validate_policy`에서 다른 설정 거부):

| No. | 정책 | 구현 |
|---:|---|---|
| 1 | 금액 후보 없는 정정 | 비금액 정정으로 일괄 확정하지 않고 금액 변경 미확정(`AMOUNT_CHANGE_UNDETERMINED`)으로 처리. 검증 이벤트가 없으면 X9·X10 NULL, 정정 없음(0)과 구분 |
| 2 | 미연결 정정 | 제외 유지(`EXCLUDED_UNLINKED`), 해당 공급사 X9·X10에 `UNLINKED_CORRECTIONS_EXCLUDED` 불완전성 기록(PARTIAL 또는 NULL) |
| 3 | 동일 전·후 금액 재공시 | 같은 계약 그룹에서 직전 버전과 해당 버전의 계약 총액이 이미 정정 후 금액과 같아 동일 사건이 확인된 경우만 `DUPLICATE_REDISCLOSURE`. 금액 쌍만 같으면 `DISTINCT_EVENT_KEPT`로 유지 |
| 4 | 시점 근거 불확실 고객 | `POINT_IN_TIME_USABLE`만 사용. 별칭·유사명(UNDETERMINED)·사명변경·합병 후속명(FUTURE_INFO_POSSIBLE)은 차단하고 `CUSTOMER_TIME_UNCERTAIN`으로 기록 |
| 5 | 해지 언급 정정 | 검증된 정정 후 총액 0일 때만 `CONFIRMED_BY_VERIFIED_AMOUNT`. 언급만이면 `MENTION_ONLY`이며 계약금액을 0으로 바꾸지 않음 |
| 6 | Test 동결일 | 2026-12-06 확정 |

필수 품질검증(`eligibility_checks.csv`, 전 항목 위반 0): 계약·정정·재무 미래 정보 유입, 최신 유효 버전·재무 버전 정합, 계약·정정 중복 집계, 미연결 정정 사용, 근거 없는 해지 0 금액, PK/FK, 라벨 cutoff, NULL·0 구분(Target 상태와 값, NO_EVENTS_CONFIRMED 관측 0건, 고객 불확실성의 부재 처리), 분할 시점 정합성.

## 17. STEP 9~12 Feature Engineering 계약

- 구현: `src/chainone/features/contract_features.py`(연도별 계약 관측 프레임, X1~X3), `customer_features.py`(X4~X8), `correction_features.py`(X9~X10), `snapshot.py`(14열 스냅샷·커버리지·통계·검증), 실행 `data_pipeline.py --stage features`, 설정 `config/data.yaml`의 `features`(시점·정책은 `eligibility` 재사용).
- 계약 버전·정정 이벤트·X3 재무 분모는 STEP 8 선택 결과(`select_contract_versions`, `select_correction_events`, `x3_denominator`)를 그대로 사용한다. 각 연도는 해당 연도말 선택으로 독립 재현한다(X7·X8).
- 기간 배분은 일 단위 실제 일수(윤년 포함), 금액은 Decimal로 계산하고 최종 Float64·Int64로 변환한다. X3 분모는 OFS 우선 재무 매출이며 공시상 `supplier_revenue_krw`는 사용하지 않는다.
- 모집단은 STEP 8 결산월 12월 확인 스냅샷이고 전 피처 NULL만 제외한다. 계약기간 불확실성 처리는 feature_spec §11.1을 따른다.
- 원천 이상치는 그대로 유지한다(제거·Winsorization 없음). X1이 10을 넘는 값은 원천 공시 비율과 계약금액/공시 매출이 일치하는 실제 값이다. X3이 10을 넘는 값은 주로 공시 매출(연결 기준 등)보다 OFS 매출이 작은 범위 차이와 매출 규모가 작은 기업에서 나온다.

## 18. STEP 13~15 Target·학습 데이터·시계열 분할 계약

- 구현: `src/chainone/targets/labeling.py`(라벨·provenance, STEP 8 `evaluate`도 같은 함수 사용), `src/chainone/modeling/dataset.py`(1:1 결합·split manifest·분할 검증), `src/chainone/modeling/eda.py`(개발 데이터 EDA), 실행 `data_pipeline.py --stage training`, 설정 `config/data.yaml`의 `training`(실행·cutoff는 `eligibility.target_runs` 재사용).
- Target: `target_year=base_year+1` 재무를 label_cutoff_date까지 공개된 금액 버전(HELD/RESTORED)으로 판정한다. UNRESOLVED·결산월 미검증·비12월·행 검증 실패는 INVALID_FINANCIAL_DATA, 미공개·미확보는 FINANCIAL_NOT_FOUND로 NULL 유지한다. 계정 4개는 판정에 사용한 경우에만 기록한다.
- 결합: 같은 실행의 Feature Snapshot과 라벨을 키 1:1로 결합한다(`validate=one_to_one`). Target NULL과 전 피처 NULL만 제외하고 Feature NULL·0은 보존한다.
- 분할: DEV_2022(val_train 2020 @2022-12-31 → validation 2022 @2024-12-31), FINAL_2024(final_train 2020~2022 @2024-12-31 → test 2024 @2026-12-06). 2023 기준연도는 사용하지 않는다. 학습 라벨 공개일·cutoff는 평가 스냅샷 이하, 학습 기준연도는 평가 기준연도 미만, 학습·평가 키 중복 0, Test 키 격리를 검증한다.
- EDA는 final_train(개발 데이터)과 개발 실행 클래스 분포만 사용한다. 재표본화·클래스 가중치·Feature 제거·결측 대체·이상치 처리·모델 학습은 적용하지 않는다.
