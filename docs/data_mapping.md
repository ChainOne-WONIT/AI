# Data Mapping

> 최종본 | 모델 `fin_risk_lgbm_v1.0.0` | 설계 기준선 v1.0 기준. 원천 매핑, JOIN, 수집·복원·시점 검증 규칙과 실행 결과를 정리한다.

## 1. Data Integration Overview

정제 CSV 23개(Tables 10개, Mappings 6개, Quality 7개)를 입력으로 보존한다. 계약·정정 통합에는 9개 원천 CSV를 직접 사용하고 재무 기업명 JOIN에 기업 마스터 1개를 사용한다. 재무 원천은 OpenDART 재무제표 JSON이다.

```mermaid
flowchart TD
    A[정제 CSV] --> B[Contract Integration]
    A --> C[Correction Integration]
    D[OpenDART 재무제표 JSON] --> E[Financial Integration]
    B --> F[integrated_contracts.csv · 26열]
    C --> G[integrated_corrections.csv · 11열]
    E --> H[integrated_financials.csv · 13열]
    P[정기공시 목록·XBRL] --> R[restored_financial_versions.csv · 17열]
    F --> I[Temporal Eligibility]
    G --> I
    H --> I
    R --> I
    I --> J[Feature and Target Engineering]
```

| 단계 | 실행 | 결과 |
|---|---|---|
| 계약 통합 | `data_pipeline.py --stage contracts` | 65,747 × 26 |
| 정정 통합 | `data_pipeline.py --stage corrections` | 29,508 × 11, 검증된 금액쌍 4,546건 |
| 재무 통합 | `data_pipeline.py --stage financials` | 9,618 × 13 |
| 재무 버전 복원 | `restore_financials_xbrl.py` | 366 × 17 |

## 2. Integrated Contracts Mapping

- 출력 경로: `data/interim/integrated_contracts.csv`
- 기준 테이블: `contract_versions.csv` (65,753행)
- PK: `rcept_no`
- 데이터 단위: 공시 버전당 1행
- 결과: 65,747행 × 26열 (본문 미존재 6행 제외)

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
| contract_versions | contract_text | rcept_no | LEFT JOIN | 본문 필터 후 1:1 (필수 매칭) |
| contract_versions | buyer_identity | rcept_no | LEFT JOIN | 1:0..1 |
| contract_versions | contract_buyer_mapping | rcept_no | 사전 집계 후 LEFT JOIN | 1:N → 1:0..1 |

```mermaid
flowchart TD
    A[contract_versions · 65,753행] --> B[has_contract_body = 1]
    B --> C[disclosure_list LEFT JOIN]
    C --> D[contract_text LEFT JOIN]
    D --> E[buyer_identity LEFT JOIN 및 식별키 생성]
    E --> F[contract_buyer_mapping 사전 집계 후 LEFT JOIN]
    F --> G[integrated_contracts · 65,747행 26열]
```

각 JOIN 전 키의 고유성과 결측을 검사한다. 본문 미존재 공시는 통합 계약 CSV에서 제외하되 원천에 보존한다.

### 2.3. buyer_identity_key 생성

1. `buyer_identity.csv`의 고객사 식별 상태를 확인한다.
2. 미공개·설명형·식별 불가 및 단일 고객으로 확정할 수 없는 복수 고객사를 구분한다.
3. `buyer_identity_status=name_identifiable`이고 `buyer_identity_name`이 존재하며 canonical 문자열이 유효할 때 `buyer_name_canonical`을 집계용 식별키로 사용한다.
4. 식별 불가능한 경우 식별키는 NULL이다(28,969행).
5. 고객사 식별 실패만을 이유로 계약 행을 삭제하지 않는다.

| buyer_name_raw | buyer_name_canonical | buyer_identity_key |
|---|---|---|
| 삼성전자(주) | 삼성전자 | 삼성전자 |
| 주식회사 삼성전자 | 삼성전자 | 삼성전자 |
| 삼성물산 주식회사 | 삼성물산 | 삼성물산 |
| 계약상대방 미공개 | 계약상대방 미공개 | NULL |

### 2.4. buyer_relationships_json 생성

`contract_buyer_mapping.csv`를 `rcept_no`별로 그룹화하고 `buyer_seq` 순서로 관계정보를 JSON 배열로 집계한 후 JOIN한다. 관계정보가 없음을 확인하면 `[]`, 확인 불가이면 NULL이다. `role_evidence`, `relationship_status`도 보존한다. 모든 관계자를 고객사로 간주하지 않으며, 복수 고객사에 전체 계약금액을 중복 배정하지 않는다.

