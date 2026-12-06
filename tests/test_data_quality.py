from cn_stock_mcp.app.services.data_quality import build_data_quality


def test_data_quality_reports_fallback_partial_failure_and_stale_flags():
    quality = build_data_quality(
        {
            "items": [],
            "count": 0,
            "partial_failure": True,
            "meta": {
                "used_fallback": True,
                "stale": True,
                "missing_fields": ["items.0.price"],
            },
        },
        {"status": "realtime", "age_seconds": 3600},
    )

    assert quality["schema"] == "data_quality_v1"
    assert quality["label"] == "low"
    assert quality["score"] < 60
    assert set(quality["flags"]) >= {
        "provider_fallback",
        "partial_failure",
        "stale_cache",
        "empty_result",
        "missing_fields",
        "aged_data",
    }


def test_data_quality_detects_anomalous_values_and_unknown_freshness():
    quality = build_data_quality(
        {"value": float("nan"), "meta": {}},
        {"status": "unknown", "age_seconds": None},
    )

    assert quality["factors"]["anomaly_count"] == 1
    assert "anomalous_values" in quality["flags"]
    assert "freshness_unknown" in quality["flags"]


def test_data_quality_detects_per_symbol_fallback_and_errors():
    quality = build_data_quality(
        {
            "items": [{"symbol": "600519.SH"}],
            "errors": [{"symbol": "000858.SZ", "error_code": "PROVIDER_TIMEOUT"}],
            "meta": {
                "per_symbol": {
                    "600519.SH": {"used_fallback": True},
                },
            },
        },
        {"status": "realtime", "age_seconds": 2},
    )

    assert "provider_fallback" in quality["flags"]
    assert "partial_failure" in quality["flags"]


def test_data_quality_detects_empty_named_sections_by_count():
    quality = build_data_quality(
        {
            "summary": [],
            "summary_count": 0,
            "detail": [],
            "detail_count": 0,
        },
        {"status": "unknown", "age_seconds": None},
    )

    assert quality["factors"]["empty_result"] is True
    assert "empty_result" in quality["flags"]


def test_data_quality_downgrades_records_with_only_empty_market_values():
    quality = build_data_quality(
        {"items": [{"symbol": "600519.SH", "price": None, "change_percent": ""}], "count": 1},
        {"status": "realtime", "age_seconds": 1},
    )

    assert quality["factors"]["empty_record_count"] == 1
    assert "empty_records" in quality["flags"]
    assert quality["label"] != "high"


def test_data_quality_flags_impossible_market_values():
    quality = build_data_quality(
        {"items": [{"symbol": "600519.SH", "price": -1, "low": 12, "high": 10}]},
        {"status": "realtime", "age_seconds": 1},
    )

    assert "semantic_anomalies" in quality["flags"]
    assert quality["factors"]["semantic_anomaly_count"] >= 2
    assert quality["label"] != "high"


def test_section_placeholders_and_provider_failures_do_not_imply_empty_result():
    supplied = {
        "spot": [{"price": 100}], "spot_count": 1,
        "redeem": [], "redeem_count": 0, "index": [], "index_count": 0,
    }
    for sections in ({"spot": "ok"}, {"spot": "ok", "redeem": "error"}):
        result = build_data_quality({
            **supplied, "section_status": sections, "partial_failure": "redeem" in sections,
        })
        assert not result["factors"]["empty_result"]
        assert ("partial_failure" in result["flags"]) is ("redeem" in sections)

    genuinely_empty = build_data_quality({**supplied, "section_status": {"spot": "ok", "index": "empty"}})
    assert genuinely_empty["factors"]["empty_result"]


def test_section_quality_preserves_empty_filtered_and_inapplicable_displays():
    data = {"option_list": [], "option_list_count": 0, "futures_spot": [], "futures_spot_count": 0}
    for statuses in ({"option_list.SSE": "ok"}, {"option_list": "not_applicable"}):
        assert build_data_quality({**data, "section_status": statuses})["factors"]["empty_result"]
    data["option_list"] = [{"price": 1}]
    data["option_list_count"] = 1
    assert not build_data_quality({**data, "section_status": {"option_list.SSE": "ok"}})["factors"]["empty_result"]
