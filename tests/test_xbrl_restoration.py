import importlib.util
import io
import json
import zipfile
from argparse import Namespace
from datetime import date
from pathlib import Path

import httpx
import pandas as pd
import pytest

from chainone.collection.opendart_client import OpenDartClient, OpenDartLimitError
from chainone.collection.xbrl_collector import XbrlCollector
from chainone.preprocessing.xbrl_restoration import (
    XbrlParseError,
    extract_account,
    is_twelve_months,
    parse_instance,
    precision_of,
    read_instance,
    resolve_use,
)

KEY = "test-secret-key-0000"
RCEPT = "20200326000283"


@pytest.fixture
def api_config(monkeypatch):

    monkeypatch.setenv("OPENDART_API_KEY", KEY)

    return {
        "base_url": "https://example.com/api",
        "endpoint": "fnlttSinglAcntAll.json",
        "endpoints": {"xbrl": "fnlttXbrl.xml"},
        "api_key_env": "OPENDART_API_KEY",
        "timeout": 10,
        "max_retries": 1,
        "retry_delay": 0,
        "request_interval": 0,
    }


AXIS = "ifrs-full:ConsolidatedAndSeparateFinancialStatementsAxis"


def member_xml(dimension, value):
    return (f'<xbrldi:explicitMember dimension="{dimension}">{value}'
            "</xbrldi:explicitMember>")


def context(cid, member=None, start=None, end=None, instant=None, extra=None, prefix=""):
    p = f"{prefix}:" if prefix else ""
    period = (f"<{p}instant>{instant}</{p}instant>" if instant
              else f"<{p}startDate>{start}</{p}startDate><{p}endDate>{end}</{p}endDate>")
    members = ""
    if member:
        members += member_xml(AXIS, f"ifrs-full:{member}")
    if extra:
        members += member_xml("ifrs-full:SegmentsAxis", extra)
    scenario = f"<{p}scenario>{members}</{p}scenario>" if members else ""
    return (f'<{p}context id="{cid}"><{p}entity><{p}identifier scheme="x">00994994</{p}identifier>'
            f"</{p}entity><{p}period>{period}</{p}period>{scenario}</{p}context>")


def instance(facts: str, prefix: str = "", unit: str = "KRW") -> bytes:
    p = f"{prefix}:" if prefix else ""
    xmlns = f'xmlns:{prefix}="http://www.xbrl.org/2003/instance"' if prefix else \
        'xmlns="http://www.xbrl.org/2003/instance"'
    contexts = "".join([
        context("CFY2019dFY_S", "SeparateMember", "2019-01-01", "2019-12-31", prefix=prefix),
        context("CFY2019dFY_C", "ConsolidatedMember", "2019-01-01", "2019-12-31", prefix=prefix),
        context("CFY2019eFY_S", "SeparateMember", instant="2019-12-31", prefix=prefix),
        context("CFY2019dFY", None, "2019-01-01", "2019-12-31", prefix=prefix),
        context("CFY2019dFY_SEG", "SeparateMember", "2019-01-01", "2019-12-31",
                extra="ifrs-full:X", prefix=prefix),
        context("H2019", "SeparateMember", "2019-07-01", "2019-12-31", prefix=prefix),
        context("PFY2018dFY_S", "SeparateMember", "2018-01-01", "2018-12-31", prefix=prefix),
    ])
    return (
        f'<?xml version="1.0" encoding="UTF-8"?><{p}xbrl {xmlns} '
        'xmlns:xbrldi="http://xbrl.org/2006/xbrldi" '
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
        'xmlns:iso4217="http://www.xbrl.org/2003/iso4217" '
        'xmlns:ifrs-full="http://xbrl.ifrs.org/taxonomy/2019-03-27/ifrs-full" '
        'xmlns:dart="http://dart.fss.or.kr/taxonomy/2019-10-01/ifrs/dart" '
        'xmlns:entity1="http://dart.fss.or.kr/taxonomy/2017-10-30/entity00994994">'
        f'{contexts}<{p}unit id="U"><{p}measure>iso4217:{unit}</{p}measure></{p}unit>'
        f"{facts}</{p}xbrl>"
    ).encode()


def fact(concept, ctx, value, decimals="0", ns="ifrs-full"):
    return (f'<{ns}:{concept} contextRef="{ctx}" unitRef="U" decimals="{decimals}">'
            f"{value}</{ns}:{concept}>")


