# Data Inventory

> 설계 기준선 v1.0 | 2026-12-07 | 구현 목표 및 검증 계약. 실측 완료 여부는 실행 보고서로 관리한다. 미확정 외부 의존성과 검증 실패는 차단 조건으로 취급한다. 산식·핵심 스키마는 원본 유지; 새 운영 기본안/enum은 사용자 승인 후 고정한다. 상세 실행 계약이 기존의 일반 설명보다 우선하며 API wire 규격(docs/api)은 AI 모델링 개발 완료 후 작성하며, 작성 전까지 API 관련 서술은 논리 계약이다.


## 1. Data Overview

자체 local data preprocessing에서 수집·파싱·정제한 OpenDART 데이터를 AI Repository의 입력 데이터로 활용한다.

원천 CSV는 총 23개이며, Tables 10개, Mappings 6개, Quality 7개로 구성된다.

| 데이터 출처 | 데이터 종류 | 확보 상태 |
|---|---|---|
| 자체 local data preprocessing | 계약 및 공시 데이터 | 확보 완료 |
| 자체 local data preprocessing | 계약 정정 데이터 | 확보 완료 |
| 자체 local data preprocessing | 고객사 식별 데이터 | 확보 완료 |
| 자체 local data preprocessing | 기업 마스터 데이터 | 확보 완료 |
| 자체 local data preprocessing | 매핑 및 품질검증 데이터 | 확보 완료 |
| OpenDART API | 기업별 연간 재무데이터 | 2019~2025 수집 완료(이전 실행 보고), 통합 미완료 |

## 2. Source Data Inventory

### 2.1. Tables

저장 위치: `data/raw/opendart/tables/`

| No. | 파일명 | 행 수 | 열 수 | 주요 내용 |
|---:|---|---:|---:|---|
| 1 | `opendart_corp_codes.csv` | 120,151 | 5 | 기업 고유번호 및 기업명 |
| 2 | `disclosure_list.csv` | 65,753 | 5 | 공시 목록 |
| 3 | `contract_text.csv` | 65,747 | 24 | 계약본문 및 계약 상세정보 |
| 4 | `contract_master.csv` | 36,239 | 3 | 고유 계약 식별정보 |
| 5 | `contract_versions.csv` | 65,753 | 24 | 계약 버전 및 시점별 정보 |
| 6 | `contract_correction.csv` | 29,508 | 7 | 정정공시 정보 |
| 7 | `contract_correction_item.csv` | 63,509 | 5 | 정정항목 및 정정 전후 원문 |
| 8 | `buyer_identity.csv` | 65,747 | 22 | 고객사 식별 및 표준화 |
| 9 | `buyer_code_candidates.csv` | 32,875 | 10 | 고객사 기업코드 매핑 후보 |
| 10 | `contract_buyer_mapping.csv` | 1,616 | 6 | 계약상대방 및 관계자 정보 |

### 2.2. Mappings

저장 위치: `data/raw/opendart/mappings/`

| No. | 파일명 | 행 수 | 열 수 | 주요 내용 |
|---:|---|---:|---:|---|
| 1 | `buyer_merger_mapping.csv` | 3 | 4 | 기업 합병 관계 |
| 2 | `company_alias_mapping.csv` | 84 | 2 | 기업명 별칭 매핑 |
| 3 | `company_history_mapping.csv` | 7 | 4 | 기업명 변경 이력 |
| 4 | `company_similarity_applied.csv` | 86 | 2 | 유사 기업명 통합 결과 |
| 5 | `contract_correction_candidates.csv` | 47,996 | 10 | 정정공시 연결 후보 |
| 6 | `contract_correction_links.csv` | 29,508 | 17 | 최초·정정공시 연결 결과 |

### 2.3. Quality

저장 위치: `data/raw/opendart/quality/`

