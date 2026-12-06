from __future__ import annotations

import json
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

import pandas as pd

from chainone.preprocessing.loader import load_csv
from chainone.preprocessing.validation import (
    validate_foreign_key,
    validate_identifier,
    validate_primary_key,
    validate_required_columns,
    validate_row_count,
)

OUTPUT_COLUMNS = [
    "rcept_no",
    "original_rcept_no",
    "previous_version_rcept_no",
    "supplier_corp_code",
    "supplier_name",
    "report_nm",
    "filing_role",
    "version_seq",
    "previous_version_status",
    "link_status",
    "public_date_confirmed",
    "public_date_status",
    "item_name",
    "contract_date",
    "contract_start_date",
    "contract_end_date",
    "contract_amount_krw",
    "supplier_revenue_krw",
    "contract_to_revenue_pct",
    "contract_ratio_quality_status",
    "buyer_name_raw",
    "buyer_name_canonical",
    "buyer_type",
    "relationship_status",
    "buyer_identity_key",
    "buyer_relationships_json",
]


VERSION_COLUMNS = [
    "rcept_no",
    "original_rcept_no",
    "previous_version_rcept_no",
    "supplier_corp_code",
    "filing_role",
    "version_seq",
    "previous_version_status",
    "link_status",
    "public_date_confirmed",
    "public_date_status",
    "contract_start_date",
    "contract_end_date",
    "contract_amount_krw",
]


TEXT_COLUMNS = [
    "rcept_no",
    "item_name",
    "contract_date",
    "supplier_revenue_krw",
    "contract_to_revenue_pct",
    "contract_ratio_quality_status",
]


BUYER_COLUMNS = [
    "rcept_no",
    "buyer_name_raw",
    "buyer_name_canonical",
    "buyer_type",
    "buyer_identity_status",
    "buyer_identity_name",
    "relationship_status",
]


RELATIONSHIP_COLUMNS = [
    "buyer_seq",
    "related_name_raw",
    "buyer_role",
    "role_evidence",
    "relationship_status",
]


IDENTITY_STATUSES = {
    "name_identifiable",
    "review_required",
    "unidentifiable",
    "withheld",
    "missing",
    "multiple_counterparties",
    "partially_disclosed",
}


RELATIONSHIP_STATUSES = {
    "not_applicable",
    "extracted",
    "partial",
    "pending",
}


REQUIRED_OUTPUT_COLUMNS = [
    "rcept_no",
    "supplier_corp_code",
    "supplier_name",
    "report_nm",
    "filing_role",
    "previous_version_status",
    "link_status",
    "public_date_status",
    "item_name",
    "contract_ratio_quality_status",
    "buyer_type",
    "relationship_status",
]


def is_present(value) -> bool:
    return pd.notna(value) and bool(str(value).strip())


def create_buyer_identity_key(row: pd.Series):
    """식별 가능한 고객만 표준명을 집계 키로 사용한다."""

    status = row["buyer_identity_status"]

    if pd.isna(status) or status != "name_identifiable":
        return pd.NA

    if not is_present(row["buyer_identity_name"]):
        return pd.NA

    if not is_present(row["buyer_name_canonical"]):
        return pd.NA

    return str(row["buyer_name_canonical"]).strip()


def json_value(value):
    """Pandas 결측값을 JSON null로 변환한다."""

    if pd.isna(value):
        return None

    return str(value)


def aggregate_relationships(
    mapping: pd.DataFrame,
) -> dict[str, list[dict]]:

    validate_required_columns(
        mapping,
        ["rcept_no", *RELATIONSHIP_COLUMNS],
        "contract_buyer_mapping",
    )

    validate_primary_key(
        mapping,
        ["rcept_no", "buyer_seq"],
        "contract_buyer_mapping",
    )

    mapping = mapping.copy()

    seq = pd.to_numeric(
        mapping["buyer_seq"],
        errors="raise",
    )

    if ((seq % 1 != 0) | (seq <= 0)).any():
        raise ValueError("Invalid buyer_seq")

    mapping["_sort_seq"] = seq.astype("Int64")

    validate_primary_key(
        mapping,
        ["rcept_no", "_sort_seq"],
        "contract_buyer_mapping normalized sequence",
    )

    mapping = mapping.sort_values(
        ["rcept_no", "_sort_seq"]
    )

    relationships = {}

    for rcept_no, group in mapping.groupby(
        "rcept_no",
        sort=False,
    ):
        records = []

        for _, row in group.iterrows():
            records.append({
                "buyer_seq": int(row["_sort_seq"]),
                "related_name_raw": json_value(
                    row["related_name_raw"]
                ),
                "buyer_role": json_value(
                    row["buyer_role"]
                ),
                "role_evidence": json_value(
                    row["role_evidence"]
                ),
                "relationship_status": json_value(
                    row["relationship_status"]
                ),
            })

        relationships[str(rcept_no)] = records

    return relationships


