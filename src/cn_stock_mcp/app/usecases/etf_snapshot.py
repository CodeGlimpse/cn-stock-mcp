from __future__ import annotations

from cn_stock_mcp.app.models.etf_snapshot import ETFSnapshotResult
from cn_stock_mcp.app.services.provider_router import ProviderRouter
from cn_stock_mcp.infra.time_utils import normalize_qualified_search_symbol
from cn_stock_mcp.providers.adapters.akshare_etf_snapshot_adapters import (
    adapt_etf_nav_row,
    adapt_etf_scale_row,
    adapt_etf_spot_row,
    build_etf_snapshot_summary_text,
    format_etf_symbol,
)


class ETFSnapshotUseCase:
    def __init__(self) -> None:
        self.router = ProviderRouter()

    def execute(self, request) -> dict:
        include = request.include
        sort_by = request.sort_by
        descending = request.descending
        top_n = request.top_n
        min_discount = request.min_discount
        max_discount = request.max_discount
        history_n = request.history_n

        requested = request.symbol
        qualified = normalize_qualified_search_symbol(requested) if requested is not None else None
        code = qualified.split(".", 1)[0] if qualified else (requested or "").strip()

        def matches(symbol: str) -> bool:
            if requested is None:
                return True
            if qualified is not None:
                return symbol == qualified
            return bool(code) and symbol.split(".", 1)[0] == code

        provider = self.router.get_provider("akshare")

        spot = []
        scale = []
        nav = []

        if "spot" in include:
            rows = provider.get_etf_spot_em()
            spot = [item for row in rows if matches((item := adapt_etf_spot_row(row)).symbol)]

            # Filter by discount rate
            if min_discount is not None:
                spot = [s for s in spot if s.discount_rate is not None and s.discount_rate >= min_discount]
            if max_discount is not None:
                spot = [s for s in spot if s.discount_rate is not None and s.discount_rate <= max_discount]

            # Sort
            spot = self._sort_items(spot, sort_by, descending)
            if top_n:
                spot = spot[:top_n]

        if "scale" in include:
            rows = provider.get_etf_scale_sse()
            scale = [item for row in rows if matches((item := adapt_etf_scale_row(row)).symbol)]

        # The NAV endpoint accepts a code only. A mismatched exchange would
        # otherwise be discarded and return data for a different identity.
        if ("nav" in include and len(code) == 6 and code.isascii() and code.isdigit()
                and matches(format_etf_symbol(code))):
            rows = provider.get_etf_nav(fund=code)
            nav_items = [adapt_etf_nav_row(r) for r in rows]
            nav = nav_items[-history_n:]

        summary = build_etf_snapshot_summary_text(spot, scale, nav)

        result = ETFSnapshotResult(
            spot=spot,
            spot_count=len(spot),
            scale=scale,
            scale_count=len(scale),
            nav=nav,
            nav_count=len(nav),
            summary=summary,
        )
        return result.model_dump()

    @staticmethod
    def _sort_items(items: list, key: str, descending: bool = True) -> list:
        """Sort spot items by a given attribute."""
        key_map = {
            "turnover": "turnover",
            "change_percent": "change_percent",
            "discount_rate": "discount_rate",
            "main_net_inflow": "main_net_inflow",
            "volume": "volume",
            "total_market_cap": "total_market_cap",
        }
        attr = key_map.get(key, "turnover")

        def _get_val(item):
            v = getattr(item, attr, None)
            if v is None:
                return float("-inf") if descending else float("inf")
            return v

        return sorted(items, key=_get_val, reverse=descending)
