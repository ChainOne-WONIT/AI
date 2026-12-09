# Data Dictionary

> 최종본 | 모델 `fin_risk_lgbm_v1.0.0` | 설계 기준선 v1.0 기준. NULL 수는 실행 산출물 기준이다.

## 1. Data Type Convention

- 공시접수번호(`rcept_no`)는 14자리 문자열, 기업코드(`corp_code`)는 8자리 문자열로 유지한다(앞자리 0 보존).
- `__DART_NULL__`은 CSV 저장 시 결측 표현이며 로드 시 결측값으로 변환한다. 빈 값도 결측으로 처리한다. 실제 0과 구분한다.
- 날짜는 `YYYY-MM-DD`, Python에서는 datetime으로 처리한다.
- 금액은 Decimal로 읽어 소수부를 보존하고, 평문 문자열로 저장한다(지수형·float 반올림 없음).
- 원천 계약 비율은 퍼센트 단위, Feature 비율은 소수 단위이다.
- JSON 컬럼은 유효한 JSON 문자열이며 NaN/Infinity를 쓰지 않는다.
- Feature는 nullable Float64/Int64, 라벨은 Int8이다.
- CSV는 UTF-8-SIG, 헤더 포함, 아래 표의 컬럼 순서를 따른다(26/11/13/14/14/16열).

## 2. Integrated Contracts

`data/interim/integrated_contracts.csv` — 65,747행 × 26열, 공시 버전별 1행, PK `rcept_no`.

| No. | 컬럼 | 논리 자료형 | 출력 NULL 수 | 원천 | 설명 |
|---:|---|---|---:|---|---|
| 1 | `rcept_no` | string | 0 | `contract_versions.rcept_no` | 공시접수번호 |
| 2 | `original_rcept_no` | string | 8,427 | `contract_versions.original_rcept_no` | 최초 공시접수번호(contract_versions의 C3 연결 판단값) |
| 3 | `previous_version_rcept_no` | string | 44,904 | `contract_versions.previous_version_rcept_no` | 시간순 직전 버전의 공시접수번호 |
| 4 | `supplier_corp_code` | string | 0 | `contract_versions.supplier_corp_code` | 공시 발행 공급사 OpenDART 고유번호 |
| 5 | `supplier_name` | string | 0 | `disclosure_list.corp_name` | 공시 목록의 기업명 |
| 6 | `report_nm` | string | 0 | `disclosure_list.report_nm` | 공시 제목 |
| 7 | `filing_role` | string | 0 | `contract_versions.filing_role` | 최초·정정·미분류 공시 구분 |
| 8 | `version_seq` | Int64 | 9,289 | `contract_versions.version_seq` | 공개일로 순서를 확정할 수 있는 계약 버전 순번 |
| 9 | `previous_version_status` | string | 0 | `contract_versions.previous_version_status` | 직전 버전 확인 여부와 보류 이유 |
| 10 | `link_status` | string | 0 | `contract_versions.link_status` | contract_versions 기준 연결 상태 |
| 11 | `public_date_confirmed` | date | 737 | `contract_versions.public_date_confirmed` | 목록과 접수번호 날짜가 일치한 공개일(시각 미포함) |
| 12 | `public_date_status` | string | 0 | `contract_versions.public_date_status` | 공개일 근거의 일치·충돌 상태 |
| 13 | `item_name` | string | 0 | `contract_text.item_name` | 계약내용 또는 품목 |
| 14 | `contract_date` | date | 67 | `contract_text.contract_date` | 계약 체결 또는 수주일 |
| 15 | `contract_start_date` | date | 3,391 | `contract_versions.contract_start_date` | 계약 시작일 |
| 16 | `contract_end_date` | date | 5,196 | `contract_versions.contract_end_date` | 계약 종료일 |
| 17 | `contract_amount_krw` | DECIMAL(16,2) | 709 | `contract_versions.contract_amount_krw` | 정제 계약금액(원) |
| 18 | `supplier_revenue_krw` | Int64 | 34 | `contract_text.supplier_revenue_krw` | 공시 본문에 기재된 공급사 최근 매출액(원) |
| 19 | `contract_to_revenue_pct` | DECIMAL(10,3) | 718 | `contract_text.contract_to_revenue_pct` | 공시 기재 매출액 대비 계약금액 비율(%) |
| 20 | `contract_ratio_quality_status` | string | 0 | `contract_text.contract_ratio_quality_status` | 공시 비율과 재계산 비율 비교 상태 |
| 21 | `buyer_name_raw` | string | 1,600 | `buyer_identity.buyer_name_raw` | 계약상대방 원문 |
| 22 | `buyer_name_canonical` | string | 1,600 | `buyer_identity.buyer_name_canonical` | 검토된 매핑을 반영한 고객 표준 문자열 |
| 23 | `buyer_type` | string | 0 | `buyer_identity.buyer_type` | 고객 표기 유형 |
| 24 | `relationship_status` | string | 0 | `buyer_identity.relationship_status` | 복수·역할 관계의 추출 상태 |
| 25 | `buyer_identity_key` | string | 28,969 | 신규 생성 | 식별 가능한 고객 집계 키 |
| 26 | `buyer_relationships_json` | JSON | 395 | `contract_buyer_mapping` 사전 집계 | 관계자 및 역할 목록. 관계 없음 `[]`, 확인 불가 NULL |

