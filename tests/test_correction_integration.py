from decimal import Decimal

import pandas as pd
import pytest

from chainone.preprocessing.correction_integration import (
    OUTPUT_COLUMNS,
    evaluate_amount_candidate,
    fits_amount_precision,
    is_total_amount_field,
    normalize_field_name,
    parse_decimal,
    select_amount_candidates,
    validate_integrated_corrections,
    validate_item_keys,
)

RECEIPT = "20260101000001"


def make_candidate(**overrides):

    row = {
        "rcept_no": RECEIPT,
        "item_seq": "1",
        "corrected_field_raw": "계약금액(원)",
        "before_value_raw": "100,000,000",
        "after_value_raw": "40,000,000",
        "before_amount_candidate": "100000000",
        "after_amount_candidate": "40000000",
        "before_unit_evidence": "label_krw_unit",
        "after_unit_evidence": "label_krw_unit",
        "before_vs_previous_status": "match",
        "before_vs_direct_target_status": (
            "comparison_receipt_unavailable"
        ),
        "after_vs_current_status": "match",
        "c2_amount_unit_change_involved": "0",
        "c2_before_issue": "0",
        "c2_after_issue": "0",
    }

    row.update(overrides)

    return row


def test_output_schema():

    assert len(OUTPUT_COLUMNS) == 11

    assert len(set(OUTPUT_COLUMNS)) == 11

    assert OUTPUT_COLUMNS[0] == "rcept_no"

    assert OUTPUT_COLUMNS[-2:] == [
        "before_amount_candidate",
        "after_amount_candidate",
    ]


@pytest.mark.parametrize(
    "value",
    [
        "계약금액(원)",
        "계약금액",
        "- 계약금액(원)",
        "2. 계약내역\n- 계약금액(원)",
        "5. 계약내역-계약금액(원)",
        "2. 계약내역 중 계약금액(원)",
        "계약금액 총액(원)",
        "2. 계약내역 中 계약금액(원)",
        "2. 계약내역(계약금액(원))",
        "총 계약금액",
        "【2. 계약내역】 중 '계약금액 총액'",
        "_계약금액 총액",
        "> 계약금액",
        ", 계약금액",
        "계약내용 계약금액",
        "계약내용 중 계약금액",
        "계약금액 원",
    ],
)
def test_total_amount_field(value):

    assert is_total_amount_field(value)


@pytest.mark.parametrize(
    "value",
    [
        "매출액 대비(%)",
        "최근 매출액",
        "계약기간",
        "확정 계약금액",
        "조건부 계약금액",
        "선급금",
        "기타 투자판단에 참고할 사항\n- 계약금액",
        "계약금액 총액(원)\n매출액 대비(%)",
        "당진화력발전소 계약금액 변경",
        "계약금액 매출액대비(%)",
        "계약금액(월)",
        "확정계약금액 USD",
    ],
)
def test_non_total_amount_field(value):

    assert not is_total_amount_field(value)


def test_normalize_field_name():

    result = normalize_field_name(
        "2. 계약내역 中 계약금액(원)"
    )

    assert result == "계약금액"


def test_decimal_precision():

    number = parse_decimal(
        "12345678901234.12"
    )

    assert number == Decimal(
        "12345678901234.12"
    )

    assert fits_amount_precision(number)


@pytest.mark.parametrize(
    "value",
    [
        "NaN",
        "Infinity",
        "invalid",
    ],
)
def test_invalid_decimal(value):

    assert parse_decimal(value) is None


def test_amount_precision_overflow():

    assert not fits_amount_precision(
        Decimal("100000000000000")
    )

    assert not fits_amount_precision(
        Decimal("1.001")
    )


def test_valid_amount_candidate():

    status, reason = evaluate_amount_candidate(
        pd.Series(make_candidate())
    )

    assert status == "ELIGIBLE"

    assert reason == "before_and_after_confirmed"


