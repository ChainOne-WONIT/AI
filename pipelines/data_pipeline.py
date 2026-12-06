from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from chainone.features.eligibility import FEATURES, evaluate, quality_checks, summarize
from chainone.features.financial_asof import FinancialAsOf
from chainone.features.snapshot import (
    build_features,
    feature_checks,
    feature_statistics,
    typed_snapshot,
)
from chainone.features.temporal import classify_buyer_time, classify_corrections
from chainone.preprocessing.contract_integration import (
    integrate_contracts,
    validate_integrated_contracts,
)
from chainone.preprocessing.correction_integration import (
    integrate_corrections,
    validate_integrated_corrections,
)
from chainone.preprocessing.financial_integration import (
    OUTPUT_COLUMNS as FINANCIAL_COLUMNS,
)
from chainone.preprocessing.financial_integration import (
    SELECTION_STATUSES,
    integrate_financials,
    validate_integrated_financials,
)
from chainone.preprocessing.loader import (
    load_config,
    load_csv,
)

ROOT = Path(__file__).resolve().parents[1]


def resolve_config() -> dict:

    config = load_config(
        ROOT / "config/data.yaml"
    )

    for key, value in config["paths"].items():
        config["paths"][key] = str(
            ROOT / value
        )

    return config


def save_csv_atomic(
    df: pd.DataFrame,
    path: Path,
    null_token: str,
) -> None:

    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    temp_path = path.with_suffix(".tmp")

    df.to_csv(
        temp_path,
        index=False,
        encoding="utf-8-sig",
        na_rep=null_token,
    )

    temp_path.replace(path)


def save_quality_report(
    quality: pd.DataFrame,
    report_path: Path,
) -> None:

    current_stages = (
        quality["stage"]
        .dropna()
        .unique()
        .tolist()
    )

    if report_path.exists():

        previous = pd.read_csv(
            report_path,
            dtype="string",
            keep_default_na=False,
            na_values=["__DART_NULL__"],
        )

        previous = previous.loc[
            ~previous["stage"].isin(
                current_stages
            )
        ]

        quality = pd.concat(
            [previous, quality],
            ignore_index=True,
        )

    save_csv_atomic(
        quality,
        report_path,
        null_token="__DART_NULL__",
    )

def run_contracts(config: dict) -> None:

    paths = config["paths"]
    settings = config["contracts"]

    print("=== Contract Integration ===")

    contracts, quality = integrate_contracts(
        config
    )

    output_path = (
        Path(paths["interim"])
        / settings["output"]
    )

    report_dir = Path(paths["reports"])

    contract_report_dir = (
        report_dir / "contract_integration"
    )

    null_token = settings["null_token"]

    # 통합 CSV 저장
    save_csv_atomic(
        contracts,
        output_path,
        null_token,
    )

    # 저장된 CSV를 다시 로드하여 확인
    reloaded = load_csv(
        output_path,
        null_token=null_token,
    )

    validate_integrated_contracts(
        reloaded,
        settings["expected_rows"],
    )

    pd.testing.assert_frame_equal(
        contracts.astype("string"),
        reloaded.astype("string"),
    )

    quality = pd.concat(
        [
            quality,
            pd.DataFrame([{
                "stage": "contracts",
                "metric": "csv_roundtrip_validation",
                "value": "PASS",
            }]),
        ],
        ignore_index=True,
    )

    # 컬럼별 결측 보고서
    null_report = pd.DataFrame({
        "column": contracts.columns,
        "null_count": contracts.isna().sum().values,
        "null_rate": (
            contracts.isna().mean().values
        ),
        "non_null_count": (
            contracts.notna().sum().values
        ),
    })

    save_csv_atomic(
        null_report,
        contract_report_dir / "null_report.csv",
        null_token,
    )

    # 주요 범주형 상태 집계
    status_rows = []

    status_columns = [
        "filing_role",
        "link_status",
        "previous_version_status",
        "public_date_status",
        "contract_ratio_quality_status",
        "buyer_type",
        "relationship_status",
    ]

    for column in status_columns:

        counts = contracts[column].value_counts(
            dropna=False
        )

        for value, count in counts.items():

            status_rows.append({
                "column": column,
                "status": value,
                "count": int(count),
            })

    status_report = pd.DataFrame(
        status_rows
    )

    save_csv_atomic(
        status_report,
        contract_report_dir / "status_distribution.csv",
        null_token,
    )

    save_csv_atomic(
        quality,
        contract_report_dir / "contract_quality.csv",
        null_token,
    )

    save_quality_report(
        quality,
        report_dir / "integration_quality.csv",
    )

    print("\n=== Integration Summary ===")
    print(f"Rows: {len(contracts):,}")
    print(f"Columns: {len(contracts.columns)}")

    print(
        "Duplicate PK:",
        contracts.duplicated("rcept_no").sum(),
    )

    print(
        "Supplier count:",
        contracts["supplier_corp_code"].nunique(),
    )

    print(
        "Buyer identity keys:",
        contracts["buyer_identity_key"].notna().sum(),
    )

    print(
        "Unique buyer identity keys:",
        contracts["buyer_identity_key"].nunique(),
    )

    print(
        "Missing buyer identity keys:",
        contracts["buyer_identity_key"].isna().sum(),
    )

    print("\n=== Quality Report ===")

    print(
        quality.to_string(index=False)
    )

    print("\nCSV Roundtrip Validation: PASS")
    print(f"Output: {output_path}")
    print(f"Reports: {contract_report_dir}")


