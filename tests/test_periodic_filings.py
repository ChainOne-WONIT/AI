import importlib.util
import json
from argparse import Namespace
from pathlib import Path

import httpx
import pandas as pd
import pytest

from chainone.collection.opendart_client import (
    OpenDartClient,
    OpenDartFatalError,
    OpenDartLimitError,
)
from chainone.collection.periodic_filing_collector import PeriodicFilingCollector
from chainone.preprocessing.filing_link import (
    build_filing_table,
    link_financials,
    load_filing_rows,
    parse_report_name,
    select_restoration_targets,
)

KEY = "test-secret-key-0000"
CORP = "00126380"

QUERY = {
    "bgn_de": "20190101",
    "end_de": "20261207",
    "pblntf_ty": "A",
    "pblntf_detail_ty": "A001",
    "last_reprt_at": "N",
    "page_count": 2,
}


@pytest.fixture
def api_config(monkeypatch):

    monkeypatch.setenv("OPENDART_API_KEY", KEY)

    return {
        "base_url": "https://example.com/api",
        "endpoint": "fnlttSinglAcntAll.json",
        "endpoints": {"company": "company.json", "list": "list.json"},
        "api_key_env": "OPENDART_API_KEY",
        "timeout": 10,
        "max_retries": 1,
        "retry_delay": 0,
        "request_interval": 0,
    }


def filing(rcept_no, report_nm, rm=""):
    return {"corp_code": CORP, "corp_name": "테스트", "rcept_no": rcept_no,
            "rcept_dt": rcept_no[:8], "report_nm": report_nm, "rm": rm, "flr_nm": "테스트"}


ROWS = [
    filing("20200320000001", "사업보고서 (2019.12)", "정"),
    filing("20200601000002", "[기재정정]사업보고서 (2019.12)"),
    filing("20210319000003", "사업보고서 (2020.12)"),
]


