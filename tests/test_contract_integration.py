import json

import pandas as pd
import pytest

from chainone.preprocessing.contract_integration import (
    OUTPUT_COLUMNS,
    aggregate_relationships,
    create_buyer_identity_key,
    create_relationship_json,
    integrate_contracts,
    merge_one_to_one,
    validate_date_column,
    validate_decimal_column,
    validate_relationship_status_consistency,
)
from chainone.preprocessing.loader import load_csv
from chainone.preprocessing.validation import (
    validate_foreign_key,
    validate_primary_key,
)


def test_output_schema():

    assert len(OUTPUT_COLUMNS) == 26
    assert len(set(OUTPUT_COLUMNS)) == 26
    assert OUTPUT_COLUMNS[0] == "rcept_no"

    assert OUTPUT_COLUMNS[-2:] == [
        "buyer_identity_key",
        "buyer_relationships_json",
    ]


def test_load_csv_preserves_identifiers(tmp_path):

    path = tmp_path / "source.csv"

    path.write_text(
        "rcept_no,corp_code,amount\n"
        "20260101000001,00126380,123456789.12\n"
        "20260101000002,00000001,__DART_NULL__\n",
        encoding="utf-8",
    )

    result = load_csv(path)

    assert result.loc[0, "rcept_no"] == "20260101000001"
    assert result.loc[0, "corp_code"] == "00126380"
    assert result.loc[0, "amount"] == "123456789.12"
    assert pd.isna(result.loc[1, "amount"])


def test_duplicate_primary_key():

    df = pd.DataFrame({
        "rcept_no": ["A", "A"],
    })

    with pytest.raises(ValueError):
        validate_primary_key(
            df,
            ["rcept_no"],
            "test",
        )


def test_null_primary_key():

    df = pd.DataFrame({
        "rcept_no": ["A", pd.NA],
    })

    with pytest.raises(ValueError):
        validate_primary_key(
            df,
            ["rcept_no"],
            "test",
        )


def test_foreign_key_violation():

    child = pd.Series(["A", "B"])
    parent = pd.Series(["A"])

    with pytest.raises(ValueError):
        validate_foreign_key(
            child,
            parent,
            "test_fk",
        )


def test_identity_key_identifiable():

    row = pd.Series({
        "buyer_identity_status": "name_identifiable",
        "buyer_identity_name": "삼성전자",
        "buyer_name_canonical": "삼성전자",
    })

    assert create_buyer_identity_key(row) == "삼성전자"


@pytest.mark.parametrize(
    "status",
    [
        "review_required",
        "unidentifiable",
        "withheld",
        "missing",
        "multiple_counterparties",
        "partially_disclosed",
    ],
)
def test_identity_key_unidentifiable(status):

    row = pd.Series({
        "buyer_identity_status": status,
        "buyer_identity_name": pd.NA,
        "buyer_name_canonical": "검토 대상",
    })

    assert pd.isna(
        create_buyer_identity_key(row)
    )


def test_identity_key_missing_name():

    row = pd.Series({
        "buyer_identity_status": "name_identifiable",
        "buyer_identity_name": pd.NA,
        "buyer_name_canonical": "삼성전자",
    })

    assert pd.isna(
        create_buyer_identity_key(row)
    )


def test_merge_preserves_rows():

    left = pd.DataFrame({
        "rcept_no": ["A", "B"],
    })

    right = pd.DataFrame({
        "rcept_no": ["A", "B"],
        "name": ["기업 A", "기업 B"],
    })

    result = merge_one_to_one(
        left,
        right,
        "test",
    )

    assert len(result) == 2


def test_merge_missing_required_row():

    left = pd.DataFrame({
        "rcept_no": ["A", "B"],
    })

    right = pd.DataFrame({
        "rcept_no": ["A"],
    })

    with pytest.raises(ValueError):
        merge_one_to_one(
            left,
            right,
            "test",
        )


def test_merge_duplicate_rows():

    left = pd.DataFrame({
        "rcept_no": ["A"],
    })

    right = pd.DataFrame({
        "rcept_no": ["A", "A"],
    })

    with pytest.raises(pd.errors.MergeError):
        merge_one_to_one(
            left,
            right,
            "test",
        )


def test_relationship_aggregation():

    mapping = pd.DataFrame({
        "rcept_no": ["A", "A"],
        "buyer_seq": ["2", "1"],
        "related_name_raw": ["기관 B", "기업 A"],
        "buyer_role": [
            "demand_entity",
            "contract_counterparty",
        ],
        "role_evidence": [
            pd.NA,
            "계약상대방",
        ],
        "relationship_status": [
            "extracted",
            "extracted",
        ],
    })

    result = aggregate_relationships(mapping)

    assert len(result) == 1
    assert len(result["A"]) == 2
    assert result["A"][0]["buyer_seq"] == 1
    assert result["A"][1]["buyer_seq"] == 2

    assert result["A"][1]["role_evidence"] is None


def test_relationship_empty():

    result = create_relationship_json(
        "A",
        "not_applicable",
        {},
    )

    assert result == "[]"