| No. | 파일명 | 행 수 | 열 수 | 주요 내용 |
|---:|---|---:|---:|---|
| 1 | `company_similarity_mapping_audit.csv` | 89 | 4 | 기업명 통합 검증 |
| 2 | `contract_as_of_replay_audit.csv` | 4 | 14 | 과거 시점 계약 복원 검증 |
| 3 | `contract_final_validation_report.csv` | 40 | 4 | 계약 및 정정 데이터 검증 |
| 4 | `contract_version_amount_checks.csv` | 13,969 | 25 | 정정 전후 계약금액 검증 |
| 5 | `data_dictionary.csv` | 204 | 14 | 원천 데이터 컬럼 명세 |
| 6 | `final_quality_report.csv` | 105 | 7 | 최종 데이터 품질검증 |
| 7 | `final_unresolved_issues.csv` | 45,518 | 7 | 미해결 데이터 이슈 |

행 수와 열 수는 기존 로컬 전처리 환경의 `check_csv_structure.py` 실행 결과로 보고된 수치이다. 해당 스크립트와 원천 CSV는 이번 문서 검수에서 재실행하지 못했다. 로드맵 단계 8에서 원천 파일별 행·열 수 및 SHA-256을 재검증하고 `reports/source_inventory.csv`에 기록한다. 미해결 데이터 이슈의 행 수는 이슈 기록 수이며 고유 계약 수가 아니다.

## 3. Data Usage

23개의 원천 CSV를 보존하고, 통합 CSV 생성에 직접 활용하는 파일과 보조 및 검증 목적으로 활용하는 파일을 구분한다.

### 3.1. 직접 활용 데이터 — 10개

| No. | 원천 CSV | Contracts | Corrections |
|---:|---|:---:|:---:|
| 1 | `contract_versions.csv` | O | O |
| 2 | `disclosure_list.csv` | O | — |
| 3 | `contract_text.csv` | O | — |
| 4 | `buyer_identity.csv` | O | — |
| 5 | `contract_buyer_mapping.csv` | O | — |
| 6 | `contract_correction.csv` | — | O |
| 7 | `contract_correction_links.csv` | — | O |
| 8 | `contract_version_amount_checks.csv` | — | O |
| 9 | `contract_correction_item.csv` | — | O (정정 원문 대조) |
| 10 | `opendart_corp_codes.csv` | — | — (재무 기업명 JOIN) |

```mermaid
flowchart TD
    V[contract_versions.csv] --> C[integrated_contracts.csv · 26열]
    V --> R[integrated_corrections.csv · 11열]
    D[disclosure_list.csv] --> C
    T[contract_text.csv] --> C
    B[buyer_identity.csv] --> C
    M[contract_buyer_mapping.csv] --> C
    K[contract_correction.csv] --> R
    L[contract_correction_links.csv] --> R
    A[contract_version_amount_checks.csv] --> R
```

### 3.2. 보조 및 검증 데이터 — 13개

| No. | 파일명 | 활용 목적 |
|---:|---|---|
| 1 | `contract_master.csv` | 최초공시 및 계약 식별 검증 |
| 2 | `buyer_code_candidates.csv` | 고객사 식별 검증 |
| 3 | `buyer_merger_mapping.csv` | 기업 합병 관계 확인 |
| 4 | `company_alias_mapping.csv` | 기업명 표준화 검증 |
| 5 | `company_history_mapping.csv` | 기업명 변경 이력 확인 |
| 6 | `company_similarity_applied.csv` | 유사 기업명 통합 검증 |
| 7 | `contract_correction_candidates.csv` | 최초·정정공시 연결 검증 |
| 8 | `company_similarity_mapping_audit.csv` | 기업명 매핑 품질검증 |
| 9 | `contract_as_of_replay_audit.csv` | 시계열 데이터 누수 검증 |
| 10 | `contract_final_validation_report.csv` | 계약 데이터 품질검증 |
| 11 | `data_dictionary.csv` | 컬럼 및 자료형 확인 |
| 12 | `final_quality_report.csv` | 전체 데이터 품질검증 |
| 13 | `final_unresolved_issues.csv` | 미해결 데이터 예외 확인 |

직접 활용 데이터는 10개(43.5%), 보조 및 검증 데이터는 13개(56.5%)이다. 계약·정정에 직접 활용하는 고유 파일은 9개이며 재무 기업 마스터 1개를 더한 수치다. 직접 활용 여부는 현재 확정한 통합 CSV 컬럼 매핑을 기준으로 분류하며, 보조 데이터도 통합 전 검증 과정에서 참조할 수 있다.

