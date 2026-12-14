from __future__ import annotations

from datetime import date as dt_date, datetime
from itertools import groupby
from math import isfinite
from statistics import pstdev

from cn_stock_mcp.app.models.bar import Bar, has_observed_daily_bar, observed_trade_total
from cn_stock_mcp.app.services.cache_service import CacheService
from cn_stock_mcp.app.services.fallback import run_with_fallback_meta
from cn_stock_mcp.app.services.market_data_units import sh_mainboard_daily_volume_unit
from cn_stock_mcp.app.services.metric_schema import REVIEW_METRIC_SCHEMA, REVIEW_WINDOWS
from cn_stock_mcp.app.services.market_session import as_shanghai_time
from cn_stock_mcp.app.services.provider_router import ProviderRouter
from cn_stock_mcp.app.services.symbol_resolver import SymbolResolver
from cn_stock_mcp.infra.config import get_settings
from cn_stock_mcp.infra.security import redact_sensitive_text
from cn_stock_mcp.providers.errors import ProviderError


class StockReviewUseCase:
    TRADE_DATE_DAILY_LIMIT = 160
    TRADE_DATE_PRIMARY_WINDOW = 20
    TRADE_DATE_WEEKLY_LIMIT = 8
    TRADE_DATE_MONTHLY_LIMIT = 6
    RANGE_DAILY_LIMIT = 1000
    RANGE_WEEKLY_LIMIT = 200
    RANGE_MONTHLY_LIMIT = 120

    _shared_calendar_cache: CacheService | None = None
    _shared_history_cache: CacheService | None = None
    _shared_benchmark_cache: CacheService | None = None

    def __init__(self) -> None:
        self.router = ProviderRouter()
        self.resolver = SymbolResolver()
        settings = get_settings()
        if StockReviewUseCase._shared_calendar_cache is None:
            StockReviewUseCase._shared_calendar_cache = CacheService(maxsize=512, ttl=max(int(settings.cache_ttl_list_seconds or 60), 60))
        if StockReviewUseCase._shared_history_cache is None:
            StockReviewUseCase._shared_history_cache = CacheService(maxsize=4096, ttl=max(int(settings.cache_ttl_history_seconds or 300), 60))
        if StockReviewUseCase._shared_benchmark_cache is None:
            StockReviewUseCase._shared_benchmark_cache = CacheService(maxsize=1024, ttl=max(int(settings.cache_ttl_history_seconds or 300), 60))
        self.calendar_cache = StockReviewUseCase._shared_calendar_cache
        self.history_cache = StockReviewUseCase._shared_history_cache
        self.benchmark_cache = StockReviewUseCase._shared_benchmark_cache

    def execute(self, request):
        resolved = self.resolver.resolve(request.symbol, None)
        if resolved.sec_type != "stock":
            raise ProviderError(
                "INVALID_ARGUMENT",
                f"stock_review only supports stocks (received {resolved.sec_type})",
                retryable=False,
            )
        if request.start_date and request.end_date:
            return self._execute_range_review(resolved, request)
        return self._execute_trade_date_review(resolved, request)

    def _execute_trade_date_review(self, resolved, request):
        # The request validator accepts compact dates, while calendar keys
        # and daily observations use dashed dates. Normalize before lookup.
        requested_trade_date = dt_date.fromisoformat(request.trade_date).isoformat()
        calendar = self._get_trading_calendar(market="CN", date=requested_trade_date, recent_limit=20)
        effective_trade_date = requested_trade_date if calendar.get("is_trading_day") else calendar.get("previous_trading_day")
        if not effective_trade_date:
            raise ProviderError("INVALID_ARGUMENT", f"No effective trading day for {requested_trade_date}", retryable=False)

        daily, daily_meta = self._fetch_history(
            resolved.symbol,
            "1d",
            end_date=effective_trade_date,
            limit=self.TRADE_DATE_DAILY_LIMIT,
            adjust=request.adjust,
        )

        # A missing target-session bar does not mean the last known bar
        # belongs to that session. Also discard any later rows before metrics.
        daily = self._bars_in_date_range(daily, None, effective_trade_date)
        latest = daily[-1] if daily else None
        if latest is None or self._session_date(latest) != effective_trade_date:
            raise ProviderError(
                "PROVIDER_EMPTY",
                f"No daily history for {resolved.symbol} on {effective_trade_date}",
                retryable=True,
            )

        primary_daily = self._tail(daily, self.TRADE_DATE_PRIMARY_WINDOW)
        conflict_dates = self._conflict_dates(daily_meta)
        high = self._max_field(primary_daily, "high", conflict_dates)
        low = self._min_field(primary_daily, "low", conflict_dates)
        weekly = self._tail(self._aggregate_bars(daily, "1w", conflict_dates), self.TRADE_DATE_WEEKLY_LIMIT)
        monthly = self._tail(self._aggregate_bars(daily, "1M", conflict_dates), self.TRADE_DATE_MONTHLY_LIMIT)
        weekly_meta = self._derived_history_meta(daily_meta, "1w", "natural_week")
        monthly_meta = self._derived_history_meta(daily_meta, "1M", "natural_month")

        latest_close = latest.close if self._usable_price(latest.close) else None
        daily_change_percent = self._price_return(latest.prev_close, latest.close)
        daily_change = latest.close - latest.prev_close if daily_change_percent is not None else None

        streaks = self._streaks(daily)
        stats = {
            "return_pct_5d": self._window_return(daily, 5),
            "return_pct": self._window_return(primary_daily, len(primary_daily)),
            "high": high,
            "low": low,
            "return_pct_4w": self._window_return(weekly, 4),
            "return_pct_3m": self._window_return(monthly, 3),
            "volatility_pct": self._volatility(primary_daily),
            "max_drawdown_pct": self._max_drawdown(primary_daily),
            "up_streak": streaks["up_streak"],
            "down_streak": streaks["down_streak"],
            "volume_ratio": self._ratio_to_prev_avg(primary_daily, "volume", 5),
            "turnover_ratio": self._ratio_to_prev_avg(primary_daily, "turnover", 5),
            "distance_to_high_pct": self._distance_to_level(latest.close, high),
            "distance_to_low_pct": self._distance_to_level(latest.close, low),
        }

        benchmark = self._compare_benchmark(resolved, primary_daily, range_mode=False)
        stats["relative_strength_pct"] = self._relative_strength(
            benchmark["comparison"]["stock_close_return_pct"], benchmark.get("return_pct"),
        )

        summary = self._build_trade_date_summary(
            symbol=resolved.symbol,
            requested_trade_date=requested_trade_date,
            effective_trade_date=effective_trade_date,
            latest_close=latest_close,
            daily_change_percent=daily_change_percent,
            stats=stats,
            benchmark=benchmark,
            adjusted=(effective_trade_date != requested_trade_date),
        )
        summary += self._session_conflict_summary(daily_meta)

        return {
            "symbol": resolved.symbol,
            "mode": "trade_date_review",
            "trade_date": effective_trade_date,
            "requested_trade_date": requested_trade_date,
            "latest_bar": latest,
            "daily_change": daily_change,
            "daily_change_percent": daily_change_percent,
            "stats": stats,
            "benchmark": benchmark,
            "windows": {
                "daily": daily,
                "weekly": weekly,
                "monthly": monthly,
            },
            "summary": summary,
            "source": daily_meta["final_provider"],
            "meta": {
                "metric_schema": REVIEW_METRIC_SCHEMA,
                "metric_windows": REVIEW_WINDOWS.get("trade_date", {}),
                "calendar": {
                    "requested_trade_date": requested_trade_date,
                    "effective_trade_date": effective_trade_date,
                    "requested_is_trading_day": bool(calendar.get("is_trading_day")),
                    "adjusted_to_previous_trading_day": effective_trade_date != requested_trade_date,
                    "previous_trading_day": calendar.get("previous_trading_day"),
                    "next_trading_day": calendar.get("next_trading_day"),
                },
                "history": {
                    "daily": daily_meta,
                    "weekly": weekly_meta,
                    "monthly": monthly_meta,
                },
            },
        }

    def _execute_range_review(self, resolved, request):
        requested_start = dt_date.fromisoformat(request.start_date).isoformat()
        requested_end = dt_date.fromisoformat(request.end_date).isoformat()
        start_calendar = self._get_trading_calendar(market="CN", date=requested_start, recent_limit=5)
        end_calendar = self._get_trading_calendar(market="CN", date=requested_end, recent_limit=5)

        effective_start = requested_start if start_calendar.get("is_trading_day") else start_calendar.get("next_trading_day")
        effective_end = requested_end if end_calendar.get("is_trading_day") else end_calendar.get("previous_trading_day")
        if not effective_start or not effective_end or effective_start > effective_end:
            raise ProviderError("INVALID_ARGUMENT", "No effective trading range after calendar adjustment", retryable=False)

        daily, daily_meta = self._fetch_history(
            resolved.symbol,
            "1d",
            start_date=effective_start,
            end_date=effective_end,
            limit=self.RANGE_DAILY_LIMIT,
            adjust=request.adjust,
        )

        daily = self._bars_in_date_range(daily, effective_start, effective_end)
        if not daily:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"No daily history for {resolved.symbol} in {effective_start} through {effective_end}", retryable=True)

        conflict_dates = self._conflict_dates(daily_meta)
        weekly = self._tail(self._aggregate_bars(daily, "1w", conflict_dates), self.RANGE_WEEKLY_LIMIT)
        monthly = self._tail(self._aggregate_bars(daily, "1M", conflict_dates), self.RANGE_MONTHLY_LIMIT)
        weekly_meta = self._derived_history_meta(daily_meta, "1w", "natural_week")
        monthly_meta = self._derived_history_meta(daily_meta, "1M", "natural_month")

        latest = daily[-1]
        observed_start = self._session_date(daily[0])
        observed_end = self._session_date(latest)
        start_observed = observed_start == effective_start
        end_observed = observed_end == effective_end
        total_return = self._window_return(daily, None)

        streaks = self._streaks(daily)
        stats = {
            "bars": len(daily),
            "return_pct": total_return,
            "high": self._max_field(daily, "high", conflict_dates),
            "low": self._min_field(daily, "low", conflict_dates),
            "avg_turnover": self._avg_field(daily, "turnover", conflict_dates),
            "avg_volume": self._avg_field(daily, "volume", conflict_dates),
            "return_pct_weekly": self._window_return(weekly, len(weekly)),
            "return_pct_monthly": self._window_return(monthly, len(monthly)),
            "volatility_pct": self._volatility(daily),
            "max_drawdown_pct": self._max_drawdown(daily),
            "up_streak": streaks["up_streak"],
            "down_streak": streaks["down_streak"],
            "volume_ratio": self._ratio_to_prev_avg(daily, "volume", 5),
            "turnover_ratio": self._ratio_to_prev_avg(daily, "turnover", 5),
        }

        avg_volume_unit = None
        if stats["avg_volume"] is not None and isfinite(stats["avg_volume"]):
            avg_volume_unit = sh_mainboard_daily_volume_unit(resolved.symbol, daily_meta["final_provider"])

        benchmark = self._compare_benchmark(resolved, daily, range_mode=True)
        stats["relative_strength_pct"] = self._relative_strength(
            benchmark["comparison"]["stock_close_return_pct"], benchmark.get("return_pct"),
        )

        summary = self._build_range_summary(
            symbol=resolved.symbol,
            requested_start=requested_start,
            requested_end=requested_end,
            effective_start=effective_start,
            effective_end=effective_end,
            observed_start=observed_start,
            observed_end=observed_end,
            stats=stats,
            benchmark=benchmark,
            adjusted=(effective_start != requested_start or effective_end != requested_end),
        )
        summary += self._session_conflict_summary(daily_meta)

        return {
            "symbol": resolved.symbol,
            "mode": "range_review",
            "start_date": effective_start,
            "end_date": effective_end,
            "requested_start_date": requested_start,
            "requested_end_date": requested_end,
            "latest_bar": latest,
            "stats": stats,
            **({"stats_units": {"avg_volume": avg_volume_unit}} if avg_volume_unit else {}),
            "benchmark": benchmark,
            "windows": {
                "daily": daily,
                "weekly": weekly,
                "monthly": monthly,
            },
            "summary": summary,
            "source": daily_meta["final_provider"],
            "meta": {
                "metric_schema": REVIEW_METRIC_SCHEMA,
                "metric_windows": REVIEW_WINDOWS.get("range_review", {}),
                "source_date": observed_end,
                "daily_session_evidence": {
                    "observed_start_date": observed_start,
                    "observed_end_date": observed_end,
                    "start_observed": start_observed,
                    "end_observed": end_observed,
                },
                "calendar": {
                    "requested_start_date": requested_start,
                    "requested_end_date": requested_end,
                    "effective_start_date": effective_start,
                    "effective_end_date": effective_end,
                    "adjusted_range": effective_start != requested_start or effective_end != requested_end,
                },
                "history": {
                    "daily": daily_meta,
                    "weekly": weekly_meta,
                    "monthly": monthly_meta,
                },
            },
        }

    @classmethod
    def _bars_in_date_range(cls, bars, start_date: str | None, end_date: str):
        # Upstream responses are not necessarily ordered or clipped.
        observed = [
            (day, bar) for bar in bars
            if (day := cls._session_date(bar)) is not None
            and day <= end_date and (start_date is None or start_date <= day)
        ]
        observed.sort(key=lambda pair: (pair[0], str(pair[1].time)))
        return [bar for _, bar in observed]

    @classmethod
    def _reconcile_daily_sessions(cls, bars: list[Bar], limit: int | None):
        # Rows are scoped and ordered by Shanghai session. Agreeing evidence
        # counts once; do not select a conflicting field by provider row order.
        prices = ("open", "high", "low", "close", "prev_close")
        totals = ("volume", "turnover")
        daily, conflicts = [], []
        for session, rows in groupby(bars, key=cls._session_date):
            group = list(rows)
            if len(group) == 1:
                daily.append(group[0])
                continue
            values, uncertain = {}, []
            for field in (*prices, *totals):
                observations = {
                    value for bar in group
                    if (value := getattr(bar, field, None)) is not None
                    and isfinite(value) and (value >= 0 if field in totals else value > 0)
                }
                values[field] = next(iter(observations)) if len(observations) == 1 else None
                if len(observations) > 1:
                    uncertain.append(field)
            daily.append(Bar(time=session, **values))
            if uncertain:
                conflicts.append({"session_date": session, "source_row_count": len(group), "fields": uncertain})
        if limit:
            daily = daily[-limit:]
            if daily:
                first_returned = cls._session_date(daily[0])
                conflicts = [item for item in conflicts if item["session_date"] >= first_returned]
        return daily, conflicts

    @staticmethod
    def _conflict_dates(daily_meta: dict) -> dict[str, set[str]]:
        dates: dict[str, set[str]] = {}
        for conflict in daily_meta.get("session_conflicts", ()):
            for field in conflict["fields"]:
                dates.setdefault(field, set()).add(conflict["session_date"])
        return dates

    @staticmethod
    def _session_conflict_summary(daily_meta: dict) -> str:
        count = len(daily_meta.get("session_conflicts", ()))
        return f"数据源有 {count} 个交易日的日线字段互相冲突，相关字段保留为未知。" if count else ""

    def _cache_key(self, prefix: str, *parts) -> str:
        return "::".join([prefix, *["" if part is None else str(part) for part in parts]])

    def _get_trading_calendar(self, market: str = "CN", date: str | None = None, recent_limit: int = 5):
        cache_key = self._cache_key("calendar", market, date, recent_limit)
        cached = self.calendar_cache.get(cache_key)
        if cached is not None:
            return cached
        provider = self.router.get_provider("akshare")
        result = provider.get_trading_calendar(market=market, date=date, recent_limit=recent_limit)
        if not isinstance(result.get("is_trading_day"), bool):
            raise ProviderError(
                "PROVIDER_UNAVAILABLE",
                f"Trading calendar does not cover {date}; no review session selected",
                retryable=True,
            )
        self.calendar_cache.set(cache_key, result)
        return result

    def _fetch_history(self, symbol: str, interval: str, start_date=None, end_date=None, limit=None, adjust="none"):
        cache_key = self._cache_key("stock_history", symbol, interval, start_date, end_date, limit, adjust)
        cached = self.history_cache.get(cache_key)
        if cached is not None:
            return cached

        selection = self.router.choose_provider(
            tool_name="stock_history",
            symbol=symbol,
            sec_type="stock",
            preferred="akshare",
        )
        def load(provider):
            fetch = None
            if interval == "1d" and end_date is not None:
                # Inspect every received row before the local limit; a
                # duplicate must not hide its sibling or act as prior close.
                fetch = getattr(provider, "get_daily_history_for_validation", None)
            rows = (fetch or provider.get_history)(
                symbol=symbol,
                sec_type="stock",
                interval=interval,
                start=start_date,
                end=end_date,
                limit=limit,
                adjust=adjust,
            )
            if interval != "1d" or end_date is None:
                return rows
            scoped = [
                row for row in self._bars_in_date_range(rows, start_date, end_date)
                if has_observed_daily_bar(row)
            ]
            # For the single-day review, keep earlier inputs for the
            # metrics only when the provider also observed the exact day.
            # A range only requires an in-range observation, not full coverage.
            if start_date is None and (not scoped or self._session_date(scoped[-1]) != end_date):
                return []
            return scoped

        items, fallback_meta = run_with_fallback_meta(
            self.router, selection, load, should_fallback_result=lambda rows: not rows,
        )
        conflicts = []
        if interval == "1d" and end_date is not None:
            items, conflicts = self._reconcile_daily_sessions(items, limit)
        result = (
            items,
            {
                "selected_primary": fallback_meta.selected_primary,
                "selected_fallback": fallback_meta.selected_fallback,
                "attempted": fallback_meta.attempted,
                "final_provider": fallback_meta.final_provider or selection.primary,
                "used_fallback": fallback_meta.used_fallback,
                "interval": interval,
                **({"session_conflicts": conflicts} if conflicts else {}),
            },
        )
        # An upstream can publish the requested rows after an empty or
        # off-window response, or correct contradictory values.
        if items and not conflicts:
            self.history_cache.set(cache_key, result)
        return result

    def _fetch_index_history(self, symbol: str, start_date: str, end_date: str):
        selection = self.router.choose_provider(tool_name="stock_history", symbol=symbol, sec_type="index")
        cache_key = self._cache_key(
            "index_history", symbol, start_date, end_date, selection.primary, *selection.fallback,
        )
        cached = self.history_cache.get(cache_key)
        if cached is not None:
            return cached
        first_attempt = True
        primary_rows = None

        def load(provider):
            nonlocal first_attempt, primary_rows
            is_first = first_attempt
            first_attempt = False
            rows = provider.get_history(
                symbol=symbol,
                sec_type="index",
                interval="1d",
                start=start_date,
                end=end_date,
                limit=1000,
                adjust="none",
            )
            if is_first:
                primary_rows = rows
            return rows

        def has_comparison(rows):
            return self._benchmark_window_return(rows, start_date, end_date)[0] is not None

        items, fallback_meta = run_with_fallback_meta(
            self.router,
            selection,
            load,
            # Receiving rows is not enough: one route must provide both
            # usable closes on the same observed dates as the stock.
            should_fallback_result=lambda rows: start_date < end_date and not has_comparison(rows),
        )
        aligned = has_comparison(items)
        final_provider = fallback_meta.final_provider or selection.primary
        if not aligned and primary_rows is not None:
            # A second incomplete result must not replace the existing
            # descriptive evidence from the primary. Keep attempts visible.
            items = primary_rows
            final_provider = selection.primary
        result = (
            items,
            {
                "selected_primary": fallback_meta.selected_primary,
                "selected_fallback": fallback_meta.selected_fallback,
                "attempted": fallback_meta.attempted,
                "final_provider": final_provider,
                "used_fallback": final_provider != selection.primary,
                "interval": "1d",
            },
        )
        if aligned:
            self.history_cache.set(cache_key, result)
        return result

    def _derived_history_meta(self, base_meta: dict, interval: str, aggregation: str) -> dict:
        meta = dict(base_meta)
        meta.pop("session_conflicts", None)
        meta.update(
            {
                "interval": interval,
                "derived_from": "1d",
                "aggregation": aggregation,
                "limit_applied_after_aggregation": True,
            }
        )
        return meta

    def _tail(self, items, limit: int | None):
        if not limit or len(items) <= limit:
            return items
        return items[-limit:]

    def _fill_prev_close(self, bars: list[Bar]) -> list[Bar]:
        prev_close = None
        for bar in bars:
            if bar.prev_close is None:
                bar.prev_close = prev_close
            # Do not jump over an unknown period end to invent the prior
            # close of the following aggregate period.
            prev_close = bar.close if self._usable_price(bar.close) else None
        return bars

    def _aggregate_bars(
        self, bars: list[Bar], interval: str, conflict_dates: dict[str, set[str]] | None = None,
    ) -> list[Bar]:
        if interval not in {"1w", "1M"}:
            raise ProviderError("UNSUPPORTED_INTERVAL", f"Unsupported aggregation interval: {interval}", retryable=False)
        if not bars:
            return []

        groups: list[list[Bar]] = []
        current_group: list[Bar] = []
        current_key = None

        for bar in bars:
            d = dt_date.fromisoformat(str(bar.time)[:10])
            key = (d.isocalendar().year, d.isocalendar().week) if interval == "1w" else (d.year, d.month)
            if current_key is None or key == current_key:
                current_group.append(bar)
                current_key = key
                continue
            groups.append(current_group)
            current_group = [bar]
            current_key = key

        if current_group:
            groups.append(current_group)

        aggregated: list[Bar] = []
        for group in groups:
            first = group[0]
            last = group[-1]
            aggregated.append(
                Bar(
                    time=last.time,
                    open=first.open,
                    high=self._max_field(group, "high", conflict_dates),
                    low=self._min_field(group, "low", conflict_dates),
                    close=last.close,
                    volume=observed_trade_total(b.volume for b in group),
                    turnover=observed_trade_total(b.turnover for b in group),
                    prev_close=first.prev_close,
                )
            )

        return self._fill_prev_close(aggregated)

    def _window_return(self, bars, window: int | None):
        if not bars:
            return None
        subset = bars if not window or len(bars) <= window else bars[-window:]
        first, last = subset[0], subset[-1]
        for base in (first.prev_close, first.open):
            if self._usable_price(base):
                return self._price_return(base, last.close)
        # A closing point can serve as the baseline only if it precedes a
        # distinct observable session. Do not infer more from duplicate rows.
        first_day, last_day = self._session_date(first), self._session_date(last)
        if not first_day or not last_day or first_day >= last_day:
            return None
        return self._close_to_close(first, last)

    def _volatility(self, bars):
        returns = [
            value for bar in bars
            if (value := self._price_return(bar.prev_close, bar.close)) is not None
        ]
        return pstdev(returns) if len(returns) >= 2 else None

    def _max_drawdown(self, bars):
        closes = [bar.close for bar in bars]
        # A missing or impossible price cannot bound the observed drawdown
        # for the requested bar sample. Do not turn it into a false plunge
        # (or quietly remove it and claim complete-window drawdown).
        if len(closes) < 2 or not all(self._usable_price(close) for close in closes):
            return None
        peak = closes[0]
        max_dd = 0.0
        for close in closes:
            peak = max(peak, close)
            max_dd = max(max_dd, ((peak - close) / peak) * 100)
        return max_dd

    def _streaks(self, bars):
        up = 0
        down = 0
        for bar in reversed(bars):
            if not self._usable_price(bar.close) or not self._usable_price(bar.prev_close):
                break
            if bar.close > bar.prev_close:
                if down > 0:
                    break
                up += 1
            elif bar.close < bar.prev_close:
                if up > 0:
                    break
                down += 1
            else:
                break
        return {"up_streak": up, "down_streak": down}

    def _ratio_to_prev_avg(self, bars, field: str, lookback: int = 5):
        if len(bars) < lookback + 1:
            return None
        latest = getattr(bars[-1], field, None)
        if latest is None or not isfinite(latest) or latest < 0:
            return None
        # A fixed-window ratio cannot use a smaller denominator sample.
        prior_total = observed_trade_total(getattr(bar, field, None) for bar in bars[-(lookback + 1):-1])
        if prior_total is None:
            return None
        avg = prior_total / lookback
        if avg == 0:
            return None
        ratio = latest / avg
        return ratio if isfinite(ratio) else None

    def _distance_to_level(self, latest_close, level):
        return self._price_return(level, latest_close)

    def _benchmark_for(self, resolved):
        if resolved.exchange == "BJ":
            return {"symbol": "899050.BJ", "name": "北证50"}
        if resolved.board == "chinext":
            return {"symbol": "399006.SZ", "name": "创业板指"}
        if resolved.exchange == "SZ":
            return {"symbol": "399001.SZ", "name": "深证成指"}
        return {"symbol": "000001.SH", "name": "上证指数"}

    @staticmethod
    def _session_date(bar) -> str | None:
        value = str(bar.time)
        if len(value) == 10:
            try:
                parsed = dt_date.fromisoformat(value).isoformat()
            except ValueError:
                return None
            return parsed if value == parsed else None
        if len(value) > 10 and value[10] in {"T", " "}:
            try:
                return as_shanghai_time(datetime.fromisoformat(value)).date().isoformat()
            except ValueError:
                pass
        return None

    @staticmethod
    def _usable_price(value) -> bool:
        return value is not None and isfinite(value) and value > 0

    @classmethod
    def _price_return(cls, base, close) -> float | None:
        if not cls._usable_price(base) or not cls._usable_price(close):
            return None
        result = ((close - base) / base) * 100
        return result if isfinite(result) else None

    @classmethod
    def _close_to_close(cls, first, last) -> float | None:
        return cls._price_return(first.close, last.close)

    def _benchmark_window_return(self, bars, start_date: str, end_date: str):
        observed = sorted(
            ((day, bar) for bar in bars if (day := self._session_date(bar)) is not None and start_date <= day <= end_date),
            key=lambda observation: observation[0],
        )
        if not observed:
            return None, "incomplete_endpoints", observed
        if start_date >= end_date or observed[0][0] != start_date or observed[-1][0] != end_date:
            return None, "incomplete_endpoints", observed
        first = [bar for day, bar in observed if day == start_date]
        last = [bar for day, bar in observed if day == end_date]
        # Different observations for the same anchor cannot establish a close.
        if len({bar.close for bar in first}) != 1 or len({bar.close for bar in last}) != 1:
            return None, "unusable_benchmark_values", observed
        value = self._close_to_close(first[0], last[-1])
        return value, "aligned_endpoints" if value is not None else "unusable_benchmark_values", observed

    def _compare_benchmark(self, resolved, stock_bars, range_mode: bool):
        start = self._session_date(stock_bars[0])
        end = self._session_date(stock_bars[-1])
        if not start or not end:
            return {
                **self._benchmark_for(resolved), "return_pct": None, "latest_bar": None,
                "source": None, "range_mode": range_mode,
                "comparison": {"status": "unusable_stock_endpoints", "basis": "close_to_close",
                               "start_date": start, "end_date": end, "stock_close_return_pct": None},
            }
        benchmark = self._build_benchmark_context(resolved, start, end, range_mode=range_mode)
        comparison = dict(benchmark["comparison"])
        stock_return, _, _ = self._benchmark_window_return(stock_bars, start, end)
        comparison["stock_close_return_pct"] = stock_return
        if stock_return is None:
            comparison["status"] = "unusable_stock_endpoints"
        return {**benchmark, "comparison": comparison,
                "return_pct": benchmark["return_pct"] if stock_return is not None else None}

    def _build_benchmark_context(self, resolved, start_date: str, end_date: str, range_mode: bool):
        benchmark_ref = self._benchmark_for(resolved)
        comparison = {"basis": "close_to_close", "start_date": start_date, "end_date": end_date,
                      "observed_start_date": None, "observed_end_date": None}
        try:
            selection = self.router.choose_provider(
                tool_name="stock_history", symbol=benchmark_ref["symbol"], sec_type="index",
            )
            cache_key = self._cache_key(
                "benchmark", benchmark_ref["symbol"], start_date, end_date, range_mode,
                selection.primary, *selection.fallback,
            )
            cached = self.benchmark_cache.get(cache_key)
            if cached is not None:
                return cached
            bars, meta = self._fetch_index_history(benchmark_ref["symbol"], start_date=start_date, end_date=end_date)
            bench_return, status, observed = self._benchmark_window_return(bars, start_date, end_date)
            comparison.update(
                status=status,
                observed_start_date=observed[0][0] if observed else None,
                observed_end_date=observed[-1][0] if observed else None,
            )
            result = {
                **benchmark_ref, "return_pct": bench_return,
                "latest_bar": observed[-1][1] if observed else None,
                "source": meta["final_provider"], "meta": meta, "range_mode": range_mode, "comparison": comparison,
            }
        except Exception as exc:
            comparison["status"] = "unavailable"
            result = {
                **benchmark_ref, "return_pct": None, "latest_bar": None,
                "source": None, "meta": {"error": redact_sensitive_text(exc)},
                "range_mode": range_mode, "comparison": comparison,
            }
        if result["return_pct"] is not None:
            self.benchmark_cache.set(cache_key, result)
        return result

    def _relative_strength(self, stock_return, benchmark_return):
        if stock_return is None or benchmark_return is None:
            return None
        return stock_return - benchmark_return

    def _observed_window_field(self, bars, field: str, conflict_dates: dict[str, set[str]] | None):
        # Existing absent observations do not define a field. An explicitly
        # contradictory observation must not yield a seemingly known extremum
        # or average from the other sessions in the same window.
        conflicted = (conflict_dates or {}).get(field, ())
        if conflicted and any(self._session_date(bar) in conflicted for bar in bars):
            return []
        return [getattr(bar, field) for bar in bars if getattr(bar, field, None) is not None]

    def _max_field(self, bars, field: str, conflict_dates=None):
        values = self._observed_window_field(bars, field, conflict_dates)
        return max(values) if values else None

    def _min_field(self, bars, field: str, conflict_dates=None):
        values = self._observed_window_field(bars, field, conflict_dates)
        return min(values) if values else None

    def _avg_field(self, bars, field: str, conflict_dates=None):
        values = self._observed_window_field(bars, field, conflict_dates)
        return (sum(values) / len(values)) if values else None

    def _fmt_pct(self, value):
        return "未知" if value is None else f"{value:.2f}%"

    def _fmt_num(self, value):
        return "未知" if value is None else f"{value:.2f}"

    def _fmt_ratio(self, value):
        return "未知" if value is None else f"{value:.2f}x"

    def _build_trade_date_summary(self, symbol: str, requested_trade_date: str, effective_trade_date: str, latest_close, daily_change_percent, stats: dict, benchmark: dict, adjusted: bool):
        prefix = f"{requested_trade_date}（按 {effective_trade_date} 复盘）" if adjusted else f"{effective_trade_date} 个股复盘"
        benchmark_part = ""
        if benchmark.get("return_pct") is not None:
            benchmark_part = f"；相对{benchmark.get('name')} 强弱 {self._fmt_pct(stats.get('relative_strength_pct'))}"
        return (
            f"{prefix}：{symbol} 收于 {self._fmt_num(latest_close)}，日涨跌 {self._fmt_pct(daily_change_percent)}；"
            f"近5日 {self._fmt_pct(stats.get('return_pct_5d'))}，主窗口收益 {self._fmt_pct(stats.get('return_pct'))}，"
            f"4周 {self._fmt_pct(stats.get('return_pct_4w'))}，3月 {self._fmt_pct(stats.get('return_pct_3m'))}；"
            f"波动 {self._fmt_pct(stats.get('volatility_pct'))}，最大回撤 {self._fmt_pct(stats.get('max_drawdown_pct'))}，"
            f"量比(5日) {self._fmt_ratio(stats.get('volume_ratio'))}{benchmark_part}。"
        )

    def _build_range_summary(self, symbol: str, requested_start: str, requested_end: str, effective_start: str, effective_end: str,
                             observed_start: str, observed_end: str, stats: dict, benchmark: dict, adjusted: bool):
        if adjusted:
            prefix = f"{requested_start}~{requested_end}（按 {effective_start}~{effective_end} 复盘）"
        else:
            prefix = f"{effective_start}~{effective_end} 区间复盘"
        if observed_start != effective_start or observed_end != effective_end:
            prefix += f"（实际样本 {observed_start}~{observed_end}，指标仅基于返回的日线样本）"
        benchmark_part = ""
        if benchmark.get("return_pct") is not None:
            benchmark_part = f"；相对{benchmark.get('name')} 强弱 {self._fmt_pct(stats.get('relative_strength_pct'))}"
        return (
            f"{prefix}：{symbol} 区间涨跌 {self._fmt_pct(stats.get('return_pct'))}，"
            f"区间高/低 {self._fmt_num(stats.get('high'))}/{self._fmt_num(stats.get('low'))}，"
            f"区间波动 {self._fmt_pct(stats.get('volatility_pct'))}，最大回撤 {self._fmt_pct(stats.get('max_drawdown_pct'))}，"
            f"日均成交额 {self._fmt_num(stats.get('avg_turnover'))}{benchmark_part}。"
        )
