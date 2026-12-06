from __future__ import annotations

import re
import unicodedata
from decimal import Decimal, InvalidOperation
from pathlib import Path

import pandas as pd

from chainone.preprocessing.contract_integration import (
    merge_one_to_one,
    validate_date_column,
)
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
    "supplier_corp_code",
    "correction_date",
    "public_date_confirmed",
    "public_date_status",
    "correction_reason_raw",
    "previous_version_rcept_no",
    "link_status",
    "before_amount_candidate",
    "after_amount_candidate",
]


CORRECTION_COLUMNS = [
    "rcept_no",
    "correction_date",
    "correction_reason_raw",
]


VERSION_COLUMNS = [
    "rcept_no",
    "original_rcept_no",
    "supplier_corp_code",
    "public_date_confirmed",
    "public_date_status",
    "previous_version_rcept_no",
    "link_status",
    "filing_role",
]


LINK_COLUMNS = [
    "rcept_no",
    "supplier_corp_code",
    "original_rcept_no",
    "link_status",
]


ITEM_COLUMNS = [
    "rcept_no",
    "item_seq",
    "corrected_field_raw",
    "before_value_raw",
    "after_value_raw",
]


AMOUNT_COLUMNS = [
    *ITEM_COLUMNS,
    "before_amount_candidate",
    "after_amount_candidate",
    "before_unit_evidence",
    "after_unit_evidence",
    "before_vs_previous_status",
    "before_vs_direct_target_status",
    "after_vs_current_status",
    "c2_amount_unit_change_involved",
    "c2_before_issue",
    "c2_after_issue",
]


VALID_KRW_EVIDENCE = {
    "label_krw_unit",
    "explicit_value_krw_unit",
}


UNAVAILABLE_STATUS = "comparison_receipt_unavailable"


BEFORE_REVIEW_STATUSES = {
    "mismatch_review",
    "unit_scope_unverified",
}


LINK_STATUSES = {
    "linked_revalidated",
    "linked_new",
    "linked_changed",
    "unresolved",
    "legacy_evidence_insufficient",
    "ambiguous_candidates",
    "order_unverified",
    "outside_collection",
}


# 금액 항목 정규화 후 허용하는 총액 명칭
TOTAL_AMOUNT_LABELS = {
    "계약금액",
    "계약금액총액",
    "총계약금액",
}


SOURCE_FOLDERS = {
    "corrections": "opendart_tables",
    "versions": "opendart_tables",
    "links": "opendart_mappings",
    "amount_checks": "opendart_quality",
    "correction_items": "opendart_tables",
}


def normalize_field_name(value) -> str:

    if pd.isna(value):
        return ""

    text = unicodedata.normalize(
        "NFKC",
        str(value),
    )

    text = re.sub(r"\s+", "", text)

    # 괄호·인용부호·머리 기호 제거: 【2. 계약내역】, '계약금액', _계약금액, > 계약금액
    text = re.sub(
        r"[【】\[\]「」『』'\"‘’“”<>《》_,]",
        "",
        text,
    )

    # 항목 번호 제거: 2. 계약내역, 5. 계약금액, 2계약내역 등
    text = re.sub(
        r"^\d+[.)]?",
        "",
        text,
    )

    # 계약내역·계약내용 접두어 제거
    text = re.sub(
        r"^계약(?:내역|내용)(?:중|中)?",
        "",
        text,
    )

    # 원화 단위 제거
    text = text.replace("(원)", "")

    # 구분 기호 제거
    text = re.sub(
        r"[-–—/·:().]",
        "",
        text,
    )

    # 괄호 없이 붙은 원화 단위 제거: 계약금액 원
    text = re.sub(r"원$", "", text)

    return text


def is_total_amount_field(value) -> bool:

    normalized = normalize_field_name(value)

    return normalized in TOTAL_AMOUNT_LABELS