def test_unknown_krw_unit():

    row = make_candidate(
        before_unit_evidence="unit_not_explicit",
    )

    status, reason = evaluate_amount_candidate(
        pd.Series(row)
    )

    assert status == "HELD"
    assert reason == "krw_unit_not_confirmed"


def test_zero_before_amount():

    row = make_candidate(
        before_amount_candidate="0",
    )

    status, reason = evaluate_amount_candidate(
        pd.Series(row)
    )

    assert status == "HELD"
    assert reason == "invalid_amount_range"


def test_zero_after_amount():

    row = make_candidate(
        after_amount_candidate="0",
    )

    status, _ = evaluate_amount_candidate(
        pd.Series(row)
    )

    assert status == "ELIGIBLE"


def test_missing_amount():

    row = make_candidate(
        before_amount_candidate=pd.NA,
    )

    status, reason = evaluate_amount_candidate(
        pd.Series(row)
    )

    assert status == "HELD"
    assert reason == "missing_or_invalid_amount"


def test_after_amount_mismatch():

    row = make_candidate(
        after_vs_current_status="mismatch_review",
    )

    status, reason = evaluate_amount_candidate(
        pd.Series(row)
    )

    assert status == "HELD"
    assert reason == "after_amount_not_confirmed"


def test_before_amount_mismatch():

    row = make_candidate(
        before_vs_previous_status="mismatch_review",
    )

    status, reason = evaluate_amount_candidate(
        pd.Series(row)
    )

    assert status == "HELD"

    assert reason == (
        "before_amount_comparison_conflict"
    )


def test_before_comparison_unavailable():

    row = make_candidate(
        before_vs_previous_status=(
            "comparison_receipt_unavailable"
        ),
    )

    status, reason = evaluate_amount_candidate(
        pd.Series(row)
    )

    # 비교 대상이 없으면 원화 금액이 명시되어도 확정 이벤트가 아니다.
    assert status == "UNVERIFIED"

    assert reason == (
        "before_amount_unverified_explicit_krw"
    )


def test_unit_change_flag():

    row = make_candidate(
        c2_amount_unit_change_involved="1",
    )

    status, reason = evaluate_amount_candidate(
        pd.Series(row)
    )

    assert status == "HELD"
    assert reason == "amount_issue_flag"


def test_unique_candidate_selection():

    df = pd.DataFrame(
        [make_candidate()],
        dtype="string",
    )

    selected, audit, receipt_quality = (
        select_amount_candidates(df)
    )

    assert len(selected) == 1
    assert len(audit) == 1

    assert selected.loc[
        0,
        "before_amount_candidate",
    ] == "100000000"

    assert receipt_quality.loc[
        0,
        "receipt_selection_status",
    ] == "SELECTED"


def test_identical_duplicate_candidates():

    df = pd.DataFrame(
        [
            make_candidate(item_seq="1"),
            make_candidate(item_seq="2"),
        ],
        dtype="string",
    )

    selected, audit, _ = (
        select_amount_candidates(df)
    )

    assert len(selected) == 1

    assert (
        audit["selection_status"]
        .eq("SELECTED")
        .sum()
    ) == 1

    assert (
        audit["selection_status"]
        .eq("DUPLICATE_PAIR")
        .sum()
    ) == 1


def test_conflicting_candidates():

    df = pd.DataFrame(
        [
            make_candidate(item_seq="1"),
            make_candidate(
                item_seq="2",
                after_amount_candidate="70000000",
            ),
        ],
        dtype="string",
    )

    selected, _, receipt_quality = (
        select_amount_candidates(df)
    )

    assert selected.empty

    assert receipt_quality.loc[
        0,
        "receipt_selection_status",
    ] == "CONFLICTING_CANDIDATES"


def test_held_total_amount_conflict():

    df = pd.DataFrame(
        [
            make_candidate(item_seq="1"),
            make_candidate(
                item_seq="2",
                after_amount_candidate="70000000",
                before_unit_evidence=(
                    "unit_not_explicit"
                ),
            ),
        ],
        dtype="string",
    )

    selected, _, receipt_quality = (
        select_amount_candidates(df)
    )

    assert selected.empty

    assert receipt_quality.loc[
        0,
        "receipt_selection_status",
    ] == "UNRESOLVED_TOTAL_CANDIDATE"