## 4. Additional Data Collection

Feature 및 Target 생성을 위한 기업별 연간 재무데이터 수집 범위는 2019~2025년으로 고정한다. 기존 수집 결과를 활용한다.

| 재무데이터 | 영문 컬럼명 | 활용 목적 |
|---|---|---|
| 매출액 | `revenue_krw` | Feature (X3) |
| 영업이익 | `operating_profit_krw` | Target (R1) |
| 영업활동현금흐름 | `operating_cash_flow_krw` | Target (R1, R2) |
| 유동자산 | `current_assets_krw` | Target (R2) |
| 유동부채 | `current_liabilities_krw` | Target (R2) |

위 5개 재무계정을 수집한다. 수집 대상은 공급사 기업코드 약 1,900개, 2019~2025년 사업연도이며, OFS(별도재무제표)를 우선하고 미존재 시 CFS(연결재무제표)를 사용한다. 서로 다른 재무제표의 계정을 혼합하지 않으며, 실제 계정 확보율과 물리 자료형은 수집 결과에 따라 검증한다.

## 5. Data Storage Structure

```text
data/
├── README.md                # 데이터 안내
├── raw/
│   ├── opendart/
│   │   ├── tables/          # CSV 10개
│   │   ├── mappings/        # CSV 6개
│   │   ├── quality/         # CSV 7개
│   │   ├── company/         # 기업개황 원천 JSON (STEP 8-2, {corp_code}.json, history/)
│   │   ├── periodic_filings/ # 정기공시 목록 원천 JSON (STEP 8-3, {corp_code}/page_{NNN}.json, history/)
│   │   └── xbrl/            # 재무제표 원본 XBRL zip·메타 (STEP 8-4, {rcept_no}_{reprt_code}.zip/.json, history/)
│   └── financials/          # 재무 원천 JSON
├── interim/
│   ├── integrated_contracts.csv
│   ├── integrated_corrections.csv
│   ├── integrated_financials.csv
│   └── restored_financial_versions.csv  # 과거 재무 버전 복원 금액 (STEP 8-4, 통합 CSV와 별도)
├── features/
│   └── feature_snapshot.csv
└── processed/
    └── splits/              # label_cutoff 실행별 분리 저장 (target_spec §13.5, STEP 13~15)
        ├── val_train/       # Feature 2020, label cutoff 2022-12-31 (DEV_2022 train)
        ├── validation/      # Feature 2022, label cutoff 2024-12-31 (DEV_2022 validation)
        ├── final_train/     # Feature 2020~2022, label cutoff 2024-12-31 (FINAL_2024 train)
        └── test/            # Feature 2024, 동결일 2026-12-06 (FINAL_2024 test)
            ├── target_labels.csv     # 14열
            └── training_dataset.csv  # 16열
```

## 6. Data Output Inventory

| No. | 파일명 | 컬럼 수 | 상태 |
|---:|---|---:|---|
| 1 | `integrated_contracts.csv` | 26 | 명세 확정 |
| 2 | `integrated_corrections.csv` | 11 | 명세 확정 |
| 3 | `integrated_financials.csv` | 13 | 명세 확정 |
| 4 | `feature_snapshot.csv` | 14 | 명세 확정 |
| 5 | `splits/{run}/target_labels.csv` | 14 | 실행별 생성 |
| 6 | `splits/{run}/training_dataset.csv` | 16 | 실행별 생성 |

`{run}` = `val_train`·`validation`·`final_train`·`test`. 별도의 `train.csv`·`validation.csv`·`test.csv` 및 단일 경로 `data/processed/target_labels.csv`·`training_dataset.csv`는 생성하지 않으며 분할 역할은 `reports/split_manifest.csv`로 관리한다.

계약·정정 CSV는 사용자 보고 기준 생성 완료이고 나머지는 설계 산출물이다. 실제 파일의 재검증은 로드맵 STEP 8에서 수행한다. 재무데이터의 물리 자료형 및 계정 매핑은 수집 결과에 따라 검증한다.

## 7. Data Management Policy

