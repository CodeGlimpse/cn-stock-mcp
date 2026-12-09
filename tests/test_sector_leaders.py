import pytest

from cn_stock_mcp.app.usecases.sector_leaders import SectorLeadersUseCase


class _Item:
    def __init__(self, symbol: str):
        self.symbol = symbol


class _Lookup:
    def execute(self, req):
        return {"items": [_Item("A.SH"), _Item("B.SH"), _Item("C.SH")], "meta": {"x": 1}}


class _Batch:
    def execute(self, req):
        return {
            "mode": "trade_date_review",
            "requested_trade_date": "2026-05-08",
            "requested_start_date": None,
            "requested_end_date": None,
            "items": [
                {"symbol": "A.SH", "relative_strength": 3, "return": 5, "volume_ratio": 1.2, "max_drawdown": 2},
                {"symbol": "B.SH", "relative_strength": 2, "return": 2, "volume_ratio": 1.1, "max_drawdown": 3},
                {"symbol": "C.SH", "relative_strength": -1, "return": -4, "volume_ratio": 0.8, "max_drawdown": 6},
            ],
            "partial_failure": False,
            "errors": [],
        }


def test_sector_leaders_snapshot_groups():
    uc = SectorLeadersUseCase()
    uc.sector_lookup = _Lookup()
    uc.batch_review = _Batch()

    req = type(
        "Req",
        (),
        {
            "sector_name": "1000信息",
            "sector_type": "primary",
            "trade_date": "2026-05-08",
            "start_date": None,
            "end_date": None,
            "adjust": "none",
            "provider": "zhitu",
            "sort_by": "relative_strength",
            "descending": True,
            "top_n": 2,
            "limit": 100,
            "min_relative_strength": None,
            "min_return": None,
            "max_drawdown_limit": None,
            "min_volume_ratio": None,
        },
    )()

    result = uc.execute(req)
    assert len(result["leaders"]) == 2
    assert len(result["draggers"]) == 2
    assert result["leaders"][0]["symbol"] == "A.SH"


def test_sector_leaders_return_mode_ranked_only_items_trimmed():
    uc = SectorLeadersUseCase()
    uc.sector_lookup = _Lookup()
    uc.batch_review = _Batch()

    req = type("Req", (), {"sector_name":"1000信息","sector_type":"primary","trade_date":"2026-05-08","start_date":None,"end_date":None,"adjust":"none","provider":"zhitu","sort_by":"relative_strength","descending":True,"top_n":1,"limit":100,"min_relative_strength":None,"min_return":None,"max_drawdown_limit":None,"min_volume_ratio":None,"return_mode":"ranked_only"})()
    result = uc.execute(req)
    assert len(result["items"]) == 1
    assert result["meta"]["return_mode"] == "ranked_only"


def test_sector_leaders_concept_type():
    uc = SectorLeadersUseCase()
    uc.sector_lookup = _Lookup()
    uc.batch_review = _Batch()

    req = type(
        "Req",
        (),
        {
            "sector_name": "人工智能",
            "sector_type": "concept",
            "trade_date": "2026-05-08",
            "start_date": None,
            "end_date": None,
            "adjust": "none",
            "provider": "zhitu",
            "sort_by": "relative_strength",
            "descending": True,
            "top_n": 2,
            "limit": 100,
            "min_relative_strength": None,
            "min_return": None,
            "max_drawdown_limit": None,
            "min_volume_ratio": None,
        },
    )()

    result = uc.execute(req)
    assert result["sector_type"] == "concept"
    assert len(result["leaders"]) == 2


def test_leaders_respect_requested_direction_and_exclude_unobserved_scores():
    from cn_stock_mcp.server.schemas import SectorLeadersRequest

    class SparseBatch(_Batch):
        def execute(self, req):
            response = super().execute(req)
            response["items"][2]["relative_strength"] = None
            response["items"][2]["return"] = float("nan")
            return response

    uc = SectorLeadersUseCase()
    uc.sector_lookup = _Lookup()
    uc.batch_review = SparseBatch()
    result = uc.execute(SectorLeadersRequest(
        sector_name="测试", trade_date="2026-05-08", top_n=3, descending=False,
    ))
    assert [row["symbol"] for row in result["leaders"]] == ["B.SH", "A.SH"]
    assert [row["symbol"] for row in result["draggers"]] == ["B.SH", "A.SH"]
    assert result["meta"]["ranked_count"] == 2
    assert len(result["items"]) == 3


