from types import SimpleNamespace

from cn_stock_mcp.infra.config import Settings
from cn_stock_mcp.providers import akshare_provider as module
from cn_stock_mcp.providers.akshare_provider import AKShareProvider


class _Frame:
    empty = False

    def __init__(self, rows):
        self.rows = rows

    def to_dict(self, orient="records"):
        assert orient == "records"
        return list(self.rows)


def test_sector_capital_flow_uses_compatible_endpoint_fallback(monkeypatch):
    lib = SimpleNamespace(
        stock_fund_flow_industry=object(),
        stock_sector_fund_flow_rank=object(),
    )
    provider = AKShareProvider(Settings(capital_flow_circuit_failure_threshold=3))
    calls = []

    def fake_call(endpoint, fn, **kwargs):
        calls.append((endpoint, kwargs))
        if endpoint == "stock_fund_flow_industry":
            from cn_stock_mcp.providers.errors import ProviderError

            raise ProviderError("PROVIDER_UNAVAILABLE", "legacy endpoint down", retryable=True)
        return _Frame(
            [
                {
                    "序号": 1,
                    "名称": "人工智能",
                    "今日涨跌幅": 2.1,
                    "今日主力净流入-净额": 88.0,
                    "今日主力净流入最大股": "示例股份",
                }
            ]
        )

    monkeypatch.setattr(module, "ak", lib)
    monkeypatch.setattr(provider, "_call_capital_flow_endpoint", fake_call)

    items = provider.get_sector_capital_flow("industry")

    assert [call[0] for call in calls] == [
        "stock_fund_flow_industry",
        "stock_sector_fund_flow_rank",
    ]
    assert items[0].sector_name == "人工智能"
    assert provider.last_capital_flow_meta["used_fallback_endpoint"] is True


def test_sector_capital_flow_uses_fallback_while_recovery_probe_is_busy(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event, Lock
    import cn_stock_mcp.app.services.circuit_breaker as breaker_module
    from cn_stock_mcp.providers.errors import ProviderError

    now = [100.0]
    monkeypatch.setattr(breaker_module, "monotonic", lambda: now[0])
    started, release = Event(), Event()
    lock = Lock()
    calls = {"primary": 0, "fallback": 0}

    def primary():
        with lock:
            calls["primary"] += 1
            ordinal = calls["primary"]
        if ordinal == 1:
            raise ProviderError("PROVIDER_UNAVAILABLE", "synthetic primary failure", retryable=True)
        if ordinal == 2:
            started.set()
            assert release.wait(10)
        return _Frame([{"序号": 1, "行业": "合成主端点", "净额": 10.0}])

    def fallback(**kwargs):
        assert kwargs["sector_type"] == "行业资金流"
        with lock:
            calls["fallback"] += 1
        return _Frame([{"序号": 1, "名称": "合成备用端点", "今日主力净流入-净额": 20.0}])

    provider = AKShareProvider(Settings(
        capital_flow_circuit_failure_threshold=1,
        capital_flow_circuit_reset_seconds=10,
    ))
    monkeypatch.setattr(module, "ak", SimpleNamespace(
        stock_fund_flow_industry=primary,
        stock_sector_fund_flow_rank=fallback,
    ))
    # Use the real endpoint breaker and fallback routing with entirely synthetic
    # provider operations, without the external HTTP/library wrapper.
    monkeypatch.setattr(provider, "_call_ak_quietly", lambda fn, *args, **kwargs: fn(*args, **kwargs))
    assert provider.get_sector_capital_flow("industry")[0].sector_name == "合成备用端点"
    now[0] = 110.0

    with ThreadPoolExecutor(max_workers=1) as pool:
        recovery = pool.submit(provider.get_sector_capital_flow, "industry")
        try:
            assert started.wait(10)
            assert provider.get_sector_capital_flow("industry")[0].sector_name == "合成备用端点"
            assert calls == {"primary": 2, "fallback": 2}
        finally:
            release.set()
        assert recovery.result(timeout=10)[0].sector_name == "合成主端点"
    assert provider.get_sector_capital_flow("industry")[0].sector_name == "合成主端点"
    assert calls == {"primary": 3, "fallback": 2}
