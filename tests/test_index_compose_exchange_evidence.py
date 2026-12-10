"""Exercise source exchange qualification through real CSI workbook parsing and MCP."""
from importlib import import_module
from io import BytesIO
from types import SimpleNamespace

import pytest

from cn_stock_mcp.server.mcp_server import create_server


@pytest.fixture(params=[False, True], ids=["weight-workbook", "constituents-fallback"])
def compose(request, akshare_fixture_http):
    akshare = pytest.importorskip("akshare")
    Workbook = pytest.importorskip("openpyxl").Workbook
    use_fallback = request.param
    index_code = "C90001"
    hits = []
    rows = []

    def get(url):
        name = url.rsplit("/", 1)[-1]
        assert name in {index_code + "closeweight.xls", index_code + "cons.xls"}
        hits.append(name)
        weighted = name.endswith("closeweight.xls")
        book = Workbook()
        sheet = book.active
        columns = [
            "日期", "指数代码", "指数名称", "指数英文名称", "成分券代码", "成分券名称",
            "成分券英文名称", "交易所", "交易所英文名称",
        ]
        sheet.append([*columns, "权重"] if weighted else columns)
        workbook_code = "C90002" if use_fallback and weighted else index_code
        for code, name, venue, venue_en, weight in rows:
            cells = [20261209, workbook_code, "合成指数", "Synthetic CSI index", code, name,
                     "Fixture constituent", venue, venue_en]
            sheet.append([*cells, weight] if weighted else cells)
        binary = BytesIO()
        book.save(binary)
        return SimpleNamespace(content=binary.getvalue())

    modules = {func.__module__ for func in (
        akshare.index_stock_cons_weight_csindex, akshare.index_stock_cons_csindex,
    )}
    for name in modules:
        akshare_fixture_http(import_module(name), get=get)

    def call(fixture):
        rows[:] = fixture
        hits.clear()
        result = create_server(profile_override="full").call_tool(
            "index_compose", {"index_code": index_code, "sort_by": "weight"},
        )
        assert result["success"], result
        data = result["data"]
        assert data["used_fallback_endpoint"] is use_fallback
        assert hits == [index_code + "closeweight.xls"] + ([index_code + "cons.xls"] if use_fallback else [])
        return data, use_fallback

    return call


def test_workbook_venue_overrides_guess_and_keeps_observations(compose):
    data, fallback = compose([
        (920123, "北交样本", "北京证券交易所", "Beijing Stock Exchange", 30),
        (900919, "沪B样本", "上海证券交易所", "Shanghai Stock Exchange", 20),
        (920124, "英文北交", None, "Beijing Stock Exchange", 15),
        (700, "非沪深样本", "香港联合交易所", "Hong Kong Stock Exchange", 10),
        (920125, "两个市场冲突", "北京证券交易所", "Shenzhen Stock Exchange", 9),
        (600010, "沪A样本", "上海证券交易所", None, 8),
        (9, "深A样本", None, None, 5),
        (123456, "未知代码", None, None, 3),
        (200123, "深B零权重", None, None, 0),
        (600011, "已标注非境内冲突", "上海证券交易所", "Hong Kong Stock Exchange", 0),
    ])
    assert [item["date"] for item in data["items"]] == ["2026-12-09"] * 10
    assert [item["weight"] for item in data["items"]] == (
        [None] * 10 if fallback else [30, 20, 15, 10, 9, 8, 5, 3, 0, 0]
    )
    assert data["summary"]["total_weight"] == (None if fallback else 100)
    assert [(row["symbol"], row["exchange"]) for row in data["items"]] == [
        ("920123.BJ", "北京证券交易所"),
        ("900919.SH", "上海证券交易所"),
        ("920124.BJ", "Beijing Stock Exchange"),
        ("000700", "香港联合交易所"),
        ("920125", "北京证券交易所"),
        ("600010.SH", "上海证券交易所"),
        ("000009.SZ", None),
        ("123456", None),
        ("200123.SZ", None),
        ("600011", "上海证券交易所"),
    ]


def test_existing_mainland_symbols_and_weight_order_stay_the_same(compose):
    data, fallback = compose([
        (600010, "沪A样本", "上海证券交易所", "Shanghai Stock Exchange", 75),
        (9, "深A样本", "深圳证券交易所", "Shenzhen Stock Exchange", 25),
    ])
    assert [(row["symbol"], row["exchange"], row["weight"]) for row in data["items"]] == [
        ("600010.SH", "上海证券交易所", None if fallback else 75),
        ("000009.SZ", "深圳证券交易所", None if fallback else 25),
    ]