def test_relationship_pending():

    result = create_relationship_json(
        "A",
        "pending",
        {},
    )

    assert pd.isna(result)


def test_relationship_partial():

    relationships = {
        "A": [{
            "buyer_seq": 1,
            "related_name_raw": "기업 A",
            "buyer_role": "contract_counterparty",
            "role_evidence": None,
            "relationship_status": "partial",
        }]
    }

    result = create_relationship_json(
        "A",
        "partial",
        relationships,
    )

    assert len(json.loads(result)) == 1


def test_relationship_missing_records():

    with pytest.raises(ValueError):
        create_relationship_json(
            "A",
            "extracted",
            {},
        )


def test_decimal_validation():

    values = pd.Series([
        "12345678901234.12",
        "0",
        "-123.45",
        pd.NA,
    ])

    validate_decimal_column(
        values,
        "amount",
    )


def test_invalid_decimal():

    with pytest.raises(ValueError):
        validate_decimal_column(
            pd.Series(["invalid"]),
            "amount",
        )


def test_invalid_integer():

    with pytest.raises(ValueError):
        validate_decimal_column(
            pd.Series(["1.5"]),
            "version_seq",
            integer_only=True,
        )


def test_date_validation():

    validate_date_column(
        pd.Series([
            "2026-01-01",
            "2024-02-29",
            pd.NA,
        ]),
        "date",
    )


def test_invalid_date():

    with pytest.raises(ValueError):
        validate_date_column(
            pd.Series(["2025-02-29"]),
            "date",
        )

@pytest.mark.parametrize(
    ("status", "records"),
    [
        ("not_applicable", [{"buyer_seq": 1}]),
        ("pending", [{"buyer_seq": 1}]),
        ("unknown_status", []),
    ],
)
def test_relationship_invalid_combinations(status, records):

    relationships = {"A": records} if records else {}

    with pytest.raises(ValueError):
        create_relationship_json(
            "A",
            status,
            relationships,
        )


def test_relationship_status_consistency():

    buyers = pd.DataFrame({
        "rcept_no": ["A", "B"],
        "relationship_status": ["extracted", "partial"],
    })

    mapping = pd.DataFrame({
        "rcept_no": ["A", "B"],
        "relationship_status": ["extracted", "partial"],
    })

    validate_relationship_status_consistency(buyers, mapping)

    mapping.loc[1, "relationship_status"] = "extracted"

    with pytest.raises(ValueError):
        validate_relationship_status_consistency(buyers, mapping)


# ==============================
# integrate_contracts 통합 테스트 (가상 데이터)
# ==============================

NULL = "__DART_NULL__"

R1 = "20240101000001"  # 본문 있음, 관계 추출 완료, 식별 가능
R2 = "20240102000001"  # 본문 있음, 관계 해당 없음, 식별 가능
R3 = "20240103000001"  # 본문 있음, 관계 보류, 검토 필요
R4 = "20240104000001"  # 본문 없음 (통합에서 제외)


def contract_sources() -> dict[str, pd.DataFrame]:

    versions = pd.DataFrame({
        "rcept_no": [R1, R2, R3, R4],
        "original_rcept_no": [R1, R1, NULL, NULL],
        "previous_version_rcept_no": [NULL, R1, NULL, NULL],
        "supplier_corp_code": ["00126380"] * 4,
        "filing_role": ["original", "correction", "correction", "unclassified"],
        "version_seq": ["1", "2", NULL, NULL],
        "previous_version_status": [
            "first_version",
            "prior_public_day_unique",
            "unassigned",
            "unassigned",
        ],
        "link_status": [
            "original_observed",
            "linked_revalidated",
            "unresolved",
            "missing_contract_body",
        ],
        "public_date_confirmed": ["2024-01-01", "2024-01-02", NULL, "2024-01-04"],
        "public_date_status": ["dates_agree_day_only"] * 4,
        "contract_start_date": ["2024-01-01", "2024-01-01", NULL, NULL],
        "contract_end_date": ["2024-12-31", "2025-06-30", NULL, NULL],
        "contract_amount_krw": ["1000000000.50", "1200000000.00", NULL, NULL],
        "has_contract_body": ["1", "1", "1", "0"],
        "contract_id": ["C000001", "C000001", NULL, NULL],
    })

    disclosures = pd.DataFrame({
        "rcept_no": [R1, R2, R3, R4],
        "corp_name": ["공급사 A"] * 4,
        "corp_code": ["00126380"] * 4,
        "report_nm": ["단일판매ㆍ공급계약체결"] * 4,
    })

    text = pd.DataFrame({
        "rcept_no": [R1, R2, R3],
        "item_name": ["설비 공급", "설비 공급", "부품 공급"],
        "contract_date": ["2024-01-01", "2024-01-02", NULL],
        "supplier_revenue_krw": ["10000000000", "10000000000", NULL],
        "contract_to_revenue_pct": ["10.005", "12.000", NULL],
        "contract_ratio_quality_status": [
            "within_tolerance",
            "within_tolerance",
            "not_calculable",
        ],
    })

    buyers = pd.DataFrame({
        "rcept_no": [R1, R2, R3],
        "buyer_name_raw": ["고객 B(주)", "고객 B(주)", "미공개"],
        "buyer_name_canonical": ["고객 B", "고객 B", "미공개"],
        "buyer_type": ["company", "company", "undisclosed"],
        "buyer_identity_status": [
            "name_identifiable",
            "name_identifiable",
            "review_required",
        ],
        "buyer_identity_name": ["고객 B", "고객 B", NULL],
        "relationship_status": ["extracted", "not_applicable", "pending"],
    })

    mapping = pd.DataFrame({
        "rcept_no": [R1, R1],
        "buyer_seq": ["2", "1"],
        "related_name_raw": ["기관 C", "고객 B(주)"],
        "buyer_role": ["demand_entity", "contract_counterparty"],
        "role_evidence": [NULL, "계약상대방"],
        "relationship_status": ["extracted", "extracted"],
    })

    return {
        "versions": versions,
        "disclosures": disclosures,
        "text": text,
        "buyer_identity": buyers,
        "buyer_mapping": mapping,
    }


