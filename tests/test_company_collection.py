import importlib.util
import json
from argparse import Namespace
from pathlib import Path

import httpx
import pytest

from chainone.collection.company_collector import (
    CompanyCollector,
    replace_with_retry,
    validate_acc_mt,
)
from chainone.collection.opendart_client import (
    OpenDartClient,
    OpenDartFatalError,
    OpenDartLimitError,
)

KEY = "test-secret-key-0000"
CORP = "00126380"


@pytest.fixture
def api_config(monkeypatch):

    monkeypatch.setenv("OPENDART_API_KEY", KEY)

    return {
        "base_url": "https://example.com/api",
        "endpoint": "fnlttSinglAcntAll.json",
        "endpoints": {"company": "company.json"},
        "api_key_env": "OPENDART_API_KEY",
        "timeout": 10,
        "max_retries": 1,
        "retry_delay": 0,
        "request_interval": 0,
    }


def company_response(corp_code=CORP, **fields):

    body = {
        "status": "000",
        "message": "정상",
        "corp_code": corp_code,
        "corp_name": "테스트전자",
        "acc_mt": "12",
    }
    body.update(fields)

    return {key: value for key, value in body.items() if value is not ...}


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

    return client, CompanyCollector(client, tmp_path / "company"), recorder


def ok(**fields):
    return lambda request: httpx.Response(
        200, json=company_response(request.url.params["corp_code"], **fields)
    )


# ---------------------------------------------------------------------------
# acc_mt 검증
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("12", ("12", "VALID")),
        ("01", ("01", "VALID")),
        ("06", ("06", "VALID")),
        (None, (None, "MISSING")),
        ("", (None, "MISSING")),
        ("  ", (None, "MISSING")),
        ("3", (None, "INVALID_FORMAT")),
        ("ab", (None, "INVALID_FORMAT")),
        ("012", (None, "INVALID_FORMAT")),
        (" 12", (None, "INVALID_FORMAT")),
        (12, (None, "INVALID_FORMAT")),
        ("00", (None, "OUT_OF_RANGE")),
        ("13", (None, "OUT_OF_RANGE")),
    ],
)
def test_validate_acc_mt(raw, expected):

    assert validate_acc_mt(raw) == expected


# ---------------------------------------------------------------------------
# 정상·결측·오류 응답
# ---------------------------------------------------------------------------


def test_success_saves_raw_json_without_key(api_config, tmp_path):

    client, collector, recorder = make(api_config, tmp_path, ok())

    with client:
        result = collector.collect(CORP)

    assert result["collection_status"] == "SUCCESS"
    assert result["corp_code_match"] is True
    assert result["acc_mt"] == "12"
    assert result["acc_mt_status"] == "VALID"
    assert result["fiscal_month_scope"] == "CURRENT_COMPANY_PROFILE"
    assert result["historical_fiscal_month_status"] == "UNVERIFIED"
    assert result["from_cache"] is False
    assert result["source_path"] == f"{CORP}.json"

    path = tmp_path / "company" / f"{CORP}.json"
    stored = path.read_text(encoding="utf-8")
    payload = json.loads(stored)

    assert payload["request"] == {"endpoint": "company.json", "corp_code": CORP}
    assert payload["response"]["acc_mt"] == "12"
    assert KEY not in stored
    assert recorder.requests[0].url.path.endswith("/company.json")
    assert recorder.requests[0].url.params["crtfc_key"] == KEY


@pytest.mark.parametrize(
    "fields, status",
    [({"acc_mt": ...}, "MISSING"), ({"acc_mt": ""}, "MISSING"),
     ({"acc_mt": "13"}, "OUT_OF_RANGE"), ({"acc_mt": "3"}, "INVALID_FORMAT")],
)
def test_missing_or_invalid_acc_mt_not_defaulted(api_config, tmp_path, fields, status):

    client, collector, _ = make(api_config, tmp_path, ok(**fields))

    with client:
        result = collector.collect(CORP)

    assert result["collection_status"] == "SUCCESS"
    assert result["acc_mt"] is None  # 12월로 대체하지 않음
    assert result["acc_mt_status"] == status