FACTS = "".join([
    fact("Revenue", "CFY2019dFY_S", "100"),
    fact("Revenue", "CFY2019dFY_C", "300"),
    fact("Revenue", "CFY2019dFY", "999"),
    fact("Revenue", "CFY2019dFY_SEG", "50"),
    fact("Revenue", "H2019", "40"),
    fact("Revenue", "PFY2018dFY_S", "80"),
    fact("OperatingIncomeLoss", "CFY2019dFY_S", "-7", ns="dart"),
    fact("CurrentAssets", "CFY2019eFY_S", "500"),
    fact("CurrentLiabilities", "CFY2019eFY_S", "200"),
    fact("CurrentLiabilities", "CFY2019eFY_S", "201"),
    fact("CashFlowsFromUsedInOperatingActivities", "CFY2019dFY_S", "12000", decimals="-3"),
    fact("CurrentAssets", "CFY2019dFY_S", "1", ns="entity1"),
])

END = date(2019, 12, 31)


def zipped(members: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in members.items():
            archive.writestr(name, data)
    return buffer.getvalue()


# ---------------------------------------------------------------------------
# parser
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("prefix", ["", "xbrli"])
def test_extract_selects_scope_period_and_concept(prefix):

    parsed = parse_instance(instance(FACTS, prefix=prefix))

    assert parsed["entities"] == {"00994994"}

    revenue = extract_account(parsed, "revenue_krw", "OFS", END)
    assert (revenue["account_status"], revenue["amount"], revenue["fact_count"]) == \
        ("RESTORED", 100, 1)
    assert revenue["precision"] == "EXACT" and revenue["unit"] == "KRW"

    assert extract_account(parsed, "revenue_krw", "CFS", END)["amount"] == 300
    assert extract_account(parsed, "operating_profit_krw", "OFS", END)["amount"] == -7
    assert extract_account(parsed, "current_assets_krw", "OFS", END)["amount"] == 500

    ocf = extract_account(parsed, "operating_cash_flow_krw", "OFS", END)
    assert ocf["amount"] == 12000 and ocf["precision"] == "ROUNDED_1E3"


def test_conflict_not_found_and_no_fallback():

    parsed = parse_instance(instance(FACTS))

    assert extract_account(parsed, "current_liabilities_krw", "OFS", END)["account_status"] \
        == "CONFLICT"
    # CFS 재무상태표 값 없음: OFS·차원 없는 값으로 대체하지 않음
    assert extract_account(parsed, "current_assets_krw", "CFS", END)["account_status"] \
        == "NOT_FOUND"
    # 기간 종료일 불일치 시 전기 값으로 대체하지 않음
    assert extract_account(parsed, "revenue_krw", "OFS", date(2020, 12, 31))["account_status"] \
        == "NOT_FOUND"


def test_nil_and_currency_review():

    nil = '<ifrs-full:Revenue contextRef="CFY2019dFY_S" unitRef="U" decimals="0" xsi:nil="true"/>'
    assert extract_account(parse_instance(instance(nil)), "revenue_krw", "OFS", END)[
        "account_status"] == "NIL"

    usd = parse_instance(instance(fact("Revenue", "CFY2019dFY_S", "10"), unit="USD"))
    assert extract_account(usd, "revenue_krw", "OFS", END)["account_status"] == "CURRENCY_REVIEW"

    bad = parse_instance(instance(fact("Revenue", "CFY2019dFY_S", "1.5")))
    assert extract_account(bad, "revenue_krw", "OFS", END)["account_status"] == "INVALID_AMOUNT"


@pytest.mark.parametrize(
    "start, end, expected",
    [
        ("2019-01-01", "2019-12-31", True),
        ("2018-07-01", "2019-06-30", True),
        ("2019-07-01", "2019-12-31", False),
        ("2019-03-01", "2020-02-29", True),
        (None, "2019-12-31", False),
    ],
)
def test_is_twelve_months(start, end, expected):
    assert is_twelve_months(start, end) is expected


@pytest.mark.parametrize(
    "decimals, expected",
    [("INF", "EXACT"), ("0", "EXACT"), ("2", "EXACT"), ("-6", "ROUNDED_1E6"), (None, "UNKNOWN")],
)
def test_precision_of(decimals, expected):
    assert precision_of(decimals) == expected


def test_read_instance_guards():

    assert read_instance(zipped({"a.xbrl": b"<x/>", "a.xsd": b""})) == b"<x/>"

    with pytest.raises(XbrlParseError):
        read_instance(zipped({"a.xbrl": b"<x/>", "b.xbrl": b"<x/>"}))

    with pytest.raises(XbrlParseError):
        read_instance(zipped({"a.xbrl": b'<!DOCTYPE x [<!ENTITY a "b">]><x>&a;</x>'}))


# ---------------------------------------------------------------------------
# client / collector
# ---------------------------------------------------------------------------

ZIP = zipped({"a.xbrl": instance(FACTS)})


def xml_status(status):
    body = f"<result><status>{status}</status><message>m</message></result>"
    return lambda request: httpx.Response(200, content=body.encode())


def make(api_config, tmp_path, responder):

    calls = []

    def recorder(request):
        calls.append(request)
        return responder(request)

    client = OpenDartClient(api_config, transport=httpx.MockTransport(recorder))

    return client, XbrlCollector(client, tmp_path / "xbrl"), calls


def test_collect_zip_cache_and_no_key(api_config, tmp_path):

    client, collector, calls = make(api_config, tmp_path,
                                    lambda request: httpx.Response(200, content=ZIP))

    with client:
        first = collector.collect(RCEPT)
        second = collector.collect(RCEPT)

    assert first["collection_status"] == "SUCCESS" and not first["from_cache"]
    assert second["from_cache"] and len(calls) == 1
    assert calls[0].url.path.endswith("/fnlttXbrl.xml")
    assert calls[0].url.params["rcept_no"] == RCEPT
    assert calls[0].url.params["reprt_code"] == "11011"
    assert (tmp_path / "xbrl" / f"{RCEPT}_11011.zip").read_bytes() == ZIP

    meta = (tmp_path / "xbrl" / f"{RCEPT}_11011.json").read_text(encoding="utf-8")
    assert KEY not in meta and "crtfc_key" not in meta
    assert json.loads(meta)["members"] == ["a.xbrl"]


def test_no_file_cached_without_refetch(api_config, tmp_path):

    client, collector, calls = make(api_config, tmp_path, xml_status("014"))

    with client:
        first = collector.collect(RCEPT)
        second = collector.collect(RCEPT)

    assert first["collection_status"] == second["collection_status"] == "NO_FILE"
    assert second["from_cache"] and len(calls) == 1
    assert not (tmp_path / "xbrl" / f"{RCEPT}_11011.zip").exists()


def test_tampered_zip_refetched_and_refresh_archives(api_config, tmp_path):

    client, collector, calls = make(api_config, tmp_path,
                                    lambda request: httpx.Response(200, content=ZIP))

    with client:
        collector.collect(RCEPT)
        (tmp_path / "xbrl" / f"{RCEPT}_11011.zip").write_bytes(b"PK\x03\x04broken")
        assert not collector.collect(RCEPT)["from_cache"]
        collector.collect(RCEPT, refresh=True)

    assert len(calls) == 3
    assert list((tmp_path / "xbrl" / "history").glob("*.zip"))


def test_invalid_zip_not_saved(api_config, tmp_path):

    client, collector, _ = make(api_config, tmp_path,
                                lambda request: httpx.Response(200, content=b"PK\x03\x04bad"))

    with client:
        result = collector.collect(RCEPT)

    assert result["collection_status"] == "INVALID_ZIP"
    assert not (tmp_path / "xbrl" / f"{RCEPT}_11011.json").exists()


def test_limit_raises_and_unparsable_body_errors(api_config, tmp_path):

    client, collector, _ = make(api_config, tmp_path, xml_status("020"))

    with client, pytest.raises(OpenDartLimitError):
        collector.collect(RCEPT)

    client, collector, _ = make(api_config, tmp_path,
                                lambda request: httpx.Response(200, content=b"not xml"))

    with client:
        assert collector.collect(RCEPT)["collection_status"] == "ERROR"


def test_get_xbrl_validates_arguments(api_config):

    with OpenDartClient(api_config, transport=httpx.MockTransport(xml_status("000"))) as client:
        with pytest.raises(ValueError):
            client.get_xbrl("123")
        with pytest.raises(ValueError):
            client.get_xbrl(RCEPT, "99999")


# ---------------------------------------------------------------------------
# CLI guards
# ---------------------------------------------------------------------------

def load_cli():

    path = Path(__file__).resolve().parents[1] / "pipelines" / "restore_financials_xbrl.py"
    spec = importlib.util.spec_from_file_location("restore_financials_xbrl", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    return module


CLI_CONFIG = {"xbrl_restoration": {"pilot_max_size": 2}}


@pytest.mark.parametrize(
    "args, message",
    [
        (Namespace(mode="full", rcept_nos=None, confirm_full=False), "confirm-full"),
        (Namespace(mode="pilot", rcept_nos=None, confirm_full=False), "rcept-nos"),
        (Namespace(mode="pilot", rcept_nos=f"{RCEPT},{RCEPT}", confirm_full=False), "중복"),
        (Namespace(mode="pilot", rcept_nos="20200326000001,20200326000002,20200326000003",
                   confirm_full=False), "최대"),
    ],
)
def test_cli_guards(args, message):

    with pytest.raises(SystemExit, match=message):
        load_cli().select_rcept_nos(args, CLI_CONFIG, [])


# ---------------------------------------------------------------------------
# 기준일 금액 버전 판정
# ---------------------------------------------------------------------------

def versions(*rows):
    return pd.DataFrame(
        [{"rcept_no": r, "rcept_dt": r[:8], "report_tags": tag, "is_withdrawn": withdrawn}
         for r, tag, withdrawn in rows]
    )


ORIG = ("20200320000001", None, False)
ATTACH = ("20200401000002", "첨부정정", False)
AMEND = ("20250310000003", "기재정정", False)


def test_resolve_restored_original_before_held_amendment():

    result = resolve_use(versions(ORIG, AMEND), "20201231", AMEND[0], AMEND[0][:8],
                         "20261205", {ORIG[0]: "SUCCESS"})

    assert result["resolution_status"] == "RESTORED"
    assert result["amount_rcept_no"] == ORIG[0]


def test_resolve_held_when_held_public_by_as_of():

    result = resolve_use(versions(ORIG, AMEND), "20251231", AMEND[0], AMEND[0][:8],
                         "20261205", {})

    assert result["resolution_status"] == "HELD"


def test_attachment_skipped_only_with_evidence():

    # API 근거: 보유 원본(ORIG)을 첨부정정 이후 수집 → 직전(보유) 버전
    api = resolve_use(versions(ORIG, ATTACH), "20201231", ORIG[0], ORIG[0][:8],
                      "20261205", {})
    assert api["resolution_status"] == "HELD"
    assert api["evidence"] == ["API_CURRENT_VERSION"]

    # 첨부정정 이전에 수집했다면 근거 없음 → 해당 공시 XBRL 확인 필요
    pending = resolve_use(versions(ORIG, ATTACH), "20201231", ORIG[0], ORIG[0][:8],
                          "20200325", {})
    assert pending["resolution_status"] == "PENDING"
    assert pending["request"] == ATTACH[0]

    # XBRL 014 근거 → 직전 버전 복원
    no_file = resolve_use(versions(ORIG, ATTACH, AMEND), "20201231", AMEND[0], AMEND[0][:8],
                          "20261205", {ATTACH[0]: "NO_FILE", ORIG[0]: "SUCCESS"})
    assert no_file["resolution_status"] == "RESTORED"
    assert no_file["amount_rcept_no"] == ORIG[0]
    assert no_file["evidence"] == ["XBRL_NO_FILE"]


def test_unresolved_never_falls_back_to_future_version():

    amended_no_file = resolve_use(
        versions(ORIG, ("20200601000004", "기재정정", False), AMEND), "20201231", AMEND[0],
        AMEND[0][:8], "20261205", {"20200601000004": "NO_FILE"})

    assert amended_no_file["resolution_status"] == "UNRESOLVED"
    assert amended_no_file["reason"] == "XBRL_NO_FILE"
    assert amended_no_file["amount_rcept_no"] is None

    none_public = resolve_use(versions(AMEND), "20201231", AMEND[0], AMEND[0][:8],
                              "20261205", {})
    assert none_public["resolution_status"] == "UNRESOLVED"
    assert none_public["reason"] == "NO_VERSION_BY_AS_OF"


def test_withdrawn_version_ignored():

    withdrawn = ("20200501000005", "기재정정", True)
    result = resolve_use(versions(ORIG, withdrawn, AMEND), "20201231", AMEND[0], AMEND[0][:8],
                         "20261205", {ORIG[0]: "SUCCESS"})

    assert result["amount_rcept_no"] == ORIG[0]
