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

`data/processed/target_labels.csv` — 14열, 기업·기준일별 1행. 복합키 `corp_code + base_year + snapshot_date`.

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

`data/processed/training_dataset.csv` — 16열. 식별정보 5개, Feature 10개, Target 1개.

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

정정금액 후보의 원천 NULL 수는 13,969개 정정항목 기준이며, 최초공시번호 및 버전 관련 NULL 수는 65,753개 공시 버전 기준이다. 정정 통합 29,508행의 출력 결측률을 뜻하지 않는다. 관계 JSON은 관계 없음 `[]`와 확인 불가 NULL을 구분한다. 재무 원천 JSON은 덮어쓰지 않으며, 버전 선택 범위는 아래 문단을 따른다.

현재 재무 원천은 수집 단계에서 OFS 우선(OFS 013일 때만 CFS)으로 선택된 기업·사업연도별 최신 보고서 1건이며 과거 버전(history)은 없다. 따라서 STEP 7은 수집 manifest 선택본만 통합하고, 과거 버전·공개일 근거가 승인된 수집으로 확보되면 버전을 보존하여 Feature/Target 시점에 공개된 버전을 선택하도록 확장한다. 초기 학습은 12월 결산법인으로 제한한다(`target_spec.md` §11).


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