def create_relationship_json(
    rcept_no: str,
    status,
    relationships: dict,
):
    """관계 없음과 관계 확인 불가를 구분한다."""

    records = relationships.get(str(rcept_no), [])

    if pd.isna(status):
        return pd.NA

    if status == "not_applicable":
        if records:
            raise ValueError(
                f"{rcept_no}: unexpected relationship records"
            )
        return "[]"

    if status in {"extracted", "partial"}:
        if not records:
            raise ValueError(
                f"{rcept_no}: relationship records missing"
            )

        return json.dumps(
            records,
            ensure_ascii=False,
            allow_nan=False,
        )

    if status == "pending":
        if records:
            raise ValueError(
                f"{rcept_no}: pending relationship has records"
            )

        return pd.NA

    raise ValueError(
        f"{rcept_no}: unknown relationship status {status}"
    )


def validate_relationship_status_consistency(
    buyers: pd.DataFrame,
    mapping: pd.DataFrame,
) -> None:
    """관계 레코드의 상태가 해당 공시의 고객 관계 상태와 같은지 확인한다."""

    buyer_status = buyers.set_index("rcept_no")["relationship_status"]

    expected = buyer_status.reindex(mapping["rcept_no"]).to_numpy()
    actual = mapping["relationship_status"].to_numpy()

    mismatch = int(
        (pd.Series(expected).astype("string") != pd.Series(actual).astype("string"))
        .fillna(True)
        .sum()
    )

    if mismatch:
        raise ValueError(
            f"contract_buyer_mapping: {mismatch} relationship status mismatches"
        )


def merge_one_to_one(
    left: pd.DataFrame,
    right: pd.DataFrame,
    name: str,
    required: bool = True,
) -> pd.DataFrame:

    before = len(left)

    merged = left.merge(
        right,
        on="rcept_no",
        how="left",
        validate="one_to_one",
        indicator=True,
    )

    missing = merged["_merge"].eq("left_only").sum()

    if required and missing:
        raise ValueError(
            f"{name}: {missing} unmatched rows"
        )

    merged = merged.drop(columns="_merge")

    if len(merged) != before:
        raise ValueError(
            f"{name}: row count changed"
        )

    return merged


def validate_decimal_column(
    series: pd.Series,
    name: str,
    integer_only: bool = False,
) -> None:

    for value in series.dropna():
        try:
            number = Decimal(str(value))

        except InvalidOperation as exc:
            raise ValueError(
                f"{name}: invalid number {value}"
            ) from exc

        if not number.is_finite():
            raise ValueError(
                f"{name}: non-finite number"
            )

        if integer_only and number != number.to_integral_value():
            raise ValueError(
                f"{name}: non-integer value {value}"
            )


def validate_date_column(
    series: pd.Series,
    name: str,
) -> None:

    for value in series.dropna():
        text = str(value)

        try:
            parsed = date.fromisoformat(text)

        except ValueError as exc:
            raise ValueError(
                f"{name}: invalid date {value}"
            ) from exc

        if parsed.isoformat() != text:
            raise ValueError(
                f"{name}: expected YYYY-MM-DD"
            )


def validate_integrated_contracts(
    df: pd.DataFrame,
    expected_rows: int,
) -> None:

    if df.columns.tolist() != OUTPUT_COLUMNS:
        raise ValueError("Unexpected output schema")

    validate_row_count(
        df,
        expected_rows,
        "integrated_contracts",
    )

    validate_primary_key(
        df,
        ["rcept_no"],
        "integrated_contracts",
    )

    for column in REQUIRED_OUTPUT_COLUMNS:
        if df[column].isna().any():
            raise ValueError(
                f"{column}: required value missing"
            )

    for column in [
        "rcept_no",
        "original_rcept_no",
        "previous_version_rcept_no",
    ]:
        validate_identifier(
            df[column],
            length=14,
            name=column,
            nullable=(column != "rcept_no"),
        )

    validate_identifier(
        df["supplier_corp_code"],
        length=8,
        name="supplier_corp_code",
    )

    for column in [
        "contract_amount_krw",
        "supplier_revenue_krw",
        "contract_to_revenue_pct",
        "version_seq",
    ]:
        validate_decimal_column(
            df[column],
            column,
            integer_only=column in {
                "supplier_revenue_krw",
                "version_seq",
            },
        )

    for column in [
        "public_date_confirmed",
        "contract_date",
        "contract_start_date",
        "contract_end_date",
    ]:
        validate_date_column(
            df[column],
            column,
        )

    for value in df["buyer_relationships_json"].dropna():
        records = json.loads(value)

        if not isinstance(records, list):
            raise ValueError(
                "buyer_relationships_json must be a list"
            )