본문 미존재 6건은 통합 CSV에서 제외하고 원천에 보존한다. 최초공시번호가 NULL인 행을 같은 계약으로 묶지 않는다.

## 3. Integrated Corrections

`data/interim/integrated_corrections.csv` — 29,508행 × 11열, 정정공시별 1행, PK `rcept_no`.

| No. | 컬럼 | 논리 자료형 | 출력 NULL 수 | 원천 | 설명 |
|---:|---|---|---:|---|---|
| 1 | `rcept_no` | string | 0 | `contract_correction.rcept_no` | 공시접수번호 |
| 2 | `original_rcept_no` | string | 8,427 | `contract_versions.original_rcept_no` | 최초 공시접수번호(C3 연결 판단값). contract_correction의 C1 값은 사용하지 않음 |
| 3 | `supplier_corp_code` | string | 0 | `contract_versions.supplier_corp_code` | 공급사 고유번호 |
| 4 | `correction_date` | date | 22 | `contract_correction.correction_date` | 정정문 표기 정정일 |
| 5 | `public_date_confirmed` | date | 30 | `contract_versions.public_date_confirmed` | 확인된 공개일 |
| 6 | `public_date_status` | string | 0 | `contract_versions.public_date_status` | 공개일 근거 상태 |
| 7 | `correction_reason_raw` | string | 0 | `contract_correction.correction_reason_raw` | 정정 사유 원문 |
| 8 | `previous_version_rcept_no` | string | 8,665 | `contract_versions.previous_version_rcept_no` | 시간순 직전 버전의 공시접수번호 |
| 9 | `link_status` | string | 0 | `contract_correction_links.link_status` | contract_correction_links 기준 연결 상태 |
| 10 | `before_amount_candidate` | DECIMAL(16,2) | 24,962 | `contract_version_amount_checks.before_amount_candidate` | 정정 전 계약 총액(원화·정정 전후 검증된 후보만) |
| 11 | `after_amount_candidate` | DECIMAL(16,2) | 24,962 | `contract_version_amount_checks.after_amount_candidate` | 정정 후 계약 총액(`before_amount_candidate`와 같은 정정항목) |

정정 전·후 금액이 모두 있는 공시는 4,546건이다. 금액 후보 선정 규칙은 data_mapping.md §3.3을 따르며, 모든 후보(13,969건)의 판정은 `reports/correction_amount_audit.csv`에 보존한다. 정정률은 Feature 단계에서 계산한다.

## 4. Integrated Financials

`data/interim/integrated_financials.csv` — 9,618행 × 13열, 기업·사업연도·재무제표 버전별 1행. 복합키 `corp_code + bsns_year + fs_div + rcept_no`.

| No. | 컬럼 | 자료형 | 출력 NULL 수 | 설명 |
|---:|---|---|---:|---|
| 1 | `corp_code` | string | 0 | 기업코드 |
| 2 | `corp_name` | string | 0 | 기업명(현재 마스터 표기, 모델 Feature 아님) |
| 3 | `bsns_year` | Int64 | 0 | 사업연도 |
| 4 | `fs_div` | string | 0 | OFS/CFS (OFS 9,560, CFS 58) |
| 5 | `rcept_no` | string | 0 | 재무제표 접수번호 |
| 6 | `financial_public_date` | date | 9,618 | 공개일. 수집 원천에 독립 근거가 없어 전부 NULL(`public_date_status=UNVERIFIED_NO_SOURCE`) |
| 7 | `revenue_krw` | Decimal | 348 | 매출액 |
| 8 | `operating_profit_krw` | Decimal | 102 | 영업이익 |
| 9 | `operating_cash_flow_krw` | Decimal | 171 | 영업활동현금흐름 |
| 10 | `current_assets_krw` | Decimal | 96 | 유동자산 |
| 11 | `current_liabilities_krw` | Decimal | 98 | 유동부채 |
| 12 | `currency_code` | string | 0 | 원천 통화코드(KRW 9,531, CNY 55, USD 32) |
| 13 | `financial_data_status` | string | 0 | 행 단위 검증 상태(§11) |

