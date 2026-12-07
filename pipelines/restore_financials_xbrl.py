"""과거 재무제표 버전 복원(fnlttXbrl) 실행.

Pilot: 지정한 접수번호(최대 pilot_max_size개)만 조회한다.
Full: 복원 대상 전체. 별도 승인 후 --confirm-full을 명시해야 실행된다.
유효 캐시가 있는 접수번호는 API를 호출하지 않는다. 통합 CSV는 변경하지 않는다.
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

import pandas as pd
import yaml
from dotenv import load_dotenv

from chainone.collection.company_collector import replace_with_retry
from chainone.collection.opendart_client import (
    OpenDartClient,
    OpenDartFatalError,
    OpenDartLimitError,
)
from chainone.collection.xbrl_collector import (
    RESULT_COLUMNS,
    XbrlCollector,
    validate_rcept_no,
)
from chainone.preprocessing.xbrl_restoration import (
    build_restoration,
    build_versions,
    resolve_targets,
)

ROOT = Path(__file__).resolve().parents[1]
NULL = "__DART_NULL__"


def load_config() -> dict:

    with (ROOT / "config/financials.yaml").open(encoding="utf-8") as f:
        config = yaml.safe_load(f)

    for key, value in config["paths"].items():
        config["paths"][key] = str(ROOT / value)

    config["xbrl_restoration"]["raw_dir"] = str(ROOT / config["xbrl_restoration"]["raw_dir"])

    return config


def save_csv(frame: pd.DataFrame, path: Path) -> None:

    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(".tmp")
    frame.to_csv(temp_path, index=False, encoding="utf-8-sig", na_rep=NULL)
    replace_with_retry(temp_path, path)


def load_targets(reports: Path) -> pd.DataFrame:
    """STEP 8-3 복원 대상(기준일별 사용처)."""

    return pd.read_csv(reports / "periodic_filings" / "full_restoration_targets.csv",
                       dtype=str, keep_default_na=False, na_values=[NULL])


def select_rcept_nos(args, config: dict, candidates: list[str]) -> list[str]:

    if args.mode == "full":

        if not args.confirm_full:
            raise SystemExit("전체 수집은 별도 승인 후 --confirm-full을 지정해야 합니다.")

        return candidates

    if not args.rcept_nos:
        raise SystemExit("pilot 모드는 --rcept-nos가 필요합니다.")

    codes = [validate_rcept_no(code.strip()) for code in args.rcept_nos.split(",")]
    limit = config["xbrl_restoration"]["pilot_max_size"]

    if len(set(codes)) != len(codes):
        raise SystemExit("중복 접수번호가 있습니다.")

    if len(codes) > limit:
        raise SystemExit(f"pilot 대상은 최대 {limit}개입니다.")

    return codes


def main() -> None:

    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["pilot", "full"], default="pilot")
    parser.add_argument("--rcept-nos", help="쉼표로 구분한 pilot 접수번호")
    parser.add_argument("--confirm-full", action="store_true")
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()

    load_dotenv(ROOT / ".env")
    config = load_config()
    settings = config["xbrl_restoration"]
    reports = Path(config["paths"]["reports"])

    targets = load_targets(reports)
    in_scope = targets[(targets["fiscal_month_status"] == "VERIFIED")
                       & (targets["report_fiscal_month"] == "12")]
    candidates = sorted(in_scope["restore_rcept_no"].dropna().unique())
    codes = select_rcept_nos(args, config, candidates)

    report_dir = reports / settings["report_dir"]
    results: list[dict] = []
    stopped = False
    started = time.perf_counter()

    print("=== OpenDART XBRL Restoration ===")
    print(f"Mode: {args.mode} | Targets: {len(codes)} | In-scope candidates: {len(candidates)}")

    with OpenDartClient(config["opendart"]) as client:

        collector = XbrlCollector(client, settings["raw_dir"], settings["reprt_code"])
        filings = pd.read_csv(reports / "periodic_filings" / "full_filings.csv", dtype=str,
                              keep_default_na=False, na_values=[NULL])
        financials = pd.read_csv(ROOT / "data/interim/integrated_financials.csv", dtype=str,
                                 keep_default_na=False, na_values=[NULL])

        def cached_status() -> dict[str, str]:
            status = {}
            for path in Path(settings["raw_dir"]).glob(f"*_{settings['reprt_code']}.json"):
                meta = collector.load_cache(path.name[:14])
                if meta is not None:
                    status[path.name[:14]] = collector.result(path.name[:14], meta,
                                                              True)["collection_status"]
            return status

        # pilot: 지정 접수번호 1회. full: 판정에 필요한 버전만 라운드별 수집(최대 5회).
        rounds = [codes] if args.mode == "pilot" else []
        resolution = None

        for round_no in range(1 if args.mode == "pilot" else 5):

            if args.mode == "full":
                resolution = resolve_targets(in_scope, filings, financials, ROOT,
                                             cached_status())
                pending = resolution[resolution["resolution_status"] == "PENDING"]
                batch = sorted(set(pending["resolution_reason"]))
                if not batch:
                    break
                rounds.append(batch)

            batch = rounds[round_no]
            print(f"Round {round_no + 1}: {len(batch)} requests")

            for index, rcept_no in enumerate(batch, start=1):
                try:
                    result = collector.collect(rcept_no, refresh=args.refresh)
                except (OpenDartLimitError, OpenDartFatalError) as exc:
                    print(f"Collection stopped: {exc}")
                    stopped = True
                    break

                results.append(result)
                if not result["from_cache"] or index % 50 == 0:
                    print(f"  [{index}/{len(batch)}] {rcept_no} | {result['collection_status']}")

            if stopped:
                break

        request_count = client.request_count
        status = cached_status()

    frame = pd.DataFrame(results, columns=RESULT_COLUMNS)
    save_csv(frame, report_dir / f"{args.mode}_collection.csv")

    success = sorted(code for code, value in status.items() if value == "SUCCESS")
    restored = build_restoration(
        codes=success if args.mode == "full" else
        [row["rcept_no"] for row in results if row["collection_status"] == "SUCCESS"],
        targets=targets,
        root=ROOT,
        xbrl_dir=Path(settings["raw_dir"]),
        reprt_code=settings["reprt_code"],
    )
    save_csv(restored, report_dir / f"{args.mode}_restored_accounts.csv")

    if args.mode == "full":
        resolution = resolve_targets(in_scope, filings, financials, ROOT, status)
        save_csv(resolution, report_dir / "full_asof_resolution.csv")
        save_csv(build_versions(restored, Path(settings["raw_dir"]), settings["reprt_code"]),
                 ROOT / settings["versions_path"])
        print(f"Resolution: {resolution['resolution_status'].value_counts().to_dict()}")

    fetched = int((~frame["from_cache"].astype(bool)).sum()) if len(frame) else 0

    print("\n=== Summary ===")
    print(f"Processed: {len(results)}/{len(codes)}")
    print(f"HTTP requests: {request_count} | Fetched: {fetched} | "
          f"Retry requests: {request_count - fetched}")
    print(f"Elapsed seconds: {time.perf_counter() - started:.2f}")
    print(f"Status: {frame['collection_status'].value_counts().to_dict()}")

    if len(restored):
        print(f"Account status: {restored['account_status'].value_counts().to_dict()}")

    print(f"Reports: {report_dir}")

    if stopped:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
