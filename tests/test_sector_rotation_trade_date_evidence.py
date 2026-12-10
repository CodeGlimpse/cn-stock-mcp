from types import SimpleNamespace

import pytest

from cn_stock_mcp.app.usecases.sector_lookup import SectorLookupUseCase
from cn_stock_mcp.app.usecases.sector_rotation_review import SectorRotationReviewUseCase
from cn_stock_mcp.server.mcp_server import create_server


DAY = "2026-05-12"
BEFORE = "2026-05-11"


def call_rotation(days, descending=True, **arguments):
    rotation = SectorRotationReviewUseCase()
    names = ["低收益板块", "高收益板块"]
    date_by_name = dict(zip(names, days, strict=True))

    def review(request):
        return {
            "sector_name": request.sector_name,
            "mode": "range_review" if request.start_date and request.end_date else "trade_date_review",
            "trade_date": date_by_name[request.sector_name],
            "start_date": request.start_date, "end_date": request.end_date,
            "member_count": 1, "reviewed_count": 1,
            "stats": {"avg_return": 0.0 if request.sector_name == names[0] else 10.0},
        }

    rotation.sector_review = SimpleNamespace(execute=review)
    registry = create_server(profile_override="full")
    registry.tools["sector_rotation_review"].handler = rotation.execute
    return registry.call_tool("sector_rotation_review", {
        "sector_names": names, "top_n": 1, "limit": 2, "sort_by": "avg_return",
        "descending": descending, **(arguments or {"trade_date": DAY}),
    })


@pytest.mark.parametrize("descending", [True, False])
@pytest.mark.parametrize(("days", "status", "verified", "observed", "dated"), [
    ((BEFORE, DAY), "mixed", None, [BEFORE, DAY], 2),
    ((None, DAY), "partial", None, [DAY], 1),
    ((None, None), "unavailable", None, [], 0),
    ((BEFORE, BEFORE), "agreed", BEFORE, [BEFORE], 2),
])
def test_common_date_and_wire_freshness_require_all_returned_sectors(
    days, status, verified, observed, dated, descending,
):
    body = call_rotation(days, descending=descending)
    assert body["success"]
    data = body["data"]
    assert data["requested_trade_date"] == DAY and data["trade_date"] == verified
    assert [item["trade_date"] for item in data["items"]] == list(days[::-1] if descending else days)
    assert data["meta"]["trade_date_evidence"] == {
        "basis": "returned_sector_review_trade_dates", "status": status,
        "observed_trade_dates": observed, "dated_reviewed_count": dated, "reviewed_sector_count": 2,
    }
    assert data["stats"]["avg_sector_return"] == 5.0 and not data["partial_failure"]
    assert data["leaders"][0]["avg_return"] == 10.0 and data["laggards"][0]["avg_return"] == 0.0
    freshness = body["meta"]["freshness"]
    assert freshness["as_of"] == verified
    if verified is None:
        assert freshness["status"] == "unknown" and freshness["age_seconds"] is None
        assert "不能视为同日比较" in data["summary"]
    else:
        assert freshness["status"] == "dated" and "不能视为同日比较" not in data["summary"]


def test_range_and_membership_only_do_not_gain_single_day_date_evidence(monkeypatch):
    # Membership mode bypasses the review object and creates its own provider lookup.
    monkeypatch.setattr(SectorLookupUseCase, "execute", lambda self, request: {
        "items": [SimpleNamespace(symbol="600001.SH")], "source": "zhitu",
    })
    interval = call_rotation((None, None), start_date=BEFORE, end_date=DAY)
    assert interval["success"] and interval["data"]["mode"] == "range_review"
    assert "trade_date_evidence" not in interval["data"]["meta"]
    assert interval["data"]["start_date"] == BEFORE and interval["data"]["end_date"] == DAY
    membership = call_rotation((None, None), trade_date=DAY, skip_member_detail=True)
    assert membership["success"] and membership["data"]["mode"] == "skip_member_detail"
    assert membership["data"]["trade_date"] is None and "trade_date_evidence" not in membership["data"]["meta"]
    assert membership["data"]["looked_up_count"] == 2
