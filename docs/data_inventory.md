# Data Inventory

> 최종본 | 모델 `fin_risk_lgbm_v1.0.0` | 설계 기준선 v1.0 기준. 행·열 수는 로컬 원천 파일과 실행 산출물 기준이다.

## 1. Data Overview

자체 local data preprocessing에서 수집·파싱·정제한 OpenDART 계약 공시 CSV 23개(Tables 10개, Mappings 6개, Quality 7개)와 OpenDART API로 수집한 재무제표·기업개황·정기공시 목록·재무 XBRL을 사용한다.

| 데이터 출처 | 데이터 종류 | 상태 |
|---|---|---|
| 자체 local data preprocessing | 계약·공시, 정정, 고객사 식별, 기업 마스터, 매핑·품질검증 | 확보·통합 완료 |
| OpenDART `fnlttSinglAcntAll.json` | 공급사 연간 재무제표(2019~2025) | 수집·통합 완료 |
| OpenDART `company.json` | 공급사 기업개황(현재 결산월) | 수집 완료 |
| OpenDART `list.json` | 공급사 정기공시 목록(공개일·정정 이력·사업연도별 결산월) | 수집 완료 |
| OpenDART `fnlttXbrl.xml` | 과거 재무제표 버전 원문(XBRL) | 복원 대상 수집·복원 완료 |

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
| 7 | `final_unresolved_issues.csv` | 45,518 | 7 | 미해결 데이터 이슈(이슈 기록 수, 고유 계약 수 아님) |

### 2.4. 공시 기간

- `disclosure_list.rcept_dt`: 2006-01-02 ~ 2026-11-24
- `contract_versions.public_date_confirmed`: 2006-01-13 ~ 2026-11-24
- 공급사(`contract_versions.supplier_corp_code`) 고유 기업코드: 1,900개

## 3. Data Usage

### 3.1. 직접 활용 데이터 — 10개

| No. | 원천 CSV | Contracts | Corrections | 기타 |
|---:|---|:---:|:---:|---|
| 1 | `contract_versions.csv` | O | O | 공급사 목록(수집 대상) |
| 2 | `disclosure_list.csv` | O | — | |
| 3 | `contract_text.csv` | O | — | |
| 4 | `buyer_identity.csv` | O | — | 고객 시점 근거 |
| 5 | `contract_buyer_mapping.csv` | O | — | |
| 6 | `contract_correction.csv` | — | O | |
| 7 | `contract_correction_links.csv` | — | O | |
| 8 | `contract_version_amount_checks.csv` | — | O | |
| 9 | `contract_correction_item.csv` | — | O (정정 원문 대조) | |
| 10 | `opendart_corp_codes.csv` | — | — | 재무 기업명 JOIN |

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
    I[contract_correction_item.csv] --> R
