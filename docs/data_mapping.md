# Data Mapping

Chain-One-AI | 데이터 통합 명세

## 1. Data Integration Overview

자체 local data preprocessing에서 확보한 정제 CSV 23개(Tables 10개, Mappings 6개, Quality 7개)를 입력 데이터로 보존한다. 계약 및 정정 통합에는 8개 원천 CSV를 직접 활용하며, 재무데이터는 OpenDART API를 통해 추가 수집한다.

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

계약·정정·재무 통합 CSV의 컬럼 구성은 확정된 설계이며, 재무데이터의 실제 API 계정 매핑과 물리 자료형은 수집 결과에 따라 검증한다. 실제 통합 CSV 생성 및 검증은 아직 수행하지 않았다.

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
3. 식별 가능한 고객사의 `buyer_name_canonical`을 집계용 식별키로 사용한다.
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
| 9 | 결측값 표준화 | `__DART_NULL__` 잔존 0건 |
| 10 | 계약 연결 | 최초공시 및 직전공시 참조 검증 |
| 11 | 정정금액 | 공시별 대표 계약 총액 선정 |
| 12 | 고객사 JSON | 유효한 JSON 형식 |
| 13 | 시계열 검증 | 미래 정보 유입 방지 |
| 14 | CSV 재로드 | 저장 후 정상 로드 |
| 15 | 원천 데이터 보존 | 원천 CSV 수정 및 삭제 없음 |

검증 실패 및 처리 불가능한 데이터는 별도 품질검증 결과에 기록한다. 위 수치는 목표 기준이며 실제 검증 결과가 아니다.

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
│   └── test_validation.py
└── data/
    └── interim/
        ├── integrated_contracts.csv
        ├── integrated_corrections.csv
        └── integrated_financials.csv
```

위 파일 구성은 구현 예정 구조이다. 현재 문서 작성 단계에서는 Python 코드와 통합 CSV를 생성하지 않는다.

관련 문서: [Architecture](architecture.md), [Data Inventory](data_inventory.md), [Data Dictionary](data_dictionary.md).

## 9. 구현 및 감사 정책 (로드맵 단계 5~8)

- 원천 JOIN의 1:1 및 사전 집계 카디널리티를 실행 전 검사한다. 필수 참조 실패는 원인을 기록하고 성공 산출물로 확정하지 않는다. 본문 미존재 6건의 참조는 원천 contract_versions에서 검증한다.
- 최초공시 미연결 정정공시를 독립 계약으로 생성하지 않는다. 과거 시점 연결·고객명 매핑에 미래 근거가 포함되면 당시 근거로 복원하거나 해당 피처 집계를 보류한다.
- 고객 식별키의 동명이인 충돌을 검증한다. 관계 JSON의 실제 계약상대방 여부와 금액 귀속 근거를 확인하며, 관계 정보 없음은 `[]`, 추출 실패·불명확은 NULL로 구분한다.
- `reports/integration_quality.csv` 및 `reports/correction_amount_audit.csv`에 원천 파일·키, 대표 정정항목 선정 근거, 단위, 원천 상태, 채택 여부, 제외 사유를 기록한다. 정정 전후 후보는 검증된 원화 총액만 출력하며 비금액 정정과 판정 불가를 구별한다. 두 link_status는 원천별 의미를 대조하며 문자열 동일성만으로 연결을 확정하지 않는다.
- 재무 데이터는 복합키별 원천 버전을 보존하고, OFS/CFS 선택은 Feature 또는 Target의 관측 시점에 수행한다. 수집 실패를 미존재로 간주하지 않는다. 계정 ID·명칭·통화·단위·회계기간·공개일·버전 근거는 `reports/financial_provenance.csv`에 보존한다.
- 통합 CSV 행 수는 원천 기준 예상치이며 제외 및 오류 발생 시 차이를 보고한다. 실패한 검증은 은폐하지 않는다. 시점별 Feature·Target 정책은 각 spec의 최신 추가 절을 따른다.

재무제표 버전 보존과 OFS/CFS 선택을 구분한다. 확보한 원천 버전은 보존하고 Feature/Target 계산 시점에 해당 시점까지 공개된 버전 중 선택한다. 초기 학습은 12월 결산법인으로 제한한다(`target_spec.md` §11).

## 10. As-of 검증 체크리스트

로드맵 단계 5~8에서 각 기준일에 공개된 원천만 남겨 연결과 고객 식별을 재구성하고 전체기간 매핑을 단순 필터한 결과와 비교한다. 차이가 있는 계약은 근거를 기록하고 당시 상태가 확인되지 않으면 보류한다. 기존 replay audit 4행은 전체 검증을 대신하지 않는다. 미래 정정·합병·별칭을 추가해도 과거 Feature가 변하지 않는 회귀 테스트를 작성한다. 재무 버전은 원본과 정정본의 접수번호·공개일을 대조한다. 공개 시각은 미검증이므로 초기에는 날짜 단위 연말 종료 시점만 지원한다.
