# Data Dictionary

> 설계 기준선 v1.0 | 2026-12-07 | 구현 목표 및 검증 계약. 실측 완료 여부는 실행 보고서로 관리한다. 미확정 외부 의존성과 검증 실패는 차단 조건으로 취급한다. 산식·핵심 스키마는 원본 유지; 새 운영 기본안/enum은 사용자 승인 후 고정한다. 상세 실행 계약이 기존의 일반 설명보다 우선하며 API wire 규격(docs/api)은 AI 모델링 개발 완료 후 작성하며, 작성 전까지 API 관련 서술은 논리 계약이다.


## 1. Data Type Convention

자체 local data preprocessing의 `quality/data_dictionary.csv` (204행, 14열)를 기준으로 원천 자료형과 결측 건수를 대조하였다. 아래 원천 결측 수는 통합 결과가 아니다. 출력 제약은 구현 시 검증하며, 위반 행은 별도 기록한다. 재무·Feature·Target 스키마는 `feature_spec.md`·`target_spec.md`의 설계를 따르며, 재무데이터의 물리 자료형 및 계정 매핑은 수집 결과에 따라 검증한다.

- 공시접수번호는 14자리 문자열, 기업코드는 8자리 문자열로 유지한다.
- `__DART_NULL__`은 결측값으로 변환한다. 실제 0과 구분한다.
- 날짜는 YYYY-MM-DD, Python에서는 datetime으로 처리한다.
- 계약금액과 금액 후보는 Decimal로 읽어 소수부를 보존한다. 금액 후보는 단위가 검증된 경우만 원화 금액으로 사용한다.
- 원천 계약 비율은 퍼센트 단위, Feature 비율은 소수 단위로 저장한다.
- JSON 컬럼은 유효한 JSON 문자열로 저장한다.
- 모델 입력은 Feature 생성 후 숫자형으로 변환한다.

## 2. Integrated Contracts

`data/interim/integrated_contracts.csv` — 26열, 공시 버전별 1행, PK `rcept_no`.

| No. | 컬럼 | 논리 자료형 | 원천 NULL 수 | 출력 NULL 허용(설계) | 원천 | 설명 |
|---:|---|---|---:|:---:|---|---|
| 1 | `rcept_no` | string | 0 | N | `contract_versions.rcept_no` | 공시접수번호 |
| 2 | `original_rcept_no` | string | 8433 | Y | `contract_versions.original_rcept_no` | 최초 공시접수번호(contract_versions의 C3 연결 판단값). contract_correction의 C1 기존값은 사용하지 않음 |
| 3 | `previous_version_rcept_no` | string | 44910 | Y | `contract_versions.previous_version_rcept_no` | 시간순 직전 버전의 공시접수번호 |
| 4 | `supplier_corp_code` | string | 0 | N | `contract_versions.supplier_corp_code` | 공시 발행 Supplier의 기존 OpenDART 고유번호 |
| 5 | `supplier_name` | string | 0 | N | `disclosure_list.corp_name` | 공식 또는 공시 목록의 원천 기업명 |
| 6 | `report_nm` | string | 0 | N | `disclosure_list.report_nm` | 공시 제목 |
| 7 | `filing_role` | string | 0 | N | `contract_versions.filing_role` | 최초·정정·미분류 공시 구분 |
| 8 | `version_seq` | Int64 | 9295 | Y | `contract_versions.version_seq` | 공개일로 순서를 확정할 수 있는 계약 버전 순번 |
| 9 | `previous_version_status` | string | 0 | N | `contract_versions.previous_version_status` | 직전 버전 확인 여부와 보류 이유 |
| 10 | `link_status` | string | 0 | N | `contract_versions.link_status` | contract_versions 기준 C3 확정·신규·변경·보류 등 연결 상태 |
| 11 | `public_date_confirmed` | date | 737 | Y | `contract_versions.public_date_confirmed` | 목록과 접수번호 날짜가 일치한 공개일. 정확한 시각은 미검증 |
| 12 | `public_date_status` | string | 0 | N | `contract_versions.public_date_status` | 공개일 근거의 일치·충돌 상태 |
| 13 | `item_name` | string | 0 | N | `contract_text.item_name` | 공시에 기재된 계약내용 또는 품목 |
| 14 | `contract_date` | date | 67 | Y | `contract_text.contract_date` | 공시에 기재된 계약 체결 또는 수주일 |
| 15 | `contract_start_date` | date | 3397 | Y | `contract_versions.contract_start_date` | 계약 시작일 |
| 16 | `contract_end_date` | date | 5202 | Y | `contract_versions.contract_end_date` | 계약 종료일 |
| 17 | `contract_amount_krw` | DECIMAL(16,2) | 715 | Y | `contract_versions.contract_amount_krw` | 공시 본문 단위 정제 계약금액(원) |
| 18 | `supplier_revenue_krw` | Int64 (원천 DECIMAL(15,0)) | 34 | Y | `contract_text.supplier_revenue_krw` | 공시 본문에 기재된 Supplier 최근 매출액(원) |
| 19 | `contract_to_revenue_pct` | DECIMAL(10,3) | 718 | Y | `contract_text.contract_to_revenue_pct` | 공시 기재 계약금액 대비 Supplier 매출 비율(% 단위) |
| 20 | `contract_ratio_quality_status` | string | 0 | N | `contract_text.contract_ratio_quality_status` | 공시 비율과 재계산 비율 비교 상태 |
| 21 | `buyer_name_raw` | string | 1600 | Y | `buyer_identity.buyer_name_raw` | 계약상대방 원문 |
| 22 | `buyer_name_canonical` | string | 1600 | Y | `buyer_identity.buyer_name_canonical` | 검토된 매핑을 반영한 Buyer 최종 표준 문자열 |
| 23 | `buyer_type` | string | 0 | N | `buyer_identity.buyer_type` | Buyer 공시 표기의 유형 |
| 24 | `relationship_status` | string | 0 | N | `buyer_identity.relationship_status` | 복수·역할 관계의 추출 완료·부분·보류 상태 |
| 25 | `buyer_identity_key` | string | 해당 없음 | Y | 신규 생성 | 식별 가능한 고객사 집계 키 |
| 26 | `buyer_relationships_json` | JSON | 해당 없음 | Y | contract_buyer_mapping 사전 집계 | 관계자 및 역할 목록 |