재무 공개일·버전·사업연도별 결산월은 이 CSV가 아니라 정기공시 목록 매칭 결과(`reports/periodic_filings/full_financial_links.csv`)와 기준일 금액 버전 판정(`reports/xbrl_restoration/full_asof_resolution.csv`)으로 판정한다. 비원화 재무제표는 `*_krw` 금액 5개를 NULL로 두고 UNUSABLE로 처리한다.

## 5. Feature Snapshot

`data/features/feature_snapshot.csv` — 4,105행 × 14열, 기업·기준일별 1행. 복합키 `corp_code + base_year + snapshot_date`.

| No. | 컬럼 | 자료형 | 출력 NULL 수 | 설명 |
|---:|---|---|---:|---|
| 1 | `corp_code` | string | 0 | 기업코드 |
| 2 | `corp_name` | string | 0 | 기업명 |
| 3 | `base_year` | Int64 | 0 | 기준연도 |
| 4 | `snapshot_date` | date | 0 | 관측 기준일(기준연도 12-31) |
| 5 | `max_contract_ratio_3y` | Float64 | 566 | X1 최근 3년 최대 매출대비 계약 비율 |
| 6 | `contract_ratio_over_100_count` | Int64 | 81 | X2 100% 이상 계약 건수 |
| 7 | `annual_revenue_contribution` | Float64 | 260 | X3 연간 계약 매출 기여도 추정 |
| 8 | `customer_concentration_hhi` | Float64 | 1,872 | X4 고객 집중도 |
| 9 | `top_customer_ratio` | Float64 | 1,872 | X5 최대 고객 비중 |
| 10 | `customer_count` | Int64 | 1,336 | X6 고객사 수 |
| 11 | `concentration_change_3y` | Float64 | 2,701 | X7 고객 집중도 변화 |
| 12 | `new_customer_ratio` | Float64 | 1,843 | X8 직전 3년간 관측되지 않은 고객 비중 |
| 13 | `major_contract_correction_count` | Int64 | 2,326 | X9 50% 이상 변경 정정 건수 |
| 14 | `max_contract_amount_change_rate` | Float64 | 2,326 | X10 절대 변경률이 가장 큰 정정의 부호 있는 변경률 |

산식과 관측기간은 feature_spec.md를 따른다. 결측은 0으로 바꾸지 않는다.

## 6. Target Labels

`data/processed/splits/{run}/target_labels.csv` — 14열, 실행(label cutoff)별 기업·기준일당 1행. 복합키 `corp_code + base_year + snapshot_date`. 같은 키라도 실행별 cutoff에 따라 재무 버전·라벨이 다를 수 있어 실행별로 분리 저장한다.

| No. | 컬럼 | 자료형 | NULL 허용 | 설명 |
|---:|---|---|:---:|---|
| 1 | `corp_code` | string | N | 기업코드 (8자리) |
| 2 | `base_year` | Int64 | N | Feature 기준연도 |
| 3 | `snapshot_date` | date | N | 관측 기준일 |
| 4 | `target_year` | Int64 | N | 예측 대상 사업연도 (base_year + 1) |
| 5 | `target_financial_public_date` | date | Y | 사용한 재무 금액 버전의 공개일 |
| 6 | `fs_div` | string | Y | OFS/CFS |
| 7 | `operating_profit_krw` | Decimal | Y | 영업이익 |
| 8 | `operating_cash_flow_krw` | Decimal | Y | 영업활동현금흐름 |
| 9 | `current_assets_krw` | Decimal | Y | 유동자산 |
| 10 | `current_liabilities_krw` | Decimal | Y | 유동부채 |
| 11 | `operating_cashflow_risk_flag` | Int8 | Y | R1 영업현금흐름 위험 |
| 12 | `liquidity_risk_flag` | Int8 | Y | R2 유동성 위험 |
| 13 | `target` | Int8 | Y | 재무위험 여부 0/1 또는 판정 불가(NULL) |
| 14 | `target_status` | string | N | 라벨 판정 상태(target_spec §8.1) |

판정 규칙은 target_spec.md를 따른다. 유동비율은 별도 컬럼으로 저장하지 않는다.

## 7. Training Dataset