def integrate_contracts(
    config: dict,
) -> tuple[pd.DataFrame, pd.DataFrame]:

    paths = config["paths"]
    settings = config["contracts"]

    source_dir = Path(paths["opendart_tables"])
    null_token = settings["null_token"]

    sources = {
        name: load_csv(
            source_dir / filename,
            null_token=null_token,
        )
        for name, filename in settings["sources"].items()
    }

    versions = sources["versions"]
    disclosures = sources["disclosures"]
    text = sources["text"]
    buyers = sources["buyer_identity"]
    mapping = sources["buyer_mapping"]

    for name, df in [
        ("contract_versions", versions),
        ("disclosure_list", disclosures),
        ("contract_text", text),
        ("buyer_identity", buyers),
    ]:
        validate_primary_key(
            df,
            ["rcept_no"],
            name,
        )

        validate_identifier(
            df["rcept_no"],
            length=14,
            name=f"{name}.rcept_no",
        )

    validate_required_columns(
        versions,
        [
            *VERSION_COLUMNS,
            "has_contract_body",
            "contract_id",
        ],
        "contract_versions",
    )

    validate_required_columns(
        disclosures,
        [
            "rcept_no",
            "corp_name",
            "corp_code",
            "report_nm",
        ],
        "disclosure_list",
    )

    validate_required_columns(
        text,
        TEXT_COLUMNS,
        "contract_text",
    )

    validate_required_columns(
        buyers,
        BUYER_COLUMNS,
        "buyer_identity",
    )

    validate_required_columns(
        mapping,
        ["rcept_no", *RELATIONSHIP_COLUMNS],
        "contract_buyer_mapping",
    )

    validate_identifier(
        versions["supplier_corp_code"],
        8,
        "contract_versions.supplier_corp_code",
    )

    validate_identifier(
        disclosures["corp_code"],
        8,
        "disclosure_list.corp_code",
    )

    if not versions["has_contract_body"].isin(["0", "1"]).all():
        raise ValueError("Invalid has_contract_body value")

    validate_foreign_key(
        versions["rcept_no"],
        disclosures["rcept_no"],
        "versions -> disclosures",
    )

    validate_foreign_key(
        disclosures["rcept_no"],
        versions["rcept_no"],
        "disclosures -> versions",
    )

    base = versions.loc[
        versions["has_contract_body"] == "1"
    ].copy()

    expected_rows = settings["expected_rows"]

    validate_row_count(
        base,
        expected_rows,
        "filtered contract_versions",
    )

    for name, df in [
        ("contract_text", text),
        ("buyer_identity", buyers),
    ]:
        validate_foreign_key(
            df["rcept_no"],
            base["rcept_no"],
            f"{name} -> filtered versions",
        )

        validate_foreign_key(
            base["rcept_no"],
            df["rcept_no"],
            f"filtered versions -> {name}",
        )

    validate_foreign_key(
        mapping["rcept_no"],
        base["rcept_no"],
        "contract_buyer_mapping -> versions",
    )

    if not buyers["buyer_identity_status"].isin(
        IDENTITY_STATUSES
    ).all():
        raise ValueError("Unknown buyer identity status")

    if not buyers["relationship_status"].isin(
        RELATIONSHIP_STATUSES
    ).all():
        raise ValueError("Unknown relationship status")

    if not mapping["relationship_status"].isin(
        {"extracted", "partial"}
    ).all():
        raise ValueError("Unknown mapping relationship status")

    validate_relationship_status_consistency(buyers, mapping)

    quality = []

    def record(metric, value):
        quality.append({
            "stage": "contracts",
            "metric": metric,
            "value": value,
        })

    for name, df in sources.items():
        record(f"source_{name}_rows", len(df))
        record(f"source_{name}_columns", len(df.columns))

    record(
        "excluded_missing_body_rows",
        len(versions) - len(base),
    )

    # 참조 검증: 원천 전체 공시를 기준으로 확인한다.
    # 미수집 공시 참조는 삭제하지 않고 보고서에 기록한다.
    source_receipts = set(versions["rcept_no"])

    for column in [
        "original_rcept_no",
        "previous_version_rcept_no",
    ]:
        nonnull = base[column].dropna()

        record(
            f"{column}_outside_source",
            int((~nonnull.isin(source_receipts)).sum()),
        )

    record(
        "previous_version_self_reference",
        int(
            base["previous_version_rcept_no"]
            .eq(base["rcept_no"])
            .fillna(False)
            .sum()
        ),
    )

    # contract_id와 최초공시번호 대응 검증
    pairs = (
        versions[["contract_id", "original_rcept_no"]]
        .dropna()
        .drop_duplicates()
    )

    record(
        "contract_id_multiple_originals",
        int(
            (
                pairs.groupby("contract_id")[
                    "original_rcept_no"
                ].nunique() > 1
            ).sum()
        ),
    )

    record(
        "original_multiple_contract_ids",
        int(
            (
                pairs.groupby("original_rcept_no")[
                    "contract_id"
                ].nunique() > 1
            ).sum()
        ),
    )

    # 1. 기준 테이블 선택
    result = base[VERSION_COLUMNS].copy()

    # 2. 공시 목록 JOIN
    disclosure_data = disclosures[
        ["rcept_no", "corp_name", "corp_code", "report_nm"]
    ].rename(columns={"corp_name": "supplier_name"})

    result = merge_one_to_one(
        result,
        disclosure_data,
        "disclosures",
    )

    supplier_mismatch = result["supplier_corp_code"].ne(
        result["corp_code"]
    ).fillna(True)

    record(
        "supplier_code_mismatch",
        int(supplier_mismatch.sum()),
    )

    if supplier_mismatch.any():
        raise ValueError("Supplier corp_code mismatch")

    result = result.drop(columns="corp_code")

    record("rows_after_disclosure_join", len(result))

    # 3. 계약본문 JOIN
    result = merge_one_to_one(
        result,
        text[TEXT_COLUMNS],
        "contract_text",
    )

    record("rows_after_text_join", len(result))

    # 4. 고객 식별정보 JOIN
    result = merge_one_to_one(
        result,
        buyers[BUYER_COLUMNS],
        "buyer_identity",
    )

    record("rows_after_buyer_join", len(result))

    # 5. 고객 식별키 생성
    result["buyer_identity_key"] = result.apply(
        create_buyer_identity_key,
        axis=1,
    ).astype("string")

    identified = result["buyer_identity_status"].eq(
        "name_identifiable"
    )

    record(
        "name_identifiable_rows",
        int(identified.sum()),
    )

    record(
        "identifiable_but_key_missing",
        int(
            (
                identified
                & result["buyer_identity_key"].isna()
            ).sum()
        ),
    )

    record(
        "buyer_identity_key_present",
        int(result["buyer_identity_key"].notna().sum()),
    )

    # 6. 관계정보 사전 집계
    relationships = aggregate_relationships(mapping)

    result["buyer_relationships_json"] = [
        create_relationship_json(
            rcept_no,
            status,
            relationships,
        )
        for rcept_no, status in zip(
            result["rcept_no"],
            result["relationship_status"],
            strict=True,
        )
    ]

    record("relationship_source_rows", len(mapping))

    record(
        "relationship_group_count",
        len(relationships),
    )

    # 7. 최종 스키마 선택
    result = result[OUTPUT_COLUMNS].copy()

    # 순서는 재현 가능하도록 접수번호 기준으로 정렬
    result = result.sort_values(
        "rcept_no"
    ).reset_index(drop=True)

    # 8. 최종 품질검증
    validate_integrated_contracts(
        result,
        expected_rows,
    )

    relationship_count = sum(
        len(json.loads(value))
        for value in result["buyer_relationships_json"].dropna()
    )

    record(
        "relationship_output_rows",
        relationship_count,
    )

    if relationship_count != len(mapping):
        raise ValueError("Relationship row count mismatch")

    record(
        "relationship_json_empty",
        int(result["buyer_relationships_json"].eq("[]").sum()),
    )

    record(
        "relationship_json_null",
        int(result["buyer_relationships_json"].isna().sum()),
    )

    record(
        "relationship_json_nonempty",
        int(
            (
                result["buyer_relationships_json"].notna()
                & result["buyer_relationships_json"].ne("[]")
            ).sum()
        ),
    )

    record("output_rows", len(result))
    record("output_columns", len(result.columns))

    record(
        "duplicate_primary_keys",
        int(result.duplicated("rcept_no").sum()),
    )

    for column in result.columns:
        record(
            f"null_{column}",
            int(result[column].isna().sum()),
        )

    return result, pd.DataFrame(quality)