본문 미존재 6행은 계약 피처 집계에서 제외하되 원천 이력은 보존한다. 원천의 비결측 필드가 JOIN 실패로 결측이 되면 별도 검증한다. 최초공시번호가 없는 행을 동일 계약으로 묶지 않는다. `contract_id`와 최초공시번호의 행별 대응을 삭제 전 검증한다. `buyer_identity_name`은 표준명과 결측 수가 다르므로 이름 식별 상태를 먼저 활용하여 키를 생성하고, 출력에는 상태를 저장하지 않는다. 공개일 미확정 또는 버전 순서 미확정 건은 엄격한 시점별 집계에서 보류한다.

## 3. Integrated Corrections

`data/interim/integrated_corrections.csv` — 11열, 정정공시별 1행, PK `rcept_no`.

| No. | 컬럼 | 논리 자료형 | 원천 NULL 수 | 출력 NULL 허용(설계) | 원천 | 설명 |
|---:|---|---|---:|:---:|---|---|
| 1 | `rcept_no` | string | 0 | N | `contract_correction.rcept_no` | 공시접수번호 |
| 2 | `original_rcept_no` | string | 8433 | Y | `contract_versions.original_rcept_no` | 최초 공시접수번호(contract_versions의 C3 연결 판단값). contract_correction의 C1 기존값은 사용하지 않음 |
| 3 | `supplier_corp_code` | string | 0 | N | `contract_versions.supplier_corp_code` | 공시 발행 Supplier의 기존 OpenDART 고유번호 |
| 4 | `correction_date` | date | 22 | Y | `contract_correction.correction_date` | 정정문 표기 정정일 |
| 5 | `public_date_confirmed` | date | 737 | Y | `contract_versions.public_date_confirmed` | 목록과 접수번호 날짜가 일치한 공개일. 정확한 시각은 미검증 |
| 6 | `public_date_status` | string | 0 | N | `contract_versions.public_date_status` | 공개일 근거의 일치·충돌 상태 |
| 7 | `correction_reason_raw` | string | 0 | N | `contract_correction.correction_reason_raw` | 정정 사유 원문 |
| 8 | `previous_version_rcept_no` | string | 44910 | Y | `contract_versions.previous_version_rcept_no` | 시간순 직전 버전의 공시접수번호 |
| 9 | `link_status` | string | 0 | N | `contract_correction_links.link_status` | contract_correction_links 기준 연결 상태. 계약 통합의 `link_status`(contract_versions 기준)와 값 일치 여부를 구현 시 검증 |
| 10 | `before_amount_candidate` | DECIMAL(16,2) | 4872 | Y | `contract_version_amount_checks.before_amount_candidate` | 정정 전 계약 총액. 원화 단위와 정정 전·후 금액이 모두 검증된 후보만 저장 |
| 11 | `after_amount_candidate` | DECIMAL(16,2) | 4731 | Y | `contract_version_amount_checks.after_amount_candidate` | 정정 후 계약 총액. `before_amount_candidate`와 같은 정정항목에서 선택 |

금액 후보는 정정항목 단위 원천에서 계약 총액 항목을 선정한 후 JOIN한다. 원천 명세상 단위 미확정 후보도 포함하므로 data_mapping.md §3.3의 검증 정책을 적용하고, 단위 미확정·모호한 후보와 정정 전 금액을 검증할 수 없는 후보는 결측 처리한다. 원천 NULL 수는 원천 테이블 전체 기준이다(금액 2개 컬럼은 정정항목 13,969행 기준). 2026-12-06 실행 기준 출력 NULL 수는 `original_rcept_no` 8,427, `previous_version_rcept_no` 8,665, `public_date_confirmed` 30, 금액 2개 컬럼 각 24,962이다. 정정률은 Feature 단계에서 계산한다. 두 금액이 유효하고 정정 전 금액이 양수일 때 계산한다. `original_rcept_no`는 contract_versions에서 가져온다. `rcept_no`는 계약 통합과 논리적으로 연결되지만 본문 제외로 대응 행이 없을 수 있다.

## 4. Integrated Financials

`data/interim/integrated_financials.csv` — 기업·사업연도·재무제표 버전별 1행. 복합키: `corp_code`, `bsns_year`, `fs_div`, `rcept_no`.

| No. | 컬럼 | 자료형 | NULL 허용(계약) | 설명 |
|---:|---|---|:---:|---|
| 1 | `corp_code` | string | N | 기업코드 |
| 2 | `corp_name` | string | Y | 기업명 |
| 3 | `bsns_year` | Int64 | N | 사업연도 |
| 4 | `fs_div` | string | N | OFS/CFS 구분 (OFS 우선) |
| 5 | `rcept_no` | string | N | 재무제표 접수번호 |
| 6 | `financial_public_date` | date | Y | 공개일 |
| 7 | `revenue_krw` | Decimal | Y | 매출액 |
| 8 | `operating_profit_krw` | Decimal | Y | 영업이익 |
| 9 | `operating_cash_flow_krw` | Decimal | Y | 영업활동현금흐름 |
| 10 | `current_assets_krw` | Decimal | Y | 유동자산 |
| 11 | `current_liabilities_krw` | Decimal | Y | 유동부채 |
| 12 | `currency_code` | string | Y | 통화코드 |
| 13 | `financial_data_status` | string | N | 행 단위 검증 상태(§11 제안 enum) |

