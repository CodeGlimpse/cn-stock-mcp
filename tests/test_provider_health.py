from types import SimpleNamespace

from cn_stock_mcp.app.usecases.provider_health import ProviderHealthUseCase
from cn_stock_mcp.providers.errors import ProviderError


def test_health_checks_enabled_provider_without_probing_disabled_provider():
    checked = []
    akshare = SimpleNamespace(
        search_instruments=lambda *a, **kw: [SimpleNamespace(symbol="000001.SZ")],
        get_history=lambda *a, **kw: [SimpleNamespace(close=1), SimpleNamespace(close=2)],
    )

    def get_provider(name):
        checked.append(name)
        if name == "zhitu":
            raise ProviderError("PROVIDER_DISABLED", "disabled", retryable=False)
        return akshare

    uc = ProviderHealthUseCase()
    uc.router = SimpleNamespace(get_provider=get_provider)
    uc.settings = SimpleNamespace(zhitu_enabled=False, akshare_enabled=True, resolve_zhitu_token=lambda: "")
    result = uc.execute()
    assert checked == ["akshare"]
    checks = {item["name"]: item["status"] for item in result["checks"]}
    assert checks["zhitu_history_index"] == "skipped"
    assert checks["akshare_history_stock"] == "ok"
    assert result["overall"] == "ok"


def test_health_cannot_report_ok_for_empty_or_placeholder_observations():
    zhitu = SimpleNamespace(
        get_quote=lambda *a: SimpleNamespace(timestamp="2026-05-08", price=None),
        get_history=lambda *a, **kw: [SimpleNamespace(close=float("nan"))],
        get_orderbook=lambda *a: SimpleNamespace(bids=[object()], asks=[]),
    )
    akshare = SimpleNamespace(
        search_instruments=lambda *a, **kw: [],
        get_history=lambda *a, **kw: [],
    )
    uc = ProviderHealthUseCase()
    uc.router = SimpleNamespace(get_provider={"zhitu": zhitu, "akshare": akshare}.__getitem__)
    uc.settings = SimpleNamespace(zhitu_enabled=True, akshare_enabled=True,
                                  resolve_zhitu_token=lambda: "fixture", resolve_zhitu_tokens=lambda: ["fixture"])
    result = uc.execute()
    assert result["overall"] == "degraded"
    statuses = {check["name"]: check["status"] for check in result["checks"]}
    assert statuses["zhitu_quote_index"] == statuses["zhitu_history_index"] == "error"
    assert statuses["akshare_search_stock"] == statuses["akshare_history_stock"] == "error"
    assert statuses["zhitu_orderbook_star"] == "ok"