def test_non_total_candidate_not_selected():

    df = pd.DataFrame(
        [
            make_candidate(
                item_seq="1",
                corrected_field_raw="계약금액(원)",
            ),
            make_candidate(
                item_seq="2",
                corrected_field_raw="매출액 대비(%)",
            ),
        ],
        dtype="string",
    )

    selected, audit, _ = (
        select_amount_candidates(df)
    )

    assert len(selected) == 1

    assert (
        audit["candidate_status"]
        .eq("EXCLUDED")
        .sum()
    ) == 1


def test_no_valid_candidate():

    df = pd.DataFrame(
        [
            make_candidate(
                before_unit_evidence=(
                    "unit_not_explicit"
                ),
            ),
        ],
        dtype="string",
    )

    selected, _, receipt_quality = (
        select_amount_candidates(df)
    )

    assert selected.empty

    assert receipt_quality.loc[
        0,
        "receipt_selection_status",
    ] == "NO_VALID_CANDIDATE"


def test_duplicate_item_primary_key():

    df = pd.DataFrame(
        [
            make_candidate(),
            make_candidate(),
        ],
        dtype="string",
    )

    with pytest.raises(ValueError):

        validate_item_keys(
            df,
            "test",
        )


def test_incomplete_output_amount_pair():

    row = {
        column: pd.NA
        for column in OUTPUT_COLUMNS
    }

    row.update({
        "rcept_no": RECEIPT,
        "supplier_corp_code": "00126380",
        "correction_reason_raw": "계약금액 변경",
        "public_date_status": "dates_agree_day_only",
        "link_status": "unresolved",
        "before_amount_candidate": "100000000",
    })

    df = pd.DataFrame(
        [row],
        columns=OUTPUT_COLUMNS,
        dtype="string",
    )

    with pytest.raises(ValueError):

        validate_integrated_corrections(
            df,
            expected_rows=1,
        )