필수 재무계정 5개를 포함한 13개 컬럼 구성은 target_spec.md를 따른다. 재무제표는 OFS를 우선하고 미존재 시 CFS를 사용하며, 서로 다른 재무제표의 계정을 혼합하지 않는다. R3(부채비율·당좌비율)는 Target에서 제외되었으므로 추가 재무계정은 수집하지 않는다. 물리 자료형 및 계정 매핑은 수집 결과에 따라 검증한다.

## 5. Feature Snapshot

`data/features/feature_snapshot.csv` — 14열, 기업·기준일별 1행. 복합키 `corp_code + base_year + snapshot_date`.

| No. | 컬럼 | 자료형 | NULL 허용(계약) | 설명 |
|---:|---|---|:---:|---|
| 1 | `corp_code` | string | N | 기업코드 |
| 2 | `corp_name` | string | Y | 기업명 |
| 3 | `base_year` | Int64 | N | 기준연도 |
| 4 | `snapshot_date` | date | N | 관측 기준일 |
| 5 | `max_contract_ratio_3y` | Float64 | Y | 최근 3년 최대 매출대비 계약 비율 |
| 6 | `contract_ratio_over_100_count` | Int64 | Y | 100% 이상 계약 건수 |
| 7 | `annual_revenue_contribution` | Float64 | Y | 연간 계약 매출 기여도 추정 |
| 8 | `customer_concentration_hhi` | Float64 | Y | 고객 집중도 |
| 9 | `top_customer_ratio` | Float64 | Y | 최대 고객 비중 |
| 10 | `customer_count` | Int64 | Y | 고객사 수 |
| 11 | `concentration_change_3y` | Float64 | Y | 고객 집중도 변화 |
| 12 | `new_customer_ratio` | Float64 | Y | 직전 3년간 관측되지 않은 고객 비중 |
| 13 | `major_contract_correction_count` | Int64 | Y | 50% 이상 변경 정정 건수 |
| 14 | `max_contract_amount_change_rate` | Float64 | Y | 절대 변경률이 가장 큰 정정의 부호 있는 변경률 |

피처별 산식과 관측기간은 feature_spec.md를 따른다. 결측은 무조건 0으로 바꾸지 않는다.

## 6. Target Labels

`data/processed/splits/{run}/target_labels.csv` — 14열, 실행(label_cutoff)별로 기업·기준일당 1행. 복합키 `corp_code + base_year + snapshot_date`. 같은 키라도 실행별 cutoff에 따라 재무 버전·라벨이 다를 수 있어 파일을 분리한다(target_spec §13.5).

| No. | 컬럼 | 자료형 | NULL 허용(계약) | 설명 |
|---:|---|---|:---:|---|
| 1 | `corp_code` | string | N | 기업코드 (8자리) |
| 2 | `base_year` | Int64 | N | Feature 기준연도 |
| 3 | `snapshot_date` | date | N | 관측 기준일 |
| 4 | `target_year` | Int64 | N | 예측 대상 사업연도 (base_year + 1) |
| 5 | `target_financial_public_date` | date | Y | 사용한 재무제표 공개일 |
| 6 | `fs_div` | string | Y | OFS/CFS |
| 7 | `operating_profit_krw` | Decimal | Y | 영업이익 |
| 8 | `operating_cash_flow_krw` | Decimal | Y | 영업활동현금흐름 |
| 9 | `current_assets_krw` | Decimal | Y | 유동자산 |
| 10 | `current_liabilities_krw` | Decimal | Y | 유동부채 |
| 11 | `operating_cashflow_risk_flag` | Int8 | Y | R1 영업현금흐름 위험 |
| 12 | `liquidity_risk_flag` | Int8 | Y | R2 유동성 위험 |
| 13 | `target` | Int8 | Y | 재무위험 여부 0/1 또는 판정 불가(NULL) |
| 14 | `target_status` | string | N | 라벨 판정 상태 |

판정 규칙과 `target_status` 값은 target_spec.md를 따른다. 유동비율은 별도 컬럼으로 저장하지 않는다.

## 7. Training Dataset

`data/processed/splits/{run}/training_dataset.csv` — 16열. 식별정보 5개, Feature 10개, Target 1개. 같은 실행의 Feature Snapshot과 Target Labels를 1:1로 결합하고 Target NULL만 제외한다.

| No. | 컬럼 | 자료형 | NULL 허용(계약) | 설명 |
|---:|---|---|:---:|---|
| 1 | `corp_code` | string | N | 기업코드 |
| 2 | `corp_name` | string | Y | 기업명 |
| 3 | `base_year` | Int64 | N | 기준연도 |
| 4 | `snapshot_date` | date | N | 관측 기준일 |
| 5 | `target_year` | Int64 | N | 예측 대상 사업연도 |
| 6 | `max_contract_ratio_3y` | Float64 | Y | 최근 3년 최대 매출대비 계약 비율 |
| 7 | `contract_ratio_over_100_count` | Int64 | Y | 100% 이상 계약 건수 |
| 8 | `annual_revenue_contribution` | Float64 | Y | 연간 계약 매출 기여도 추정 |
| 9 | `customer_concentration_hhi` | Float64 | Y | 고객 집중도 |
| 10 | `top_customer_ratio` | Float64 | Y | 최대 고객 비중 |
| 11 | `customer_count` | Int64 | Y | 고객사 수 |
| 12 | `concentration_change_3y` | Float64 | Y | 고객 집중도 변화 |
| 13 | `new_customer_ratio` | Float64 | Y | 직전 3년간 관측되지 않은 고객 비중 |
| 14 | `major_contract_correction_count` | Int64 | Y | 50% 이상 변경 정정 건수 |
| 15 | `max_contract_amount_change_rate` | Float64 | Y | 절대 변경률이 가장 큰 정정의 부호 있는 변경률 |
| 16 | `target` | Int8 | N | 정답 라벨 |