def write_sources(tmp_path, sources) -> dict:

    table_dir = tmp_path / "tables"
    table_dir.mkdir()

    filenames = {
        "versions": "contract_versions.csv",
        "disclosures": "disclosure_list.csv",
        "text": "contract_text.csv",
        "buyer_identity": "buyer_identity.csv",
        "buyer_mapping": "contract_buyer_mapping.csv",
    }

    for name, df in sources.items():
        df.to_csv(
            table_dir / filenames[name],
            index=False,
            encoding="utf-8-sig",
        )

    return {
        "paths": {"opendart_tables": str(table_dir)},
        "contracts": {
            "expected_rows": 3,
            "expected_columns": 26,
            "sources": filenames,
            "null_token": NULL,
            "output": "integrated_contracts.csv",
        },
    }


def test_integrate_contracts_end_to_end(tmp_path):

    config = write_sources(tmp_path, contract_sources())

    result, quality = integrate_contracts(config)

    assert result.columns.tolist() == OUTPUT_COLUMNS
    assert result["rcept_no"].tolist() == [R1, R2, R3]

    rows = result.set_index("rcept_no")

    # 식별자·금액·비율 문자열 보존
    assert rows.loc[R1, "supplier_corp_code"] == "00126380"
    assert rows.loc[R1, "contract_amount_krw"] == "1000000000.50"
    assert rows.loc[R1, "contract_to_revenue_pct"] == "10.005"
    assert rows.loc[R1, "supplier_name"] == "공급사 A"

    # 원천 결측 유지
    assert pd.isna(rows.loc[R3, "contract_amount_krw"])
    assert pd.isna(rows.loc[R3, "original_rcept_no"])

    # 고객 식별키
    assert rows.loc[R1, "buyer_identity_key"] == "고객 B"
    assert pd.isna(rows.loc[R3, "buyer_identity_key"])

    # 관계정보: 목록 / 빈 배열 / NULL 구분, buyer_seq 정렬
    records = json.loads(rows.loc[R1, "buyer_relationships_json"])
    assert [record["buyer_seq"] for record in records] == [1, 2]
    assert records[1]["role_evidence"] is None
    assert rows.loc[R2, "buyer_relationships_json"] == "[]"
    assert pd.isna(rows.loc[R3, "buyer_relationships_json"])

    metrics = dict(zip(quality["metric"], quality["value"], strict=True))

    assert metrics["excluded_missing_body_rows"] == 1
    assert metrics["rows_after_buyer_join"] == 3
    assert metrics["relationship_output_rows"] == 2
    assert metrics["relationship_json_empty"] == 1
    assert metrics["relationship_json_null"] == 1
    assert metrics["buyer_identity_key_present"] == 2
    assert metrics["output_columns"] == 26


def test_integrate_contracts_supplier_mismatch(tmp_path):

    sources = contract_sources()
    sources["disclosures"].loc[0, "corp_code"] = "00164742"

    with pytest.raises(ValueError, match="Supplier corp_code mismatch"):
        integrate_contracts(write_sources(tmp_path, sources))


def test_integrate_contracts_missing_text_row(tmp_path):

    sources = contract_sources()
    sources["text"] = sources["text"].iloc[:2]

    with pytest.raises(ValueError, match="unresolved references"):
        integrate_contracts(write_sources(tmp_path, sources))


def test_integrate_contracts_relationship_status_mismatch(tmp_path):

    sources = contract_sources()
    sources["buyer_mapping"].loc[0, "relationship_status"] = "partial"

    with pytest.raises(ValueError, match="relationship status mismatches"):
        integrate_contracts(write_sources(tmp_path, sources))


def test_integrate_contracts_row_count_guard(tmp_path):

    config = write_sources(tmp_path, contract_sources())
    config["contracts"]["expected_rows"] = 4

    with pytest.raises(ValueError, match="expected 4"):
        integrate_contracts(config)
