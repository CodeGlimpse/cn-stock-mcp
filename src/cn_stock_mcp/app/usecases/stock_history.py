from datetime import date, datetime
import time
from collections.abc import Mapping
import re

from cn_stock_mcp.app.models.bar import has_observed_daily_bar
from cn_stock_mcp.app.services.fallback import run_with_fallback_meta
from cn_stock_mcp.app.services.market_data_units import sh_mainboard_daily_volume_unit
from cn_stock_mcp.app.services.market_session import as_shanghai_time
from cn_stock_mcp.app.services.provider_router import ProviderRouter
from cn_stock_mcp.app.services.provider_types import ProviderSelection
from cn_stock_mcp.app.services.symbol_resolver import SymbolResolver
from cn_stock_mcp.infra.time_utils import normalize_qualified_search_symbol, normalize_symbol
from cn_stock_mcp.providers.errors import ProviderError


def _calendar_day_bound(value: str | None) -> date | None:
    if value is None:
        return None
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return None
    if value in (parsed.isoformat(), parsed.isoformat().replace("-", "")):
        return parsed
    return None


def _intraday_clock_bound(value: str | None) -> datetime | None:
    # Zhitu documents minute bounds as Shanghai YYYYMMDDhhmmss.
    if value is None or len(value) != 14 or not value.isascii() or not value.isdigit():
        return None
    try:
        parsed = datetime.strptime(value, "%Y%m%d%H%M%S")
    except ValueError:
        return None
    return as_shanghai_time(parsed)