| No. | 관리 원칙 | 내용 |
|---:|---|---|
| 1 | 원천 데이터 보존 | 자체 local data preprocessing 파일 수정 및 삭제 금지 |
| 2 | 원본 공시 관리 | ZIP·HTML은 자체 local data preprocessing 환경에 보존 |
| 3 | 입력 데이터 관리 | 정제 CSV 23개를 AI Repository의 `data/raw/opendart/`에 복사 |
| 4 | 산출물 분리 | 원천 데이터와 신규 생성 CSV 분리 |
| 5 | 결측값 관리 | `__DART_NULL__`을 Python 처리 단계에서 결측값으로 변환 |
| 6 | 식별자 관리 | 공시접수번호 및 기업코드의 문자열 자료형 유지 |
| 7 | 데이터 추적 | 원천 파일 및 공시접수번호를 통한 추적 |
| 8 | Git 관리 | 실제 데이터 CSV는 `.gitignore`로 업로드 제외 |
| 9 | 품질 관리 | 품질검증 결과 보존 및 통합 후 추가 검증 |
| 10 | 시점 관리 | Feature 기준일 이후 공개 정보의 피처 사용 금지; 학습 시점 이후 공개된 라벨의 학습 사용 금지 |

## 8. 수집 및 개발 단계별 산출물

Issue #5(로드맵 단계 4) 파일럿은 공급사 50개 × 7개 사업연도(350개 기업·연도 조합)를 대상으로 수행했다. 기존 이자비용 후보 확보율은 6.78%였다. 이 결과를 근거로 필수 재무계정을 5개로 조정하고, R1은 영업이익과 영업활동현금흐름이 모두 음수일 때 충족하도록 변경했다.

| 파일럿 지표 | 실측 결과 |
|---|---:|
| 전체 기업·연도 조합 | 350건 |
| 재무제표 확보 | 236건 |
| 필수 재무계정 5개 모두 확보 | 230건 |
| 변경된 Target 판정 가능 | 236건 |
| Target 양성 / 음성 / NULL | 53건 / 183건 / 114건 |
| 판정 가능 기준 양성 비율 | 22.46% (53/236) |
| R1 단독 / R2 단독 / 두 조건 중복 양성 | 33건 / 0건 / 20건 |

파일럿에서 R2 단독 양성이 0건이므로 R2가 양성 판정에 독립적으로 기여하는지는 전체 수집 후 재검증한다. 계정 확보율, 판정 가능률, Target 분포 및 R1/R2 중복도 함께 확인한다.

파일럿 이후 전체 수집은 13,300개 기업·연도 조합으로 확대 완료되었다(기존 실행 보고). 필수 재무 값은 13,300개 조합에 5개 계정값이 모두 존재한다고 가정하면 이론상 66,500개다. 실제 확보량과 API 요청 수는 별도로 집계한다.

로드맵 단계 5~8에서 통합 CSV 3개와 integration_quality.csv, correction_amount_audit.csv, financial_provenance.csv를 생성한다. 로드맵 단계 9~14에서 feature_quality.csv, target_provenance.csv 및 핵심 학습 CSV를 생성한다. 보조 보고서는 `reports/`에 저장하고 실행별 버전·설정·원천 해시를 기록한다. 실제 파일은 Git 추적에서 제외하고 명세·코드·비식별 테스트 fixture만 커밋한다.

초기 학습 대상은 기준일까지 관측된 공급사 중 적격 기업·연도이다. 약 1,900개 × 5년 = 약 9,500행은 이론적 후보 상한이며 실제 라벨 확보율과 모집단 필터에 따라 감소한다. 고객사 전체 재무제표 수집 및 공급망 그래프는 이번 범위에 포함하지 않는다.

현재 재무 원천은 수집 단계에서 OFS 우선(OFS 013일 때만 CFS)으로 선택된 기업·사업연도별 최신 보고서 1건이며 과거 버전(history)은 없다. 따라서 STEP 7은 수집 manifest 선택본만 통합하고, 과거 버전·공개일 근거가 승인된 수집으로 확보되면 버전을 보존하여 Feature/Target 시점에 공개된 버전을 선택하도록 확장한다. 초기 학습은 12월 결산법인으로 제한한다(`target_spec.md` §11).

