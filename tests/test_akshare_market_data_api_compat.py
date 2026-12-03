from types import SimpleNamespace

import pytest
from pandas import DataFrame

from cn_stock_mcp.providers.akshare_provider import AKShareProvider


@pytest.mark.parametrize("endpoint", ["stock_zh_a_spot_sina", "stock_zh_a_spot"])
def test_akshare_spot_accepts_both_api_names(monkeypatch, endpoint):
    def fetch():
        return DataFrame([{"代码": "sh688001", "名称": "Fixture", "最新价": 12.0}])

    p = AKShareProvider()
    monkeypatch.setattr(p, "_require_ak", lambda: SimpleNamespace(**{endpoint: fetch}))
    assert p.get_a_share_spot_all()[0]["代码"] == "sh688001"
    assert p._get_kc_spot_map()["688001"]["最新价"] == 12.0


@pytest.mark.parametrize("endpoint", ["index_zh_hist_em", "index_zh_a_hist"])
def test_akshare_index_history_accepts_both_api_names(monkeypatch, endpoint):
    def fetch(**kwargs):
        assert kwargs == {
            "symbol": "000001", "period": "daily",
            "start_date": "20260426", "end_date": "20260508",
        }
        return DataFrame([
            {"日期": "2026-05-05", "收盘": 10.0},
            {"日期": "2026-05-06", "收盘": 12.0},
        ])

    p = AKShareProvider()
    monkeypatch.setattr(p, "_require_ak", lambda: SimpleNamespace(**{endpoint: fetch}))
    bars = p.get_history("000001.SH", "index", "1d", "2026-05-06", "2026-05-08")
    assert [bar.time for bar in bars] == ["2026-05-06"]
    assert bars[0].prev_close == 10.0
    assert bars[0].close == 12.0