def _observed_bar_time(item, *, allow_date_only: bool = True) -> datetime | None:
    value = item.get("time") if isinstance(item, Mapping) else getattr(item, "time", None)
    if not isinstance(value, str):
        return None
    try:
        if not allow_date_only:
            # Accept basic or extended ISO dates and times, but require at
            # least minute precision instead of assuming missing time parts.
            if not re.match(r"(?:[0-9]{4}-[0-9]{2}-[0-9]{2}|[0-9]{8})[T ][0-9]{2}:?[0-9]{2}", value):
                return None
            return as_shanghai_time(datetime.fromisoformat(value))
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
        if request.sec_type and (qualified := normalize_qualified_search_symbol(request.symbol)):
            inferred = self.resolver.resolve(request.symbol, None).sec_type
            # The resolver's default "stock" is not positive identity evidence
            # for arbitrary qualified codes. Require the known stock market
            # inferred from a bare code to agree with the explicit exchange.
            known_type = inferred in {"index", "fund"} or (
                inferred == "stock" and normalize_symbol(qualified.split(".", 1)[0]) == qualified
            )
            if known_type and inferred != request.sec_type:
                raise ProviderError(
                    "INVALID_ARGUMENT", "sec_type conflicts with the exchange-qualified symbol", retryable=False,
                )
        resolved = self.resolver.resolve(request.symbol, request.sec_type)
        # Existing minute and index routes do not apply a stock adjustment.
        # Keep their longstanding unadjusted result, but report that mode;
        # echoing a requested adjustment as applied is not an observation.
        intraday = request.interval in {"5m", "15m", "30m", "60m"}
        adjustment_reason = (
            "index_unadjusted_only" if resolved.sec_type == "index"
            else "intraday_unadjusted_only" if intraday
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
        bounded_intraday = False
        start_clock = end_clock = None
        if intraday and (request.start_date or request.end_date):
            start = _calendar_day_bound(request.start_date)
            end = _calendar_day_bound(request.end_date)
            start_clock = _intraday_clock_bound(request.start_date)
            end_clock = _intraday_clock_bound(request.end_date)
            # Only verify recognized day/clock bounds; other literals keep
            # the provider's established behavior.
            bounded_intraday = (
                (request.start_date is None or start is not None or start_clock is not None)
                and (request.end_date is None or end is not None or end_clock is not None)
            )
        excluded_rows = duplicate_rows = conflicting_attempts = unobserved_rows = 0
        unobserved_intraday_rows = 0

        def load(provider):
            nonlocal excluded_rows, duplicate_rows, conflicting_attempts, unobserved_rows, unobserved_intraday_rows
            fetch = None
            if daily:
                fetch = getattr(provider, "get_daily_history_for_validation", None)
            elif bounded_intraday:
                fetch = getattr(provider, "get_intraday_history_for_date_scope", None)
            rows = (fetch or provider.get_history)(
                symbol=resolved.symbol,
                sec_type=resolved.sec_type,
                interval=request.interval,
                start=request.start_date,
                end=request.end_date,
                limit=request.limit,
                adjust=effective_adjust,
            )
            if bounded_intraday and rows:
                matched = []
                for row in rows:
                    observed = _observed_bar_time(row, allow_date_only=False)
                    if (
                        observed is None
                        or (start is not None and observed.date() < start)
                        or (end is not None and observed.date() > end)
                        or (start_clock is not None and observed < start_clock)
                        or (end_clock is not None and observed > end_clock)
                    ):
                        excluded_rows += 1
                        continue
                    # A timestamp and previous close alone are not a minute
                    # observation either. Actual zero activity remains valid.
                    if resolved.sec_type == "stock" and not has_observed_daily_bar(row):
                        unobserved_intraday_rows += 1
                        continue
                    matched.append(row)
                # Match the provider's order, but don't let an unverified
                # trailing row displace an eligible pre-limit observation.
                return matched[-request.limit:]
            if not daily or not rows:
                return rows
            matched = []
            sessions: dict[date, tuple] = {}
            for row in rows:
                observed = _observed_bar_time(row)
                day = observed.date() if observed is not None else None
                if bounded_daily and (day is None or (start and day < start) or (end and day > end)):
                    excluded_rows += 1
                    continue
                if not has_observed_daily_bar(row):
                    unobserved_rows += 1
                    continue
                values = _daily_values(row)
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
            # When the received daily observations are all verifiable, choose
            # the newest local sample by observed time, not by source order.
            # Keep the legacy order for unbounded, partly undated samples.
            if bounded_daily or all(observed is not None for observed, _ in matched):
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
            if unobserved_intraday_rows:
                raise ProviderError(
                    "PROVIDER_BAD_RESPONSE",
                    f"No returned intraday history bars for {resolved.symbol} have usable market observations",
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

        if daily and resolved.sec_type == "stock":
            # Label only the known source convention; preserve native values
            # and avoid assuming a unit from the requested provider.
            volume_unit = sh_mainboard_daily_volume_unit(resolved.symbol, fallback_meta.final_provider)
            if volume_unit is not None:
                meta["volume_unit"] = volume_unit

        if effective_adjust != request.adjust:
            meta["adjustment"] = {
                "requested": request.adjust,
                "applied": effective_adjust,
                "status": "downgraded_unadjusted",
                "reason": adjustment_reason,
            }

        if bounded_daily or bounded_intraday:
            scope = {
                "basis": "observed_daily_bar_date" if bounded_daily else "observed_intraday_bar_timestamp_date",
                "timezone": "Asia/Shanghai",
                "start_date": start.isoformat() if start else None,
                "end_date": end.isoformat() if end else None,
                "excluded_rows_across_attempts": excluded_rows,
            }
            if bounded_intraday and (start_clock is not None or end_clock is not None):
                scope.update(
                    basis="observed_intraday_bar_timestamp",
                    start_timestamp=start_clock.isoformat() if start_clock else None,
                    end_timestamp=end_clock.isoformat() if end_clock else None,
                )
            meta["date_scope"] = scope

        if unobserved_rows:
            meta["unobserved_daily_rows_across_attempts"] = unobserved_rows
        if unobserved_intraday_rows:
            meta["unobserved_intraday_rows_across_attempts"] = unobserved_intraday_rows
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
