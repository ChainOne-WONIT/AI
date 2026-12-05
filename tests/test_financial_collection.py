import httpx
import pytest

from chainone.collection.financial_audit import ACCOUNT_RULES
from chainone.collection.financial_collector import (
    FinancialCollector,
    load_supplier_codes,
)
from chainone.collection.opendart_client import (
    OpenDartClient,
    OpenDartLimitError,
)


@pytest.fixture
def config(tmp_path, monkeypatch):

    monkeypatch.setenv(
        "OPENDART_API_KEY",
        "test-key",
    )

    return {
        "opendart": {
            "base_url": "https://example.com/api",
            "endpoint": "fnlttSinglAcntAll.json",
            "api_key_env": "OPENDART_API_KEY",
            "timeout": 10,
            "max_retries": 0,
            "retry_delay": 0,
            "request_interval": 0,
        },
        "collection": {
            "reprt_code": "11011",
            "fs_div_priority": ["OFS", "CFS"],
        },
        "paths": {
            "raw_financials": str(tmp_path),
        },
    }


def success_response():

    return {
        "status": "000",
        "message": "정상",
        "list": [
            {
                "rcept_no": "20260331000001",
                "sj_div": "IS",
                "account_nm": "매출액",
                "thstrm_amount": "100000000",
                "currency": "KRW",
            }
        ],
    }


def test_supplier_codes(tmp_path):

    path = tmp_path / "contracts.csv"

    path.write_text(
        "supplier_corp_code\n"
        "00126380\n"
        "00126380\n"
        "00164742\n",
        encoding="utf-8",
    )

    codes = load_supplier_codes(path)

    assert codes == [
        "00126380",
        "00164742",
    ]


def test_ofs_success(config):

    requests = []

    def handler(request):

        requests.append(
            request.url.params["fs_div"]
        )

        return httpx.Response(
            200,
            json=success_response(),
        )

    transport = httpx.MockTransport(handler)

    with OpenDartClient(
        config["opendart"],
        transport=transport,
    ) as client:

        collector = FinancialCollector(
            client,
            config,
        )

        result = collector.collect_company_year(
            "00126380",
            2025,
        )

    assert result["status"] == "SUCCESS"
    assert result["fs_div"] == "OFS"
    assert requests == ["OFS"]


def test_cfs_fallback(config):

    requests = []

    def handler(request):

        fs_div = request.url.params["fs_div"]
        requests.append(fs_div)

        if fs_div == "OFS":
            return httpx.Response(
                200,
                json={"status": "013"},
            )

        return httpx.Response(
            200,
            json=success_response(),
        )

    with OpenDartClient(
        config["opendart"],
        transport=httpx.MockTransport(handler),
    ) as client:

        collector = FinancialCollector(
            client,
            config,
        )

        result = collector.collect_company_year(
            "00126380",
            2025,
        )

    assert result["fs_div"] == "CFS"
    assert requests == ["OFS", "CFS"]


def test_no_data(config):

    def handler(request):

        return httpx.Response(
            200,
            json={"status": "013"},
        )

    with OpenDartClient(
        config["opendart"],
        transport=httpx.MockTransport(handler),
    ) as client:

        collector = FinancialCollector(
            client,
            config,
        )

        result = collector.collect_company_year(
            "00126380",
            2025,
        )

    assert result["status"] == "NO_DATA"
    assert result["fs_div"] is None


def test_rate_limit(config):

    def handler(request):

        return httpx.Response(
            200,
            json={"status": "020"},
        )

    with OpenDartClient(
        config["opendart"],
        transport=httpx.MockTransport(handler),
    ) as client:

        with pytest.raises(OpenDartLimitError):

            client.get_financial_statements(
                "00126380",
                2025,
                "OFS",
            )


def test_cache(config):

    requests = []

    def handler(request):

        requests.append(request)

        return httpx.Response(
            200,
            json=success_response(),
        )

    with OpenDartClient(
        config["opendart"],
        transport=httpx.MockTransport(handler),
    ) as client:

        collector = FinancialCollector(
            client,
            config,
        )

        collector.collect_company_year(
            "00126380",
            2025,
        )

        collector.collect_company_year(
            "00126380",
            2025,
        )

    assert len(requests) == 1


def test_required_financial_accounts():

    expected = {
        "revenue_krw",
        "operating_profit_krw",
        "operating_cash_flow_krw",
        "current_assets_krw",
        "current_liabilities_krw",
    }

    assert set(ACCOUNT_RULES) == expected


def test_interest_expense_not_required():

    assert "interest_expense_krw" not in ACCOUNT_RULES