`data/processed/splits/{run}/training_dataset.csv` — 16열. 식별정보 5개, Feature 10개, Target 1개. 같은 실행의 Feature Snapshot과 Target Labels를 키 1:1로 결합하고 Target NULL과 전 Feature NULL 행만 제외한다.

| No. | 컬럼 | 자료형 | NULL 허용 | 설명 |
|---:|---|---|:---:|---|
| 1 | `corp_code` | string | N | 기업코드 |
| 2 | `corp_name` | string | Y | 기업명 |
| 3 | `base_year` | Int64 | N | 기준연도 |
| 4 | `snapshot_date` | date | N | 관측 기준일 |
| 5 | `target_year` | Int64 | N | 예측 대상 사업연도 |
| 6~15 | X1~X10 | Float64/Int64 | Y | §5와 같은 순서·자료형 |
| 16 | `target` | Int8 | N | 정답 라벨 |

| 실행 | 행 수 |
|---|---:|
| `val_train` | 716 |
| `validation` | 808 |
| `final_train` | 2,279 |
| `test` | 848 |

식별정보·`target_year`·재무계정·위험 플래그·공개일·라벨 상태는 모델 입력이 아니다.

## 8. Data Constraints

- PK 중복·결측 0건, 식별자 길이 및 문자열 유지.
- JOIN 카디널리티 검증, 정정항목 사전 집계, 계약 중복 집계 없음.
- 계약금액은 검증된 원화 금액만 사용한다.
- 재무금액은 계정에 따라 음수 허용(영업이익·OCF). 유동자산·유동부채 음수는 해당 조건을 판정하지 않는다.
- 기준일 이후 공개된 공시·재무 버전과 미래 근거 고객 매핑을 Feature에 사용하지 않는다.
- Feature 범위는 feature_spec.md의 X1~X10 정의를 따른다.
- 원천 CSV와 원천 JSON을 덮어쓰지 않으며 오류와 제외 사유를 보고서에 기록한다.

## 9. 원천 명세 대조

원천 `quality/data_dictionary.csv`(204행 × 14열) 기준 원천 결측 수: contract_versions의 `contract_id`·`original_rcept_no` 각 8,433건, `version_seq` 9,295건, `public_date_confirmed` 737건; buyer_identity의 `buyer_name_canonical` 1,600건, `buyer_identity_name` 28,969건; contract_version_amount_checks(13,969행)의 `before_amount_candidate` 4,872건, `after_amount_candidate` 4,731건. 원천 수치는 원천 테이블 전체 기준이며 통합 CSV의 출력 NULL 수(§2~§3)와 단위가 다르다.

## 10. 보조 산출물 스키마

다음 보고서는 모델 입력이 아닌 검증·재현용이다.

### 10.1. 통합 단계

| 보고서 (reports/) | 키 | 컬럼 |
|---|---|---|
| `integration_quality.csv` | stage + metric | `stage`, `metric`, `value` |
| `correction_amount_audit.csv` | rcept_no + item_seq | 원문(`corrected_field_raw`, `before/after_value_raw`), 금액 후보, 단위 근거, 비교 금액, `before_vs_previous_status`, `before_vs_direct_target_status`, `after_vs_current_status`, `candidate_status`, `candidate_reason`, `selection_status`, `selection_reason` 등 29열 |
| `financial_account_audit.csv` | 재무 복합키 + feature_account | `source_path`, `source_row_index`, `account_id`, `account_nm`, `account_detail`, `sj_div`, `currency`, `amount_raw`, `candidate_count`, `candidate_classes`, `selection_status`, `reason`, `selected_amount`, `row_quarantine`, `output_amount`, `prev_year_ratio`, `next_year_ratio`, `unit_jump_flag`, `sign_change_vs_neighbor` |
| `financial_provenance.csv` | 재무 복합키 | `source_path`, `source_sha256`, `collected_at`, `requested_bsns_year`, `source_bsns_years`, `account_row_count`, `source_currencies`, `receipt_date_candidate`, `financial_public_date`, `public_date_status`, `fiscal_year_end_month`, `fiscal_evidence`, `version_status`, `receipt_shared_years`, `financial_data_status`, `quarantine_reasons`, `unit_anomaly_detail` |
| `financial_integration/receipt_date_review.csv` | 재무 복합키 | `receipt_date_candidate`, `receipt_year_lag`, `days_after_calendar_year_end`, `reason`, `resolution_status` |
| `{contract,correction,financial}_integration/` | — | 품질 지표, NULL 보고, 상태 분포 |

### 10.2. 기업개황 수집

