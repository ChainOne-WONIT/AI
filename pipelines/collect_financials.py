from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

import pandas as pd
import yaml
from dotenv import load_dotenv

from chainone.collection.financial_audit import (
    ACCOUNT_RULES,
    audit_financial_files,
)
from chainone.collection.financial_collector import (
    FinancialCollector,
    load_supplier_codes,
)
from chainone.collection.opendart_client import (
    OpenDartClient,
    OpenDartError,
    OpenDartFatalError,
    OpenDartLimitError,
)

ROOT = Path(__file__).resolve().parents[1]


def load_config() -> dict:

    path = ROOT / "config/financials.yaml"

    with path.open(
        encoding="utf-8"
    ) as f:
        config = yaml.safe_load(f)

    for key, value in config["paths"].items():
        config["paths"][key] = str(ROOT / value)

    return config


def save_report(
    results: list[dict],
    path: Path,
):

    df = pd.DataFrame(results)

    for column in [
        "receipt_numbers",
        "attempted_fs_div",
    ]:

        if column in df.columns:
            df[column] = df[column].apply(
                lambda value: json.dumps(
                    value,
                    ensure_ascii=False,
                )
            )

    df.to_csv(
        path,
        index=False,
        encoding="utf-8-sig",
    )


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--mode",
        choices=["smoke", "pilot", "full"],
        default="smoke",
    )

    parser.add_argument(
        "--refresh",
        action="store_true",
    )

    args = parser.parse_args()

    load_dotenv(ROOT / ".env")

    config = load_config()
    collection = config["collection"]

    codes = load_supplier_codes(
        config["paths"]["supplier_source"]
    )

    total_company_count = len(codes)

    rng = random.Random(
        collection["random_seed"]
    )

    rng.shuffle(codes)

    years = list(range(
        collection["start_year"],
        collection["end_year"] + 1,
    ))

    if args.mode == "smoke":
        codes = codes[
            :collection["smoke_test_size"]
        ]

        years = [collection["end_year"]]

    elif args.mode == "pilot":
        codes = codes[
            :collection["pilot_size"]
        ]

    report_dir = Path(
        config["paths"]["reports"]
    ) / "financial_collection"

    report_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    report_path = (
        report_dir
        / f"{args.mode}_collection.csv"
    )

    results = []

    total = len(codes) * len(years)

    print("=== OpenDART Financial Collection ===")
    print(f"Mode: {args.mode}")
    print(f"Total suppliers: {total_company_count}")
    print(f"Selected suppliers: {len(codes)}")
    print(f"Years: {years}")
    print(f"Collection targets: {total}")

    stopped = False

    with OpenDartClient(
        config["opendart"]
    ) as client:

        collector = FinancialCollector(
            client,
            config,
        )

        for corp_code in codes:

            for year in years:

                try:
                    result = collector.collect_company_year(
                        corp_code,
                        year,
                        refresh=args.refresh,
                    )

                except (
                    OpenDartLimitError,
                    OpenDartFatalError,
                ) as exc:

                    print(f"Collection stopped: {exc}")
                    stopped = True
                    break

                except OpenDartError as exc:

                    result = {
                        "corp_code": corp_code,
                        "bsns_year": year,
                        "fs_div": None,
                        "status": "ERROR",
                        "account_count": 0,
                        "receipt_numbers": [],
                        "attempted_fs_div": [],
                        "error": str(exc),
                    }

                results.append(result)

                # 중단되더라도 지금까지의 결과 보존
                if len(results) % 20 == 0:
                    save_report(
                        results,
                        report_path,
                    )

                print(
                    f"[{len(results)}/{total}] "
                    f"{corp_code} | {year} | "
                    f"{result['status']} | "
                    f"{result['fs_div']}"
                )

            if stopped:
                break

    save_report(
        results,
        report_path,
    )

    if not results:
        print("수집 결과가 없습니다.")
        raise SystemExit(1)

    audit = audit_financial_files(
        collection_results=results,
        raw_dir=config["paths"]["raw_financials"],
        reprt_code=collection["reprt_code"],
    )

    audit.to_csv(
        report_dir / f"{args.mode}_account_audit.csv",
        index=False,
        encoding="utf-8-sig",
    )

    print("\n=== Collection Summary ===")

    print(
        audit["collection_status"].value_counts()
    )

    success = audit[
        audit["collection_status"] == "SUCCESS"
    ]

    summary = []

    print("\n=== Account Candidate Coverage ===")

    for column in ACCOUNT_RULES:

        found = int(
            (success[column] == "FOUND").sum()
        )

        success_coverage = (
            found / len(success)
            if len(success) else 0.0
        )

        overall_coverage = (
            found / total
            if total else 0.0
        )

        summary.append({
            "account": column,
            "found_count": found,
            "successful_statements": len(success),
            "requested_company_years": total,
            "coverage_among_success": success_coverage,
            "coverage_among_requested": overall_coverage,
        })

        print(
            f"{column}: "
            f"{found}/{len(success)} "
            f"({success_coverage:.2%})"
        )

    pd.DataFrame(summary).to_csv(
        report_dir / f"{args.mode}_coverage.csv",
        index=False,
        encoding="utf-8-sig",
    )

    print(f"\nReports: {report_dir}")
    print(f"Processed: {len(results)}/{total}")

    if stopped:
        raise SystemExit(1)


if __name__ == "__main__":
    main()