식별정보는 모델 입력에서 제외한다. 판정 불가 라벨은 학습 대상에서 제외한다.

## 8. Data Constraints

- PK 중복·결측 금지, 식별자 길이 및 문자열 유지.
- JOIN cardinality 검증, 정정항목 사전 집계 및 계약 중복 방지.
- 계약금액은 검증된 원화 금액을 사용하며 음수 또는 단위 불확실 값은 별도 검토한다.
- 계약기간 종료일은 시작일 이상이어야 한다.
- 재무금액은 계정에 따라 음수 허용.
- 기준일 이후 공개된 공시 및 사후 확정 연결·고객사 매핑의 정보 누수를 검증한다.
- Feature의 허용 범위는 feature_spec.md의 X1~X10 정의에 따라 검증한다.
- 원천 CSV를 덮어쓰지 않으며 오류와 제외 사유를 기록한다.

## 9. 검증 범위와 확인 사항

원천 명세에는 contract_versions의 `contract_id` 및 `original_rcept_no` 결측이 각각 8,433건, `version_seq` 결측 9,295건, `public_date_confirmed` 결측 737건으로 기록되어 있다. buyer_identity의 `buyer_name_canonical` 결측은 1,600건, `buyer_identity_name` 결측은 28,969건이다. 금액 후보의 결측은 각각 4,872건 및 4,731건이며 단위 미확정 후보가 포함된다고 명시되어 있다. 이 문서는 원천 명세를 검토한 결과이며 실제 값의 행별 일치, 상태별 분포, JOIN 결과 및 시점별 복원 결과는 검증하지 않았다.

## 10. 보조 검증 산출물 및 시점 제약

6개 핵심 CSV의 컬럼 수는 위에 명시한 순서대로 26/11/13/14/14/16이며, 각 CSV의 컬럼 순서는 해당 스키마 표를 따른다. 다음 보고서는 모델 입력이 아닌 검증·재현용이며, 세부 물리 스키마는 해당 Issue 구현 시 확정한다.

| 보조 파일 (reports/) | 연결 기준 | 내용 |
|---|---|---|
| integration_quality.csv | 원천 파일 + 원천 키 | JOIN·자료형·누락·제외 근거 |
| correction_amount_audit.csv | rcept_no | 대표 항목·단위·검증 상태 |
| financial_provenance.csv | corp_code + bsns_year + fs_div + rcept_no | 계정·회계기간·공개일·버전 근거 |
| feature_quality.csv | corp_code + base_year + snapshot_date (+ feature) | 커버리지·결측·시점 검증 |
| target_provenance.csv | corp_code + base_year + snapshot_date (실행별) | 라벨 버전·공개일·cutoff |
| company_collection/{mode}_collection.csv | corp_code | 기업개황(company.json) 수집 상태·현재 결산월(acc_mt)·원천 추적 |
| periodic_filings/{mode}_collection.csv | corp_code | 정기공시 목록(list.json) 수집 상태·건수·페이지 |
| periodic_filings/{mode}_filings.csv | rcept_no | 정기공시 행·보고서 종류·정정 여부·보고 기간·최초/최신 버전 |
| periodic_filings/{mode}_financial_links.csv | corp_code + bsns_year + rcept_no | 재무 접수번호 매칭·공개일·사업연도별 결산월 검증 |
| periodic_filings/{mode}_restoration_targets.csv | corp_code + bsns_year + usage_role + as_of_date | 기준일 필요 버전이 보유 버전과 다른 사용처(복원 사유 포함) |
| xbrl_restoration/{mode}_collection.csv | rcept_no + reprt_code | fnlttXbrl 수집 상태·zip 해시·캐시 여부 |
| xbrl_restoration/{mode}_restored_accounts.csv | rcept_no + account | 버전별 계정 추출 상태·context·단위·정밀도·보유 금액 대비 |
| xbrl_restoration/full_asof_resolution.csv | corp_code + bsns_year + usage_role + as_of_date | 기준일 금액 버전 판정(HELD/RESTORED/UNRESOLVED) |

**기업개황 수집 결과 스키마 (STEP 8-2 구현).** 원천 `data/raw/opendart/company/{corp_code}.json`(최상위 `request`{endpoint, corp_code}/`collected_at`/`response` 원문 전체, API Key 미저장, 재수집 시 기존 파일은 `history/{corp_code}_{UTC}.json`으로 보존). 결과 CSV `reports/company_collection/{pilot|full}_collection.csv`는 corp_code PK, 17열: `corp_code`, `collection_status`, `api_status`, `api_message`, `response_corp_code`, `corp_code_match`, `corp_name`, `acc_mt_raw`, `acc_mt`, `acc_mt_status`, `fiscal_month_scope`, `historical_fiscal_month_status`, `source_path`(raw 디렉터리 기준 상대 경로), `source_sha256`, `collected_at`, `from_cache`, `error`. UTF-8-SIG, 결측 `__DART_NULL__`.

| 상태 컬럼 | 값 | 의미 |
|---|---|---|
| collection_status | SUCCESS | 000 응답, 요청·응답 corp_code 일치 |
| | NO_DATA | 013 응답 |
| | INVALID_RESPONSE | 000 응답이나 corp_code 불일치 등 구조 오류(acc_mt 미채택) |
| | ERROR | 재시도 후 요청 실패(원천 파일 미생성) |
| acc_mt_status | VALID | 두 자리 01~12 |
| | MISSING | 키 없음·NULL·공백 |
| | INVALID_FORMAT | 두 자리 숫자가 아님(보정하지 않음) |
| | OUT_OF_RANGE | 00 또는 13 이상 |
| | NOT_AVAILABLE | SUCCESS가 아니어서 판정 불가 |