def parse_decimal(value) -> Decimal | None:

    if pd.isna(value):
        return None

    try:
        number = Decimal(
            str(value).strip()
        )

    except InvalidOperation:
        return None

    if not number.is_finite():
        return None

    return number


def decimal_to_string(value: Decimal) -> str:

    return format(value, "f")


def fits_amount_precision(value: Decimal) -> bool:
    """DECIMAL(16,2) 범위 확인."""

    if not value.is_finite():
        return False

    if abs(value) >= Decimal("100000000000000"):
        return False

    # 소수점 이하 두 자리로 정확히 표현 가능한지 확인
    scaled = value * Decimal("100")

    return scaled == scaled.to_integral_value()


def format_metric_value(value) -> str:
    """품질 지표를 정수·비율·문자열 구분이 유지되는 문자열로 변환한다."""

    if isinstance(value, bool):
        return str(value)

    if isinstance(value, int):
        return str(value)

    if isinstance(value, float):
        if value.is_integer():
            return str(int(value))

        return f"{value:.6f}"

    if hasattr(value, "item"):
        return format_metric_value(value.item())

    return str(value)


def validate_item_keys(
    df: pd.DataFrame,
    name: str,
) -> None:

    validate_primary_key(
        df,
        ["rcept_no", "item_seq"],
        name,
    )

    validate_identifier(
        df["rcept_no"],
        length=14,
        name=f"{name}.rcept_no",
    )

    # 정정항목 번호는 양의 정수여야 한다.
    valid = df["item_seq"].str.fullmatch(
        r"[1-9][0-9]*"
    ).fillna(False)

    if not valid.all():
        raise ValueError(
            f"{name}: invalid item_seq"
        )


def values_equal(
    left: pd.Series,
    right: pd.Series,
) -> pd.Series:

    return (
        left.eq(right).fillna(False)
        | (left.isna() & right.isna())
    )


def evaluate_amount_candidate(
    row: pd.Series,
) -> tuple[str, str]:

    if not is_total_amount_field(
        row["corrected_field_raw"]
    ):
        return (
            "EXCLUDED",
            "not_confirmed_total_amount_field",
        )

    before = parse_decimal(
        row["before_amount_candidate"]
    )

    after = parse_decimal(
        row["after_amount_candidate"]
    )

    if before is None or after is None:
        return (
            "HELD",
            "missing_or_invalid_amount",
        )

    if before <= 0 or after < 0:
        return (
            "HELD",
            "invalid_amount_range",
        )

    if not (
        fits_amount_precision(before)
        and fits_amount_precision(after)
    ):
        return (
            "HELD",
            "amount_precision_out_of_range",
        )

    if (
        row["before_unit_evidence"]
        not in VALID_KRW_EVIDENCE
        or row["after_unit_evidence"]
        not in VALID_KRW_EVIDENCE
    ):
        return (
            "HELD",
            "krw_unit_not_confirmed",
        )

    for column in [
        "c2_amount_unit_change_involved",
        "c2_before_issue",
        "c2_after_issue",
    ]:

        if (
            pd.isna(row[column])
            or str(row[column]) != "0"
        ):
            return (
                "HELD",
                "amount_issue_flag",
            )

    if row["after_vs_current_status"] != "match":
        return (
            "HELD",
            "after_amount_not_confirmed",
        )

    previous_status = row[
        "before_vs_previous_status"
    ]

    direct_status = row[
        "before_vs_direct_target_status"
    ]

    if (
        previous_status in BEFORE_REVIEW_STATUSES
        or direct_status in BEFORE_REVIEW_STATUSES
    ):
        return (
            "HELD",
            "before_amount_comparison_conflict",
        )

    if (
        previous_status == "match"
        or direct_status == "match"
    ):
        return (
            "ELIGIBLE",
            "before_and_after_confirmed",
        )

    # 정정 전 금액을 비교할 공시가 없으면 원문에 원화 금액이
    # 명시되어 있어도 확정 이벤트로 보지 않는다.
    # 감사 보고서에만 별도 후보로 보존하고 출력 금액은 NULL로 둔다.
    if (
        previous_status == UNAVAILABLE_STATUS
        and direct_status == UNAVAILABLE_STATUS
    ):
        return (
            "UNVERIFIED",
            "before_amount_unverified_explicit_krw",
        )

    return (
        "HELD",
        "before_amount_not_confirmed",
    )


