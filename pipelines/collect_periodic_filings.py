"""사업보고서 공시목록(list.json) 수집 및 재무 접수번호 연결.

Pilot: 지정한 기업코드(최대 pilot_max_size개)만 조회한다.
Full: 전체 공급사 조회. 별도 승인 후 --confirm-full을 명시해야 실행된다.
유효 캐시가 있는 페이지는 API를 호출하지 않으므로 중단 후 재실행하면 이어서 수집한다.
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

import pandas as pd
import yaml
from dotenv import load_dotenv

from chainone.collection.company_collector import replace_with_retry, validate_corp_code
from chainone.collection.financial_collector import load_supplier_codes
from chainone.collection.opendart_client import (
    OpenDartClient,
    OpenDartFatalError,
    OpenDartLimitError,
)
from chainone.collection.periodic_filing_collector import (
    RESULT_COLUMNS,
    PeriodicFilingCollector,
)
from chainone.preprocessing.filing_link import (
    build_filing_table,
    link_financials,
    load_filing_rows,
    select_restoration_targets,
)

ROOT = Path(__file__).resolve().parents[1]
NULL = "__DART_NULL__"


def load_config() -> dict:

    with (ROOT / "config/financials.yaml").open(encoding="utf-8") as f:
        config = yaml.safe_load(f)

    for key, value in config["paths"].items():
        config["paths"][key] = str(ROOT / value)

    config["periodic_filings"]["raw_dir"] = str(ROOT / config["periodic_filings"]["raw_dir"])

    return config


def save_csv(frame: pd.DataFrame, path: Path) -> None:

    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(".tmp")
    frame.to_csv(temp_path, index=False, encoding="utf-8-sig", na_rep=NULL)
    replace_with_retry(temp_path, path)


def select_codes(args, config: dict, suppliers: list[str]) -> list[str]:

    if args.mode == "full":

        if not args.confirm_full:
            raise SystemExit("전체 수집은 별도 승인 후 --confirm-full을 지정해야 합니다.")

        return suppliers

    if not args.corp_codes:
        raise SystemExit("pilot 모드는 --corp-codes가 필요합니다.")

    codes = [validate_corp_code(code.strip()) for code in args.corp_codes.split(",")]
    limit = config["periodic_filings"]["pilot_max_size"]

    if len(set(codes)) != len(codes):
        raise SystemExit("중복 기업코드가 있습니다.")

    if len(codes) > limit:
        raise SystemExit(f"pilot 대상은 최대 {limit}개입니다.")

    unknown = sorted(set(codes) - set(suppliers))

    if unknown:
        raise SystemExit(f"공급사 목록에 없는 기업코드: {unknown}")

    return codes


def load_acc_mt(report_dir: Path) -> dict[str, str]:

    path = report_dir / "full_collection.csv"

    if not path.exists():
        return {}

    frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    valid = frame[frame["acc_mt_status"] == "VALID"]

    return dict(zip(valid["corp_code"], valid["acc_mt"], strict=True))


def main() -> None:

    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["pilot", "full"], default="pilot")
    parser.add_argument("--corp-codes", help="쉼표로 구분한 pilot 기업코드")
    parser.add_argument("--confirm-full", action="store_true")
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()

    load_dotenv(ROOT / ".env")
    config = load_config()
    settings = config["periodic_filings"]

    suppliers = load_supplier_codes(config["paths"]["supplier_source"])
    codes = select_codes(args, config, suppliers)

    report_dir = Path(config["paths"]["reports"]) / settings["report_dir"]
    results: list[dict] = []
    stopped = False
    started = time.perf_counter()

    print("=== OpenDART Periodic Filing Collection ===")
    print(f"Mode: {args.mode} | Targets: {len(codes)} | Suppliers: {len(suppliers)}")

    with OpenDartClient(config["opendart"]) as client:

        collector = PeriodicFilingCollector(client, settings["raw_dir"], settings)

        for index, corp_code in enumerate(codes, start=1):

            try:
                result = collector.collect(corp_code, refresh=args.refresh)
            except (OpenDartLimitError, OpenDartFatalError) as exc:
                print(f"Collection stopped: {exc}")
                stopped = True
                break

            results.append(result)
            save_csv(pd.DataFrame(results, columns=RESULT_COLUMNS),
                     report_dir / f"{args.mode}_collection.csv")

            print(
                f"[{index}/{len(codes)}] {corp_code} | {result['collection_status']} | "
                f"rows={result['rows_collected']} pages={result['total_page']} | "
                f"cache={result['pages_from_cache']} fetched={result['pages_fetched']}"
            )

        request_count = client.request_count

    frame = pd.DataFrame(results, columns=RESULT_COLUMNS)
    collected = set(frame.loc[frame["collection_status"].isin(["SUCCESS", "NO_DATA"]),
                              "corp_code"])

    filings = build_filing_table(load_filing_rows(settings["raw_dir"], sorted(collected)))
    save_csv(filings, report_dir / f"{args.mode}_filings.csv")

    financials = pd.read_csv(ROOT / "data/interim/integrated_financials.csv",
                             dtype=str, keep_default_na=False)
    financials = financials[financials["corp_code"].isin(codes)]
    acc_mt = load_acc_mt(Path(config["paths"]["reports"])
                         / config["company_collection"]["report_dir"])
    links = link_financials(financials, filings, collected, acc_mt)
    save_csv(links, report_dir / f"{args.mode}_financial_links.csv")

    rules = settings["restoration"]
    targets = select_restoration_targets(
        links, filings, rules["feature_base_years"], rules["feature_max_age"],
        [str(cutoff) for cutoff in rules["label_cutoffs"]],
    )
    save_csv(targets, report_dir / f"{args.mode}_restoration_targets.csv")

    fetched = int(frame["pages_fetched"].sum()) if len(frame) else 0

    print("\n=== Summary ===")
    print(f"Processed: {len(results)}/{len(codes)}")
    print(f"HTTP requests: {request_count}")
    print(f"Pages fetched: {fetched} | Pages from cache: "
          f"{int(frame['pages_from_cache'].sum()) if len(frame) else 0}")
    print(f"Retry requests: {request_count - fetched}")
    print(f"Elapsed seconds: {time.perf_counter() - started:.2f}")
    print(f"Status: {frame['collection_status'].value_counts().to_dict()}")
    print(f"Filings: {len(filings)} | amendments: {int(filings['is_amendment'].sum())}")
    print(f"Financial rows: {len(links)} | link: {links['link_status'].value_counts().to_dict()}")
    print(f"Public date: {links['public_date_status'].value_counts().to_dict()}")
    print(f"Fiscal month: {links['fiscal_month_reason'].value_counts().to_dict()}")
    print(f"Restoration uses: {len(targets)} | unique restore rcept_no: "
          f"{targets['restore_rcept_no'].nunique()}")
    print(f"Reports: {report_dir}")

    if stopped:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
