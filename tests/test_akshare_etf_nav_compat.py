from types import SimpleNamespace

import pytest

from cn_stock_mcp.providers.akshare_provider import AKShareProvider


@pytest.mark.parametrize("endpoint", ["fund_exchange_nav_hist_em", "fund_etf_fund_info_em"])
def test_etf_nav_accepts_akshare_endpoint_names(monkeypatch, endpoint):
    rows = [{"净值日期": "2026-05-06", "单位净值": 1.0}]
    calls = []

    def fetch(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(to_dict=lambda **kw: rows)

    p = AKShareProvider()
    monkeypatch.setattr(p, "_require_ak", lambda: SimpleNamespace(**{endpoint: fetch}))
    assert p.get_etf_nav("159919", "20260501", "20260507") == rows
    assert calls == [{"fund": "159919", "start_date": "20260501", "end_date": "20260507"}]