def run_corrections(config: dict) -> None:

    paths = config["paths"]
    settings = config["corrections"]

    print("=== Correction Integration ===")

    (
        corrections,
        quality,
        amount_audit,
        receipt_quality,
    ) = integrate_corrections(config)

    output_path = (
        Path(paths["interim"])
        / settings["output"]
    )

    report_dir = Path(paths["reports"])

    correction_report_dir = (
        report_dir / "correction_integration"
    )

    null_token = settings["null_token"]

    # 기존 계약 통합 데이터와의 연결 검증
    contract_path = (
        Path(paths["interim"])
        / config["contracts"]["output"]
    )

    contracts = load_csv(
        contract_path,
        null_token=config["contracts"]["null_token"],
    )

    if contracts["rcept_no"].duplicated().any():
        raise ValueError(
            "Duplicate contract receipt number"
        )

    contract_reference = contracts[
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

    cross_check = corrections.merge(
        contract_reference,
        on="rcept_no",
        how="left",
        validate="one_to_one",
        suffixes=("_correction", "_contract"),
        indicator=True,
    )

    matched = cross_check.loc[
        cross_check["_merge"] == "both"
    ]

    cross_metrics = [
        {
            "stage": "corrections",
            "metric": "matched_contract_receipts",
            "value": str(len(matched)),
        },
        {
            "stage": "corrections",
            "metric": "unmatched_contract_receipts",
            "value": str(int(
                cross_check["_merge"]
                .eq("left_only")
                .sum()
            )),
        },
    ]

    for column in [
        "supplier_corp_code",
        "original_rcept_no",
        "previous_version_rcept_no",
        "public_date_confirmed",
        "public_date_status",
        "link_status",
    ]:

        left = matched[
            f"{column}_correction"
        ]

        right = matched[
            f"{column}_contract"
        ]

        equal = (
            left.eq(right).fillna(False)
            | (left.isna() & right.isna())
        )

        mismatch = int((~equal).sum())

        cross_metrics.append({
            "stage": "corrections",
            "metric": f"contract_cross_{column}_mismatch",
            "value": str(mismatch),
        })

        if mismatch:

            raise ValueError(
                f"Contracts/corrections mismatch: "
                f"{column}, {mismatch} rows"
            )

    quality = pd.concat(
        [
            quality,
            pd.DataFrame(cross_metrics),
        ],
        ignore_index=True,
    )

    # 통합 CSV 저장
    save_csv_atomic(
        corrections,
        output_path,
        null_token,
    )

    # 저장 후 재로드 검증
    reloaded = load_csv(
        output_path,
        null_token=null_token,
    )

    validate_integrated_corrections(
        reloaded,
        settings["expected_rows"],
    )

    pd.testing.assert_frame_equal(
        corrections.astype("string"),
        reloaded.astype("string"),
    )

    quality = pd.concat(
        [
            quality,
            pd.DataFrame([{
                "stage": "corrections",
                "metric": "csv_roundtrip_validation",
                "value": "PASS",
            }]),
        ],
        ignore_index=True,
    )

    # 정정금액 후보 단위 감사 보고서
    save_csv_atomic(
        amount_audit,
        report_dir / "correction_amount_audit.csv",
        null_token,
    )

    # 정정공시 단위 금액 선정 보고서
    save_csv_atomic(
        receipt_quality,
        correction_report_dir
        / "receipt_amount_quality.csv",
        null_token,
    )

    # 계약 통합 데이터에 대응하지 않는 공시
    unmatched = cross_check.loc[
        cross_check["_merge"] == "left_only",
        ["rcept_no"],
    ]

    save_csv_atomic(
        unmatched,
        correction_report_dir
        / "unmatched_contract_receipts.csv",
        null_token,
    )

    # 컬럼별 결측 보고서
    null_report = pd.DataFrame({
        "column": corrections.columns,
        "null_count": (
            corrections.isna().sum().values
        ),
        "null_rate": (
            corrections.isna().mean().values
        ),
        "non_null_count": (
            corrections.notna().sum().values
        ),
    })

    save_csv_atomic(
        null_report,
        correction_report_dir / "null_report.csv",
        null_token,
    )

    # 주요 상태값 분포
    status_rows = []

    for column in [
        "link_status",
        "public_date_status",
    ]:

        counts = corrections[column].value_counts(
            dropna=False
        )

        for value, count in counts.items():

            status_rows.append({
                "column": column,
                "status": value,
                "count": int(count),
            })

    for value, count in receipt_quality[
        "receipt_selection_status"
    ].value_counts(dropna=False).items():

        status_rows.append({
            "column": "receipt_selection_status",
            "status": value,
            "count": int(count),
        })

    save_csv_atomic(
        pd.DataFrame(status_rows),
        correction_report_dir
        / "status_distribution.csv",
        null_token,
    )

    # 현재 단계 품질 보고서
    save_csv_atomic(
        quality,
        correction_report_dir
        / "correction_quality.csv",
        null_token,
    )

    # 통합 품질 보고서 갱신
    save_quality_report(
        quality,
        report_dir / "integration_quality.csv",
    )

    print("\n=== Integration Summary ===")

    print(f"Rows: {len(corrections):,}")
    print(f"Columns: {len(corrections.columns)}")

    print(
        "Duplicate PK:",
        corrections.duplicated("rcept_no").sum(),
    )

    print(
        "Supplier count:",
        corrections["supplier_corp_code"].nunique(),
    )

    print(
        "Source amount candidates:",
        len(amount_audit),
    )

    print(
        "Selected amount pairs (verified):",
        corrections[
            "before_amount_candidate"
        ].notna().sum(),
    )

    print(
        "Unverified candidate receipts (audit only):",
        int(
            receipt_quality["unverified_candidate_count"]
            .gt(0)
            .sum()
        ),
    )

    print("\n=== Receipt Selection Status ===")

    print(
        receipt_quality[
            "receipt_selection_status"
        ].value_counts().to_string()
    )

    print("\n=== Candidate Evaluation ===")

    print(
        amount_audit[
            "candidate_reason"
        ].value_counts().to_string()
    )

    print("\n=== Quality Report ===")
    print(quality.to_string(index=False))

    print("\nCSV Roundtrip Validation: PASS")

    print(f"Output: {output_path}")
    print(f"Reports: {correction_report_dir}")

def run_financials(config: dict) -> None:

    paths = config["paths"]
    settings = config["financials"]
    null_token = settings["null_token"]

    print("=== Financial Integration ===")

    result = integrate_financials(config)

    financials = result["integrated"]
    quality = result["quality"]

    output_path = Path(paths["interim"]) / settings["output"]
    report_dir = Path(paths["reports"])
    financial_report_dir = report_dir / "financial_integration"

    # 통합 CSV 저장 후 재로드 검증
    save_csv_atomic(financials, output_path, null_token)

    reloaded = load_csv(output_path, null_token=null_token)

    validate_integrated_financials(reloaded, settings["expected_success"])

    if len(reloaded.columns) != settings["expected_columns"]:
        raise ValueError("integrated_financials: unexpected column count")

    pd.testing.assert_frame_equal(
        financials.astype("string"),
        reloaded.astype("string"),
    )

    quality = pd.concat(
        [
            quality,
            pd.DataFrame([{
                "stage": "financials",
                "metric": "csv_roundtrip_validation",
                "value": "PASS",
            }]),
        ],
        ignore_index=True,
    )

    save_csv_atomic(
        result["account_audit"],
        report_dir / "financial_account_audit.csv",
        null_token,
    )

    save_csv_atomic(
        result["provenance"],
        report_dir / "financial_provenance.csv",
        null_token,
    )

    save_csv_atomic(
        result["receipt_review"],
        financial_report_dir / "receipt_date_review.csv",
        null_token,
    )

    null_report = pd.DataFrame({
        "column": financials.columns,
        "null_count": financials.isna().sum().values,
        "null_rate": financials.isna().mean().values,
        "non_null_count": financials.notna().sum().values,
    })

    save_csv_atomic(
        null_report,
        financial_report_dir / "null_report.csv",
        null_token,
    )

    status_rows = []

    for value, count in (
        financials["financial_data_status"].value_counts().sort_index().items()
    ):
        status_rows.append({
            "column": "financial_data_status",
            "account": "__ROW__",
            "status": value,
            "count": int(count),
        })

    audit = result["account_audit"]

    for column in FINANCIAL_COLUMNS[6:11]:

        counts = audit.loc[
            audit["feature_account"] == column, "selection_status"
        ].value_counts()

        for status in SELECTION_STATUSES:
            status_rows.append({
                "column": "selection_status",
                "account": column,
                "status": status,
                "count": int(counts.get(status, 0)),
            })

    save_csv_atomic(
        pd.DataFrame(status_rows),
        financial_report_dir / "status_distribution.csv",
        null_token,
    )

    save_csv_atomic(
        quality,
        financial_report_dir / "financial_quality.csv",
        null_token,
    )

    save_quality_report(
        quality,
        report_dir / "integration_quality.csv",
    )

    print("\n=== Integration Summary ===")
    print(f"Rows: {len(financials):,}")
    print(f"Columns: {len(financials.columns)}")

    print("\n=== Financial Data Status ===")
    print(financials["financial_data_status"].value_counts().to_string())

    print("\n=== Quality Report ===")
    print(quality.to_string(index=False))

    print("\nCSV Roundtrip Validation: PASS")
    print(f"Output: {output_path}")
    print(f"Reports: {financial_report_dir}")


def load_asof_inputs(config: dict) -> dict:
    """STEP 8 시점 검증 입력(통합·복원·보조 산출물) 로드 및 분류. API 호출 없음."""

    settings = config["eligibility"]
    sources = settings["sources"]
    null_token = settings["null_token"]
    interim = Path(config["paths"]["interim"])

    def read(path) -> pd.DataFrame:
        return pd.read_csv(ROOT / path if not Path(path).is_absolute() else path, dtype=str,
                           keep_default_na=False, na_values=[null_token, ""])

    contracts = read(interim / config["contracts"]["output"])
    corrections = read(interim / config["corrections"]["output"])
    financials = read(interim / config["financials"]["output"])

    rename_targets: set[str] = set()
    for path, column in sources["rename_mappings"]:
        rename_targets |= set(read(path)[column].dropna())

    buyer_class = classify_buyer_time(contracts, read(sources["buyer_identity"]),
                                      rename_targets)
    classified = classify_corrections(corrections, read(sources["receipt_quality"]))
    fin = FinancialAsOf(financials, read(sources["financial_links"]), read(sources["filings"]),
                        read(sources["resolution"]), read(sources["restored_versions"]))

    return {"contracts": contracts, "classified": classified, "buyer_class": buyer_class,
            "fin": fin}


def run_eligibility(config: dict) -> None:
    """STEP 8-5~8-7: 시점 검증 및 학습 적격성(기존·복원 데이터만 사용, API 호출 없음)."""

    settings = config["eligibility"]
    null_token = settings["null_token"]
    report_dir = Path(config["paths"]["reports"])
    out_dir = report_dir / settings["report_dir"]

    print("=== Temporal Validation & Eligibility ===")

    inputs = load_asof_inputs(config)
    contracts, classified = inputs["contracts"], inputs["classified"]
    buyer_class, fin = inputs["buyer_class"], inputs["fin"]

    result = evaluate(contracts, classified, buyer_class, fin, settings)
    summary = summarize(result)
    checks = quality_checks(result, contracts, fin, set(contracts["supplier_corp_code"]),
                            settings.get("split_pairs"))

    policy = pd.DataFrame([
        {"metric": "buyer_time_class", "status": k, "count": int(v)}
        for k, v in buyer_class.value_counts().items()
    ] + [
        {"metric": "correction_class", "status": k, "count": int(v)}
        for k, v in classified["correction_class"].value_counts().items()
    ] + [
        {"metric": "correction_linked", "status": str(k), "count": int(v)}
        for k, v in classified["is_linked"].value_counts().items()
    ] + [
        {"metric": "termination_mentions", "status": k, "count": int(v)}
        for k, v in classified.loc[classified["mentions_termination"], "correction_class"]
        .value_counts().items()
    ] + [
        {"metric": "termination_status", "status": k, "count": int(v)}
        for k, v in classified["termination_status"].value_counts().items()
    ] + [
        {"metric": "same_pair_status", "status": k, "count": int(v)}
        for k, v in result["correction_events"]["same_pair_status"].value_counts().items()
    ])

    outputs = {
        "contract_asof_selection.csv": result["contract_selection"],
        "contract_visibility.csv": result["contract_visibility"],
        "correction_asof_events.csv": result["correction_events"][[
            "rcept_no", "supplier_corp_code", "original_rcept_no",
            "previous_version_rcept_no", "public_date_confirmed", "base_year",
            "snapshot_date", "correction_class", "receipt_selection_status", "is_linked",
            "mentions_termination", "termination_status", "same_pair_status",
            "event_usage"]],
        "snapshot_eligibility.csv": result["snapshots"],
        "feature_availability.csv": result["feature_availability"],
        "financial_asof_selection.csv": result["x3_selection"],
        "target_eligibility.csv": result["targets"],
        "eligibility_summary.csv": summary,
        "eligibility_checks.csv": checks,
        "policy_review.csv": policy,
    }

    for name, frame in outputs.items():
        save_csv_atomic(frame, out_dir / name, null_token)

    failed = checks[checks["result"] == "FAIL"]
    quality = pd.DataFrame(
        [{"stage": "eligibility", "metric": row.check, "value": str(row.violations)}
         for row in checks.itertuples()]
        + [{"stage": "eligibility", "metric": "quality_checks",
            "value": "PASS" if failed.empty else "FAIL"}])
    save_quality_report(quality, report_dir / "integration_quality.csv")

    print(checks.to_string(index=False))
    print(summary[summary["section"] == "target"].pivot_table(
        index=["run", "base_year"], columns="metric", values="value", aggfunc="first")
        .to_string())
    print(f"Reports: {out_dir}")

    if not failed.empty:
        raise SystemExit("eligibility quality checks failed")


def run_features(config: dict) -> None:
    """STEP 9~12: X1~X10 계산 및 feature_snapshot.csv 생성(Target·학습 데이터 미생성)."""

    settings = config["eligibility"]
    feature_settings = config["features"]
    null_token = feature_settings["null_token"]
    report_dir = Path(config["paths"]["reports"])
    out_dir = report_dir / feature_settings["report_dir"]
    output_path = ROOT / feature_settings["output"]

    print("=== Feature Engineering (X1~X10) ===")

    inputs = load_asof_inputs(config)
    contracts, fin = inputs["contracts"], inputs["fin"]
    result = evaluate(contracts, inputs["classified"], inputs["buyer_class"], fin, settings)
    built = build_features(result, contracts)
    snapshot = built["snapshot"]

    save_csv_atomic(snapshot, output_path, null_token)
    reloaded = pd.read_csv(output_path, dtype=str, keep_default_na=False,
                           na_values=[null_token, ""])
    roundtrip = typed_snapshot(reloaded.assign(**{
        f: pd.to_numeric(reloaded[f]) for f in FEATURES},
        base_year=reloaded["base_year"].astype(int)))
    pd.testing.assert_frame_equal(snapshot, roundtrip)

    x3 = result["x3_selection"]
    x3_public = x3.set_index(["corp_code", "base_year"])["amount_public_date"]
    checks = pd.concat([
        feature_checks(snapshot, built["status"], contracts, result["correction_events"],
                       x3_public),
        quality_checks(result, contracts, fin, set(contracts["supplier_corp_code"]))
        .assign(check=lambda f: "asof_" + f["check"]),
        pd.DataFrame([{"check": "csv_roundtrip", "violations": 0, "result": "PASS",
                       "note": "typed reload equals in-memory snapshot"}]),
    ], ignore_index=True)

    statistics = feature_statistics(snapshot)
    provenance = built["status"][["corp_code", "base_year", "snapshot_date", "feature",
                                  "sources"]].dropna(subset=["sources"])

    save_csv_atomic(built["quality"], report_dir / feature_settings["quality_output"],
                    null_token)
    for name, frame in {
        "feature_status.csv": built["status"].drop(columns=["sources"]),
        "feature_provenance.csv": provenance,
        "feature_statistics.csv": statistics,
        "feature_checks.csv": checks,
        "snapshot_exclusions.csv": built["excluded"],
    }.items():
        save_csv_atomic(frame, out_dir / name, null_token)

    failed = checks[checks["result"] == "FAIL"]
    quality = pd.DataFrame(
        [{"stage": "features", "metric": row.check, "value": str(row.violations)}
         for row in checks.itertuples()]
        + [{"stage": "features", "metric": "snapshot_rows", "value": str(len(snapshot))},
           {"stage": "features", "metric": "quality_checks",
            "value": "PASS" if failed.empty else "FAIL"}])
    save_quality_report(quality, report_dir / "integration_quality.csv")

    print(f"Snapshot: {output_path} | rows {len(snapshot):,} x {len(snapshot.columns)}")
    print(snapshot.groupby("base_year").size().to_string())
    print(checks[checks["result"] == "FAIL"].to_string(index=False) if len(failed)
          else f"Checks: {len(checks)} PASS")
    print(f"Reports: {out_dir}")

    if not failed.empty:
        raise SystemExit("feature quality checks failed")


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--stage",
        required=True,
        choices=[
            "contracts",
            "corrections",
            "financials",
            "eligibility",
            "features",
        ],
    )

    args = parser.parse_args()

    config = resolve_config()

    if args.stage == "contracts":

        run_contracts(config)

    elif args.stage == "corrections":

        run_corrections(config)

    elif args.stage == "financials":

        run_financials(config)

    elif args.stage == "eligibility":

        run_eligibility(config)

    elif args.stage == "features":

        run_features(config)


if __name__ == "__main__":
    main()