**정기공시 목록 스키마 (STEP 8-3 구현).** 원천 `data/raw/opendart/periodic_filings/{corp_code}/page_{NNN}.json`(최상위 `request`{endpoint, corp_code, bgn_de, end_de, pblntf_ty, pblntf_detail_ty, last_reprt_at, page_count, page_no}/`collected_at`/`response` 원문 전체, API Key 미저장, 재수집 시 `history/`에 보존). 요청 조건이 다른 캐시는 재조회한다. 서버는 `pblntf_detail_ty=A001`을 지정해도 반기·분기보고서를 함께 반환하므로 보고서 종류는 보고서명으로 판정한다(`사업보고서`=ANNUAL, `반기보고서`=HALF, `분기보고서`=QUARTER, 그 외 OTHER). 모든 행(최초·정정·철회)을 보존한다.

| 파일 | 주요 컬럼 |
|---|---|
| `{mode}_collection.csv` | corp_code, collection_status(SUCCESS/NO_DATA/INCONSISTENT/ERROR), total_count, total_page, rows_collected, pages_from_cache, pages_fetched, error |
| `{mode}_filings.csv` | corp_code, rcept_no, rcept_dt, report_nm, report_base_nm, report_kind, report_tags, is_amendment(태그에 '정정' 포함), rm, is_withdrawn(rm에 '철'), period_ym/period_year/period_month(보고서명 "(YYYY.MM)"), flr_nm, original_rcept_no/dt(같은 기업·종류·보고 기간의 철회 제외 최초 비정정본), latest_rcept_no/dt(철회 제외 최종 접수), version_count, version_seq |
| `{mode}_financial_links.csv` | 재무 키 + 매칭 공시 컬럼, link_status(MATCHED/NOT_IN_LIST/CORP_NOT_COLLECTED), financial_public_date, financial_first_public_date, public_date_status, version_differs_from_original, is_latest_version, rcept_dt_matches_rcept_no, period_year_minus_bsns_year, prior_annual_period_ym, fiscal_period_months, fiscal_month_status, fiscal_month_reason, report_fiscal_month, current_acc_mt, fiscal_month_check |
| `{mode}_restoration_targets.csv` | corp_code, bsns_year, base_year, usage_role(FEATURE_SNAPSHOT/TARGET_LABEL_CUTOFF), as_of_date, held_rcept_no, held_public_date, restore_rcept_no, restore_public_date, restore_report_nm, prior_version_status(AVAILABLE/NO_PRIOR_VERSION), fiscal_month_status, report_fiscal_month |

- 공개일: `financial_public_date`는 재무 rcept_no와 정확히 매칭된 사업보고서의 `rcept_dt`(현재 금액 버전 공개일), `financial_first_public_date`는 같은 보고 기간 최초 제출본의 `rcept_dt`이다. 매칭되지 않았거나 사업보고서가 아니면 NULL·UNVERIFIED. 접수번호 앞 8자리는 공개일 근거로 사용하지 않는다(불일치 사례 존재).
- 사업연도별 결산월: 매칭 사업보고서의 보고 기간 연도가 bsns_year와 같고, 같은 연도 사업보고서 기간이 하나이며, 직전 사업보고서 기간과의 간격이 12개월(직전 기간 미수집 시 판정 생략)이면 `fiscal_month_status=VERIFIED`, `report_fiscal_month`=보고 기간 월(`fiscal_month_reason=REPORT_PERIOD`). 그 외(NOT_MATCHED, NOT_ANNUAL_REPORT, PERIOD_MISSING, PERIOD_YEAR_MISMATCH, MULTIPLE_ANNUAL_PERIODS_IN_YEAR, FISCAL_PERIOD_NOT_12_MONTHS)는 UNVERIFIED이며 결산월을 기록하지 않는다. `current_acc_mt`·`fiscal_month_check`는 비교용이며 과거 연도에 소급하지 않는다.
- 복원 대상: 기준일 시점에 사용될 재무 행의 보유 버전 공개일이 기준일 이후인 경우. Feature는 스냅샷 t-12-31까지 최초 공개된 사업연도 중 최신(최대 경과 2년), Target은 `target_year`(=bsns_year) 재무를 label cutoff(2022-12-31, 2024-12-31, Test 동결 제안 2026-12-06)별로 판정한다. `restore_rcept_no`는 기준일까지 공개된 같은 보고서의 최신 비철회 버전이다. 기준일 설정은 `config/financials.yaml`의 `periodic_filings.restoration`.

**재무 버전 복원 스키마 (STEP 8-4 구현).** 원천 `data/raw/opendart/xbrl/{rcept_no}_{reprt_code}.zip`(fnlttXbrl 원문)과 같은 이름의 `.json` 메타(`request`{endpoint, rcept_no, reprt_code}, `collected_at`, `api_status`, `api_message`, `zip_sha256`, `zip_size`, `members`; API Key 미저장). 013/014도 메타로 기록하며, 메타·zip 해시가 일치하는 캐시는 재호출하지 않는다.

`data/interim/restored_financial_versions.csv` — 복원 버전당 1행, PK `rcept_no`, 17열: `corp_code`, `bsns_year`, `fs_div`(보유 통합 행의 범위), `rcept_no`, `rcept_dt`, `report_nm`, 재무계정 5개(DECIMAL(20,0), KRW), `currency_code`, `restoration_status`(COMPLETE/PARTIAL/FAILED), `account_statuses`, `precision`, `source_path`(xbrl 디렉터리 기준), `source_sha256`. RESTORED가 아닌 계정은 NULL이며 다른 버전·범위·기간 값으로 채우지 않는다. 기존 `integrated_financials.csv`는 변경하지 않는다.