def test_integrate_corrections_end_to_end(tmp_path):

    from chainone.preprocessing.correction_integration import (
        integrate_corrections,
    )

    tables = tmp_path / "tables"
    mappings = tmp_path / "mappings"
    quality = tmp_path / "quality"

    for path in [tables, mappings, quality]:

        path.mkdir()

    original = "20250101000001"

    receipt_a = "20260101000001"
    receipt_b = "20260101000002"

    corrections = pd.DataFrame([
        {
            "rcept_no": receipt_a,
            "correction_date": "2026-01-01",
            "correction_reason_raw": "금액 변경",
        },
        {
            "rcept_no": receipt_b,
            "correction_date": "2026-01-01",
            "correction_reason_raw": "일정 변경",
        },
    ])

    versions = pd.DataFrame([
        {
            "rcept_no": receipt,
            "original_rcept_no": original,
            "supplier_corp_code": "00126380",
            "public_date_confirmed": "2026-01-01",
            "public_date_status": "dates_agree_day_only",
            "previous_version_rcept_no": original,
            "link_status": "linked_revalidated",
            "filing_role": "correction",
        }
        for receipt in [receipt_a, receipt_b]
    ])

    links = versions[
        [
            "rcept_no",
            "supplier_corp_code",
            "original_rcept_no",
            "link_status",
        ]
    ].copy()

    candidate = make_candidate(
        rcept_no=receipt_a,
    )

    amount_checks = pd.DataFrame(
        [candidate]
    )

    items = pd.DataFrame([
        {
            "rcept_no": receipt_a,
            "item_seq": "1",
            "corrected_field_raw": "계약금액(원)",
            "before_value_raw": "100,000,000",
            "after_value_raw": "40,000,000",
        },
        {
            "rcept_no": receipt_b,
            "item_seq": "1",
            "corrected_field_raw": "계약기간",
            "before_value_raw": "2026-03-01",
            "after_value_raw": "2026-06-01",
        },
    ])

    source_files = [
        (
            corrections,
            tables / "contract_correction.csv",
        ),
        (
            versions,
            tables / "contract_versions.csv",
        ),
        (
            links,
            mappings / "contract_correction_links.csv",
        ),
        (
            items,
            tables / "contract_correction_item.csv",
        ),
        (
            amount_checks,
            quality / "contract_version_amount_checks.csv",
        ),
    ]

    for df, path in source_files:

        df.to_csv(
            path,
            index=False,
            encoding="utf-8-sig",
            na_rep="__DART_NULL__",
        )

    config = {
        "paths": {
            "opendart_tables": str(tables),
            "opendart_mappings": str(mappings),
            "opendart_quality": str(quality),
        },
        "corrections": {
            "expected_rows": 2,
            "expected_columns": 11,
            "null_token": "__DART_NULL__",
            "output": "integrated_corrections.csv",
            "sources": {
                "corrections": "contract_correction.csv",
                "versions": "contract_versions.csv",
                "links": "contract_correction_links.csv",
                "amount_checks": (
                    "contract_version_amount_checks.csv"
                ),
                "correction_items": (
                    "contract_correction_item.csv"
                ),
            },
        },
    }

    (
        result,
        quality_report,
        amount_audit,
        receipt_quality,
    ) = integrate_corrections(config)

    assert result.shape == (2, 11)

    assert result.columns.tolist() == OUTPUT_COLUMNS

    assert result.loc[
        0,
        "supplier_corp_code",
    ] == "00126380"

    assert result.loc[
        0,
        "before_amount_candidate",
    ] == "100000000"

    assert result.loc[
        0,
        "after_amount_candidate",
    ] == "40000000"

    assert pd.isna(
        result.loc[1, "before_amount_candidate"]
    )

    assert pd.isna(
        result.loc[1, "after_amount_candidate"]
    )

    assert len(amount_audit) == 1

    assert len(receipt_quality) == 2

    assert receipt_quality.loc[
        1,
        "receipt_selection_status",
    ] == "NO_SOURCE_CANDIDATE"

    assert (
        quality_report["metric"]
        .eq("output_rows")
        .any()
    )

    # 연결 상태 불일치가 있을 경우 실패하는지도 검사
    links.loc[0, "link_status"] = "unresolved"

    links.to_csv(
        mappings / "contract_correction_links.csv",
        index=False,
        encoding="utf-8-sig",
    )

    with pytest.raises(
        ValueError,
        match="link_status_mismatch",
    ):

        integrate_corrections(config)


# ==============================
# F1: 정정 전 금액 미검증 후보 분리
# ==============================


def test_before_value_missing_or_complex_is_held():

    row = make_candidate(
        before_vs_previous_status="value_missing_or_complex",
        before_vs_direct_target_status="comparison_receipt_unavailable",
    )

    status, reason = evaluate_amount_candidate(pd.Series(row))

    assert status == "HELD"
    assert reason == "before_amount_not_confirmed"


def unverified_candidate(**overrides):

    values = {
        "before_vs_previous_status": "comparison_receipt_unavailable",
        "before_vs_direct_target_status": "comparison_receipt_unavailable",
    }

    values.update(overrides)

    return make_candidate(**values)


def test_unverified_only_receipt_not_selected():

    df = pd.DataFrame([unverified_candidate()], dtype="string")

    selected, audit, receipt_quality = select_amount_candidates(df)

    assert selected.empty

    assert audit.loc[0, "candidate_status"] == "UNVERIFIED"
    assert audit.loc[0, "selection_status"] == "NOT_SELECTED"

    receipt = receipt_quality.loc[0]

    assert receipt["receipt_selection_status"] == "UNVERIFIED_CANDIDATE_ONLY"
    assert receipt["unverified_candidate_count"] == 1
    assert receipt["eligible_candidate_count"] == 0