예시(가상 데이터):

```json
[
  {"buyer_seq": 1, "related_name_raw": "기업 A", "buyer_role": "계약상대방"},
  {"buyer_seq": 2, "related_name_raw": "기관 B", "buyer_role": "수요기관"}
]
```

## 3. Integrated Corrections Mapping

- 출력 경로: `data/interim/integrated_corrections.csv`
- 기준 테이블: `contract_correction.csv`
- PK: `rcept_no`
- 데이터 단위: 정정공시당 1행
- 결과: 29,508행 × 11열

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

`link_status`는 `contract_correction_links` 기준이며 계약 통합의 `link_status`(contract_versions 기준)와 의미가 다르다. `original_rcept_no`는 contract_versions의 C3 연결 판단값을 사용한다.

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
    A[contract_version_amount_checks · 13,969행] --> B[corrected_field_raw 확인]
    B --> C[계약 총액 정정항목 선정]
    C --> D[정정 전후 금액 및 단위 확인]
    D --> E[공시별 최대 1행으로 정리]
    E --> F[contract_correction에 LEFT JOIN]
    G[contract_versions] --> F
    H[contract_correction_links] --> F
    F --> I[integrated_corrections · 29,508행 11열]
```

| rcept_no | 정정항목 | 정정 전 | 정정 후 | 처리 |
|---|---|---:|---:|---|
| A001 | 계약금액 총액 | 100억 | 40억 | 채택 |
| A001 | 국내 공급분 | 60억 | 30억 | 제외 |
| A001 | 해외 공급분 | 40억 | 10억 | 제외 |

출력 예시(원 단위): `A001`, `before_amount_candidate=10000000000`, `after_amount_candidate=4000000000`.

후보 상태(`reports/correction_amount_audit.csv`의 `candidate_status`). 출력 금액은 `ELIGIBLE` 후보에서만 선택한다.

| 후보 상태 | 조건 | 출력 금액 |
|---|---|---|
| `ELIGIBLE` | 계약 총액 항목, 원화 단위 확인, 정정 후 금액이 해당 공시 금액과 일치, 정정 전 금액이 직전·직접 대상 공시 금액과 일치 | 선택 가능 |
| `UNVERIFIED` | 정정 전 금액의 비교 공시가 없음(원문에는 원화 금액 명시) | NULL |
| `HELD` | 금액 해석 불가, 단위 미확정, 비교 충돌, 이상 플래그 등 | NULL |
| `EXCLUDED` | 계약 총액이 아닌 정정항목 | NULL |

공시 단위 상태(`reports/correction_integration/receipt_amount_quality.csv`): `SELECTED`, `UNVERIFIED_CANDIDATE_ONLY`, `CONFLICTING_CANDIDATES`, `UNRESOLVED_TOTAL_CANDIDATE`, `NO_VALID_CANDIDATE`, `NO_SOURCE_CANDIDATE`. 선택된 쌍과 다른 금액을 가진 `HELD`·`UNVERIFIED` 후보가 있으면 대표값을 정하지 않는다. 금액을 해석할 수 없는 후보와 정정 전·후가 비교 금액과 모두 불일치한 후보(예: 매출액 대비 비율이 금액 항목으로 기재된 경우)는 경쟁 후보로 보지 않고 `held_contradicted_by_comparison`으로 기록한다. 임의로 첫 번째 항목을 채택하지 않는다.

결과: `SELECTED` 4,546건. 단위 미명시(1,510건), 금액 후보 미생성 원문(1,123건), `확정계약금액` 항목(590건), 금액과 비율이 붙어 기재된 혼합 항목(902행)은 채택하지 않았다.

## 4. Integrated Financials Mapping

- 출력 경로: `data/interim/integrated_financials.csv`
- 입력: `reports/financial_collection/full_collection.csv`(수집 manifest)와 `data/raw/financials/{corp_code}/{bsns_year}/11011_{fs_div}.json`
- 데이터 단위: 기업·사업연도·재무제표 버전
- 복합 식별키: `corp_code + bsns_year + fs_div + rcept_no`
- 결과: 9,618행 × 13열

| No. | 출력 컬럼 | 원천 정보 |
|---:|---|---|
| 1 | corp_code | 기업 고유번호 |
| 2 | corp_name | 기업 마스터(`opendart_corp_codes.csv`) |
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
| 13 | financial_data_status | 행 단위 검증 결과 |

### 4.1. 재무 통합 규칙

1. manifest의 (corp_code, bsns_year) 유일성, 기업×연도 집합, 상태, fs_div, 접수번호를 검증한다. SUCCESS(9,618)에 기록된 파일만 입력으로 사용하고 NO_DATA(3,682)는 행을 만들지 않는다. ERROR는 0건이다.
2. 경로·request·계정별 corp_code/bsns_year/reprt_code, `response.status=000`, 계정 행 수·접수번호를 manifest와 대조한다. 불일치는 FAIL이며 산출물을 게시하지 않는다.
3. 기업 마스터를 corp_code로 N:1 JOIN한다(FK 미매칭 0건).
4. `financial_audit.py`의 `ACCOUNT_RULES`로 계정을 선택한다. 표준 ID: `ifrs-full_Revenue`(IS/CIS), `dart_OperatingIncomeLoss`(IS/CIS), `ifrs-full_CashFlowsFromUsedInOperatingActivities`(CF), `ifrs-full_CurrentAssets`(BS), `ifrs-full_CurrentLiabilities`(BS). 이름 부분 일치로 하위 계정을 합산하지 않는다.
5. 같은 버전·범위 안에서 총액 계정, `account_detail`, ID/명칭, 통화, `thstrm_amount`를 검사한다. 전기·전전기·누적 값으로 대체하지 않는다. 실제 0과 음수를 보존한다. 같은 의미·금액은 중복 제거하고 의미·금액이 충돌하면 NULL이다.
6. OFS 일부 계정 결측을 CFS 계정으로 보충하지 않는다. 비원화 재무제표는 KRW 컬럼을 NULL로 두고 UNUSABLE로 처리한다.
7. 접수번호 앞 8자리는 공개일 근거로 사용하지 않는다. 수집 원천에 공개일 독립 근거가 없어 `financial_public_date`는 전부 NULL이며, 공개일은 정기공시 목록 매칭(§6)으로 판정한다. `collected_at`은 수집 시각이며 공개일이 아니다.
8. 저장 전 PK·스키마·금액·날짜·통화 검증, 임시 파일 저장 및 재로드 일치 확인 후 교체한다. 기존 계약·정정 CSV와 원천은 변경하지 않는다.

결과: 원천 JSON 17,040개, 선택 계정행 1,404,623개, history 파일 0개. 상태 COMPLETE 9,183, PARTIAL 343, UNUSABLE 88, UNIT_ANOMALY_REVIEW 3, FISCAL_YEAR_MISMATCH 1. 계정 선택 상세는 `reports/financial_account_audit.csv`, 원천 추적은 `reports/financial_provenance.csv`.

## 5. Cross-Dataset Relationships

| 연결 대상 | 연결 기준 | 목적 |
|---|---|---|
| Contracts ↔ Corrections | rcept_no | 공시별 정정정보 |
| Contracts ↔ Contracts | original_rcept_no | 동일 계약 그룹 식별 |
| Contracts ↔ Contracts | previous_version_rcept_no | 직전 계약 버전 추적 |
| Contracts ↔ Financials | supplier_corp_code = corp_code | 공급사 재무정보 연결 |
| Corrections ↔ Financials | supplier_corp_code = corp_code | 기업별 정정정보 집계 |

`original_rcept_no`는 그룹 식별자이므로 이 컬럼만으로 두 통합 CSV를 직접 JOIN하지 않는다. NULL끼리 같은 계약으로 묶지 않는다. 재무정보는 기업코드, 사업연도, 재무제표 구분, 기준일 금액 버전 판정(§7)으로 선택하며 다중 버전을 그대로 JOIN하지 않는다.

### 5.1. 시점별 계약 상태 선택

같은 계약의 최초공시와 정정공시를 별도 계약으로 집계하지 않는다. 기준일 이후 공개된 공시를 제외하고 기준일에 확인 가능한 최신 계약 상태를 선택한다.

```mermaid
flowchart LR
    A[2022.03 최초공시 100억원] --> B[2023.06 정정 80억원]
    B --> C[2024.12.31 기준일]
    C -. 미래 정보 제외 .-> D[2025.02 정정 50억원]
