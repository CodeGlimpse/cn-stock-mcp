from cn_stock_mcp.infra.time_utils import normalize_qualified_search_symbol


def sh_mainboard_daily_volume_unit(symbol: str, final_provider: str | None) -> str | None:
    """Return only the verified native convention for Shanghai mainboard daily stock bars."""
    canonical = normalize_qualified_search_symbol(symbol)
    if canonical and canonical.endswith(".SH") and canonical.startswith(("600", "601", "603", "605")):
        return {"zhitu": "lots", "akshare": "shares"}.get(final_provider)
    return None