def test_unverified_same_pair_keeps_confirmed_selection():

    df = pd.DataFrame(
        [
            make_candidate(item_seq="1"),
            unverified_candidate(item_seq="2"),
        ],
        dtype="string",
    )

    selected, audit, receipt_quality = select_amount_candidates(df)

    assert len(selected) == 1

    chosen = audit.loc[audit["selection_status"] == "SELECTED"]

    assert chosen["candidate_status"].tolist() == ["ELIGIBLE"]
    assert receipt_quality.loc[0, "receipt_selection_status"] == "SELECTED"


def test_unverified_different_pair_blocks_selection():

    df = pd.DataFrame(
        [
            make_candidate(item_seq="1"),
            unverified_candidate(
                item_seq="2",
                after_amount_candidate="70000000",
            ),
        ],
        dtype="string",
    )

    selected, _, receipt_quality = select_amount_candidates(df)

    assert selected.empty
    assert (
        receipt_quality.loc[0, "receipt_selection_status"]
        == "UNRESOLVED_TOTAL_CANDIDATE"
    )


# ==============================
# W1: 경쟁 후보 판정
# ==============================


def test_held_without_amount_does_not_block():

    df = pd.DataFrame(
        [
            make_candidate(item_seq="1"),
            make_candidate(
                item_seq="2",
                before_amount_candidate=pd.NA,
                after_amount_candidate=pd.NA,
                before_unit_evidence="foreign_or_complex",
                after_unit_evidence="foreign_or_complex",
            ),
        ],
        dtype="string",
    )

    selected, audit, receipt_quality = select_amount_candidates(df)

    assert len(selected) == 1
    assert audit.loc[1, "candidate_reason"] == "missing_or_invalid_amount"
    assert receipt_quality.loc[0, "receipt_selection_status"] == "SELECTED"


def test_held_ratio_row_contradicted_by_comparison():

    # 매출액 대비 비율이 계약금액 항목으로 들어온 경우
    df = pd.DataFrame(
        [
            make_candidate(item_seq="1"),
            make_candidate(
                item_seq="2",
                before_value_raw="14.13",
                after_value_raw="14.27",
                before_amount_candidate="14.13",
                after_amount_candidate="14.27",
                before_vs_previous_status="mismatch_review",
                before_vs_direct_target_status="mismatch_review",
                after_vs_current_status="mismatch_review",
            ),
        ],
        dtype="string",
    )

    selected, audit, receipt_quality = select_amount_candidates(df)

    assert len(selected) == 1
    assert selected.loc[0, "after_amount_candidate"] == "40000000"
    assert audit.loc[1, "selection_reason"] == "held_contradicted_by_comparison"
    assert receipt_quality.loc[0, "receipt_selection_status"] == "SELECTED"


def test_held_with_partial_match_still_blocks():

    # 정정 후 금액만 불일치하고 정정 전 금액은 일치하면 경쟁 후보로 본다.
    df = pd.DataFrame(
        [
            make_candidate(item_seq="1"),
            make_candidate(
                item_seq="2",
                after_amount_candidate="70000000",
                after_vs_current_status="mismatch_review",
            ),
        ],
        dtype="string",
    )

    selected, _, receipt_quality = select_amount_candidates(df)

    assert selected.empty
    assert (
        receipt_quality.loc[0, "receipt_selection_status"]
        == "UNRESOLVED_TOTAL_CANDIDATE"
    )


# ==============================
# W2: 품질 지표 값 형식
# ==============================


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (29508, "29508"),
        (29508.0, "29508"),
        (0.1534, "0.153400"),
        ("PASS", "PASS"),
    ],
)
def test_format_metric_value(value, expected):

    from chainone.preprocessing.correction_integration import (
        format_metric_value,
    )

    assert format_metric_value(value) == expected


# ==============================
# W6: 전체 통합 및 파이프라인 테스트 (가상 데이터)
# ==============================

ORIGINAL = "20250101000001"
CONFIRMED = "20260101000001"  # 정정 전·후 검증 완료
UNVERIFIED = "20260101000002"  # 정정 전 비교 대상 없음
NON_AMOUNT = "20260101000003"  # 금액 후보 없음