```

위 가상 예시에서 2024년 말 기준 계약금액은 80억원, 계약 건수는 1건이다.

## 6. Data Transformation

| No. | 처리 대상 | 변환 방식 |
|---:|---|---|
| 1 | `__DART_NULL__` | Python 결측값으로 변환 |
| 2 | rcept_no | 14자리 문자열 유지 |
| 3 | corp_code | 8자리 문자열 유지 |
| 4 | 계약 및 정정금액 | Decimal 변환, 원 단위 및 소수점 보존 |
| 5 | 공급사 매출액 | Nullable Integer |
| 6 | 계약 비율 | 원천 퍼센트 단위 유지 |
| 7 | 날짜 | YYYY-MM-DD 형식 |
| 8 | 본문 미존재 계약 | 통합 계약 CSV에서 제외 |
| 9 | 고객사 식별키 | 식별 가능 여부 확인 후 생성 |
| 10 | 복수 관계자 정보 | JSON 배열로 사전 집계 |
| 11 | 정정금액 | 계약 총액 대표 항목 선정 |
| 12 | 최초공시번호 결측 | NULL끼리 동일 계약으로 묶지 않음 |

| 파생 데이터 | 생성 단계 | 통합 CSV 저장 |
|---|---|---|
| buyer_identity_key | Data Integration | O |
| buyer_relationships_json | Data Integration | O |
| 계약금액 변경률, 50% 이상 변경 여부 | Feature Engineering | X |
| 고객사별 계약금액 비중, HHI | Feature Engineering | X |
| 연간 계약 기여금액 | Feature Engineering | X |
| 재무위험 여부 | Target Engineering | X |

정정금액 변경률은 정정 전 금액이 양수이고 정정 후 금액이 유효할 때 `(after - before) / before`로 계산한다. 계산 불가 값을 0으로 대체하지 않는다.

## 7. Integration Validation

| No. | 검증 항목 | 결과 |
|---:|---|---|
| 1 | 출력 컬럼 수 | Contracts 26, Corrections 11, Financials 13 |
| 2 | PK 중복·결측 | 0건 |
| 3 | 행 수 | 계약 65,747, 정정 29,508, 재무 9,618 |
| 4 | JOIN 행 증식 | 0건 |
| 5 | 기업코드 | 앞자리 0 보존 |
| 6 | 금액 변환 | 소수점 및 원천 금액 보존 |
| 7 | 결측값 표준화 | 로드 후 문자열 `__DART_NULL__` 잔존 0건 |
| 8 | 정정금액 | 공시별 대표 계약 총액 최대 1건 |
| 9 | 고객사 JSON | 유효한 JSON |
| 10 | CSV 재로드 | 저장 후 재로드 일치 |
| 11 | 원천 데이터 보존 | 원천 수정·삭제 없음 |

단계별 지표는 `reports/integration_quality.csv`(stage = contracts, corrections, financials)에 기록한다.

## 8. 구현 파일 구성

```text
src/chainone/
├── collection/
│   ├── opendart_client.py            # 공통 요청·재시도·한도 처리
│   ├── financial_collector.py        # 재무제표 수집
│   ├── financial_audit.py            # ACCOUNT_RULES, 계정 후보 선정
│   ├── company_collector.py          # 기업개황
│   ├── periodic_filing_collector.py  # 정기공시 목록
│   └── xbrl_collector.py             # 재무 XBRL
├── preprocessing/
│   ├── loader.py
│   ├── contract_integration.py
│   ├── correction_integration.py
│   ├── financial_integration.py
│   ├── filing_link.py                # 보고서 파싱·재무 매칭·결산월·복원 대상
│   ├── xbrl_restoration.py           # 계정 추출·기준일 금액 버전 판정
│   └── validation.py
└── features/
    ├── temporal.py                   # 계약 버전·정정 이벤트·고객 시점 근거
    ├── financial_asof.py             # 재무 기준일 버전·R1/R2
    └── eligibility.py                # Feature 사용 가능 여부·Target 적격성·검증
