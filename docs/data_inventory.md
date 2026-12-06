# Data Inventory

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
| OpenDART API | 기업별 연간 재무데이터 | 추가 수집 예정 |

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

### 3.1. 직접 활용 데이터 — 8개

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

### 3.2. 보조 및 검증 데이터 — 15개

| No. | 파일명 | 활용 목적 |
|---:|---|---|
| 1 | `opendart_corp_codes.csv` | 재무데이터 수집 대상 기업 확인 |
| 2 | `contract_master.csv` | 최초공시 및 계약 식별 검증 |
| 3 | `contract_correction_item.csv` | 정정항목 및 계약 총액 선정 검증 |
| 4 | `buyer_code_candidates.csv` | 고객사 식별 검증 |
| 5 | `buyer_merger_mapping.csv` | 기업 합병 관계 확인 |
| 6 | `company_alias_mapping.csv` | 기업명 표준화 검증 |
| 7 | `company_history_mapping.csv` | 기업명 변경 이력 확인 |
| 8 | `company_similarity_applied.csv` | 유사 기업명 통합 검증 |
| 9 | `contract_correction_candidates.csv` | 최초·정정공시 연결 검증 |
| 10 | `company_similarity_mapping_audit.csv` | 기업명 매핑 품질검증 |
| 11 | `contract_as_of_replay_audit.csv` | 시계열 데이터 누수 검증 |
| 12 | `contract_final_validation_report.csv` | 계약 데이터 품질검증 |
| 13 | `data_dictionary.csv` | 컬럼 및 자료형 확인 |
| 14 | `final_quality_report.csv` | 전체 데이터 품질검증 |
| 15 | `final_unresolved_issues.csv` | 미해결 데이터 예외 확인 |

직접 활용 데이터는 8개(34.8%), 보조 및 검증 데이터는 15개(65.2%)이다. 직접 활용 여부는 현재 확정한 통합 CSV 컬럼 매핑을 기준으로 분류하며, 보조 데이터도 통합 전 검증 과정에서 참조할 수 있다.

## 4. Additional Data Collection

Feature 및 Target 생성을 위한 기업별 연간 재무데이터를 추가 수집한다.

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
│   │   └── quality/         # CSV 7개
│   └── financials/          # 재무데이터 수집 예정
├── interim/
│   ├── integrated_contracts.csv
│   ├── integrated_corrections.csv
│   └── integrated_financials.csv
├── features/
│   └── feature_snapshot.csv
└── processed/
    ├── target_labels.csv
    ├── training_dataset.csv
    └── splits/
        ├── train.csv
        ├── validation.csv
        └── test.csv
```

## 6. Data Output Inventory

| No. | 파일명 | 컬럼 수 | 상태 |
|---:|---|---:|---|
| 1 | `integrated_contracts.csv` | 26 | 명세 확정 |
| 2 | `integrated_corrections.csv` | 11 | 명세 확정 |
| 3 | `integrated_financials.csv` | 13 | 명세 확정 |
| 4 | `feature_snapshot.csv` | 14 | 명세 확정 |
| 5 | `target_labels.csv` | 14 | 명세 확정 |
| 6 | `training_dataset.csv` | 16 | 명세 확정 |
| 7 | `train.csv` | 16 | 생성 예정 |
| 8 | `validation.csv` | 16 | 생성 예정 |
| 9 | `test.csv` | 16 | 생성 예정 |

위 CSV는 실제 생성된 산출물이 아닌 설계된 산출물이며, 실제 생성 및 품질검증은 이후 수행한다. 재무데이터의 물리 자료형 및 계정 매핑은 수집 결과에 따라 검증한다.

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

표본 선정 기준과 실패 사유를 기록한 뒤 전체 수집 범위 약 13,300개 기업·연도 조합으로 확대한다. 필수 재무 값은 13,300개 조합에 5개 계정값이 모두 존재한다고 가정하면 이론상 66,500개다. 실제 확보량과 API 요청 수는 별도로 집계한다.

로드맵 단계 5~8에서 통합 CSV 3개와 integration_quality.csv, correction_amount_audit.csv, financial_provenance.csv를 생성한다. 로드맵 단계 9~14에서 feature_quality.csv, target_provenance.csv 및 핵심 학습 CSV를 생성한다. 보조 보고서는 `reports/`에 저장하고 실행별 버전·설정·원천 해시를 기록한다. 실제 파일은 Git 추적에서 제외하고 명세·코드·비식별 테스트 fixture만 커밋한다.

초기 학습 대상은 기준일까지 관측된 공급사 중 적격 기업·연도이다. 약 1,900개 × 5년 = 약 9,500행은 이론적 후보 상한이며 실제 라벨 확보율과 모집단 필터에 따라 감소한다. 고객사 전체 재무제표 수집 및 공급망 그래프는 이번 범위에 포함하지 않는다.

재무제표 버전 보존과 OFS/CFS 선택을 구분한다. 확보한 원천 버전은 보존하고 Feature/Target 계산 시점에 해당 시점까지 공개된 버전 중 선택한다. 초기 학습은 12월 결산법인으로 제한한다(`target_spec.md` §11).

## 9. 공시 수집 기간 확인

기존 수집 계획 범위는 1999-01-01~2026-11-24이다. 실제 원천 CSV의 최소·최대 공개일 및 연도별 관측 건수는 미검증 상태이며, 계획 범위가 관측 완전성을 보장하지 않는다. 로드맵 단계 5~8에서 `disclosure_list.rcept_dt` 및 `contract_versions.public_date_confirmed`의 범위와 연도별 누락을 검증한다. 2020년 스냅샷의 X7·X8에는 최소 2017년 관측 이력이 필요하며, 이전에 시작한 장기계약도 확인한다. 이력이 불충분하면 관련 피처를 NULL 또는 부분 관측으로 기록한다.
