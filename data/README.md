# Chain-One AI 데이터 안내

실제 데이터는 로컬에서 관리하며 Git에 커밋하지 않는다. 이 문서는 Issue #3의 데이터 배치 안내이다.

| 경로 | 내용 |
|---|---|
| `raw/opendart/tables/` | 원천 테이블 CSV 10개 |
| `raw/opendart/mappings/` | 매핑 CSV 6개 |
| `raw/opendart/quality/` | 품질 CSV 7개 |
| `raw/financials/` | 2019~2025년 재무 원천 및 버전 (수집 예정) |
| `interim/` | 계약 26열, 정정 11열, 재무 13열 |
| `features/` | feature_snapshot.csv (14열) |
| `processed/` | target_labels.csv (14열), training_dataset.csv (16열) |
| `processed/splits/` | train.csv, validation.csv, test.csv |

기존 전처리의 final/tables, mappings, quality에서 CSV 23개를 각각 복사한다. 원천 ZIP/HTML은 기존 환경에 보존한다. 원천 파일을 수정하지 않고 식별자의 앞자리 0과 NULL/0 구분을 유지한다. 실제 행 수, 파일 해시 및 수집 기간은 로드맵 단계 8에서 확인한다. API 키 및 데이터 파일을 커밋하지 않는다. 이 README가 무시되는 경우 `git add -f data/README.md`로 이 파일만 추가한다.

상세 명세: [Inventory](../docs/data_inventory.md), [Dictionary](../docs/data_dictionary.md), [Mapping](../docs/data_mapping.md), [Feature](../docs/feature_spec.md), [Target](../docs/target_spec.md).
