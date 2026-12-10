from types import SimpleNamespace

import pytest

from cn_stock_mcp.app.usecases.sector_rotation_review import SectorRotationReviewUseCase
from cn_stock_mcp.server.schemas import SectorRotationReviewRequest


DAY = "2026-05-12"


def _rotation(rows, **kwargs):
    usecase = SectorRotationReviewUseCase()

    def reviewed(request):
        row = rows[request.sector_name]
        ret, relative, sentiment = row
        return {
            "sector_name": request.sector_name, "mode": "trade_date_review",
            "trade_date": DAY, "reviewed_count": 1, "member_count": 1,
            "breadth": {
                "positive_count": int(ret is not None and ret > 0),
                "negative_count": int(ret is not None and ret < 0),
            },
            "stats": {"avg_return": ret, "avg_relative_strength": relative},
            "sentiment": {"score": sentiment},
        }

    usecase.sector_review = SimpleNamespace(execute=reviewed)
    payload = {"sector_names": list(rows), "trade_date": DAY, "top_n": 1, **kwargs}
    return usecase.execute(SectorRotationReviewRequest(**payload))


@pytest.mark.parametrize(("sort_by", "descending"), [("avg_return", False), ("avg_relative_strength", True)])
def test_summary_uses_average_return_instead_of_caller_display_sort(sort_by, descending):
    result = _rotation({
        "平均收益较高": (10.0, 1.5, 3.0), "平收但相对强弱较高": (0.0, 2.0, 3.0),
    }, sort_by=sort_by, descending=descending)
    assert [item["sector_name"] for item in result["items"]] == ["平收但相对强弱较高", "平均收益较高"]
    assert result["leaders"][0]["sector_name"] == "平均收益较高"
    assert result["laggards"][0]["sector_name"] == "平收但相对强弱较高"
    assert "平均收益最高板块 平均收益较高，最低板块 平收但相对强弱较高" in result["summary"]
    assert "主线候选 平均收益较高" in result["summary"]


def test_summary_mainline_comes_only_from_the_explicit_bucket():
    result = _rotation({"有数据的零收益": (0.0, 0.0, 0.0), "缺少收益": (None, None, 0.0)})
    assert result["buckets"]["mainline_sectors"] == []
    assert "主线候选 暂无" in result["summary"]
    assert "仅 有数据的零收益 有可用的平均收益，不作板块间收益比较" in result["summary"]
    assert "平均收益最高板块" not in result["summary"]


def test_summary_without_any_observed_returns_names_no_extrema():
    result = _rotation({"未知甲": (None, None, 0.0), "未知乙": (None, None, 0.0)})
    assert "无可用于比较的板块平均收益" in result["summary"]
    assert "未知甲" not in result["summary"] and "未知乙" not in result["summary"]
    assert "主线候选 暂无" in result["summary"]


def test_summary_does_not_invent_differences_when_all_observed_values_tie():
    result = _rotation({"甲": (0.0, 0.0, 0.0), "乙": (0.0, 0.0, 0.0)})
    assert "已观测板块的平均收益并列" in result["summary"]
    assert "平均收益最高板块" not in result["summary"] and "最低板块" not in result["summary"]
    assert "主线候选 暂无" in result["summary"]