def _call_leaders_with_reviewed_cards(monkeypatch, dates, request, ranges=None):
    from cn_stock_mcp.app.usecases.sector_lookup import SectorLookupUseCase
    from cn_stock_mcp.app.usecases.stock_review_batch import StockReviewBatchUseCase
    from cn_stock_mcp.server.mcp_server import create_server

    cards = []
    for pos, day in enumerate(dates):
        item = {
            "symbol": f"{pos}.SH", "trade_date": day, "return": 4-pos,
            "benchmark": {"latest_bar": {"timestamp": "2026-06-30T01:02:03Z"}},
        }
        if ranges is not None and ranges[pos] is not None:
            lo, hi = ranges[pos]
            item["daily_session_evidence"] = {"observed_start_date": lo, "observed_end_date": hi}
        cards.append(item)

    monkeypatch.setattr(SectorLookupUseCase, "execute", lambda _self, req: _Lookup().execute(req))

    def batch(_self, req):
        return {
            "items": cards, "mode": "range_review" if req.start_date else "trade_date_review",
            "requested_trade_date": req.trade_date,
            "requested_start_date": req.start_date, "requested_end_date": req.end_date,
        }

    monkeypatch.setattr(StockReviewBatchUseCase, "execute", batch)
    payload = create_server(profile_override="full").call_tool("sector_leaders", {
        "sector_name": "fixture", "sort_by": "return", "top_n": 1, "return_mode": "ranked_only", **request,
    })
    assert payload["success"]
    return payload["data"], payload["meta"]["freshness"]


@pytest.mark.parametrize(("days", "date_request", "status", "trade_date"), [
    (["2026-05-08", "2026-05-08"], {"trade_date": "2026-05-09"}, "agreed", "2026-05-08"),
    (["2026-05-08", "2026-05-08"], {"trade_date": "2026-05-08"}, "agreed", "2026-05-08"),
    (["2026-05-08", "2026-05-07"], {"trade_date": "2026-05-09"}, "mixed", None),
    (["2026-05-08", None], {"trade_date": "2026-05-09"}, "partial", None),
    ([None, None], {}, "unavailable", None),
])
def test_sector_leaders_use_actual_reviewed_session_before_display_limit(
    monkeypatch, days, date_request, status, trade_date,
):
    data, freshness = _call_leaders_with_reviewed_cards(monkeypatch, days, date_request)
    assert data["trade_date"] == trade_date
    if date_request:
        assert data["requested_trade_date"] == date_request["trade_date"]
    assert data["meta"]["trade_date_evidence"]["status"] == status
    assert data["meta"]["trade_date_evidence"]["observed_trade_dates"] == sorted({day for day in days if day})
    assert freshness["as_of"] == trade_date == data["meta"]["source_date"]
    assert data["reviewed_count"] == 2
    assert data["items"][0]["return"] == data["leaders"][0]["return"] == 4
    assert len(data["items"]) == 1 and data["draggers"][0]["return"] == 3


@pytest.mark.parametrize(("ranges", "status", "as_of"), [
    ([("2026-05-04", "2026-05-08")] * 2, "agreed", "2026-05-08"),
    ([("2026-05-04", "2026-05-08"), ("2026-05-04", "2026-05-07")], "mixed", None),
    ([("2026-05-04", "2026-05-08"), None], "partial", None),
    ([None, None], "unavailable", None),
])
def test_sector_leaders_range_separates_request_bounds_from_observed_history(monkeypatch, ranges, status, as_of):
    data, freshness = _call_leaders_with_reviewed_cards(
        monkeypatch, [None, None],
        {"start_date": "2026-05-02", "end_date": "2026-05-09"}, ranges=ranges,
    )
    assert data["trade_date"] is data["requested_trade_date"] is None
    assert (data["start_date"], data["end_date"]) == ("2026-05-02", "2026-05-09")
    assert data["meta"]["range_sample_evidence"]["status"] == status
    assert freshness["as_of"] == as_of == data["meta"]["source_date"]
    assert data["items"][0]["return"] == data["leaders"][0]["return"] == 4
