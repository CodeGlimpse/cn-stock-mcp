from datetime import date, datetime
import time
from collections.abc import Mapping
from math import isfinite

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


def _daily_values(item) -> tuple:
    # Compare the actual candle values, not the formatting of the date.
    fields = ("open", "high", "low", "close", "volume", "turnover", "prev_close")
    return tuple(item.get(name) if isinstance(item, Mapping) else getattr(item, name, None) for name in fields)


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
        daily = request.interval == "1d"
        bounded_daily = daily and bool(request.start_date or request.end_date)
        start = date.fromisoformat(request.start_date) if bounded_daily and request.start_date else None
        end = date.fromisoformat(request.end_date) if bounded_daily and request.end_date else None
        excluded_rows = duplicate_rows = conflicting_attempts = unobserved_rows = 0

        def load(provider):
            nonlocal excluded_rows, duplicate_rows, conflicting_attempts, unobserved_rows
            fetch = getattr(provider, "get_daily_history_for_validation", None) if daily else None
            rows = (fetch or provider.get_history)(
                symbol=resolved.symbol,
                sec_type=resolved.sec_type,
                interval=request.interval,
                start=request.start_date,
                end=request.end_date,
                limit=request.limit,
                adjust=effective_adjust,
            )
            if not daily or not rows:
                return rows
            matched = []
            sessions: dict[date, tuple] = {}
            for row in rows:
                observed = _observed_daily_time(row)
                day = observed.date() if observed is not None else None
                if bounded_daily and (day is None or (start and day < start) or (end and day > end)):
                    excluded_rows += 1
                    continue
                values = _daily_values(row)
                # A previous close alone can be derived from an earlier
                # session. It does not establish an observation on this day.
                if not any(type(value) in (int, float) and isfinite(value) for value in values[:-1]):
                    unobserved_rows += 1
                    continue
                if day is not None:
                    if day in sessions:
                        if values != sessions[day]:
                            conflicting_attempts += 1
                            raise ProviderError(
                                "PROVIDER_BAD_RESPONSE",
                                "History source returned conflicting daily bars for one Shanghai session",
                                retryable=True,
                            )
                        duplicate_rows += 1
                        continue
                    sessions[day] = values
                matched.append((observed, row))
            if bounded_daily:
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
            if unobserved_rows:
                raise ProviderError(
                    "PROVIDER_BAD_RESPONSE",
                    f"No returned daily history bars for {resolved.symbol} have usable market observations",
                    retryable=True,
                )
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

        if unobserved_rows:
            meta["unobserved_daily_rows_across_attempts"] = unobserved_rows
        if duplicate_rows:
            meta["duplicate_daily_rows_across_attempts"] = duplicate_rows
        if conflicting_attempts:
            meta["attempts_with_conflicting_daily_bars"] = conflicting_attempts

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