pipelines/
├── collect_financials.py
├── collect_company.py
├── collect_periodic_filings.py
├── restore_financials_xbrl.py
└── data_pipeline.py                  # --stage contracts|corrections|financials|eligibility|features|training
config/
├── data.yaml
└── financials.yaml
```

관련 문서: [Architecture](architecture.md), [Data Inventory](data_inventory.md), [Data Dictionary](data_dictionary.md).

## 9. OpenDART 수집 규칙

### 9.1. 공통

- `OpenDartClient`의 공통 요청·재시도·제한 처리를 사용한다. 원천 응답 전체를 보존하고 API Key는 저장·출력하지 않는다.
- 유효 캐시가 있으면 API를 호출하지 않는다. 손상·불일치 캐시만 재조회하며, `--refresh`는 캐시를 무시한다. 재수집 시 기존 파일은 `history/`에 보존한다.
- 020·429·인증 오류는 즉시 중단하며 재실행 시 캐시가 없는 대상부터 이어서 수집한다. 5xx·800·900은 재시도 후 실패 시 ERROR로 기록한다.
- 기업개황·정기공시·XBRL의 full 모드는 `--confirm-full`을 명시해야 실행된다. pilot은 `--corp-codes`/`--rcept-nos`로 최대 10건이다.

### 9.2. 재무제표 (`collect_financials.py`)

공급사 1,900개 × 2019~2025, `fnlttSinglAcntAll.json`, `reprt_code=11011`. OFS를 요청하고 013이면 CFS를 요청한다. 모드: smoke / pilot / full.

### 9.3. 기업개황 (`collect_company.py`)

`company.json`, 기업당 1회. `acc_mt`는 현재 결산월이며 과거 사업연도별 결산월로 소급하지 않는다. 결과: 1,900개 SUCCESS.

### 9.4. 정기공시 목록 (`collect_periodic_filings.py`)

`list.json`(`bgn_de=20190101`, `end_de=20261207`, `pblntf_ty=A`, `pblntf_detail_ty=A001`, `last_reprt_at=N`, `page_count=100`, 전 페이지). 최초·정정 공시를 모두 보존한다. 결산월은 사업연도별 보고 기간 근거로만 확정하고 근거 부족·충돌은 UNVERIFIED로 유지한다. 결과: SUCCESS 1,619, NO_DATA 281, 공시 51,104건, 재무 9,618건 모두 매칭, 결산월 VERIFIED 9,603.

### 9.5. 재무 버전 복원 (`restore_financials_xbrl.py`)

정기공시 단계의 복원 대상 중 사업연도 결산월이 VERIFIED·12월인 행의 기준일 사용처를 대상으로, 판정에 필요한 버전만 라운드별로 `fnlttXbrl.xml`을 수집한다. 복원 금액은 `restored_financial_versions.csv`와 판정 보고서로만 제공하고 `integrated_financials.csv`를 수정하지 않는다. UNRESOLVED 사용처는 해당 기준일 Feature·Target에서 제외하며 최신본으로 대체하지 않는다. 결과: 365건 요청(SUCCESS 358, 014 7), 복원 버전 366건, 기준일 판정 HELD 336·RESTORED 549·UNRESOLVED 9.

스키마·판정 규칙은 data_dictionary.md §10.2~§10.4를 따른다.

## 10. 시점 검증 및 학습 적격성 (`--stage eligibility`)

- 계약: 기준일까지 공개된 연결 버전 중 최신 유효 버전을 선택한다. 최초공시가 미공개이거나 순서 미확정·체인 단절·순번 중복이면 그룹을 보류한다. 미래 버전은 제외 건수만 기록한다.
- 재무: 기준일까지 공개된 최신 비철회 사업보고서 버전이 보유 버전이면 HELD, 아니면 XBRL 판정(HELD/RESTORED)만 사용한다. UNRESOLVED는 제외, 결산월 미검증은 보류, 비12월은 제외, 복원 미추출 계정은 NULL로 둔다.
- 분할: val_train(2020, cutoff 2022-12-31), validation(2022, 2024-12-31), final_train(2020~2022, 2024-12-31), test(2024, 동결일 2026-12-06).
- 일부 Feature 결측만으로 스냅샷을 제외하지 않는다. 전 Feature UNAVAILABLE이거나 결산월이 12월로 확인되지 않은 경우만 제외한다.

확정 정책(`eligibility.validate_policy`가 다른 설정을 거부):

| No. | 정책 | 구현 |
|---:|---|---|
| 1 | 금액 후보 없는 정정 | 비금액 정정으로 확정하지 않고 금액 변경 미확정(`AMOUNT_CHANGE_UNDETERMINED`)으로 처리. 검증 이벤트가 없으면 X9·X10 NULL |
| 2 | 미연결 정정 | 제외(`EXCLUDED_UNLINKED`), 해당 공급사 X9·X10에 `UNLINKED_CORRECTIONS_EXCLUDED` 불완전성 기록 |
| 3 | 동일 전·후 금액 재공시 | 같은 계약 그룹에서 직전 버전과 해당 버전의 계약 총액이 이미 정정 후 금액과 같아 동일 사건이 확인된 경우만 `DUPLICATE_REDISCLOSURE`. 금액 쌍만 같으면 `DISTINCT_EVENT_KEPT` |
| 4 | 시점 근거 불확실 고객 | `POINT_IN_TIME_USABLE`만 사용. 별칭·유사명·사명변경·합병 후속명은 차단하고 `CUSTOMER_TIME_UNCERTAIN`으로 기록 |
| 5 | 해지 언급 정정 | 검증된 정정 후 총액 0일 때만 `CONFIRMED_BY_VERIFIED_AMOUNT`. 언급만이면 `MENTION_ONLY`이며 계약금액을 0으로 바꾸지 않음 |
| 6 | Test 동결일 | 2026-12-06 |

품질검증(`reports/eligibility/eligibility_checks.csv`): 계약·정정·재무 미래 정보 유입, 최신 유효 버전·재무 버전 정합, 중복 집계, 미연결 정정 사용, 근거 없는 해지 0 금액, PK/FK, 라벨 cutoff, NULL·0 구분, 분할 시점 정합성 — 30항목 모두 위반 0(PASS).

## 11. Feature Engineering (`--stage features`)

- 구현: `features/contract_features.py`(X1~X3), `customer_features.py`(X4~X8), `correction_features.py`(X9~X10), `snapshot.py`(14열 스냅샷·커버리지·통계·검증). 설정 `config/data.yaml`의 `features`(시점·정책은 `eligibility` 재사용).
- 계약 버전·정정 이벤트·X3 재무 분모는 §10의 선택 결과(`select_contract_versions`, `select_correction_events`, `x3_denominator`)를 그대로 사용한다. X7·X8의 비교연도는 해당 연도말 선택으로 독립 재현한다.
- 기간 배분은 일 단위 실제 일수(윤년 포함), 금액은 Decimal로 계산하고 최종 Float64·Int64로 변환한다. X3 분모는 OFS 우선 재무 매출이며 공시상 `supplier_revenue_krw`는 사용하지 않는다.
- 원천 이상치는 그대로 유지한다(제거·Winsorization 없음). X1이 10을 넘는 값은 원천 공시 비율과 계약금액/공시 매출이 일치하는 실제 값이다. X3이 10을 넘는 값은 주로 공시 매출(연결 기준 등)보다 OFS 매출이 작은 범위 차이와 매출 규모가 작은 기업에서 나온다.
- 결과: 4,105행, 검증 53항목 PASS.

## 12. Target·학습 데이터·시계열 분할 (`--stage training`)

- 구현: `targets/labeling.py`(라벨·provenance), `modeling/dataset.py`(1:1 결합·split manifest·분할 검증), `modeling/eda.py`(개발 데이터 EDA). 설정 `config/data.yaml`의 `training`(실행·cutoff는 `eligibility.target_runs`).
- Target: `target_year=base_year+1` 재무를 label_cutoff_date까지 공개된 금액 버전(HELD/RESTORED)으로 판정한다. 결산월 미검증·비12월·UNRESOLVED·행 검증 실패는 INVALID_FINANCIAL_DATA, 미공개·미확보는 FINANCIAL_NOT_FOUND로 NULL 유지한다.
- 결합: 같은 실행의 Feature Snapshot과 라벨을 키 1:1로 결합한다(`validate=one_to_one`). Target NULL과 전 Feature NULL만 제외하고 Feature NULL·0은 보존한다.
- 분할: DEV_2022(val_train 2020 @2022-12-31 → validation 2022 @2024-12-31), FINAL_2024(final_train 2020~2022 @2024-12-31 → test 2024 @2026-12-06). 2023 기준연도는 사용하지 않는다. 학습 라벨 cutoff ≤ 평가 스냅샷, 학습 기준연도 < 평가 기준연도, 학습·평가 키 중복 0, Test 키 격리를 검증한다.
- EDA는 final_train과 개발 실행 클래스 분포만 사용한다. 재표본화·클래스 가중치·Feature 제거·결측 대체·이상치 처리는 이 단계에서 적용하지 않는다.
- 결과: `join_report.csv` 기준 모든 실행에서 스냅샷·라벨 1:1 매칭(미매칭 0), 검증 63항목 PASS.