원천 `data/raw/opendart/company/{corp_code}.json`(최상위 `request`{endpoint, corp_code} / `collected_at` / `response` 원문, API Key 미저장, 재수집 시 기존 파일은 `history/{corp_code}_{UTC}.json`으로 보존). 결과 `reports/company_collection/{pilot|full}_collection.csv`는 corp_code PK, 17열: `corp_code`, `collection_status`, `api_status`, `api_message`, `response_corp_code`, `corp_code_match`, `corp_name`, `acc_mt_raw`, `acc_mt`, `acc_mt_status`, `fiscal_month_scope`, `historical_fiscal_month_status`, `source_path`, `source_sha256`, `collected_at`, `from_cache`, `error`.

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

`acc_mt`는 VALID일 때만 원천값을 저장한다. `fiscal_month_scope=CURRENT_COMPANY_PROFILE`은 수집 시점의 현재 결산월이라는 뜻이고, `historical_fiscal_month_status=UNVERIFIED`는 과거 사업연도별 결산월이 아니라는 뜻이다. 현재 결산월을 과거 사업연도에 소급하지 않는다.

### 10.3. 정기공시 목록

원천 `data/raw/opendart/periodic_filings/{corp_code}/page_{NNN}.json`(최상위 `request`{endpoint, corp_code, bgn_de, end_de, pblntf_ty, pblntf_detail_ty, last_reprt_at, page_count, page_no} / `collected_at` / `response`, API Key 미저장, 재수집 시 `history/` 보존). 서버는 `pblntf_detail_ty=A001`이어도 반기·분기보고서를 함께 반환하므로 보고서 종류는 보고서명으로 판정한다(`사업보고서`=ANNUAL, `반기보고서`=HALF, `분기보고서`=QUARTER, 그 외 OTHER). 최초·정정·철회 행을 모두 보존한다.

| 파일 (reports/periodic_filings/) | 주요 컬럼 |
|---|---|
| `{mode}_collection.csv` | corp_code, collection_status(SUCCESS/NO_DATA/INCONSISTENT/ERROR), total_count, total_page, rows_collected, pages_from_cache, pages_fetched, error |
| `{mode}_filings.csv` | corp_code, rcept_no, rcept_dt, report_nm, report_base_nm, report_kind, report_tags, is_amendment, rm, is_withdrawn, period_ym/period_year/period_month, flr_nm, original_rcept_no/dt, latest_rcept_no/dt, version_count, version_seq |
| `{mode}_financial_links.csv` | 재무 키 + 매칭 공시 컬럼, link_status(MATCHED/NOT_IN_LIST/CORP_NOT_COLLECTED), financial_public_date, financial_first_public_date, public_date_status, version_differs_from_original, is_latest_version, rcept_dt_matches_rcept_no, period_year_minus_bsns_year, prior_annual_period_ym, fiscal_period_months, fiscal_month_status, fiscal_month_reason, report_fiscal_month, current_acc_mt, fiscal_month_check |
| `{mode}_restoration_targets.csv` | corp_code, bsns_year, base_year, usage_role(FEATURE_SNAPSHOT/TARGET_LABEL_CUTOFF), as_of_date, held_rcept_no, held_public_date, restore_rcept_no, restore_public_date, restore_report_nm, prior_version_status(AVAILABLE/NO_PRIOR_VERSION), fiscal_month_status, report_fiscal_month |

- 공개일: `financial_public_date`는 재무 rcept_no와 정확히 매칭된 사업보고서의 `rcept_dt`, `financial_first_public_date`는 같은 보고 기간 최초 제출본의 `rcept_dt`이다. 접수번호 앞 8자리는 공개일 근거로 사용하지 않는다(불일치 사례 존재).
- 사업연도별 결산월: 매칭 사업보고서의 보고 기간 연도가 bsns_year와 같고, 같은 연도 사업보고서 기간이 하나이며, 직전 사업보고서 기간과의 간격이 12개월(직전 기간 미수집 시 판정 생략)이면 `fiscal_month_status=VERIFIED`, `report_fiscal_month`=보고 기간 월이다. 그 외(NOT_MATCHED, NOT_ANNUAL_REPORT, PERIOD_MISSING, PERIOD_YEAR_MISMATCH, MULTIPLE_ANNUAL_PERIODS_IN_YEAR, FISCAL_PERIOD_NOT_12_MONTHS)는 UNVERIFIED이다.
- 복원 대상: 기준일에 사용할 재무 행의 보유 버전 공개일이 기준일 이후인 경우이다. `restore_rcept_no`는 기준일까지 공개된 같은 보고서의 최신 비철회 버전이다.

