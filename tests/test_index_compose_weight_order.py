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
            {"指数代码": "000300", "成分券代码": "600001", "成分券名称": "Small", "权重": 1.0},
            {"指数代码": "000300", "成分券代码": "600002", "成分券名称": "Largest", "权重": 3.0},
            {"指数代码": "000300", "成分券代码": "600003", "成分券名称": "Unknown"},
            {"指数代码": "000300", "成分券代码": "600004", "成分券名称": "Nonfinite", "权重": float("nan")},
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


@pytest.mark.parametrize("primary", [
    [],
    [{"指数代码": "000905", "成分券代码": "600999", "权重": 97.0}],
    [{"指数代码": "000300", "成分券代码": "000nan", "权重": 97.0}],
])
def test_index_compose_uses_constituent_fallback_after_unusable_weight_rows(monkeypatch, primary):
    from types import SimpleNamespace

    calls = []
    class WorkbookFixture(Fixture):
        def index_stock_cons_weight_csindex(self, symbol):
            calls.append(("weights", symbol))
            return SimpleNamespace(to_dict=lambda **_kwargs: primary)

        def index_stock_cons_csindex(self, symbol):
            calls.append(("members", symbol))
            return SimpleNamespace(to_dict=lambda **_kwargs: [
                {"指数代码": "0300.0", "成分券代码": "0001.0"},
                {"指数代码": "000905", "成分券代码": "600999"},
            ])

    use_case = IndexComposeUseCase()
    monkeypatch.setattr(use_case.router, "get_provider", lambda _: WorkbookFixture())
    result = use_case.execute(IndexComposeRequest(index_code="000300.SH"))
    assert [row["symbol"] for row in result["items"]] == ["000001.SZ"]
    assert result["items"][0]["index_code"] == "000300" and result["items"][0]["weight"] is None
    assert result["used_fallback_endpoint"] is True
    weight_evidence, member_evidence = result["endpoint_evidence"]
    assert weight_evidence["status"] == ("no_matching_rows" if primary else "empty_rows")
    assert member_evidence["matched_rows"] == 1 and member_evidence["discarded_rows"] == 1
    assert calls == [("weights", "000300"), ("members", "000300")]


def test_index_compose_rejects_all_unbound_rows_without_claiming_zero_members(monkeypatch):
    from types import SimpleNamespace
    from cn_stock_mcp.providers.errors import ProviderError

    class Unbound(Fixture):
        def index_stock_cons_csindex(self, symbol):
            return SimpleNamespace(to_dict=lambda **_kwargs: [{"成分券代码": "600001"}])

        index_stock_cons_weight_csindex = index_stock_cons_csindex

    use_case = IndexComposeUseCase()
    monkeypatch.setattr(use_case.router, "get_provider", lambda _: Unbound())
    with pytest.raises(ProviderError) as error:
        use_case.execute(IndexComposeRequest(index_code="000300"))
    assert error.value.code == "PROVIDER_UNAVAILABLE" and error.value.retryable


def test_index_compose_preserves_valid_weight_rows_in_mixed_workbook(monkeypatch):
    from types import SimpleNamespace

    class Mixed(Fixture):
        def index_stock_cons_weight_csindex(self, symbol):
            assert symbol == "H30033"
            return SimpleNamespace(to_dict=lambda **_kwargs: [
                {"指数代码": "H30033", "成分券代码": "000002", "权重": 0.0},
                {"指数代码": "000905", "成分券代码": "600999", "权重": 97.0},
                {"指数代码": "H30033", "成分券代码": "000nan", "权重": 1000.0},
            ])

        def index_stock_cons_csindex(self, symbol):
            pytest.fail("usable weighted workbook should not trigger fallback")

    use_case = IndexComposeUseCase()
    monkeypatch.setattr(use_case.router, "get_provider", lambda _: Mixed())
    result = use_case.execute(IndexComposeRequest(index_code="H30033", top_n=1))
    assert [row["symbol"] for row in result["items"]] == ["000002.SZ"]
    assert result["items"][0]["weight"] == 0.0 and not result["used_fallback_endpoint"]
    assert result["endpoint_evidence"][0]["discarded_rows"] == 2


@pytest.mark.parametrize(("top_n", "include_weight", "subset", "weight"), [
    (2, True, True, 90.0),
    (2, False, True, None),
    (4, True, False, 95.0),
])
def test_index_compose_summary_labels_actual_truncation_of_verified_rows(monkeypatch, top_n, include_weight, subset, weight):
    class SameDateWorkbook(Fixture):
        def to_dict(self, orient):
            day = "2026-07-01"
            return [
                {"日期": day, "指数代码": "000300", "成分券代码": "600001", "权重": 65},
                {"日期": day, "指数代码": "000905", "成分券代码": "600999", "权重": 1000},
                {"日期": day, "指数代码": "000300", "成分券代码": "600002", "权重": 25},
                {"日期": day, "指数代码": "000300", "成分券代码": "000001", "权重": 5},
                {"日期": day, "指数代码": "000300", "成分券代码": "920300", "权重": 0},
            ]

    use_case = IndexComposeUseCase()
    monkeypatch.setattr(use_case.router, "get_provider", lambda _: SameDateWorkbook())
    result = use_case.execute(IndexComposeRequest(index_code="000300", top_n=top_n, include_weight=include_weight))
    assert result["endpoint_evidence"][0]["matched_rows"] == 4
    assert result["endpoint_evidence"][0]["discarded_rows"] == 1
    assert not result["used_fallback_endpoint"]
    assert [row["symbol"] for row in result["items"]] == ["600001.SH", "600002.SH", "000001.SZ", "920300.BJ"][:top_n]
    assert result["summary"]["constituent_count"] == top_n
    assert result["summary"]["as_of_date"] == "2026-07-01"
    assert result["summary"]["total_weight"] == weight
    if subset:
        assert "按 top_n 返回成分样本 2/4 条" in result["summary_text"]
        if include_weight:
            assert "样本总权重90.00%" in result["summary_text"]
        else:
            assert "权重" not in result["summary_text"]
    else:
        assert "成分股4只" in result["summary_text"]
        assert "按 top_n" not in result["summary_text"]