def write_pipeline_fixture(tmp_path) -> dict:

    tables = tmp_path / "raw" / "tables"
    mappings = tmp_path / "raw" / "mappings"
    quality = tmp_path / "raw" / "quality"
    interim = tmp_path / "interim"
    reports = tmp_path / "reports"

    for path in [tables, mappings, quality, interim, reports]:
        path.mkdir(parents=True)

    receipts = [CONFIRMED, UNVERIFIED, NON_AMOUNT]

    corrections = pd.DataFrame({
        "rcept_no": receipts,
        "correction_date": ["2026-01-01"] * 3,
        "correction_reason_raw": ["금액 변경", "금액 변경", "일정 변경"],
    })

    versions = pd.DataFrame({
        "rcept_no": receipts,
        "original_rcept_no": [ORIGINAL, pd.NA, ORIGINAL],
        "supplier_corp_code": ["00126380"] * 3,
        "public_date_confirmed": ["2026-01-01", "2026-01-01", pd.NA],
        "public_date_status": [
            "dates_agree_day_only",
            "dates_agree_day_only",
            "date_conflict_no_confirmed_public_day",
        ],
        "previous_version_rcept_no": [ORIGINAL, pd.NA, CONFIRMED],
        "link_status": ["linked_revalidated", "unresolved", "linked_revalidated"],
        "filing_role": ["correction"] * 3,
    })

    links = versions[
        ["rcept_no", "supplier_corp_code", "original_rcept_no", "link_status"]
    ].copy()

    amount_checks = pd.DataFrame([
        make_candidate(rcept_no=CONFIRMED),
        unverified_candidate(rcept_no=UNVERIFIED),
    ])

    items = pd.DataFrame({
        "rcept_no": [CONFIRMED, UNVERIFIED, NON_AMOUNT],
        "item_seq": ["1", "1", "1"],
        "corrected_field_raw": ["계약금액(원)", "계약금액(원)", "계약기간"],
        "before_value_raw": ["100,000,000", "100,000,000", "2026-03-01"],
        "after_value_raw": ["40,000,000", "40,000,000", "2026-06-01"],
    })

    contracts = versions[
        [
            "rcept_no",
            "supplier_corp_code",
            "original_rcept_no",
            "previous_version_rcept_no",
            "public_date_confirmed",
            "public_date_status",
            "link_status",
        ]
    ]

    for df, path in [
        (corrections, tables / "contract_correction.csv"),
        (versions, tables / "contract_versions.csv"),
        (links, mappings / "contract_correction_links.csv"),
        (items, tables / "contract_correction_item.csv"),
        (amount_checks, quality / "contract_version_amount_checks.csv"),
        (contracts, interim / "integrated_contracts.csv"),
    ]:
        df.to_csv(
            path,
            index=False,
            encoding="utf-8-sig",
            na_rep="__DART_NULL__",
        )

    # 기존 계약 단계 품질 보고서 (보존 대상)
    pd.DataFrame({
        "stage": ["contracts", "corrections"],
        "metric": ["output_rows", "stale_metric"],
        "value": ["65747", "1"],
    }).to_csv(
        reports / "integration_quality.csv",
        index=False,
        encoding="utf-8-sig",
    )

    return {
        "paths": {
            "opendart_tables": str(tables),
            "opendart_mappings": str(mappings),
            "opendart_quality": str(quality),
            "interim": str(interim),
            "reports": str(reports),
        },
        "contracts": {
            "null_token": "__DART_NULL__",
            "output": "integrated_contracts.csv",
        },
        "corrections": {
            "expected_rows": 3,
            "expected_columns": 11,
            "null_token": "__DART_NULL__",
            "output": "integrated_corrections.csv",
            "sources": {
                "corrections": "contract_correction.csv",
                "versions": "contract_versions.csv",
                "links": "contract_correction_links.csv",
                "amount_checks": "contract_version_amount_checks.csv",
                "correction_items": "contract_correction_item.csv",
            },
        },
    }