### 10.4. 재무 버전 복원 (XBRL)

원천 `data/raw/opendart/xbrl/{rcept_no}_{reprt_code}.zip`(fnlttXbrl 원문)과 같은 이름의 `.json` 메타(`request`{endpoint, rcept_no, reprt_code}, `collected_at`, `api_status`, `api_message`, `zip_sha256`, `zip_size`, `members`; API Key 미저장). 013/014도 메타로 기록하며, 메타·zip 해시가 일치하는 캐시는 재호출하지 않는다.

`data/interim/restored_financial_versions.csv` — 366행 × 17열, 복원 버전당 1행, PK `rcept_no`: `corp_code`, `bsns_year`, `fs_div`, `rcept_no`, `rcept_dt`, `report_nm`, 재무계정 5개(DECIMAL(20,0), KRW), `currency_code`, `restoration_status`(COMPLETE/PARTIAL/FAILED), `account_statuses`, `precision`, `source_path`, `source_sha256`. RESTORED가 아닌 계정은 NULL이며 다른 버전·범위·기간 값으로 채우지 않는다. `integrated_financials.csv`는 변경하지 않는다.

| 규칙 | 내용 |
|---|---|
| 계정 | `ACCOUNT_RULES` 표준계정 ID와 같은 XBRL 개념(ifrs-full/dart 네임스페이스)만 사용. 계정명 대체·합산 없음 |
| context | 보고 기간 종료일 instant(BS) 또는 정확히 12개월 duration(IS·CF). 차원은 `ConsolidatedAndSeparateFinancialStatementsAxis` 하나(OFS=SeparateMember, CFS=ConsolidatedMember)만 허용 |
| 값 | 단위 KRW, 정수, 동일 개념·context 값 단일. 상태 RESTORED/NOT_FOUND/NIL/CONFLICT/CURRENCY_REVIEW/INVALID_AMOUNT. `precision`은 decimals 기준 EXACT 또는 ROUNDED_1E{n} |
| 정합성 | 인스턴스 entity = corp_code, 당기 context 연도 = bsns_year, DOCTYPE/ENTITY 선언 거부 |

`reports/xbrl_restoration/`: `{mode}_collection.csv`(rcept_no + reprt_code: 수집 상태·zip 해시·캐시), `{mode}_restored_accounts.csv`(rcept_no + account: 계정 추출 상태·context·단위·정밀도·보유 금액 대비), `full_asof_resolution.csv`(corp_code + bsns_year + usage_role + as_of_date: 기준일 금액 버전 판정 HELD/RESTORED/UNRESOLVED).

기준일 금액 버전 판정: 기준일까지 공개된 비철회 사업보고서 버전을 최신순으로 따라가 처음 금액이 확인되는 버전을 사용한다. 보유 버전이면 HELD, XBRL 복원 버전이면 RESTORED이다. [첨부정정]은 (a) 보유 JSON을 그 공시 이후 수집했는데도 API 현재 버전이 그보다 앞선 보유 버전인 경우(`API_CURRENT_VERSION`) 또는 (b) fnlttXbrl 014(`XBRL_NO_FILE`)인 경우에만 재무 변경 없음으로 보고 직전 버전으로 넘어간다. 근거가 없거나 복원 실패인 정정본은 UNRESOLVED이며 미래 정정본·최신본으로 대체하지 않는다. 대상은 사업연도 결산월이 VERIFIED이고 12월인 행이다.

### 10.5. 시점 검증·학습 적격성

`data_pipeline.py --stage eligibility`가 기존·복원 데이터만으로 생성한다(API 호출 없음). 출력 `reports/eligibility/`, 날짜 `YYYY-MM-DD`, 기준일 당일 공개분 포함.