```

### 3.2. 보조 및 검증 데이터 — 13개

| No. | 파일명 | 활용 목적 |
|---:|---|---|
| 1 | `contract_master.csv` | 최초공시 및 계약 식별 검증 |
| 2 | `buyer_code_candidates.csv` | 고객사 식별 검증 |
| 3 | `buyer_merger_mapping.csv` | 기업 합병 관계(고객 시점 판정) |
| 4 | `company_alias_mapping.csv` | 기업명 표준화 검증 |
| 5 | `company_history_mapping.csv` | 기업명 변경 이력(고객 시점 판정) |
| 6 | `company_similarity_applied.csv` | 유사 기업명 통합 검증 |
| 7 | `contract_correction_candidates.csv` | 최초·정정공시 연결 검증 |
| 8 | `company_similarity_mapping_audit.csv` | 기업명 매핑 품질검증 |
| 9 | `contract_as_of_replay_audit.csv` | 시계열 데이터 누수 검증 |
| 10 | `contract_final_validation_report.csv` | 계약 데이터 품질검증 |
| 11 | `data_dictionary.csv` | 컬럼 및 자료형 확인 |
| 12 | `final_quality_report.csv` | 전체 데이터 품질검증 |
| 13 | `final_unresolved_issues.csv` | 미해결 데이터 예외 확인 |

## 4. OpenDART 수집 결과

### 4.1. 재무제표 (Issue #5)

- 대상: 공급사 1,900개 × 2019~2025 사업연도 = 13,300개 조합, 사업보고서(`reprt_code=11011`).
- 재무제표 선택: OFS 우선, OFS 응답이 013(데이터 없음)일 때만 CFS.
- 결과(`reports/financial_collection/full_collection.csv`): SUCCESS 9,618(OFS 9,560, CFS 58), NO_DATA 3,682, ERROR 0. 원천 JSON 17,040개, 선택 계정행 1,404,623개.

| 재무계정 | 영문 컬럼명 | 활용 | 후보 확보(9,618건 중) |
|---|---|---|---:|
| 매출액 | `revenue_krw` | Feature (X3) | 9,273 |
| 영업이익 | `operating_profit_krw` | Target (R1) | 9,524 |
| 영업활동현금흐름 | `operating_cash_flow_krw` | Target (R1, R2) | 9,452 |
| 유동자산 | `current_assets_krw` | Target (R2) | 9,525 |
| 유동부채 | `current_liabilities_krw` | Target (R2) | 9,523 |

### 4.2. 파일럿과 Target 정의 조정 (Issue #5)

파일럿은 공급사 50개 × 7개 사업연도(350개 조합)로 수행했다. 기존 이자비용 후보 확보율이 6.78%여서 필수 재무계정을 5개로 조정하고, R1을 영업이익과 영업활동현금흐름이 모두 음수일 때로 변경했다.

| 파일럿 지표 | 결과 |
|---|---:|
| 전체 기업·연도 조합 | 350건 |
| 재무제표 확보 | 236건 |
| 필수 재무계정 5개 모두 확보 | 230건 |
| Target 양성 / 음성 / NULL | 53건 / 183건 / 114건 |
| 판정 가능 기준 양성 비율 | 22.46% (53/236) |

### 4.3. 기업개황·정기공시·XBRL (Issue #13)

| 수집 | 결과 |
|---|---|
| 기업개황(`company.json`) | 1,900개 SUCCESS. 현재 결산월 12월 1,870, 3월 13, 6월 6, 9월 6, 10월 2 |
| 정기공시 목록(`list.json`, 2019-01-01~2026-12-07) | SUCCESS 1,619, NO_DATA 281. 공시 행 51,104건 |
| 재무 접수번호 매칭 | 9,618건 모두 MATCHED. 사업연도별 결산월 VERIFIED 9,603, UNVERIFIED 15 |
| 복원 대상(기준일 필요 버전 ≠ 보유 버전) | 909건 |
| 재무 XBRL(`fnlttXbrl`) | 365건 요청: SUCCESS 358, NO_FILE(014) 7 |
| 복원 재무 버전 | 366건: COMPLETE 354, PARTIAL 12 |
| 기준일 금액 버전 판정 | HELD 336, RESTORED 549, UNRESOLVED 9(`XBRL_NO_FILE`) |

## 5. Data Storage Structure

```text
data/
├── README.md
├── raw/
│   ├── opendart/
│   │   ├── tables/            # CSV 10개
│   │   ├── mappings/          # CSV 6개
│   │   ├── quality/           # CSV 7개
│   │   ├── company/           # 기업개황 원천 JSON ({corp_code}.json, history/)
│   │   ├── periodic_filings/  # 정기공시 목록 원천 JSON ({corp_code}/page_{NNN}.json, history/)
│   │   └── xbrl/              # 재무 XBRL zip·메타 ({rcept_no}_{reprt_code}.zip/.json, history/)
│   └── financials/            # 재무 원천 JSON ({corp_code}/{bsns_year}/11011_{fs_div}.json)
├── interim/
│   ├── integrated_contracts.csv
│   ├── integrated_corrections.csv
│   ├── integrated_financials.csv
│   └── restored_financial_versions.csv
├── features/
│   └── feature_snapshot.csv
└── processed/
    └── splits/
        ├── val_train/         # Feature 2020, label cutoff 2022-12-31
        ├── validation/        # Feature 2022, label cutoff 2024-12-31
        ├── final_train/       # Feature 2020~2022, label cutoff 2024-12-31
        └── test/              # Feature 2024, 라벨 동결일 2026-12-06
            ├── target_labels.csv     # 14열
            └── training_dataset.csv  # 16열
