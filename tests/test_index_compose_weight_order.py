import pytest

from cn_stock_mcp.app.usecases.index_compose import IndexComposeUseCase
from cn_stock_mcp.server.schemas import IndexComposeRequest


class Fixture:
    def _require_ak(self):
        return self

    def _call_ak_quietly(self, fn, **kwargs):
        return fn(**kwargs)

    def index_stock_cons_weight_csindex(self, symbol):
        assert symbol == "000300"
        return self

    def to_dict(self, orient):
        return [
            {"成分券代码": "600001", "成分券名称": "Small", "权重": 1.0},
            {"成分券代码": "600002", "成分券名称": "Largest", "权重": 3.0},
            {"成分券代码": "600003", "成分券名称": "Unknown"},
            {"成分券代码": "600004", "成分券名称": "Nonfinite", "权重": float("nan")},
        ]


@pytest.mark.parametrize(("include_weight", "descending", "expected_symbol", "weight"), [
    (False, True, "600002.SH", None),
    (True, True, "600002.SH", 3.0),
    (True, False, "600001.SH", 1.0),
    (False, False, "600001.SH", None),
])
def test_index_compose_orders_by_known_weight_before_display_projection(
    monkeypatch, include_weight, descending, expected_symbol, weight,
):
    uc = IndexComposeUseCase()
    monkeypatch.setattr(uc.router, "get_provider", lambda name: Fixture())
    result = uc.execute(IndexComposeRequest(index_code="000300", sort_by="weight", top_n=1,
        include_weight=include_weight, descending=descending))
    assert [row["symbol"] for row in result["items"]] == [expected_symbol]
    assert result["items"][0]["weight"] == weight
    assert result["summary"]["total_weight"] == weight
