"""기업개황(company.json) 수집 실행.

Pilot: 지정한 기업코드(최대 pilot_max_size개)만 조회한다.
Full: 전체 공급사 조회. 별도 승인 후 --confirm-full을 명시해야 실행된다.
유효 캐시가 있는 기업은 API를 호출하지 않으므로 중단 후 재실행하면 이어서 수집한다.
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

import pandas as pd
import yaml
from dotenv import load_dotenv

from chainone.collection.company_collector import (
    RESULT_COLUMNS,
    CompanyCollector,
    replace_with_retry,
    validate_corp_code,
)
from chainone.collection.financial_collector import load_supplier_codes
from chainone.collection.opendart_client import (
    OpenDartClient,
    OpenDartFatalError,
    OpenDartLimitError,
)

ROOT = Path(__file__).resolve().parents[1]


def load_config() -> dict:

    with (ROOT / "config/financials.yaml").open(encoding="utf-8") as f:
        config = yaml.safe_load(f)

    for key, value in config["paths"].items():
        config["paths"][key] = str(ROOT / value)

    return config


def save_results(results: list[dict], path: Path) -> None:

    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(".tmp")

    pd.DataFrame(results, columns=RESULT_COLUMNS).to_csv(
        temp_path, index=False, encoding="utf-8-sig", na_rep="__DART_NULL__"
    )
    replace_with_retry(temp_path, path)


def select_codes(args, config: dict, suppliers: list[str]) -> list[str]:

    if args.mode == "full":

        if not args.confirm_full:
            raise SystemExit("전체 수집은 별도 승인 후 --confirm-full을 지정해야 합니다.")

        return suppliers

    if not args.corp_codes:
        raise SystemExit("pilot 모드는 --corp-codes가 필요합니다.")

    codes = [validate_corp_code(code.strip()) for code in args.corp_codes.split(",")]
    limit = config["company_collection"]["pilot_max_size"]

    if len(set(codes)) != len(codes):
        raise SystemExit("중복 기업코드가 있습니다.")

    if len(codes) > limit:
        raise SystemExit(f"pilot 대상은 최대 {limit}개입니다.")

    unknown = sorted(set(codes) - set(suppliers))

    if unknown:
        raise SystemExit(f"공급사 목록에 없는 기업코드: {unknown}")

    return codes


def main() -> None:

    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["pilot", "full"], default="pilot")
    parser.add_argument("--corp-codes", help="쉼표로 구분한 pilot 기업코드")
    parser.add_argument("--confirm-full", action="store_true")
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()

    load_dotenv(ROOT / ".env")
    config = load_config()

    suppliers = load_supplier_codes(config["paths"]["supplier_source"])
    codes = select_codes(args, config, suppliers)

    report_path = (
        Path(config["paths"]["reports"])
        / config["company_collection"]["report_dir"]
        / f"{args.mode}_collection.csv"
    )

    results: list[dict] = []
    stopped = False
    started = time.perf_counter()

    print("=== OpenDART Company Collection ===")
    print(f"Mode: {args.mode} | Targets: {len(codes)} | Suppliers: {len(suppliers)}")

    with OpenDartClient(config["opendart"]) as client:

        collector = CompanyCollector(client, config["paths"]["raw_company"])

        for index, corp_code in enumerate(codes, start=1):

            try:
                result = collector.collect(corp_code, refresh=args.refresh)
            except (OpenDartLimitError, OpenDartFatalError) as exc:
                print(f"Collection stopped: {exc}")
                stopped = True
                break

            results.append(result)
            save_results(results, report_path)

            print(
                f"[{index}/{len(codes)}] {corp_code} | {result['collection_status']} | "
                f"acc_mt={result['acc_mt_raw']} ({result['acc_mt_status']}) | "
                f"cache={result['from_cache']}"
            )

        request_count = client.request_count

    elapsed = time.perf_counter() - started
    frame = pd.DataFrame(results, columns=RESULT_COLUMNS)

    print("\n=== Summary ===")
    print(f"Processed: {len(results)}/{len(codes)}")
    print(f"HTTP requests: {request_count}")
    print(f"Cache hits: {int(frame['from_cache'].sum()) if len(frame) else 0}")
    fetched = int((~frame["from_cache"].astype(bool)).sum()) if len(frame) else 0
    print(f"Fetched (non-cache) companies: {fetched}")
    print(f"Retry requests: {request_count - fetched}")
    print(f"Elapsed seconds: {elapsed:.2f}")
    print(f"Status: {frame['collection_status'].value_counts().to_dict()}")
    print(f"acc_mt status: {frame['acc_mt_status'].value_counts().to_dict()}")
    print(f"acc_mt: {frame['acc_mt'].value_counts(dropna=False).to_dict()}")
    print(f"Report: {report_path}")

    if stopped:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