STEP 8-5~8-8 시점 검증·학습 적격성 보고서는 `reports/eligibility/`(10개 CSV, 스키마는 data_dictionary §10)에 저장한다. Feature 값·라벨·분할 CSV는 생성하지 않으며 STEP 9 이후 산출물이다.

STEP 9~12 Feature 산출물은 `data/features/feature_snapshot.csv`(14열, data_dictionary §5)이며, 품질 보고서는 `reports/feature_quality.csv`와 `reports/features/`(5개 CSV, 스키마는 data_dictionary §10)에 저장한다. Target·학습 데이터는 생성하지 않는다.

STEP 13~15 산출물은 실행별 `data/processed/splits/{run}/target_labels.csv`(14열)·`training_dataset.csv`(16열)이다. 실행 정의는 `config/data.yaml`의 `eligibility.target_runs`와 `training.splits`, 분할 정보는 `reports/split_manifest.csv`, 라벨 근거는 `reports/targets/`, 개발 데이터 EDA는 `reports/eda/`에 저장한다(스키마는 data_dictionary §10). 모델 학습 산출물은 생성하지 않는다.

## 9. 공시 수집 기간 확인

기존 수집 계획 범위는 1999-01-01~2026-11-24이다. 실제 원천 CSV의 최소·최대 공개일 및 연도별 관측 건수는 미검증 상태이며, 계획 범위가 관측 완전성을 보장하지 않는다. 로드맵 단계 5~8에서 `disclosure_list.rcept_dt` 및 `contract_versions.public_date_confirmed`의 범위와 연도별 누락을 검증한다. 2020년 스냅샷의 X7·X8에는 최소 2017년 관측 이력이 필요하며, 이전에 시작한 장기계약도 확인한다. 이력이 불충분하면 관련 피처를 NULL 또는 부분 관측으로 기록한다.


## 10. 재무 원천 스냅샷 및 실측 이력

이전 실행 로그 기준(이번 MD 검토에서는 원천 실물 미제공): 1,900개 × 7년=13,300조합, SUCCESS 9,618, NO_DATA 3,682, ERROR 0, OFS 9,560, CFS 58. 원천 JSON 17,040개, 선택 계정행 1,404,623개로 보고되었다. FOUND는 매출 9,273, 영업이익 9,524, OCF 9,452, 유동자산 9,525, 유동부채 9,523; 5계정 확보 9,193건이라는 이전 보고는 STEP 7에서 재검증한다. 후보 확보 수와 최종 유효 금액·시점 적격 수는 다르다.

- 원천 경로: `data/raw/financials/{corp_code}/{bsns_year}/11011_{fs_div}.json`; 최상위 request/collected_at/response, 실제 계정 배열 response.list.
- `reports/financial_collection/full_collection.csv`를 현재 스냅샷 manifest로 사용한다. full_account_audit.csv, full_coverage.csv는 수집 비교 기준; pilot/smoke는 보존용.
- history/의 실제 존재 및 중복 여부는 검사한다. 수집 캐시가 모든 과거 공시 버전을 보장하지 않으므로 과거 자료 존재를 추정하지 않는다.
- NO_DATA와 미조회/ERROR는 별개 상태로 유지하며 가짜 재무행을 만들지 않는다.
- 계약·정정 이전 실행 결과: 계약 65,747×26, 정정 29,508×11, 검증 금액쌍 4,546건(사용자 보고). STEP 8에서 해시 및 재로드 검증.
- 결산월 및 공개일 근거 데이터는 학습 게이트이다. 기존 원천으로 확보 가능 여부부터 확인하고 부족하면 별도 승인된 수집/검증 작업으로 보완한다. STEP 7에서는 API 재호출 금지.
- Local AI DB에는 통합 결과만이 아니라 buyer_identity, contract_correction_item, contract_correction_links, contract_version_amount_checks, 재무 원천 및 수집 manifest의 재현 필드를 보존한다. Backend RDS에는 기존 서비스 데이터와 평가 결과만 둔다. 물리 DB 및 인프라 배치는 후속 단계.