| 규칙 | 내용 |
|---|---|
| 계정 | `ACCOUNT_RULES` 표준계정 ID와 같은 XBRL 개념(ifrs-full/dart 네임스페이스)만 사용. 계정명 대체·합산 없음 |
| context | 보고 기간 종료일 instant(BS) 또는 정확히 12개월 duration(IS·CF). 차원은 `ConsolidatedAndSeparateFinancialStatementsAxis` 하나(OFS=SeparateMember, CFS=ConsolidatedMember)만 허용 |
| 값 | 단위 KRW, 정수, 동일 개념·context 값 단일. 상태 RESTORED/NOT_FOUND/NIL/CONFLICT/CURRENCY_REVIEW/INVALID_AMOUNT. `precision`은 decimals 기준 EXACT 또는 ROUNDED_1E{n} |
| 정합성 | 인스턴스 entity = corp_code, 당기 context 연도 = bsns_year, DOCTYPE/ENTITY 선언 거부 |

기준일 금액 버전 판정(`full_asof_resolution.csv`): 기준일까지 공개된 비철회 사업보고서 버전을 최신순으로 따라가 첫 번째로 금액이 확인되는 버전을 사용한다. 보유 버전이면 HELD, XBRL 복원 버전이면 RESTORED. [첨부정정]은 (a) 보유 JSON을 그 공시 이후 수집했는데도 API 현재 버전이 그보다 앞선 보유 버전인 경우(`API_CURRENT_VERSION`) 또는 (b) fnlttXbrl 014(`XBRL_NO_FILE`)인 경우에만 재무 변경 없음으로 보고 직전 버전으로 넘어간다. 근거가 없거나 복원 실패·014인 정정본은 UNRESOLVED이며 미래 정정본·최신본으로 대체하지 않는다. 대상은 사업연도 결산월이 VERIFIED이고 12월인 행이며 결산월 미검증 행은 보류한다.

`acc_mt`는 VALID일 때만 원천값을 그대로 저장하며 결측·비정상 값을 12월로 대체하지 않는다. `fiscal_month_scope=CURRENT_COMPANY_PROFILE`은 수집 시점 기업개황의 현재 결산월임을 뜻하고, `historical_fiscal_month_status=UNVERIFIED`는 과거 사업연도별 결산월이 검증되지 않았음을 뜻한다. 현재 결산월을 과거 사업연도에 소급 적용하지 않으며, 공시 접수월만으로 결산월을 확정하지 않는다.

정정금액 후보의 원천 NULL 수는 13,969개 정정항목 기준이며, 최초공시번호 및 버전 관련 NULL 수는 65,753개 공시 버전 기준이다. 정정 통합 29,508행의 출력 결측률을 뜻하지 않는다. 관계 JSON은 관계 없음 `[]`와 확인 불가 NULL을 구분한다. 재무 원천 JSON은 덮어쓰지 않으며, 버전 선택 범위는 아래 문단을 따른다.

현재 재무 원천은 수집 단계에서 OFS 우선(OFS 013일 때만 CFS)으로 선택된 기업·사업연도별 최신 보고서 1건이며 과거 버전(history)은 없다. 따라서 STEP 7은 수집 manifest 선택본만 통합하고, 과거 버전·공개일 근거가 승인된 수집으로 확보되면 버전을 보존하여 Feature/Target 시점에 공개된 버전을 선택하도록 확장한다. 초기 학습은 12월 결산법인으로 제한한다(`target_spec.md` §11).

**시점 검증·학습 적격성 스키마 (STEP 8-5~8-8 구현).** `data_pipeline.py --stage eligibility`가 기존·복원 데이터만으로 생성한다(API 호출 없음, Feature 값·`target_labels.csv` 미생성). 출력은 `reports/eligibility/`이며 날짜는 'YYYY-MM-DD', 기준일 당일 공개분 포함.

| 파일 | 단위·키 | 주요 컬럼 |
|---|---|---|
| `contract_asof_selection.csv` | 기준일×계약 그룹, PK (`as_of_date`, `original_rcept_no`) | `supplier_corp_code`, `root_public_date`, `selection_status`(SELECTED/HOLD_AMBIGUOUS_ORDER/HOLD_BROKEN_CHAIN/HOLD_DUPLICATE_SEQ), `selected_rcept_no`·`selected_public_date`·`selected_version_seq`(SELECTED만), `visible_versions`, `future_versions_excluded` |
| `contract_visibility.csv` | 기준일 | `rows_visible`, `rows_future`, `rows_public_unconfirmed`, `unlinked_corrections_visible` |
| `correction_asof_events.csv` | 기준연도×정정공시, PK (`base_year`, `rcept_no`) | `correction_class`(AMOUNT_VERIFIED/AMOUNT_INVALID/AMOUNT_UNDETERMINED/NO_AMOUNT_CANDIDATE), `receipt_selection_status`, `is_linked`, `mentions_termination`, `termination_status`(CONFIRMED_BY_VERIFIED_AMOUNT/MENTION_ONLY), `same_pair_status`(CONFIRMED_SAME_EVENT/DISTINCT_EVENT_KEPT), `event_usage`(USED/EXCLUDED_UNLINKED/EXCLUDED_ROOT_NOT_PUBLIC/EXCLUDED_PREVIOUS_NOT_PUBLIC/DUPLICATE_REDISCLOSURE) |
| `snapshot_eligibility.csv` | PK (`corp_code`, `base_year`) | `snapshot_date`, `fiscal_status`(DECEMBER_CONFIRMED/FISCAL_MONTH_HOLD/NON_DECEMBER/FISCAL_UNKNOWN), `features_available`, `feature_eligible`, `exclusion_reason` |
| `feature_availability.csv` | PK (`corp_code`, `base_year`, `feature`) | `availability_status`(COMPLETE/PARTIAL/NO_EVENTS_CONFIRMED/UNAVAILABLE), `n_valid`, `n_total`, `reason` |
| `financial_asof_selection.csv` | X3 분모, PK (`corp_code`, `base_year`) | `x3_status`, `bsns_year`, `selection_status`, `fs_div`, `amount_rcept_no`, `amount_public_date`, `first_public_date` |
| `target_eligibility.csv` | PK (`run`, `corp_code`, `base_year`) | `target_year`, `label_cutoff_date`, `selection_status`(HELD/RESTORED/UNRESOLVED/NOT_PUBLIC/FISCAL_MONTH_HOLD/NON_DECEMBER/FINANCIAL_NOT_FOUND/RESOLUTION_MISSING), `amount_rcept_no`, `amount_public_date`, `fs_div`, R1·R2·`target`(Int, NULL 유지), `target_status`, `training_eligible`, `exclusion_reason` |
| `eligibility_summary.csv` | 긴 형식 | `section`(snapshot/feature/target), `run`, `base_year`, `metric`, `value` |
| `eligibility_checks.csv` | 검증 항목 | `check`, `violations`, `result`(PASS/FAIL), `note` |
| `policy_review.csv` | 정책 집계 | `metric`, `status`, `count` |

