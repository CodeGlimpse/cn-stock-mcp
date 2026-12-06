from datetime import date, datetime
import time
from collections.abc import Mapping

from cn_stock_mcp.app.services.fallback import run_with_fallback_meta
from cn_stock_mcp.app.services.market_session import as_shanghai_time
from cn_stock_mcp.app.services.provider_router import ProviderRouter
from cn_stock_mcp.app.services.provider_types import ProviderSelection
from cn_stock_mcp.app.services.symbol_resolver import SymbolResolver
from cn_stock_mcp.providers.errors import ProviderError


def _observed_daily_time(item) -> datetime | None:
    value = item.get("time") if isinstance(item, Mapping) else getattr(item, "time", None)
    if not isinstance(value, str):
        return None
    try:
        if date.fromisoformat(value[:10]).isoformat() != value[:10]:
            return None
        if len(value) == 10 or value[10] in {"T", " "}:
            return as_shanghai_time(datetime.fromisoformat(value))
    except (ValueError, OverflowError):
        return None
    return None


class StockHistoryUseCase:
    def __init__(self) -> None:
        self.router = ProviderRouter()
        self.resolver = SymbolResolver()

    def execute(self, request):
        started_at = time.perf_counter()
        resolved = self.resolver.resolve(request.symbol, request.sec_type)
        # Existing minute and index routes do not apply a stock adjustment.
        # Keep their longstanding unadjusted result, but report that mode;
        # echoing a requested adjustment as applied is not an observation.
        adjustment_reason = (
            "index_unadjusted_only" if resolved.sec_type == "index"
            else "intraday_unadjusted_only" if request.interval in {"5m", "15m", "30m", "60m"}
            else None
        )
        effective_adjust = "none" if adjustment_reason else request.adjust
        preference = list(getattr(request, "provider_preference", None) or [])
        if preference:
            ordered = list(dict.fromkeys(preference))
            selection = self.router.filter_selection(
                ProviderSelection(primary=ordered[0], fallback=ordered[1:])
            )
        else:
            selection = self.router.choose_provider(
                tool_name="stock_history",
                symbol=resolved.symbol,
                sec_type=resolved.sec_type,
                preferred=getattr(request, "provider", None),
            )
        bounded_daily = request.interval == "1d" and bool(request.start_date or request.end_date)
        start = date.fromisoformat(request.start_date) if bounded_daily and request.start_date else None
        end = date.fromisoformat(request.end_date) if bounded_daily and request.end_date else None
        excluded_rows = 0

        def load(provider):
            nonlocal excluded_rows
            rows = provider.get_history(
                symbol=resolved.symbol,
                sec_type=resolved.sec_type,
                interval=request.interval,
                start=request.start_date,
                end=request.end_date,
                limit=request.limit,
                adjust=effective_adjust,
            )
            if not bounded_daily or not rows:
                return rows
            matched = []
            for row in rows:
                observed = _observed_daily_time(row)
                if observed is None or (start and observed.date() < start) or (end and observed.date() > end):
                    excluded_rows += 1
                else:
                    matched.append((observed, row))
            matched.sort(key=lambda pair: pair[0])
            return [row for _, row in matched[-request.limit:]]

        items, fallback_meta = run_with_fallback_meta(
            self.router, selection, load, should_fallback_result=lambda value: not value,
        )
        if not items:
            # An empty result from one provider does not establish that
            # history is absent when another attempted provider failed.
            if fallback_meta.last_error is not None:
                error = fallback_meta.last_error
                raise ProviderError(error["error_code"], error["message"], retryable=error["retryable"])
            if excluded_rows:
                raise ProviderError(
                    "PROVIDER_BAD_RESPONSE",
                    f"No returned history bars for {resolved.symbol} have a verifiable date in the requested range",
                    retryable=True,
                )
            raise ProviderError(
                "PROVIDER_EMPTY",
                f"No history returned for {resolved.symbol} from enabled providers",
                retryable=True,
            )
        provider_used = fallback_meta.final_provider or selection.primary
        latency_ms = int((time.perf_counter() - started_at) * 1000)
        meta = {
            "selected_primary": fallback_meta.selected_primary,
            "selected_fallback": fallback_meta.selected_fallback,
            "attempted": fallback_meta.attempted,
            "final_provider": fallback_meta.final_provider,
            "used_fallback": fallback_meta.used_fallback,
            "provider_used": provider_used,
            "fallback_chain": [selection.primary, *selection.fallback],
            "latency_ms": latency_ms,
        }

        if effective_adjust != request.adjust:
            meta["adjustment"] = {
                "requested": request.adjust,
                "applied": effective_adjust,
                "status": "downgraded_unadjusted",
                "reason": adjustment_reason,
            }

        if bounded_daily:
            meta["date_scope"] = {
                "basis": "observed_daily_bar_date",
                "timezone": "Asia/Shanghai",
                "start_date": start.isoformat() if start else None,
                "end_date": end.isoformat() if end else None,
                "excluded_rows_across_attempts": excluded_rows,
            }

        if request.interval in {"1w", "1M"}:
            # Only AKShare's stock route fetches daily bars and aggregates
            # within this project. Zhitu and AKShare index/fund use interval
            # endpoints whose constituents or boundary behavior are opaque.
            locally_aggregated = resolved.sec_type == "stock" and provider_used == "akshare"
            meta["bar_origin"] = "local_daily_aggregation" if locally_aggregated else "provider_interval"
        else:
            locally_aggregated = False
        if locally_aggregated:
            meta.update(
                {
                    "derived_from": "1d",
                    "aggregation": "calendar_week" if request.interval == "1w" else "calendar_month",
                    "limit_applied_after_aggregation": True,
                    "partial_period_at_range_edges": bool(request.start_date or request.end_date),
                }
            )

        return {
            "symbol": resolved.symbol,
            "sec_type": resolved.sec_type,
            "interval": request.interval,
            "start_date": request.start_date,
            "end_date": request.end_date,
            "adjust": effective_adjust,
            "items": items,
            "count": len(items),
            "source": provider_used,
            "meta": meta,
        }