| 파일 | 단위·키 | 주요 컬럼 |
|---|---|---|
| `contract_asof_selection.csv` | PK (`as_of_date`, `original_rcept_no`) | `supplier_corp_code`, `root_public_date`, `selection_status`(SELECTED/HOLD_AMBIGUOUS_ORDER/HOLD_BROKEN_CHAIN/HOLD_DUPLICATE_SEQ), `selected_rcept_no`·`selected_public_date`·`selected_version_seq`, `visible_versions`, `future_versions_excluded` |
| `contract_visibility.csv` | 기준일 | `rows_visible`, `rows_future`, `rows_public_unconfirmed`, `unlinked_corrections_visible` |
| `correction_asof_events.csv` | PK (`base_year`, `rcept_no`) | `correction_class`(AMOUNT_VERIFIED/AMOUNT_INVALID/AMOUNT_UNDETERMINED/NO_AMOUNT_CANDIDATE), `receipt_selection_status`, `is_linked`, `mentions_termination`, `termination_status`(CONFIRMED_BY_VERIFIED_AMOUNT/MENTION_ONLY), `same_pair_status`(CONFIRMED_SAME_EVENT/DISTINCT_EVENT_KEPT), `event_usage`(USED/EXCLUDED_UNLINKED/EXCLUDED_ROOT_NOT_PUBLIC/EXCLUDED_PREVIOUS_NOT_PUBLIC/DUPLICATE_REDISCLOSURE) |
| `snapshot_eligibility.csv` | PK (`corp_code`, `base_year`) | `snapshot_date`, `fiscal_status`(DECEMBER_CONFIRMED/FISCAL_MONTH_HOLD/NON_DECEMBER/FISCAL_UNKNOWN), `features_available`, `feature_eligible`, `exclusion_reason` |
| `feature_availability.csv` | PK (`corp_code`, `base_year`, `feature`) | `availability_status`(COMPLETE/PARTIAL/NO_EVENTS_CONFIRMED/UNAVAILABLE), `n_valid`, `n_total`, `reason` |
| `financial_asof_selection.csv` | PK (`corp_code`, `base_year`) | `x3_status`, `bsns_year`, `selection_status`, `fs_div`, `amount_rcept_no`, `amount_public_date`, `first_public_date` |
| `target_eligibility.csv` | PK (`run`, `corp_code`, `base_year`) | `target_year`, `label_cutoff_date`, `selection_status`(HELD/RESTORED/UNRESOLVED/NOT_PUBLIC/FISCAL_MONTH_HOLD/NON_DECEMBER/FINANCIAL_NOT_FOUND/RESOLUTION_MISSING), `amount_rcept_no`, `amount_public_date`, `fs_div`, R1·R2·`target`, `target_status`, `training_eligible`, `exclusion_reason` |
| `eligibility_summary.csv` | 긴 형식 | `section`(snapshot/feature/target), `run`, `base_year`, `metric`, `value` |
| `eligibility_checks.csv` | 검증 항목 | `check`, `violations`, `result`(PASS/FAIL), `note` — 30항목 PASS |
| `policy_review.csv` | 정책 집계 | `metric`, `status`, `count` |

`reason`은 `|`로 결합한다. 고객 불확실성(`CUSTOMER_TIME_UNCERTAIN`, `CUSTOMER_NOT_IDENTIFIABLE`)과 실제 부재(`NO_OVERLAP_CONTRACT` 또는 NO_EVENTS_CONFIRMED), 정정 불완전성(`AMOUNT_CHANGE_UNDETERMINED`, `UNLINKED_CORRECTIONS_EXCLUDED`, `CHAIN_NOT_PUBLIC_EXCLUDED`)과 정정 없음(NO_EVENTS_CONFIRMED)을 구분한다. NO_EVENTS_CONFIRMED(실제 0)는 `n_total=0`일 때만 허용한다.

### 10.6. Feature 품질

`data_pipeline.py --stage features`가 생성한다. 키는 `corp_code`, `base_year`, `snapshot_date`이다.

| 파일 | 단위 | 주요 컬럼 |
|---|---|---|
| `reports/feature_quality.csv` | 스냅샷 | `buyer_count_coverage`, `buyer_amount_coverage`, `contract_ratio_coverage`, `contract_period_coverage`, `correction_amount_coverage`(분모 0이면 NULL), `coverage_status`, `partial_features`, `null_features` |
| `reports/features/feature_status.csv` | 스냅샷×Feature | `feature`, `value`, `status`(COMPLETE/PARTIAL/NO_EVENTS_CONFIRMED/UNAVAILABLE), `n_valid`, `n_total`, `reason` |
| `reports/features/feature_provenance.csv` | 스냅샷×Feature | `feature`, `sources`(`|` 결합 접수번호: 계약 선택 버전, 정정공시, X3 재무 금액 버전) |
| `reports/features/feature_statistics.csv` | `scope`(ALL/연도)×Feature | `rows`, `valid`, `null`, `null_rate`, `zeros`, `min`, `p01`, `p05`, `p25`, `median`, `p75`, `p95`, `p99`, `max`, `mean`, `outliers_iqr`, `constant` |
| `reports/features/feature_checks.csv` | 검증 항목 | `check`, `violations`, `result`, `note` — 53항목 PASS |
| `reports/features/snapshot_exclusions.csv` | 제외 스냅샷 | `exclusion_reason`(ALL_FEATURES_NULL 7, FISCAL_UNKNOWN 232, NON_DECEMBER 51, FISCAL_MONTH_HOLD 10) |

