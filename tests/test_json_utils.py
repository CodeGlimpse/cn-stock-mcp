import json

from cn_stock_mcp.infra.json_utils import dumps_json


def test_dumps_json_converts_non_finite_numbers_to_null():
    payload = json.loads(dumps_json({"nan": float("nan"), "inf": float("inf")}))
    assert payload == {"nan": None, "inf": None}


def test_finite_json_numbers_remain_numbers_without_coercing_decimal_text():
    from decimal import Decimal

    payload = json.loads(dumps_json({
        "quote": {"price": 99.5, "change": -0.125, "open": -0.0},
        "invalid": [float("nan"), float("inf"), float("-inf")],
        "formatted": ["0.000100", Decimal("1.234500"), "000001.SZ"],
        "count": 2,
        "known": False,
    }))
    assert payload["quote"] == {"price": 99.5, "change": -0.125, "open": -0.0}
    assert all(isinstance(value, float) for value in payload["quote"].values())
    assert payload["invalid"] == [None, None, None]
    assert payload["formatted"] == ["0.000100", "1.234500", "000001.SZ"]
    assert payload["count"] == 2
    assert payload["known"] is False