def test_integrate_corrections_unverified_output_null(tmp_path):

    from chainone.preprocessing.correction_integration import (
        integrate_corrections,
    )

    config = write_pipeline_fixture(tmp_path)

    result, quality, audit, receipt_quality = integrate_corrections(config)

    rows = result.set_index("rcept_no")

    assert result.shape == (3, 11)
    assert rows.loc[CONFIRMED, "before_amount_candidate"] == "100000000"

    # 미검증 후보는 출력 금액에 포함하지 않는다.
    assert pd.isna(rows.loc[UNVERIFIED, "before_amount_candidate"])
    assert pd.isna(rows.loc[UNVERIFIED, "after_amount_candidate"])

    statuses = receipt_quality.set_index("rcept_no")["receipt_selection_status"]

    assert statuses[CONFIRMED] == "SELECTED"
    assert statuses[UNVERIFIED] == "UNVERIFIED_CANDIDATE_ONLY"
    assert statuses[NON_AMOUNT] == "NO_SOURCE_CANDIDATE"

    metrics = dict(zip(quality["metric"], quality["value"], strict=True))

    assert metrics["selected_amount_receipts"] == "1"
    assert metrics["unverified_candidate_receipts"] == "1"
    assert metrics["candidate_status_UNVERIFIED"] == "1"
    assert all(isinstance(value, str) for value in quality["value"])


def load_pipeline_module():

    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "pipelines" / "data_pipeline.py"

    spec = importlib.util.spec_from_file_location("data_pipeline", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    return module


def test_run_corrections_pipeline(tmp_path):

    from chainone.preprocessing.loader import load_csv

    pipeline = load_pipeline_module()
    config = write_pipeline_fixture(tmp_path)

    pipeline.run_corrections(config)

    interim = tmp_path / "interim"
    reports = tmp_path / "reports"

    # 저장 후 재로드: 스키마 및 NULL 보존
    output = load_csv(interim / "integrated_corrections.csv")

    assert output.columns.tolist() == OUTPUT_COLUMNS
    assert output["before_amount_candidate"].notna().sum() == 1

    audit = load_csv(reports / "correction_amount_audit.csv")

    assert len(audit) == 2
    assert set(audit["candidate_status"]) == {"ELIGIBLE", "UNVERIFIED"}

    quality = load_csv(reports / "integration_quality.csv")

    # 계약 단계 지표는 유지하고, 정정 단계의 이전 지표는 교체한다.
    contracts = quality.loc[quality["stage"] == "contracts"]

    assert contracts["metric"].tolist() == ["output_rows"]
    assert contracts["value"].tolist() == ["65747"]

    corrections = quality.loc[quality["stage"] == "corrections"]

    assert "stale_metric" not in set(corrections["metric"])

    metrics = dict(zip(corrections["metric"], corrections["value"], strict=True))

    assert metrics["matched_contract_receipts"] == "3"
    assert metrics["contract_cross_link_status_mismatch"] == "0"
    assert metrics["csv_roundtrip_validation"] == "PASS"
    assert not any(value.endswith(".0") for value in corrections["value"])

    receipt_quality = load_csv(
        reports / "correction_integration" / "receipt_amount_quality.csv"
    )

    assert len(receipt_quality) == 3


def test_run_corrections_contract_mismatch(tmp_path):

    pipeline = load_pipeline_module()
    config = write_pipeline_fixture(tmp_path)

    contracts_path = tmp_path / "interim" / "integrated_contracts.csv"
    contracts = pd.read_csv(contracts_path, dtype=str, keep_default_na=False)
    contracts.loc[0, "link_status"] = "unresolved"
    contracts.to_csv(contracts_path, index=False, encoding="utf-8-sig")

    with pytest.raises(ValueError, match="link_status"):
        pipeline.run_corrections(config)

    # 검증 실패 시 통합 CSV를 저장하지 않는다.
    assert not (tmp_path / "interim" / "integrated_corrections.csv").exists()
