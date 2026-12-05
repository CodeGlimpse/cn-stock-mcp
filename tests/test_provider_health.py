from types import SimpleNamespace

from cn_stock_mcp.app.usecases.provider_health import ProviderHealthUseCase
from cn_stock_mcp.providers.errors import ProviderError


def test_health_checks_enabled_provider_without_probing_disabled_provider():
    checked = []
    akshare = SimpleNamespace(
        search_instruments=lambda *a, **kw: [object()],
        get_history=lambda *a, **kw: [object(), object()],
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
