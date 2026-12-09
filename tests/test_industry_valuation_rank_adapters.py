import pytest

from cn_stock_mcp.app.models.industry_valuation_rank import IndustryValuationItem
from cn_stock_mcp.providers.adapters.industry_valuation_rank_adapters import (
    build_sector_item,
    rank_items,
    build_summary,
    build_summary_text,
)


class _Q:
    def __init__(self, pe=None, pb=None):
        self.pe = pe
        self.pb = pb


def test_build_sector_item_basic():
    symbols = ["000001.SZ", "600519.SH", "000333.SZ"]
    quotes = [_Q(pe=8, pb=0.9), _Q(pe=35, pb=8), _Q(pe=14, pb=3)]
    item = build_sector_item("1000金融", symbols, quotes)

    assert item.sector_name == "1000金融"
    assert item.member_count == 3
    assert item.quote_coverage_count == 3
    assert item.pe_median == pytest.approx(14)
    assert item.pb_median == pytest.approx(3)
    assert item.pb_below_one_ratio == pytest.approx(1 / 3)


def test_rank_items_and_labels():
    items = [
        IndustryValuationItem(sector_name="A", pe_median=8, pb_median=1),
        IndustryValuationItem(sector_name="B", pe_median=15, pb_median=2),
        IndustryValuationItem(sector_name="C", pe_median=30, pb_median=5),
    ]
    ranked = rank_items(items, sort_by="pe_median", descending=False)
    assert [x.sector_name for x in ranked] == ["A", "B", "C"]
    assert ranked[0].pe_rank == 1
    assert ranked[-1].pe_rank == 3
    assert ranked[0].valuation_label in {"low", "neutral"}


def test_build_summary_and_text():
    items = [
        IndustryValuationItem(sector_name="A", valuation_label="low"),
        IndustryValuationItem(sector_name="B", valuation_label="neutral"),
        IndustryValuationItem(sector_name="C", valuation_label="high"),
    ]
    s = build_summary(items)
    assert s.sector_count == 3
    assert s.low_valuation_count == 1
    assert s.neutral_valuation_count == 1
    assert s.high_valuation_count == 1
    t = build_summary_text(s)
    assert "低估/中性/高估=1/1/1" in t


def test_request_schema():
    from cn_stock_mcp.server.schemas import IndustryValuationRankRequest

    req = IndustryValuationRankRequest(sector_names=["1000金融", "1000金融", "1000医药"], top_n=2)
    assert req.sector_names == ["1000金融", "1000医药"]
    assert req.top_n == 2

    with pytest.raises(ValueError):
        IndustryValuationRankRequest(sector_names=["", "   "])


def test_industry_valuation_rank_uses_request_sector_type():
    from unittest.mock import MagicMock, patch
    from cn_stock_mcp.app.usecases.industry_valuation_rank import IndustryValuationRankUseCase
    from cn_stock_mcp.app.services.provider_types import ProviderSelection

    uc = IndustryValuationRankUseCase()
    captured_sector_type = []

    class _FakeProvider:
        name = "zhitu"
        def get_sector_lookup(self, mode, sector_type=None, sector_name=None, limit=100):
            class _M:
                symbol = "600519.SH"
            captured_sector_type.append(sector_type)
            return [_M()]
        def get_quotes(self, symbols=None, sec_type=None):
            return []

    fake = _FakeProvider()

    with patch.object(uc.router, "get_provider", return_value=fake):
        with patch.object(uc.router, "choose_provider", return_value=ProviderSelection(primary="zhitu", fallback=[])):
            req = type("Req", (), {
                "sector_names": ["人工智能"],
                "sector_type": "concept",
                "sort_by": "pe_median",
                "descending": False,
                "top_n": None,
                "member_limit": 50,
            })()
            result = uc.execute(req)

    assert captured_sector_type[0] == "concept"
    assert result["sector_type"] == "concept"


@pytest.mark.parametrize("ordered_names", [("A", "B"), ("B", "A")])
def test_equal_sector_valuations_do_not_become_high_or_low_by_input_order(ordered_names):
    items = [IndustryValuationItem(sector_name=name, pe_median=8.0, pb_median=0.0) for name in ordered_names]
    ranked = rank_items(items, sort_by="valuation_percentile")
    assert {(item.pe_rank, item.pb_rank, item.valuation_percentile, item.valuation_label) for item in ranked} == {
        (1, 1, 0.5, "neutral"),
    }


def test_percentile_uses_same_metric_midpoint_for_ties_only():
    items = [
        IndustryValuationItem(sector_name="A", pe_median=8, pb_median=1),
        IndustryValuationItem(sector_name="B", pe_median=8, pb_median=None),
        IndustryValuationItem(sector_name="C", pe_median=25, pb_median=2),
    ]
    ranked = {item.sector_name: item for item in rank_items(items)}
    assert ranked["A"].pe_rank == ranked["B"].pe_rank == 1
    assert ranked["C"].pe_rank == 3
    assert ranked["A"].valuation_percentile == pytest.approx(.125)
    assert ranked["B"].valuation_percentile == pytest.approx(.25)
    assert ranked["C"].valuation_percentile == 1


def test_nonfinite_observations_do_not_change_industry_valuation_metrics():
    item = build_sector_item("fixture", ["A", "B", "C", "D"], [
        _Q(pe=6, pb=0), _Q(pe=0, pb=float("nan")),
        _Q(pe=float("inf"), pb=1), _Q(pe=float("nan"), pb=float("-inf")),
    ])
    assert item.pe_median == item.pe_mean == 6
    assert item.pe_positive_ratio == .5
    assert item.pb_median == item.pb_mean == .5 and item.pb_below_one_ratio == .5
    assert item.extra["valuation_evidence"] == {
        "pe_observed_count": 2, "pe_positive_count": 1, "pb_observed_count": 2,
    }


@pytest.mark.parametrize(
    ("symbols", "quotes", "expected"),
    [
        pytest.param(["A", "B", "C"], [_Q(10, 1.5), _Q(), _Q()], (1, 1, 1), id="sparse"),
        pytest.param(["A", "B", "C"], [_Q(10, 1.5)] * 3, (3, 3, 3), id="dense"),
        pytest.param(["A", "B", "C"], [_Q()] * 3, (0, 0, 0), id="quotes-without-valuations"),
        pytest.param(["A", "B", "C"], [_Q(10), _Q(0, 0)], (2, 1, 1), id="missing-quote-vs-zero"),
        pytest.param([], [], (0, 0, 0), id="no-returned-members"),
    ],
)
def test_valuation_evidence_counts_the_exact_sample_per_metric(symbols, quotes, expected):
    item = build_sector_item("fixture", symbols, quotes)
    assert item.member_count == len(symbols)
    assert item.quote_coverage_count == len(quotes)
    assert item.extra["valuation_evidence"] == dict(zip(
        ("pe_observed_count", "pe_positive_count", "pb_observed_count"), expected, strict=True,
    ))
