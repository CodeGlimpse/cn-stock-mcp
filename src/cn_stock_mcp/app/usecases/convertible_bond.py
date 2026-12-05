from __future__ import annotations

from cn_stock_mcp.app.models.convertible_bond import ConvertibleBondResult
from cn_stock_mcp.app.services.market_session import as_shanghai_time
from cn_stock_mcp.app.services.provider_router import ProviderRouter
from cn_stock_mcp.providers.adapters.akshare_convertible_bond_adapters import (
    adapt_cb_index_row,
    adapt_cb_redeem_row,
    adapt_cb_spot_row,
    build_cb_summary_text,
    redeem_status_category,
)


class ConvertibleBondUseCase:
    def __init__(self) -> None:
        self.router = ProviderRouter()

    def execute(self, request) -> dict:
        include = request.include
        sort_by = request.sort_by
        descending = request.descending
        top_n = request.top_n
        max_conv_premium = request.max_conv_premium
        min_ytm = request.min_ytm
        min_double_low = request.min_double_low
        max_double_low = request.max_double_low
        call_status_filter = request.call_status_filter
        history_n = request.history_n

        provider = self.router.get_provider("akshare")

        spot = []
        redeem = []
        index = []
        index_evidence = None
        index_price_conflict = False

        if "spot" in include:
            rows = provider.get_cb_spot()
            spot = [adapt_cb_spot_row(r) for r in rows]

            # Filter
            if max_conv_premium is not None:
                spot = [s for s in spot if s.conv_premium is not None and s.conv_premium <= max_conv_premium]
            if min_ytm is not None:
                spot = [s for s in spot if s.ytm is not None and s.ytm >= min_ytm]
            if min_double_low is not None:
                spot = [s for s in spot if s.double_low is not None and s.double_low >= min_double_low]
            if max_double_low is not None:
                spot = [s for s in spot if s.double_low is not None and s.double_low <= max_double_low]

            # Sort
            spot = self._sort_items(spot, sort_by, descending)
            if top_n:
                spot = spot[:top_n]

        if "redeem" in include:
            rows = provider.get_cb_redeem()
            redeem = [adapt_cb_redeem_row(r) for r in rows]

            if call_status_filter not in (None, "all"):
                redeem = [r for r in redeem if redeem_status_category(r.call_status) == call_status_filter]

            if top_n:
                redeem = redeem[:top_n]

        if "index" in include:
            rows = provider.get_cb_index()
            today = as_shanghai_time().date().isoformat()
            invalid_dates = future_dates = 0
            index_items = []
            for row in rows:
                point = adapt_cb_index_row(row)
                if point is None:
                    invalid_dates += 1
                elif point.date > today:
                    future_dates += 1
                else:
                    index_items.append(point)
            index = sorted(index_items, key=lambda point: point.date)[-history_n:]
            latest_date = index[-1].date if index else None
            latest_levels = {
                point.price for point in index_items if point.date == latest_date and point.price is not None
            }
            index_price_conflict = len(latest_levels) > 1
            index_evidence = {
                "scope": "dated_provider_rows",
                "invalid_date_rows": invalid_dates,
                "future_date_rows": future_dates,
                "latest_returned_date": latest_date,
                "latest_price_available": bool(index and index[-1].price is not None and not index_price_conflict),
                "latest_price_conflict": index_price_conflict,
            }

        summary = build_cb_summary_text(spot, redeem, index, index_price_conflict=index_price_conflict)

        result = ConvertibleBondResult(
            spot=spot,
            spot_count=len(spot),
            redeem=redeem,
            redeem_count=len(redeem),
            index=index,
            index_count=len(index),
            summary=summary,
        )
        payload = result.model_dump()
        if index_evidence is not None:
            payload["index_evidence"] = index_evidence
        return payload

    @staticmethod
    def _sort_items(items: list, key: str, descending: bool = True) -> list:
        """Sort spot items by a given attribute."""
        key_map = {
            "double_low": "double_low",
            "conv_premium": "conv_premium",
            "ytm": "ytm",
            "change_percent": "change_percent",
            "turnover": "turnover",
            "remaining_years": "remaining_years",
        }
        attr = key_map.get(key, "double_low")

        def _get_val(item):
            v = getattr(item, attr, None)
            if v is None:
                return float("inf") if not descending else float("-inf")
            return v

        return sorted(items, key=_get_val, reverse=descending)
