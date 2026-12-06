from __future__ import annotations

from collections.abc import Callable

from cn_stock_mcp.providers.errors import ProviderError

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

        section_status: dict[str, str] = {}
        failures: list[tuple[str, ProviderError]] = []

        def load(section: str, fetch: Callable):
            try:
                rows = fetch()
            except Exception as exc:
                section_status[section] = "error"
                failures.append((section, ProviderError(
                    exc.code if isinstance(exc, ProviderError) else "INTERNAL_ERROR",
                    f"Convertible bond section could not be loaded: {section}",
                    retryable=isinstance(exc, ProviderError) and exc.retryable,
                )))
                return []
            section_status[section] = "ok" if rows else "empty"
            return rows

        def load_spot():
            rows = [adapt_cb_spot_row(row) for row in provider.get_cb_spot()]
            if max_conv_premium is not None:
                rows = [item for item in rows if item.conv_premium is not None and item.conv_premium <= max_conv_premium]
            if min_ytm is not None:
                rows = [item for item in rows if item.ytm is not None and item.ytm >= min_ytm]
            if min_double_low is not None:
                rows = [item for item in rows if item.double_low is not None and item.double_low >= min_double_low]
            if max_double_low is not None:
                rows = [item for item in rows if item.double_low is not None and item.double_low <= max_double_low]
            rows = self._sort_items(rows, sort_by, descending)
            return rows[:top_n] if top_n else rows

        def load_redeem():
            rows = [adapt_cb_redeem_row(row) for row in provider.get_cb_redeem()]
            if call_status_filter not in (None, "all"):
                rows = [item for item in rows if redeem_status_category(item.call_status) == call_status_filter]
            return rows[:top_n] if top_n else rows

        index_evidence = None
        index_price_conflict = False

        def load_index():
            nonlocal index_evidence, index_price_conflict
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
            return index

        spot = load("spot", load_spot) if "spot" in include else []
        redeem = load("redeem", load_redeem) if "redeem" in include else []
        index = load("index", load_index) if "index" in include else []
        if failures and all(status == "error" for status in section_status.values()):
            raise failures[0][1]

        summary = build_cb_summary_text(spot, redeem, index, index_price_conflict=index_price_conflict)
        if failures:
            summary += "；部分请求分区不可用：" + "、".join(section for section, _ in failures)

        result = ConvertibleBondResult(
            spot=spot,
            spot_count=len(spot),
            redeem=redeem,
            redeem_count=len(redeem),
            index=index,
            index_count=len(index),
            summary=summary,
        )
        payload = {
            **result.model_dump(),
            "section_status": section_status,
            "partial_failure": bool(failures),
            "errors": [
                {
                    "section": section, "error_code": error.code, "message": error.message,
                    "retryable": error.retryable, "provider": "akshare",
                }
                for section, error in failures
            ],
        }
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