def is_contradicted_by_comparison(
    row: pd.Series,
) -> bool:
    """비교 금액과 정정 전·후가 모두 불일치한 후보인지 확인한다.

    매출액 대비 비율처럼 계약 총액이 아닌 값이 금액 항목으로
    들어온 경우를 경쟁 총액 후보에서 제외하기 위해 사용한다.
    """

    before_statuses = {
        row["before_vs_previous_status"],
        row["before_vs_direct_target_status"],
    }

    return (
        row["after_vs_current_status"] == "mismatch_review"
        and "match" not in before_statuses
        and "mismatch_review" in before_statuses
    )


def is_competing_candidate(
    row: pd.Series,
) -> bool:
    """대표 금액 선정을 막을 수 있는 다른 총액 후보인지 확인한다."""

    if row["candidate_status"] not in {"HELD", "UNVERIFIED"}:
        return False

    before = parse_decimal(row["before_amount_candidate"])
    after = parse_decimal(row["after_amount_candidate"])

    # 금액을 해석할 수 없는 후보는 비교 대상이 아니다.
    if before is None or after is None:
        return False

    return not is_contradicted_by_comparison(row)


def select_amount_candidates(
    amount_checks: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:

    validate_required_columns(
        amount_checks,
        AMOUNT_COLUMNS,
        "contract_version_amount_checks",
    )

    validate_item_keys(
        amount_checks,
        "contract_version_amount_checks",
    )

    audit = amount_checks.copy()

    audit["_numeric_seq"] = (
        audit["item_seq"].map(int)
    )

    audit = audit.sort_values(
        ["rcept_no", "_numeric_seq"]
    ).reset_index(drop=True)

    evaluations = [
        evaluate_amount_candidate(row)
        for _, row in audit.iterrows()
    ]

    audit["candidate_status"] = [
        status for status, _ in evaluations
    ]

    audit["candidate_reason"] = [
        reason for _, reason in evaluations
    ]

    audit["selection_status"] = "NOT_SELECTED"

    audit["selection_reason"] = (
        audit["candidate_reason"]
    )

    selected = []
    receipt_audit = []

    for rcept_no, group in audit.groupby(
        "rcept_no",
        sort=False,
    ):

        eligible = group.loc[
            group["candidate_status"] == "ELIGIBLE"
        ]

        held = group.loc[
            group["candidate_status"] == "HELD"
        ]

        unverified = group.loc[
            group["candidate_status"] == "UNVERIFIED"
        ]

        competing_mask = group.apply(
            is_competing_candidate,
            axis=1,
        )

        competing = group.loc[competing_mask]

        # 비교 금액과 모두 불일치한 보류 후보는 경쟁 후보로 보지 않고
        # 감사 보고서에 사유를 남긴다.
        ignored = held.index.difference(competing.index)

        contradicted = [
            index
            for index in ignored
            if is_contradicted_by_comparison(audit.loc[index])
        ]

        if contradicted:
            audit.loc[
                contradicted,
                "selection_reason",
            ] = "held_contradicted_by_comparison"

        pairs = {}

        for index, row in eligible.iterrows():

            before = parse_decimal(
                row["before_amount_candidate"]
            )

            after = parse_decimal(
                row["after_amount_candidate"]
            )

            pair = (before, after)

            pairs.setdefault(pair, []).append(index)

        selected_seq = pd.NA
        reason = ""

        if not pairs and not unverified.empty:

            # 원문 원화 금액은 있으나 정정 전 금액을 검증할 수 없음
            receipt_status = "UNVERIFIED_CANDIDATE_ONLY"

            reason = "before_amount_unverified"

        elif not pairs:

            receipt_status = "NO_VALID_CANDIDATE"

            reason = "no_eligible_amount_pair"

        elif len(pairs) > 1:

            receipt_status = "CONFLICTING_CANDIDATES"

            reason = "multiple_distinct_amount_pairs"

            audit.loc[
                eligible.index,
                "selection_reason",
            ] = reason

        else:

            pair = next(iter(pairs))

            # 해석 가능한 다른 총액 후보(보류 또는 미검증)가
            # 남아 있으면 대표값을 임의로 결정하지 않는다.
            unresolved_conflict = False

            for _, row in competing.iterrows():

                held_pair = (
                    parse_decimal(
                        row["before_amount_candidate"]
                    ),
                    parse_decimal(
                        row["after_amount_candidate"]
                    ),
                )

                if held_pair != pair:
                    unresolved_conflict = True
                    break

            if unresolved_conflict:

                receipt_status = "UNRESOLVED_TOTAL_CANDIDATE"

                reason = "held_total_amount_conflict"

                audit.loc[
                    eligible.index,
                    "selection_reason",
                ] = reason

            else:

                indices = pairs[pair]

                # 동일 금액 쌍이면 비교 검증이 완료된
                # 후보를 우선한다.
                preferred = [
                    index
                    for index in indices
                    if audit.loc[
                        index,
                        "candidate_reason",
                    ] == "before_and_after_confirmed"
                ]

                chosen_index = (
                    preferred[0]
                    if preferred
                    else indices[0]
                )

                chosen = audit.loc[chosen_index]

                selected_seq = chosen["item_seq"]

                selected.append({
                    "rcept_no": rcept_no,
                    "before_amount_candidate": (
                        decimal_to_string(pair[0])
                    ),
                    "after_amount_candidate": (
                        decimal_to_string(pair[1])
                    ),
                })

                audit.loc[
                    chosen_index,
                    "selection_status",
                ] = "SELECTED"

                audit.loc[
                    chosen_index,
                    "selection_reason",
                ] = "unique_valid_amount_pair"

                duplicate_indices = [
                    index
                    for index in indices
                    if index != chosen_index
                ]

                if duplicate_indices:

                    audit.loc[
                        duplicate_indices,
                        "selection_status",
                    ] = "DUPLICATE_PAIR"

                    audit.loc[
                        duplicate_indices,
                        "selection_reason",
                    ] = "same_amount_pair_selected"

                receipt_status = "SELECTED"

                reason = chosen["candidate_reason"]

        receipt_audit.append({
            "rcept_no": rcept_no,
            "source_candidate_count": len(group),
            "eligible_candidate_count": len(eligible),
            "held_candidate_count": len(held),
            "unverified_candidate_count": len(unverified),
            "distinct_eligible_pair_count": len(pairs),
            "selected_item_seq": selected_seq,
            "receipt_selection_status": receipt_status,
            "receipt_selection_reason": reason,
        })

    selected_df = pd.DataFrame(
        selected,
        columns=[
            "rcept_no",
            "before_amount_candidate",
            "after_amount_candidate",
        ],
    ).astype("string")

    receipt_audit_df = pd.DataFrame(
        receipt_audit,
        columns=[
            "rcept_no",
            "source_candidate_count",
            "eligible_candidate_count",
            "held_candidate_count",
            "unverified_candidate_count",
            "distinct_eligible_pair_count",
            "selected_item_seq",
            "receipt_selection_status",
            "receipt_selection_reason",
        ],
    )

    audit = audit.drop(columns="_numeric_seq")

    validate_primary_key(
        selected_df,
        ["rcept_no"],
        "selected_amount_candidates",
    )

    return (
        selected_df,
        audit,
        receipt_audit_df,
    )


def validate_integrated_corrections(
    df: pd.DataFrame,
    expected_rows: int,
) -> None:

    if df.columns.tolist() != OUTPUT_COLUMNS:
        raise ValueError(
            "Unexpected correction output schema"
        )

    validate_row_count(
        df,
        expected_rows,
        "integrated_corrections",
    )

    validate_primary_key(
        df,
        ["rcept_no"],
        "integrated_corrections",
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
            nullable=column != "rcept_no",
        )

    validate_identifier(
        df["supplier_corp_code"],
        length=8,
        name="supplier_corp_code",
    )

    for column in [
        "correction_reason_raw",
        "public_date_status",
        "link_status",
    ]:

        if df[column].isna().any():
            raise ValueError(
                f"{column}: required value missing"
            )

    if not df["link_status"].isin(
        LINK_STATUSES
    ).all():
        raise ValueError(
            "Unknown correction link status"
        )

    for column in [
        "correction_date",
        "public_date_confirmed",
    ]:

        validate_date_column(
            df[column],
            column,
        )

    before_null = df[
        "before_amount_candidate"
    ].isna()

    after_null = df[
        "after_amount_candidate"
    ].isna()

    if not before_null.eq(after_null).all():
        raise ValueError(
            "Incomplete selected amount pair"
        )

    for before_raw, after_raw in zip(
        df["before_amount_candidate"],
        df["after_amount_candidate"],
        strict=True,
    ):

        if pd.isna(before_raw):
            continue

        before = parse_decimal(before_raw)
        after = parse_decimal(after_raw)

        if before is None or after is None:
            raise ValueError(
                "Invalid selected amount"
            )

        if before <= 0 or after < 0:
            raise ValueError(
                "Invalid selected amount range"
            )

        if not (
            fits_amount_precision(before)
            and fits_amount_precision(after)
        ):
            raise ValueError(
                "Selected amount precision error"
            )


def integrate_corrections(
    config: dict,
) -> tuple[
    pd.DataFrame,
    pd.DataFrame,
    pd.DataFrame,
    pd.DataFrame,
]:

    paths = config["paths"]
    settings = config["corrections"]

    null_token = settings["null_token"]
    expected_rows = settings["expected_rows"]

    sources = {}

    for name, folder_key in SOURCE_FOLDERS.items():

        path = (
            Path(paths[folder_key])
            / settings["sources"][name]
        )

        sources[name] = load_csv(
            path,
            null_token=null_token,
        )

    corrections = sources["corrections"]
    versions = sources["versions"]
    links = sources["links"]
    amount_checks = sources["amount_checks"]
    items = sources["correction_items"]

    for name, df, columns in [
        (
            "contract_correction",
            corrections,
            CORRECTION_COLUMNS,
        ),
        (
            "contract_versions",
            versions,
            VERSION_COLUMNS,
        ),
        (
            "contract_correction_links",
            links,
            LINK_COLUMNS,
        ),
    ]:

        validate_required_columns(
            df,
            columns,
            name,
        )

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
        items,
        ITEM_COLUMNS,
        "contract_correction_item",
    )

    validate_item_keys(
        items,
        "contract_correction_item",
    )

    validate_required_columns(
        amount_checks,
        AMOUNT_COLUMNS,
        "contract_version_amount_checks",
    )

    validate_item_keys(
        amount_checks,
        "contract_version_amount_checks",
    )

    validate_row_count(
        corrections,
        expected_rows,
        "contract_correction",
    )

    # 정정공시와 계약 버전 참조 검증
    validate_foreign_key(
        corrections["rcept_no"],
        versions["rcept_no"],
        "corrections -> versions",
    )

    validate_foreign_key(
        corrections["rcept_no"],
        links["rcept_no"],
        "corrections -> links",
    )

    validate_foreign_key(
        links["rcept_no"],
        corrections["rcept_no"],
        "links -> corrections",
    )

    validate_foreign_key(
        items["rcept_no"],
        corrections["rcept_no"],
        "items -> corrections",
    )

    validate_foreign_key(
        corrections["rcept_no"],
        items["rcept_no"],
        "corrections -> items",
    )

    validate_foreign_key(
        amount_checks["rcept_no"],
        corrections["rcept_no"],
        "amount_checks -> corrections",
    )

    # 금액 후보가 실제 정정항목에 존재하는지 확인
    # 복합키: rcept_no + item_seq
    item_comparison = amount_checks[
        ITEM_COLUMNS
    ].merge(
        items[ITEM_COLUMNS],
        on=["rcept_no", "item_seq"],
        how="left",
        validate="one_to_one",
        suffixes=("_check", "_item"),
        indicator=True,
    )

    if not item_comparison["_merge"].eq("both").all():
        raise ValueError(
            "Amount candidate item reference missing"
        )

    for column in [
        "corrected_field_raw",
        "before_value_raw",
        "after_value_raw",
    ]:

        equal = values_equal(
            item_comparison[f"{column}_check"],
            item_comparison[f"{column}_item"],
        )

        if not equal.all():
            raise ValueError(
                f"Amount candidate raw value mismatch: "
                f"{column}"
            )

    quality = []

    def record(metric, value):

        quality.append({
            "stage": "corrections",
            "metric": metric,
            "value": format_metric_value(value),
        })

    for name, df in sources.items():

        record(
            f"source_{name}_rows",
            len(df),
        )

        record(
            f"source_{name}_columns",
            len(df.columns),
        )

    # 1. 정정공시를 기준으로 계약 버전 JOIN
    result = corrections[
        CORRECTION_COLUMNS
    ].copy()

    version_data = versions[
        VERSION_COLUMNS
    ].rename(
        columns={
            "link_status": "version_link_status",
        }
    )

    result = merge_one_to_one(
        result,
        version_data,
        "correction_versions",
    )

    if not result["filing_role"].eq(
        "correction"
    ).all():

        raise ValueError(
            "Non-correction filing in correction table"
        )

    record(
        "rows_after_versions_join",
        len(result),
    )

    # 2. 정정공시 연결정보 JOIN
    link_data = links[
        LINK_COLUMNS
    ].rename(
        columns={
            "supplier_corp_code": "link_supplier_code",
            "original_rcept_no": "link_original_rcept_no",
        }
    )

    result = merge_one_to_one(
        result,
        link_data,
        "correction_links",
    )

    comparisons = [
        (
            "supplier_corp_code",
            "link_supplier_code",
            "supplier_code_mismatch",
        ),
        (
            "original_rcept_no",
            "link_original_rcept_no",
            "original_receipt_mismatch",
        ),
        (
            "version_link_status",
            "link_status",
            "link_status_mismatch",
        ),
    ]

    for left, right, metric in comparisons:

        equal = values_equal(
            result[left],
            result[right],
        )

        mismatch = int((~equal).sum())

        record(metric, mismatch)

        if mismatch:

            raise ValueError(
                f"{metric}: {mismatch} rows"
            )

    record(
        "rows_after_links_join",
        len(result),
    )

    # 3. 정정금액 대표 후보 선정
    (
        selected,
        amount_audit,
        receipt_audit,
    ) = select_amount_candidates(
        amount_checks
    )

    # 4. 금액 후보 LEFT JOIN
    result = merge_one_to_one(
        result,
        selected,
        "selected_correction_amounts",
        required=False,
    )

    record(
        "rows_after_amount_join",
        len(result),
    )

    # 5. 공시별 품질 보고서
    # 금액 후보가 없는 정정공시도 보고서에 포함
    receipt_quality = corrections[
        ["rcept_no"]
    ].merge(
        receipt_audit,
        on="rcept_no",
        how="left",
        validate="one_to_one",
    )

    count_columns = [
        "source_candidate_count",
        "eligible_candidate_count",
        "held_candidate_count",
        "unverified_candidate_count",
        "distinct_eligible_pair_count",
    ]

    for column in count_columns:

        receipt_quality[column] = (
            receipt_quality[column]
            .fillna(0)
            .astype("Int64")
        )

    receipt_quality[
        "receipt_selection_status"
    ] = receipt_quality[
        "receipt_selection_status"
    ].fillna("NO_SOURCE_CANDIDATE")

    receipt_quality[
        "receipt_selection_reason"
    ] = receipt_quality[
        "receipt_selection_reason"
    ].fillna("no_amount_candidate_in_source")

    # 6. 최종 출력 스키마
    result = (
        result[OUTPUT_COLUMNS]
        .sort_values("rcept_no")
        .reset_index(drop=True)
        .astype("string")
    )

    validate_integrated_corrections(
        result,
        expected_rows,
    )

    # 7. 최종 품질검증
    record("output_rows", len(result))
    record("output_columns", len(result.columns))

    record(
        "duplicate_primary_keys",
        int(result.duplicated("rcept_no").sum()),
    )

    record(
        "amount_source_rows",
        len(amount_checks),
    )

    record(
        "amount_audit_rows",
        len(amount_audit),
    )

    record(
        "amount_source_receipts",
        amount_checks["rcept_no"].nunique(),
    )

    record(
        "selected_amount_receipts",
        len(selected),
    )

    record(
        "receipts_without_source_candidate",
        int(
            receipt_quality[
                "receipt_selection_status"
            ].eq("NO_SOURCE_CANDIDATE").sum()
        ),
    )

    record(
        "receipts_without_selected_amount",
        int(
            result["before_amount_candidate"]
            .isna()
            .sum()
        ),
    )

    record(
        "amount_pair_coverage",
        len(selected) / len(result)
        if len(result) else 0,
    )

    for status, count in receipt_quality[
        "receipt_selection_status"
    ].value_counts().items():

        record(
            f"receipt_status_{status}",
            int(count),
        )

    for reason, count in amount_audit[
        "candidate_reason"
    ].value_counts().items():

        record(
            f"candidate_reason_{reason}",
            int(count),
        )

    for status, count in amount_audit[
        "candidate_status"
    ].value_counts().items():

        record(
            f"candidate_status_{status}",
            int(count),
        )

    # 미검증 후보는 출력 금액에 포함하지 않으므로 별도 집계한다.
    record(
        "unverified_candidate_receipts",
        int(
            receipt_quality["unverified_candidate_count"]
            .gt(0)
            .sum()
        ),
    )

    record(
        "held_contradicted_by_comparison",
        int(
            amount_audit["selection_reason"]
            .eq("held_contradicted_by_comparison")
            .sum()
        ),
    )

    for column in result.columns:

        record(
            f"null_{column}",
            int(result[column].isna().sum()),
        )

    if len(amount_audit) != len(amount_checks):
        raise ValueError(
            "Amount audit row loss"
        )

    selected_count = int(
        result["before_amount_candidate"]
        .notna()
        .sum()
    )

    if selected_count != len(selected):
        raise ValueError(
            "Selected amount count mismatch"
        )

    # 출력 금액은 정정 전·후가 모두 검증된 후보에서만 선택한다.
    selected_rows = amount_audit.loc[
        amount_audit["selection_status"] == "SELECTED"
    ]

    if not selected_rows["candidate_status"].eq("ELIGIBLE").all():
        raise ValueError(
            "Unverified amount candidate selected"
        )

    receipt_quality = (
        receipt_quality
        .sort_values("rcept_no")
        .reset_index(drop=True)
    )

    return (
        result,
        pd.DataFrame(quality),
        amount_audit,
        receipt_quality,
    )