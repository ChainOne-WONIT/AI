# Chain-One AI 데이터 안내

실제 데이터는 로컬에서 관리하며 Git에 커밋하지 않는다.

| 경로 | 내용 |
|---|---|
| `raw/opendart/tables/` | 원천 테이블 CSV 10개 |
| `raw/opendart/mappings/` | 매핑 CSV 6개 |
| `raw/opendart/quality/` | 품질 CSV 7개 |
| `raw/opendart/company/` | 기업개황 원천 JSON (`collect_company.py`) |
| `raw/opendart/periodic_filings/` | 정기공시 목록 원천 JSON (`collect_periodic_filings.py`) |
| `raw/opendart/xbrl/` | 재무 XBRL zip·메타 (`restore_financials_xbrl.py`) |
| `raw/financials/` | 2019~2025년 재무제표 원천 JSON (`collect_financials.py`) |
| `interim/` | 통합 CSV 3개(계약 26열, 정정 11열, 재무 13열), `restored_financial_versions.csv`(17열) |
| `features/` | `feature_snapshot.csv` (14열) |
| `processed/splits/{run}/` | 실행(val_train, validation, final_train, test)별 `target_labels.csv`(14열), `training_dataset.csv`(16열) |

`raw/opendart/`의 tables, mappings, quality에는 자체 local data preprocessing의 정제 CSV 23개를 복사한다. 원천 ZIP/HTML은 기존 환경에 보존한다. 원천 파일을 수정하지 않고 식별자의 앞자리 0과 NULL/0 구분을 유지한다. API 키 및 데이터 파일을 커밋하지 않는다. 이 README가 무시되는 경우 `git add -f data/README.md`로 이 파일만 추가한다.

상세 명세: [Inventory](../docs/data_inventory.md), [Dictionary](../docs/data_dictionary.md), [Mapping](../docs/data_mapping.md), [Feature](../docs/feature_spec.md), [Target](../docs/target_spec.md).