def test_no_data_013(api_config, tmp_path):

    client, collector, _ = make(
        api_config, tmp_path,
        lambda request: httpx.Response(200, json={"status": "013", "message": "없음"}),
    )

    with client:
        result = collector.collect(CORP)

    assert result["collection_status"] == "NO_DATA"
    assert result["acc_mt"] is None
    assert result["acc_mt_status"] == "NOT_AVAILABLE"
    assert (tmp_path / "company" / f"{CORP}.json").exists()


def test_corp_code_mismatch(api_config, tmp_path):

    client, collector, _ = make(
        api_config, tmp_path,
        lambda request: httpx.Response(200, json=company_response("00999999")),
    )

    with client:
        result = collector.collect(CORP)

    assert result["collection_status"] == "INVALID_RESPONSE"
    assert result["corp_code_match"] is False
    assert result["acc_mt"] is None


def test_limit_error_stops(api_config, tmp_path):

    client, collector, _ = make(
        api_config, tmp_path, lambda request: httpx.Response(200, json={"status": "020"})
    )

    with client, pytest.raises(OpenDartLimitError):
        collector.collect(CORP)

    assert not (tmp_path / "company" / f"{CORP}.json").exists()


def test_fatal_error_stops(api_config, tmp_path):

    client, collector, _ = make(
        api_config, tmp_path, lambda request: httpx.Response(200, json={"status": "010"})
    )

    with client, pytest.raises(OpenDartFatalError):
        collector.collect(CORP)


def test_server_error_retried_then_error_result(api_config, tmp_path):

    client, collector, recorder = make(
        api_config, tmp_path, lambda request: httpx.Response(500)
    )

    with client:
        result = collector.collect(CORP)

    assert result["collection_status"] == "ERROR"
    assert len(recorder.requests) == 2  # max_retries=1
    assert client.request_count == 2
    assert KEY not in result["error"]
    assert not (tmp_path / "company" / f"{CORP}.json").exists()


def test_transient_error_then_success(api_config, tmp_path):

    responses = iter([httpx.Response(200, json={"status": "800"})])

    def responder(request):
        return next(responses, None) or ok()(request)

    client, collector, recorder = make(api_config, tmp_path, responder)

    with client:
        result = collector.collect(CORP)

    assert result["collection_status"] == "SUCCESS"
    assert len(recorder.requests) == 2


# ---------------------------------------------------------------------------
# 캐시·중복 방지·재개
# ---------------------------------------------------------------------------


def test_cache_reuse_and_no_duplicate_call(api_config, tmp_path):

    client, collector, recorder = make(api_config, tmp_path, ok())

    with client:
        first = collector.collect(CORP)
        second = collector.collect(CORP)

    assert len(recorder.requests) == 1
    assert second["from_cache"] is True
    assert second["source_sha256"] == first["source_sha256"]
    assert second["collected_at"] == first["collected_at"]
    assert {k: v for k, v in first.items() if k != "from_cache"} == {
        k: v for k, v in second.items() if k != "from_cache"
    }


def test_no_data_cache_reused(api_config, tmp_path):

    client, collector, recorder = make(
        api_config, tmp_path, lambda request: httpx.Response(200, json={"status": "013"})
    )

    with client:
        collector.collect(CORP)
        result = collector.collect(CORP)

    assert len(recorder.requests) == 1
    assert result["collection_status"] == "NO_DATA"


def test_corrupt_or_mismatched_cache_refetched(api_config, tmp_path):

    path = tmp_path / "company" / f"{CORP}.json"
    path.parent.mkdir(parents=True)
    path.write_text("{broken", encoding="utf-8")

    client, collector, recorder = make(api_config, tmp_path, ok())

    with client:
        result = collector.collect(CORP)

        assert len(recorder.requests) == 1
        assert result["from_cache"] is False

        payload = json.loads(path.read_text(encoding="utf-8"))
        payload["request"]["corp_code"] = "00000001"
        path.write_text(json.dumps(payload), encoding="utf-8")

        collector.collect(CORP)

    assert len(recorder.requests) == 2


def test_refresh_archives_previous(api_config, tmp_path):

    client, collector, recorder = make(api_config, tmp_path, ok())

    with client:
        collector.collect(CORP)
        collector.collect(CORP, refresh=True)

    assert len(recorder.requests) == 2
    assert len(list((tmp_path / "company" / "history").glob(f"{CORP}_*.json"))) == 1


