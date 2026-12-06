from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from chainone.preprocessing.contract_integration import (
    integrate_contracts,
    validate_integrated_contracts,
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

    if report_path.exists():

        previous = pd.read_csv(
            report_path,
            dtype="string",
        )

        previous = previous.loc[
            previous["stage"] != "contracts"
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


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--stage",
        required=True,
        choices=["contracts"],
    )

    args = parser.parse_args()

    config = resolve_config()

    if args.stage == "contracts":
        run_contracts(config)


if __name__ == "__main__":
    main()