def paged(rows, page_count=2, total=None):
    """rows를 page_count 단위로 나눠 응답하는 responder."""

    def responder(request):
        page_no = int(request.url.params["page_no"])
        total_count = len(rows) if total is None else total
        total_page = max(1, -(-total_count // page_count))
        chunk = rows[(page_no - 1) * page_count: page_no * page_count]
        return httpx.Response(200, json={
            "status": "000", "message": "정상", "page_no": page_no,
            "page_count": page_count, "total_count": total_count,
            "total_page": total_page, "list": chunk,
        })

    return responder


class Recorder:

    def __init__(self, responder):
        self.requests = []
        self.responder = responder

    def __call__(self, request):
        self.requests.append(request)
        return self.responder(request)


def make(api_config, tmp_path, responder):

    recorder = Recorder(responder)
    client = OpenDartClient(api_config, transport=httpx.MockTransport(recorder))

    return client, PeriodicFilingCollector(client, tmp_path / "filings", QUERY), recorder


# ---------------------------------------------------------------------------
# collector
# ---------------------------------------------------------------------------

def test_paged_collection_params_and_storage(api_config, tmp_path):

    client, collector, recorder = make(api_config, tmp_path, paged(ROWS))

    with client:
        result = collector.collect(CORP)

    assert result["collection_status"] == "SUCCESS"
    assert (result["total_count"], result["total_page"], result["rows_collected"]) == (3, 2, 3)
    assert result["pages_fetched"] == 2 and result["pages_from_cache"] == 0

    params = recorder.requests[0].url.params
    assert recorder.requests[0].url.path.endswith("/list.json")
    assert params["corp_code"] == CORP
    assert params["last_reprt_at"] == "N"
    assert params["pblntf_ty"] == "A" and params["pblntf_detail_ty"] == "A001"
    assert [r.url.params["page_no"] for r in recorder.requests] == ["1", "2"]

    for path in (tmp_path / "filings" / CORP).glob("page_*.json"):
        text = path.read_text(encoding="utf-8")
        assert KEY not in text
        assert "crtfc_key" not in text
        assert json.loads(text)["request"]["endpoint"] == "list.json"


def test_cache_reuse_and_resume(api_config, tmp_path):

    client, collector, recorder = make(api_config, tmp_path, paged(ROWS))

    with client:
        collector.collect(CORP)
        (tmp_path / "filings" / CORP / "page_002.json").unlink()
        result = collector.collect(CORP)

    assert len(recorder.requests) == 3  # 1차 2페이지 + 누락 페이지 1회
    assert result["pages_from_cache"] == 1 and result["pages_fetched"] == 1
    assert result["collection_status"] == "SUCCESS"


def test_cache_with_different_query_refetched(api_config, tmp_path):

    client, collector, recorder = make(api_config, tmp_path, paged(ROWS))

    with client:
        collector.collect(CORP)
        collector.query = {**QUERY, "end_de": "20251231"}
        collector.collect(CORP)

    assert len(recorder.requests) == 4


def test_refresh_archives_previous(api_config, tmp_path):

    client, collector, _ = make(api_config, tmp_path, paged(ROWS))

    with client:
        collector.collect(CORP)
        collector.collect(CORP, refresh=True)

    assert len(list((tmp_path / "filings" / CORP / "history").glob("*.json"))) == 2


def test_no_data_013(api_config, tmp_path):

    responder = lambda request: httpx.Response(  # noqa: E731
        200, json={"status": "013", "message": "조회된 데이타가 없습니다."})
    client, collector, recorder = make(api_config, tmp_path, responder)

    with client:
        first = collector.collect(CORP)
        second = collector.collect(CORP)

    assert first["collection_status"] == "NO_DATA" and first["rows_collected"] == 0
    assert second["pages_from_cache"] == 1
    assert len(recorder.requests) == 1


def test_count_mismatch_is_inconsistent(api_config, tmp_path):

    client, collector, _ = make(api_config, tmp_path, paged(ROWS, total=4))

    with client:
        result = collector.collect(CORP)

    assert result["collection_status"] == "INCONSISTENT"
    assert "total_count" in result["error"]


def test_limit_and_fatal_raise(api_config, tmp_path):

    for status, error in (("020", OpenDartLimitError), ("010", OpenDartFatalError)):
        responder = lambda request, s=status: httpx.Response(  # noqa: E731
            200, json={"status": s, "message": "x"})
        client, collector, _ = make(api_config, tmp_path, responder)

        with client, pytest.raises(error):
            collector.collect(CORP)


def test_server_error_gives_error_result(api_config, tmp_path):

    client, collector, recorder = make(api_config, tmp_path,
                                       lambda request: httpx.Response(500))

    with client:
        result = collector.collect(CORP)

    assert result["collection_status"] == "ERROR"
    assert not (tmp_path / "filings" / CORP / "page_001.json").exists()


@pytest.mark.parametrize(
    "kwargs",
    [
        {"corp_code": "123"},
        {"bgn_de": "2019-01-01"},
        {"last_reprt_at": "X"},
        {"page_count": 101},
        {"page_no": 0},
    ],
)
def test_disclosure_list_argument_validation(api_config, kwargs):

    base = {"corp_code": CORP, "bgn_de": "20190101", "end_de": "20261207",
            "pblntf_ty": "A", "pblntf_detail_ty": "A001"}

    with OpenDartClient(api_config, transport=httpx.MockTransport(paged(ROWS))) as client:
        with pytest.raises(ValueError):
            client.get_disclosure_list(**{**base, **kwargs})


# ---------------------------------------------------------------------------
# parser / linker
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "name, amendment, period, tags",
    [
        ("사업보고서 (2023.12)", False, "2023.12", []),
        ("[기재정정]사업보고서 (2022.03)", True, "2022.03", ["기재정정"]),
        ("[첨부추가]사업보고서 (2021.06)", False, "2021.06", ["첨부추가"]),
        ("[기재정정][첨부정정]사업보고서 (2020.12)", True, "2020.12", ["기재정정", "첨부정정"]),
        ("사업보고서", False, None, []),
        ("사업보고서 (2020.13)", False, None, []),
    ],
)
def test_parse_report_name(name, amendment, period, tags):

    parsed = parse_report_name(name)

    assert parsed["is_amendment"] is amendment
    assert parsed["period_ym"] == period
    assert parsed["report_tags"] == tags


def test_build_filing_table_versions():

    table = build_filing_table(ROWS).set_index("rcept_no")

    first, amended = table.loc["20200320000001"], table.loc["20200601000002"]

    assert first["original_rcept_no"] == amended["original_rcept_no"] == "20200320000001"
    assert first["latest_rcept_no"] == "20200601000002"
    assert first["original_rcept_dt"] == "20200320"
    assert amended["latest_rcept_dt"] == "20200601"
    assert (first["version_seq"], amended["version_seq"], first["version_count"]) == (1, 2, 2)
    assert table.loc["20210319000003", "version_count"] == 1


def test_withdrawn_filing_excluded_from_versions():

    rows = ROWS + [filing("20200701000009", "[기재정정]사업보고서 (2019.12)", "철")]
    table = build_filing_table(rows).set_index("rcept_no")

    assert table.loc["20200701000009", "is_withdrawn"]
    assert table.loc["20200320000001", "latest_rcept_no"] == "20200601000002"


def test_link_financials():

    filings = build_filing_table(ROWS)
    financials = pd.DataFrame([
        {"corp_code": CORP, "corp_name": "테스트", "bsns_year": "2019",
         "rcept_no": "20200601000002"},
        {"corp_code": CORP, "corp_name": "테스트", "bsns_year": "2020",
         "rcept_no": "20210319000003"},
        {"corp_code": CORP, "corp_name": "테스트", "bsns_year": "2021",
         "rcept_no": "20220318000004"},
        {"corp_code": "00000009", "corp_name": "기타", "bsns_year": "2021",
         "rcept_no": "20220318000005"},
    ])

    links = link_financials(financials, filings, {CORP}, {CORP: "03"}).set_index("rcept_no")

    amended = links.loc["20200601000002"]
    assert amended["link_status"] == "MATCHED"
    assert amended["financial_first_public_date"] == "20200320"
    assert amended["rcept_dt"] == "20200601"
    assert amended["version_differs_from_original"]
    assert amended["financial_public_date"] == "20200601"
    assert amended["public_date_status"] == "VERIFIED"
    assert amended["is_latest_version"]
    assert amended["rcept_dt_matches_rcept_no"]
    assert amended["period_year_minus_bsns_year"] == 0
    assert amended["fiscal_month_status"] == "VERIFIED"
    assert amended["report_fiscal_month"] == 12
    assert amended["fiscal_month_check"] == "DIFFERS_FROM_CURRENT"  # 현재 03은 소급하지 않음

    assert not links.loc["20210319000003", "version_differs_from_original"]
    assert links.loc["20220318000004", "public_date_status"] == "UNVERIFIED"
    assert links.loc["20220318000004", "fiscal_month_status"] == "UNVERIFIED"
    assert links.loc["20220318000004", "link_status"] == "NOT_IN_LIST"
    assert links.loc["20220318000005", "link_status"] == "CORP_NOT_COLLECTED"
    assert links.loc["20220318000005", "fiscal_month_check"] == "NOT_AVAILABLE"


def test_load_filing_rows_skips_history_and_no_data(api_config, tmp_path):

    client, collector, _ = make(api_config, tmp_path, paged(ROWS))

    with client:
        collector.collect(CORP)
        collector.collect(CORP, refresh=True)

    rows = load_filing_rows(tmp_path / "filings", [CORP])

    assert sorted(row["rcept_no"] for row in rows) == sorted(r["rcept_no"] for r in ROWS)


# ---------------------------------------------------------------------------
# CLI guards
# ---------------------------------------------------------------------------

def load_cli():

    path = Path(__file__).resolve().parents[1] / "pipelines" / "collect_periodic_filings.py"
    spec = importlib.util.spec_from_file_location("collect_periodic_filings", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    return module


CLI_CONFIG = {"periodic_filings": {"pilot_max_size": 3}}
SUPPLIERS = ["00000001", "00000002", "00000003", "00000004"]


@pytest.mark.parametrize(
    "args, message",
    [
        (Namespace(mode="full", corp_codes=None, confirm_full=False), "confirm-full"),
        (Namespace(mode="pilot", corp_codes=None, confirm_full=False), "corp-codes"),
        (Namespace(mode="pilot", corp_codes="00000001,00000001", confirm_full=False), "중복"),
        (Namespace(mode="pilot", corp_codes=",".join(SUPPLIERS), confirm_full=False), "최대"),
        (Namespace(mode="pilot", corp_codes="00000009", confirm_full=False), "공급사"),
    ],
)
def test_cli_guards(args, message):

    with pytest.raises(SystemExit, match=message):
        load_cli().select_codes(args, CLI_CONFIG, SUPPLIERS)


def test_report_kind_separates_version_groups():

    rows = [
        filing("20220914000075", "사업보고서 (2022.06)"),
        filing("20220816000001", "반기보고서 (2022.06)"),
        filing("20220301000001", "사업보고서제출기한연장신고서"),
    ]
    table = build_filing_table(rows).set_index("rcept_no")

    assert table.loc["20220914000075", "report_kind"] == "ANNUAL"
    assert table.loc["20220816000001", "report_kind"] == "HALF"
    assert table.loc["20220301000001", "report_kind"] == "OTHER"
    assert table.loc["20220914000075", "version_count"] == 1
    assert table.loc["20220914000075", "original_rcept_no"] == "20220914000075"


def fin(bsns_year, rcept_no):
    return {"corp_code": CORP, "corp_name": "테스트", "bsns_year": bsns_year, "rcept_no": rcept_no}


def test_fiscal_month_change_is_unverified():

    rows = [
        filing("20200927000001", "사업보고서 (2020.06)"),
        filing("20210927000001", "사업보고서 (2021.06)"),
        filing("20220927000001", "사업보고서 (2022.06)"),
        filing("20230321000001", "사업보고서 (2022.12)"),
        filing("20240321000001", "사업보고서 (2023.12)"),
    ]
    financials = pd.DataFrame([fin("2021", "20210927000001"), fin("2022", "20230321000001"),
                               fin("2023", "20240321000001"), fin("2020", "20200927000001")])

    links = link_financials(financials, build_filing_table(rows), {CORP}, {CORP: "12"})
    links = links.set_index("bsns_year")

    assert links.loc["2021", "fiscal_month_reason"] == "REPORT_PERIOD"
    assert links.loc["2021", "report_fiscal_month"] == 6
    assert links.loc["2022", "fiscal_month_reason"] == "MULTIPLE_ANNUAL_PERIODS_IN_YEAR"
    assert links.loc["2023", "fiscal_month_reason"] == "REPORT_PERIOD"
    assert links.loc["2023", "fiscal_period_months"] == 12
    assert pd.isna(links.loc["2020", "fiscal_period_months"])  # 이전 보고 기간 미수집
    assert links.loc["2020", "fiscal_month_status"] == "VERIFIED"


def test_period_year_mismatch_is_unverified():

    rows = [filing("20200320000001", "사업보고서 (2019.12)")]
    links = link_financials(pd.DataFrame([fin("2020", "20200320000001")]),
                            build_filing_table(rows), {CORP}, {})

    assert links.loc[0, "fiscal_month_reason"] == "PERIOD_YEAR_MISMATCH"
    assert pd.isna(links.loc[0, "report_fiscal_month"])


def test_select_restoration_targets():

    rows = [
        filing("20200320000001", "사업보고서 (2019.12)"),
        filing("20200601000002", "[기재정정]사업보고서 (2019.12)"),
        filing("20250310000003", "[기재정정]사업보고서 (2019.12)"),
        filing("20210319000004", "사업보고서 (2020.12)"),
        filing("20230320000005", "사업보고서 (2021.12)"),
    ]
    filings = build_filing_table(rows)
    financials = pd.DataFrame([fin("2019", "20250310000003"), fin("2020", "20210319000004"),
                               fin("2021", "20230320000005")])
    links = link_financials(financials, filings, {CORP}, {})

    targets = select_restoration_targets(links, filings, [2020, 2021, 2022], 2,
                                         ["20221231", "20261206"])

    feature = targets[targets["usage_role"] == "FEATURE_SNAPSHOT"]
    assert list(feature["as_of_date"]) == ["20201231"]  # 2021·2022 스냅샷은 2020년 재무 사용
    assert feature.iloc[0]["restore_rcept_no"] == "20200601000002"

    label = targets[targets["usage_role"] == "TARGET_LABEL_CUTOFF"]
    assert list(label["as_of_date"]) == ["20221231"]  # 2026 cutoff에는 보유 버전이 공개됨
    assert label.iloc[0]["base_year"] == 2018
    assert set(targets["prior_version_status"]) == {"AVAILABLE"}
    # 2021년 재무는 2022 cutoff 이후 최초 공개 → 사용 대상 아님
    assert "2021" not in set(targets["bsns_year"])


def test_newer_version_by_as_of_is_target():

    rows = [
        filing("20220320000001", "사업보고서 (2021.12)"),
        filing("20240601000002", "[기재정정]사업보고서 (2021.12)"),
    ]
    filings = build_filing_table(rows)
    links = link_financials(pd.DataFrame([fin("2021", "20220320000001")]), filings, {CORP}, {})

    targets = select_restoration_targets(links, filings, [2021], 2, ["20221231", "20241231"])

    assert list(targets["as_of_date"]) == ["20241231"]
    assert targets.iloc[0]["restoration_reason"] == "NEWER_VERSION_BY_AS_OF"
    assert targets.iloc[0]["restore_rcept_no"] == "20240601000002"
