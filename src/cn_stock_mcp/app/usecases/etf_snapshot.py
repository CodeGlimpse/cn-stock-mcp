from __future__ import annotations

from collections.abc import Callable
from typing import TypeVar

from cn_stock_mcp.app.models.etf_snapshot import ETFNAVItem, ETFSnapshotResult
from cn_stock_mcp.app.services.provider_router import ProviderRouter
from cn_stock_mcp.infra.time_utils import normalize_qualified_search_symbol
from cn_stock_mcp.providers.errors import ProviderError
from cn_stock_mcp.providers.adapters.akshare_etf_snapshot_adapters import (
    adapt_etf_nav_row,
    adapt_etf_scale_row,
    adapt_etf_spot_row,
    build_etf_snapshot_summary_text,
    format_etf_symbol,
)


_T = TypeVar("_T")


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

        sections: dict[str, str] = {}
        failures: list[tuple[str, ProviderError]] = []

        def load(section: str, fetch: Callable[[], list[_T]]) -> list[_T]:
            try:
                rows = fetch()
            except Exception as exc:
                sections[section] = "error"
                failures.append((section, ProviderError(
                    exc.code if isinstance(exc, ProviderError) else "INTERNAL_ERROR",
                    f"ETF snapshot section could not be loaded: {section}",
                    retryable=isinstance(exc, ProviderError) and exc.retryable,
                )))
                return []
            sections[section] = "ok" if rows else "empty"
            return rows

        def load_spot():
            items = [item for row in provider.get_etf_spot_em()
                     if matches((item := adapt_etf_spot_row(row)).symbol)]
            if min_discount is not None:
                items = [item for item in items if item.discount_rate is not None and item.discount_rate >= min_discount]
            if max_discount is not None:
                items = [item for item in items if item.discount_rate is not None and item.discount_rate <= max_discount]
            items = self._sort_items(items, sort_by, descending)
            return items[:top_n] if top_n else items

        spot = load("spot", load_spot) if "spot" in include else []
        scale = []
        if "scale" in include:
            scale_date = request.scale_date
            if scale_date is None:
                sections["scale"] = "date_required"
                failures.append(("scale", ProviderError(
                    "INVALID_ARGUMENT", "scale_date is required for ETF share statistics", retryable=False,
                )))
            else:
                def load_scale():
                    rows = [adapt_etf_scale_row(row) for row in
                            provider.get_etf_scale_sse(date=scale_date.replace("-", ""))]
                    dated = [item for item in rows if item.date == scale_date]
                    if rows and not dated:
                        raise ProviderError("PROVIDER_UNAVAILABLE", "No rows for requested scale_date", retryable=True)
                    return [item for item in dated if matches(item.symbol)]

                scale = load("scale", load_scale)
        nav = []
        nav_latest_day_rows: list[ETFNAVItem] | None = None
        nav_unknown_date_count = 0
        if "nav" in include:
            # The code-only NAV endpoint must not attribute data to a
            # different exchange from the requested instrument.
            if len(code) == 6 and code.isascii() and code.isdigit() and matches(format_etf_symbol(code)):
                def load_nav() -> list[ETFNAVItem]:
                    nonlocal nav_latest_day_rows, nav_unknown_date_count
                    rows = provider.get_etf_nav(fund=code)
                    dated = [item for row in rows if (item := adapt_etf_nav_row(row)) is not None]
                    nav_unknown_date_count = len(rows) - len(dated)
                    if rows and not dated:
                        raise ProviderError(
                            "PROVIDER_UNAVAILABLE", "No ETF NAV rows with a verified date", retryable=True,
                        )
                    # AKShare can sort undated rows after the latest valid day.
                    # Apply the history limit only to dated observations.
                    ordered = sorted(dated, key=lambda item: item.date)
                    if ordered:
                        latest_day = ordered[-1].date
                        nav_latest_day_rows = [item for item in ordered if item.date == latest_day]
                    return ordered[-history_n:]

                nav = load("nav", load_nav)
            else:
                sections["nav"] = "not_applicable"

        if failures and not any(status in {"ok", "empty"} for status in sections.values()):
            raise failures[0][1]

        summary = build_etf_snapshot_summary_text(spot, scale, nav, nav_latest_day_rows=nav_latest_day_rows)
        if nav_unknown_date_count:
            summary += f"；{nav_unknown_date_count}条净值记录日期不可用，未计入历史"
        if failures:
            summary += "；部分请求分区不可用：" + "、".join(section for section, _ in failures)

        result = ETFSnapshotResult(
            spot=spot,
            spot_count=len(spot),
            scale=scale,
            scale_count=len(scale),
            nav=nav,
            nav_count=len(nav),
            summary=summary,
        )
        return {
            **result.model_dump(),
            "section_status": sections,
            "requested_scale_date": request.scale_date if "scale" in include else None,
            "partial_failure": bool(failures),
            **({"nav_unknown_date_count": nav_unknown_date_count} if nav_unknown_date_count else {}),
            "errors": [
                {
                    "section": section, "error_code": error.code, "message": error.message,
                    "retryable": error.retryable, "provider": "akshare",
                }
                for section, error in failures
            ],
        }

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