```

## 6. Data Output Inventory

| No. | 파일명 | 행 × 열 | 비고 |
|---:|---|---:|---|
| 1 | `integrated_contracts.csv` | 65,747 × 26 | 본문 미존재 6건 제외 |
| 2 | `integrated_corrections.csv` | 29,508 × 11 | 검증된 정정 금액쌍 4,546건 |
| 3 | `integrated_financials.csv` | 9,618 × 13 | COMPLETE 9,183, PARTIAL 343, UNUSABLE 88, UNIT_ANOMALY_REVIEW 3, FISCAL_YEAR_MISMATCH 1 |
| 4 | `restored_financial_versions.csv` | 366 × 17 | COMPLETE 354, PARTIAL 12 |
| 5 | `feature_snapshot.csv` | 4,105 × 14 | 기준연도 2020: 745, 2021: 789, 2022: 837, 2023: 859, 2024: 875 |
| 6 | `splits/{run}/target_labels.csv` | 745 / 837 / 2,371 / 875 × 14 | val_train / validation / final_train / test |
| 7 | `splits/{run}/training_dataset.csv` | 716 / 808 / 2,279 / 848 × 16 | Target NULL 제외 |

분할 역할은 `reports/split_manifest.csv`로 관리하며 별도의 `train.csv`·`validation.csv`·`test.csv`나 단일 경로 `data/processed/target_labels.csv`는 만들지 않는다.

### 6.1. 학습 모집단

| 항목 | 건수 |
|---|---:|
| 스냅샷 후보(기업 × 기준연도 2020~2024) | 4,405 |
| 결산월 12월 확인(DECEMBER_CONFIRMED) | 4,112 |
| 제외: 결산월 미확인(FISCAL_UNKNOWN) | 232 |
| 제외: 비12월 결산(NON_DECEMBER) | 51 |
| 제외: 결산월 보류(FISCAL_MONTH_HOLD) | 10 |
| 제외: 전 Feature NULL(ALL_FEATURES_NULL) | 7 |
| Feature 스냅샷 | 4,105 |

## 7. 보고서 산출물

| 위치 | 내용 |
|---|---|
| `reports/financial_collection/` | 재무 수집 manifest·계정 감사·커버리지(smoke/pilot/full) |
| `reports/company_collection/`, `reports/periodic_filings/`, `reports/xbrl_restoration/` | 기업개황·정기공시·XBRL 수집 및 복원 결과 |
| `reports/contract_integration/`, `reports/correction_integration/`, `reports/financial_integration/` | 단계별 품질·NULL·상태 분포 |
| `reports/integration_quality.csv` | 단계별(contracts, corrections, financials, eligibility, features, training) 품질 지표 |
| `reports/correction_amount_audit.csv` | 정정 금액 후보 13,969건 판정 |
| `reports/financial_account_audit.csv`, `reports/financial_provenance.csv` | 재무 계정 선택·원천 추적 |
| `reports/eligibility/` | 시점 검증·학습 적격성 10개 CSV |
| `reports/feature_quality.csv`, `reports/features/` | Feature 커버리지·상태·원천·통계·검증 |
| `reports/split_manifest.csv`, `reports/targets/`, `reports/eda/` | 분할, 라벨 근거·결합·검증, 개발 데이터 EDA |
| `reports/evaluation_metrics.json`, `model_comparison.csv`, `test_predictions.csv`, `shap_importance.csv`, `reports/modeling/` | 모델 평가·비교·SHAP |
| `reports/inference_scope/profile_status_2024.csv` | 2024년 기준 공급사별 점수화 가능 여부 |

스키마는 `data_dictionary.md` §10~§11을 따른다. 실제 데이터·보고서 파일은 Git에서 제외하고 명세·코드·테스트 fixture만 커밋한다.

## 8. Data Management Policy

| No. | 관리 원칙 | 내용 |
|---:|---|---|
| 1 | 원천 데이터 보존 | 정제 CSV와 OpenDART 원천 응답을 수정·삭제하지 않음. 재수집 시 기존 파일은 `history/`에 보존 |
| 2 | 원본 공시 관리 | ZIP·HTML은 자체 local data preprocessing 환경에 보존 |
| 3 | 산출물 분리 | 원천 데이터와 생성 CSV 분리 |
| 4 | 결측값 관리 | `__DART_NULL__`을 로드 시 결측값으로 변환 |
| 5 | 식별자 관리 | 공시접수번호(14자리)·기업코드(8자리) 문자열 유지 |
| 6 | 데이터 추적 | 원천 경로·SHA-256·접수번호로 추적 |
| 7 | Git 관리 | 데이터·모델·보고서는 `.gitignore`로 제외 |
| 8 | 보안 | API Key를 원천 파일·보고서에 저장하지 않음 |
| 9 | 시점 관리 | 기준일 이후 공개 정보의 Feature 사용 금지, 라벨 cutoff 이후 공개 라벨의 학습 사용 금지 |