값 0은 `status=NO_EVENTS_CONFIRMED` 또는 계산된 값일 때만, NULL은 `status=UNAVAILABLE`일 때만 허용한다.

### 10.7. Target·분할·EDA

`data_pipeline.py --stage training`이 생성한다. 실행(`run`)은 val_train, validation, final_train, test이다.

| 파일 | 단위·키 | 주요 컬럼 |
|---|---|---|
| `reports/targets/target_provenance_{run}.csv` | 실행×스냅샷 | `run`, 스냅샷 키, `target_year`, `rcept_no`(금액 버전), `fs_div`, `public_date`, `first_public_date`, `label_cutoff_date`, `selection_status`, `row_status`, `target_status`, `selection_reason` |
| `reports/split_manifest.csv` | 실행×스냅샷 | 스냅샷 키, `run`, `fold_id`(DEV_2022/FINAL_2024), `split_role`(train/validation/test), `training_cutoff_date`, `label_cutoff_date`, `eligibility_reason` |
| `reports/targets/join_report.csv` | 실행 | `snapshot_rows`, `label_rows`, `matched`, `snapshot_only`, `label_only`, `target_null_excluded`, `all_features_null_excluded`, `training_rows` |
| `reports/targets/training_checks.csv` | 검증 항목 | `check`, `violations`, `result`, `note` — 63항목 PASS |
| `reports/eda/class_distribution.csv` | 실행×범위(ALL/연도) | `rows`, `two_classes`, `positives`, `negatives`, `positive_rate`(Test는 건수·클래스 존재만) |
| `reports/eda/feature_profile.csv` | 범위×Feature | feature_statistics와 같은 형식(final_train) |
| `reports/eda/feature_target.csv` | Feature | 결측률, 0 건수, 결측·관측·0별 양성률, 클래스별 중앙값, `auc_present`, `spearman_target`, 사분위 양성률 |
| `reports/eda/feature_correlation.csv` | Feature 쌍 | `pair_rows`, `spearman`(쌍별 완전 관측, 최소 30행) |
| `reports/eda/subgroup_impact.csv`, `outlier_sensitivity.csv` | 하위집단 | X1·X3 이상치, X3 공시/재무 매출 범위 차이(≥5배), 결측 하위집단의 규모·양성률·상관 변화 |

EDA는 개발 실행만 사용하고 Test는 무결성 검증에만 사용한다.

### 10.8. 모델링

| 파일 | 내용 |
|---|---|
| `reports/test_predictions.csv` | `corp_code`, `base_year`, `snapshot_date`, `corp_name`, `target_year`, `target`, `sample`, `model`, `probability`, `risk_score`, `raw_score`, `predicted_label_0_5`, `predicted_label_analysis`, `model_version` |
| `reports/shap_importance.csv` | `rank`, `feature_order`, `feature`, `mean_abs_shap`, `mean_shap`, `value_shap_spearman`, `direction`, NULL·0 하위집단별 SHAP, `sample`(final_train/test) |
| `reports/model_comparison.csv` | 단계, 후보, 클래스 가중치, iteration, Train/Validation AP·ROC-AUC·Gap·Brier, 파라미터 |
| `reports/modeling/model_checks.csv` | 모델 검증 31항목 PASS |

## 11. 재무 상태 enum

행 단위 `financial_data_status`(통합 재무 CSV):

| 값 | 의미 | 건수 |
|---|---|---:|
| COMPLETE | 5개 계정 모두 유효 | 9,183 |
| PARTIAL | 1~4개 계정 유효 | 343 |
| UNUSABLE | 유효 계정 0개(비원화 포함) | 88 |
| UNIT_ANOMALY_REVIEW | 인접 연도 대비 단위 이상 의심. 금액 5개 NULL, 원천 금액은 감사·provenance 보고서에 보존 | 3 |
| FISCAL_YEAR_MISMATCH | 보고서 사업연도가 요청 연도와 다름. 금액 NULL | 1 |

계정 단위 `selection_status`(`financial_account_audit.csv`): SELECTED / DEDUPLICATED / CONFLICT / NOT_FOUND / MISSING_AMOUNT / INVALID_AMOUNT / CURRENCY_REVIEW. 두 enum은 혼용하지 않는다. COMPLETE가 학습 적격을 뜻하지 않으며, 공개일·결산월 적격성은 §10.3~§10.5로 판정한다.