def test_resume_after_limit(api_config, tmp_path):

    codes = ["00000001", "00000002", "00000003"]
    state = {"limit": True}

    def responder(request):
        if request.url.params["corp_code"] == "00000002" and state["limit"]:
            return httpx.Response(200, json={"status": "020"})
        return ok()(request)

    client, collector, recorder = make(api_config, tmp_path, responder)

    done = []

    with client:
        for code in codes:
            try:
                done.append(collector.collect(code))
            except OpenDartLimitError:
                break

        assert [r["corp_code"] for r in done] == ["00000001"]

        state["limit"] = False
        before = len(recorder.requests)

        resumed = [collector.collect(code) for code in codes]

    assert len(recorder.requests) - before == 2  # 00000001은 캐시 재사용
    assert [r["from_cache"] for r in resumed] == [True, False, False]


def test_invalid_corp_code_rejected(api_config, tmp_path):

    client, collector, recorder = make(api_config, tmp_path, ok())

    with client, pytest.raises(ValueError):
        collector.collect("1234")

    assert recorder.requests == []


# ---------------------------------------------------------------------------
# 기존 재무 수집 회귀 및 CLI 가드
# ---------------------------------------------------------------------------


def test_financial_endpoint_unchanged(api_config):

    recorder = Recorder(lambda request: httpx.Response(200, json={"status": "013"}))

    with OpenDartClient(api_config, transport=httpx.MockTransport(recorder)) as client:
        result = client.get_financial_statements(CORP, 2025, "OFS")

    params = recorder.requests[0].url.params

    assert result["status"] == "013"
    assert recorder.requests[0].url.path.endswith("/fnlttSinglAcntAll.json")
    assert dict(params) == {
        "crtfc_key": KEY, "corp_code": CORP, "bsns_year": "2025",
        "reprt_code": "11011", "fs_div": "OFS",
    }


def test_financial_empty_success_still_rejected(api_config):

    from chainone.collection.opendart_client import OpenDartError

    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, json={"status": "000", "list": []})
    )

    with OpenDartClient(api_config, transport=transport) as client:
        with pytest.raises(OpenDartError, match="비어"):
            client.get_financial_statements(CORP, 2025, "OFS")


def test_missing_company_endpoint_config(api_config):

    api_config.pop("endpoints")

    with OpenDartClient(api_config) as client, pytest.raises(ValueError, match="endpoint"):
        client.get_company(CORP)


def load_cli():

    path = Path(__file__).resolve().parents[1] / "pipelines" / "collect_company.py"
    spec = importlib.util.spec_from_file_location("collect_company", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    return module


CLI_CONFIG = {"company_collection": {"pilot_max_size": 3}}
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

    cli = load_cli()

    with pytest.raises(SystemExit, match=message):
        cli.select_codes(args, CLI_CONFIG, SUPPLIERS)


def test_cli_pilot_and_confirmed_full():

    cli = load_cli()

    pilot = Namespace(mode="pilot", corp_codes="00000002, 00000001", confirm_full=False)
    full = Namespace(mode="full", corp_codes=None, confirm_full=True)

    assert cli.select_codes(pilot, CLI_CONFIG, SUPPLIERS) == ["00000002", "00000001"]
    assert cli.select_codes(full, CLI_CONFIG, SUPPLIERS) == SUPPLIERS


def test_replace_with_retry_recovers_from_transient_lock(tmp_path, monkeypatch):

    source = tmp_path / "a.tmp"
    target = tmp_path / "a.csv"
    source.write_text("new", encoding="utf-8")
    target.write_text("old", encoding="utf-8")

    original = Path.replace
    calls = {"n": 0}

    def flaky(self, other):
        calls["n"] += 1
        if calls["n"] < 3:
            raise PermissionError("locked")
        return original(self, other)

    monkeypatch.setattr(Path, "replace", flaky)
    replace_with_retry(source, target, delay=0)

    assert target.read_text(encoding="utf-8") == "new"
    assert calls["n"] == 3


def test_replace_with_retry_gives_up(tmp_path, monkeypatch):

    def locked(self, other):
        raise PermissionError("locked")

    monkeypatch.setattr(Path, "replace", locked)

    with pytest.raises(PermissionError):
        replace_with_retry(tmp_path / "a", tmp_path / "b", attempts=3, delay=0)