`reason`은 `|`로 결합한다. 고객 불확실성(`CUSTOMER_TIME_UNCERTAIN`, `CUSTOMER_NOT_IDENTIFIABLE`)과 실제 부재(`NO_OVERLAP_CONTRACT` 또는 NO_EVENTS_CONFIRMED), 정정 불완전성(`AMOUNT_CHANGE_UNDETERMINED`, `UNLINKED_CORRECTIONS_EXCLUDED`, `CHAIN_NOT_PUBLIC_EXCLUDED`)과 정정 없음(NO_EVENTS_CONFIRMED)을 구분한다. NO_EVENTS_CONFIRMED(실제 0)는 `n_total=0`일 때만 허용한다. `integration_quality.csv`에는 stage `eligibility`로 검증 결과를 추가한다.

**Feature Snapshot 품질 보고서 스키마 (STEP 9~12 구현).** `data_pipeline.py --stage features`가 STEP 8 `evaluate` 결과로 생성한다. 키는 `corp_code`, `base_year`, `snapshot_date`(스냅샷과 동일)이다.

| 파일 | 단위·키 | 주요 컬럼 |
|---|---|---|
| `reports/feature_quality.csv` | 결산월 12월 확인 스냅샷 1행 | `buyer_count_coverage`, `buyer_amount_coverage`, `contract_ratio_coverage`, `contract_period_coverage`, `correction_amount_coverage`(Float, 분모 0이면 NULL), `coverage_status`(COMPLETE/PARTIAL/NO_EVENTS_CONFIRMED/UNAVAILABLE), `partial_features`, `null_features` |
| `reports/features/feature_status.csv` | 스냅샷×Feature | `feature`, `value`, `status`(COMPLETE/PARTIAL/NO_EVENTS_CONFIRMED/UNAVAILABLE), `n_valid`, `n_total`, `reason` |
| `reports/features/feature_provenance.csv` | 스냅샷×Feature(원천 있는 행) | `feature`, `sources`(`|` 결합 접수번호: 계약 선택 버전, 정정공시, X3 재무 금액 버전) |
| `reports/features/feature_statistics.csv` | `scope`(ALL/연도)×Feature | `rows`, `valid`, `null`, `null_rate`, `zeros`, `min`, `p01`, `p05`, `p25`, `median`, `p75`, `p95`, `p99`, `max`, `mean`, `outliers_iqr`, `constant` |
| `reports/features/feature_checks.csv` | 검증 항목 | `check`, `violations`, `result`(PASS/FAIL), `note`. 스키마·PK·범위·NULL/0·원천 공개일·중복 및 STEP 8 시점 검증(`asof_` 접두) |
| `reports/features/snapshot_exclusions.csv` | 제외 스냅샷 | `exclusion_reason`(ALL_FEATURES_NULL 또는 결산월 상태) |

값 0은 `status=NO_EVENTS_CONFIRMED` 또는 계산된 값일 때만, NULL은 `status=UNAVAILABLE`일 때만 허용한다. `reason`의 `PERIOD_OR_HELD_UNKNOWN`은 feature_spec §11.1의 계약기간 불확실성이다. `integration_quality.csv`에는 stage `features`로 결과를 추가한다.

**Target·학습 데이터·분할·EDA 보고서 스키마 (STEP 13~15 구현).** `data_pipeline.py --stage training`이 Feature Snapshot과 STEP 8 재무 as-of 선택(`FinancialAsOf`)으로 생성한다. 실행(`run`)은 val_train, validation, final_train, test이다.

| 파일 | 단위·키 | 주요 컬럼 |
|---|---|---|
| `reports/targets/target_provenance_{run}.csv` | 실행×스냅샷, PK (`corp_code`, `base_year`, `snapshot_date`) | `run`, `target_year`, `rcept_no`(금액 버전), `fs_div`, `public_date`, `first_public_date`, `label_cutoff_date`, `selection_status`(HELD/RESTORED/UNRESOLVED/NOT_PUBLIC/FISCAL_MONTH_HOLD/NON_DECEMBER/FINANCIAL_NOT_FOUND/RESOLUTION_MISSING), `row_status`, `target_status`, `selection_reason`(LABELLED_{선택상태} 또는 제외 사유) |
| `reports/split_manifest.csv` | 실행×스냅샷 | 스냅샷 키, `run`, `fold_id`(DEV_2022/FINAL_2024), `split_role`(train/validation/test), `training_cutoff_date`, `label_cutoff_date`, `eligibility_reason`(TRAINING_ELIGIBLE 또는 TARGET_{target_status}) |
| `reports/targets/join_report.csv` | 실행 | `snapshot_rows`, `label_rows`, `matched`, `snapshot_only`, `label_only`, `target_null_excluded`, `all_features_null_excluded`, `training_rows` |
| `reports/targets/training_checks.csv` | 검증 항목 | `check`, `violations`, `result`, `note`. 라벨 PK·target_year·세 값 논리·상태 일치·cutoff·단일 cutoff·스키마·Target NULL·실행 간 라벨 혼합·Feature 보존·분할 순서·키 중복·Test 격리 |
| `reports/eda/class_distribution.csv` | 실행×범위(ALL/연도) | `rows`, `two_classes`, `positives`, `negatives`, `positive_rate`(Test는 건수·클래스 존재만) |
| `reports/eda/feature_profile.csv` | 범위×Feature | feature_statistics와 같은 형식(final_train) |
| `reports/eda/feature_target.csv` | Feature | `null_rate`, `zero_count`, 결측·관측·0별 양성률, 클래스별 중앙값, `auc_present`, `spearman_target`, 사분위 양성률 |
| `reports/eda/feature_correlation.csv` | Feature 쌍 | `pair_rows`, `spearman`(쌍별 완전 관측, 최소 30행) |
| `reports/eda/subgroup_impact.csv`, `outlier_sensitivity.csv` | 하위집단 | X1·X3 이상치, X3 공시/재무 매출 범위 차이(≥5배), X9·X10 및 고객 Feature 결측 하위집단의 규모·양성률·상관 변화(제거하지 않음) |

모델 입력은 X1~X10만 사용하며 식별정보·`target_year`·재무계정·위험 플래그·공개일·라벨 상태는 학습 CSV 또는 모델 입력에 넣지 않는다. EDA는 개발 실행만 사용하고 Test는 무결성 검증에만 사용한다. `integration_quality.csv`에는 stage `training`으로 결과를 추가한다.


## 11. 물리 직렬화 및 품질 계약

CSV UTF-8-SIG, 헤더 및 기존 26/11/13/14/14/16열 순서 고정. `__DART_NULL__`은 저장 시 결측 표현이며 로드 후 실제 문자열 잔존 0건을 검사한다. 빈 값도 로더에서 NULL 처리한다. ID는 string, 날짜는 ISO 날짜, 금액은 Decimal 기반 평문 문자열(지수형/float 반올림 금지), Feature는 nullable Float64/Int64, 라벨 Int8. Decimal 금액의 최대 precision/scale은 실제 분포 검증 후 DB 타입으로 확정하며 임의 절삭하지 않는다. JSON은 null을 사용하며 NaN/Infinity 직렬화 금지.

재무 통합의 행 단위 `financial_data_status` 제안 enum: COMPLETE(5계정 유효), PARTIAL(1~4개 유효), UNUSABLE(0개 유효, 비원화 포함), FISCAL_YEAR_MISMATCH(보고서 사업연도가 요청 연도와 다름, 금액 NULL), UNIT_ANOMALY_REVIEW(인접 연도 대비 단위 이상 의심, 통합 CSV의 금액 5개는 NULL 처리하고 원천 금액은 `financial_account_audit.csv` 및 `financial_provenance.csv`에 보존). 계정 단위 상태는 `financial_account_audit.csv`의 `selection_status`(data_mapping §11-5)로 분리하며 두 enum을 혼용하지 않는다. 공개일·회계기간 적격성은 별도 provenance로 판정하며 COMPLETE가 학습 적격을 뜻하지 않는다. currency_code는 원천 통화코드를 그대로 보존한다(원화면 KRW, 한 재무제표 안에 통화가 혼재해 범위가 불명확하면 NULL). 비원화(예: USD, CNY) 재무제표는 `*_krw` 금액 컬럼 5개를 NULL로 두고 financial_data_status를 UNUSABLE로 처리하며, 비원화 금액을 KRW 컬럼에 저장하지 않는다. 기업명은 현재 마스터 표기이며 모델 피처가 아니다.

보조 산출물 최소 논리 키 및 필드(핵심 CSV 변경 없음):

| 보고서 | 키/최소 필드 |
|---|---|
| source_inventory.csv | source_path, row_count, column_count, sha256, run_id |
| integration_quality.csv | stage, metric, value (기존 공유 형식 유지) |
| financial_account_audit.csv | 재무 복합키, feature_account, source_path, source_row_index, account_id, account_nm, account_detail, sj_div, currency, amount_raw, selection_status, reason |
| financial_provenance.csv | 재무 복합키, source_path, source_sha256, collected_at, receipt_date_candidate, financial_public_date, public_date_status, fiscal_year_end_month, fiscal_evidence, version_status |
| financial_integration/receipt_date_review.csv | 재무 복합키, receipt_date_candidate, reason, resolution_status |
| feature_quality.csv | 스냅샷 키, feature_name, coverage_status, eligible_count, used_count, excluded_count, reason, 관련 커버리지 |
| target_provenance.csv | 스냅샷 키, target_year, rcept_no, fs_div, public_date, label_cutoff_date, selection_reason |
| split_manifest.csv | 스냅샷 키, fold_id, split_role, training_cutoff_date, label_cutoff_date, eligibility_reason |

보고서의 실제 중복 후보 행은 원천 행 번호로 식별하고 실행별 run_id 또는 분리된 경로로 구분한다. 이미 구현된 계약/정정 감사 스키마는 변경하지 않는다. 필수 근거가 없으면 NULL 및 사유를 남긴다.
