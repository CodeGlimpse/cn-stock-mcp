from __future__ import annotations

from datetime import datetime, timezone
import json
from math import isfinite

from cn_stock_mcp.app.models.market_pool import MarketPoolItem
from cn_stock_mcp.app.models.quote import Quote
from cn_stock_mcp.app.services.data_freshness import build_data_freshness, build_quote_freshness
from cn_stock_mcp.app.services.fallback import run_with_fallback_meta
from cn_stock_mcp.app.services.error_mapper import serialize_exception
from cn_stock_mcp.app.services.market_session import as_shanghai_time
from cn_stock_mcp.app.services.metric_schema import (
    REVIEW_ENVELOPE_SCHEMA,
    REVIEW_METRIC_SCHEMA,
    SENTIMENT_SCORE_SCHEMA,
    SENTIMENT_SCORE_SCHEMA_NAME,
    build_sentiment_payload,
)
from cn_stock_mcp.app.services.provider_router import ProviderRouter
from cn_stock_mcp.infra.security import redact_sensitive_text
from cn_stock_mcp.infra.time_utils import normalize_qualified_search_symbol
from cn_stock_mcp.providers.errors import ProviderError


class MarketBriefUseCase:
    REVIEW_INDICES = [
        ("000001.SH", "上证指数"),
        ("399001.SZ", "深证成指"),
        ("399006.SZ", "创业板指"),
        ("899050.BJ", "北证50"),
    ]

    def __init__(self) -> None:
        self.router = ProviderRouter()

    @staticmethod
    def _has_index_data(value) -> bool:
        return isinstance(value, dict) and bool(value.get("indices"))

    def _current_overview(self, provider, market: str, trade_date: str) -> tuple[dict, dict]:
        payload = provider.get_market_overview(market)
        if not self._has_index_data(payload):
            return {}, {}

        # The pool/brief date is fixed once at request start. Check quote
        # clocks at receipt so a legitimate tick during provider I/O is not
        # deemed future, without relabeling quotes or pools at midnight.
        observed_at = datetime.now(timezone.utc)
        included = []
        excluded = {}
        for quote in payload["indices"]:
            freshness = build_data_freshness(
                {"timestamp": self._value(quote, "timestamp")}, observed_at,
                future_timestamp_skew_seconds=0,
            )
            if "source_time_in_future" in freshness["warnings"]:
                reason = "timestamp_in_future"
            elif payload.get("source_timestamp_status") == "unavailable" or freshness["status"] != "realtime":
                reason = "timestamp_unavailable"
            elif as_shanghai_time(datetime.fromisoformat(freshness["as_of"])).date().isoformat() != trade_date:
                reason = "different_shanghai_date"
            else:
                included.append(quote)
                continue
            symbol = self._value(quote, "symbol")
            if symbol:
                excluded[symbol] = reason

        return {**payload, "indices": included}, excluded

    def _current_index_freshness(self, indices: list) -> dict:
        evidence = build_quote_freshness(
            {"items": indices}, datetime.now(timezone.utc),
            requested_symbols=[symbol for symbol, _ in self.REVIEW_INDICES],
        )
        # This brief has historically exposed the newest observation. Keep
        # that timestamp, while aging and tracking each expected index.
        newest = max(
            (item for item in evidence["per_item"] if item["state"] != "unknown"),
            key=lambda item: item["as_of"], default=None,
        )
        if newest is not None:
            for field in ("as_of", "basis", "status", "age_seconds"):
                evidence[field] = newest[field]
        evidence["as_of_scope"] = "latest_verified_benchmark_observation"
        evidence["coverage_scope"] = "expected_benchmark_indices"
        return evidence

    @staticmethod
    def _distinct_pool_observations(items: list) -> list:
        # Duplicate observations from one pool do not add to its breadth.
        # Preserve differing observations (including conflicts) and order.
        seen: set[str] = set()
        distinct = []
        for item in items:
            row = item.model_dump() if isinstance(item, MarketPoolItem) else item
            symbol = row.get("symbol") if isinstance(row, dict) else None
            if isinstance(symbol, str) and normalize_qualified_search_symbol(symbol) == symbol:
                try:
                    key = json.dumps(row, sort_keys=True, separators=(",", ":"))
                except (TypeError, ValueError):
                    pass
                else:
                    if key in seen:
                        continue
                    seen.add(key)
            distinct.append(item)
        return distinct

    def execute(self, request):
        requested_trade_date = request.trade_date or as_shanghai_time(datetime.now(timezone.utc)).date().isoformat()
        review_mode = request.trade_date is not None

        calendar_meta: dict = {}
        effective_trade_date = requested_trade_date

        if review_mode:
            effective_trade_date, calendar_meta = self._resolve_review_trade_date(
                request.market,
                requested_trade_date,
            )
            overview, overview_meta = self._build_historical_overview(
                request.market,
                effective_trade_date,
                provider=request.provider,
            )
        else:
            overview_selection = self.router.choose_provider(
                tool_name="market_overview",
                sec_type="index",
                preferred=(None if request.provider == "mixed" else request.provider),
            )
            (overview, excluded), overview_meta = run_with_fallback_meta(
                self.router,
                overview_selection,
                lambda provider: self._current_overview(provider, request.market, effective_trade_date),
                should_fallback_result=lambda value: not self._has_index_data(value[0]),
            )
            overview_meta = {
                "selected_primary": overview_meta.selected_primary,
                "selected_fallback": overview_meta.selected_fallback,
                "attempted": overview_meta.attempted,
                "final_provider": overview_meta.final_provider,
                "used_fallback": overview_meta.used_fallback,
                "mode": "realtime",
            }
            if excluded:
                overview_meta["excluded_index_timestamps"] = excluded

        if not self._has_index_data(overview):
            raise ProviderError(
                "PROVIDER_UNAVAILABLE",
                "Market brief returned no index data from enabled providers" if review_mode else
                "Market brief returned no index data with a verified timestamp for the current Shanghai date",
                retryable=True,
            )

        # Make coverage explicit: a provider can return a successful envelope
        # with only a subset of the benchmark indices.
        overview_indices = overview.get("indices", []) if isinstance(overview, dict) else []
        returned_index_symbols = {
            self._value(item, "symbol") for item in overview_indices if self._value(item, "symbol")
        }
        expected_index_symbols = {symbol for symbol, _ in self.REVIEW_INDICES}
        missing_index_symbols = sorted(expected_index_symbols - returned_index_symbols)
        expected_index_count = len(expected_index_symbols)
        covered_index_count = expected_index_count - len(missing_index_symbols)
        if missing_index_symbols:
            overview_meta = dict(overview_meta)
            overview_meta["partial_failure"] = True
            overview_meta.setdefault("errors", [])
            overview_meta["errors"] = [
                *overview_meta.get("errors", []),
                {
                    "error_code": "PARTIAL_RESULT",
                    "message": "overview did not return all benchmark indices",
                    "missing_symbols": missing_index_symbols,
                    "retryable": True,
                },
            ]

        pools: dict[str, dict] = {}
        pools_meta: dict[str, dict] = {}
        pool_errors: list[dict] = []
        if request.include_pools:
            def load_pool(provider, pool_type):
                items = provider.get_market_pool(pool_type=pool_type, trade_date=effective_trade_date)
                # Match standalone market_pool: only Zhitu preserves the
                # distinction between an explicit empty list and no listing.
                if not items and not (provider.name == "zhitu" and items == []):
                    raise ProviderError(
                        "PROVIDER_EMPTY",
                        f"No {pool_type} pool rows returned for {effective_trade_date}",
                        retryable=True,
                    )
                return items

            for pool_type in ("limit_up", "limit_down", "strong"):
                pool_selection = None
                try:
                    pool_selection = self.router.choose_provider(
                        tool_name="market_pool",
                        sec_type="stock",
                        preferred=(getattr(request, "provider", None) or "zhitu"),
                    )
                    items, pool_meta = run_with_fallback_meta(
                        self.router,
                        pool_selection,
                        lambda provider, _pool_type=pool_type: load_pool(provider, _pool_type),
                    )
                except Exception as exc:
                    items = []
                    pool_errors.append({"pool_type": pool_type, **serialize_exception(exc)})
                    pool_meta = None
                items = self._distinct_pool_observations(items)
                top_items = items[: request.top_n] if request.top_n else items
                pools[pool_type] = {
                    "count": len(items) if pool_meta is not None else None,
                    "top_items": top_items,
                    "source": (pool_meta.final_provider if pool_meta else None) or (pool_selection.primary if pool_selection else None),
                    "available": pool_meta is not None,
                }
                pools_meta[pool_type] = {
                    "selected_primary": pool_meta.selected_primary if pool_meta else None,
                    "selected_fallback": pool_meta.selected_fallback if pool_meta else [],
                    "attempted": pool_meta.attempted if pool_meta else [],
                    "final_provider": pool_meta.final_provider if pool_meta else None,
                    "used_fallback": pool_meta.used_fallback if pool_meta else False,
                    "failed": pool_meta is None,
                }

        indices = overview_indices
        index_freshness = None if review_mode else self._current_index_freshness(indices)
        index_ranking = self._build_index_ranking(indices)
        breadth = self._build_breadth(pools)
        sentiment = self._build_sentiment(index_ranking, breadth)
        highlights = self._build_highlights(index_ranking, breadth)

        stats = self._build_stats(index_ranking, breadth)
        continuity = self._build_continuity(index_ranking)
        known_ranking = [item for item in index_ranking if item.get("change_percent") is not None]
        leaders = self._build_item_cards(known_ranking[: request.top_n], mode=("trade_date_review" if review_mode else "realtime_brief"), trade_date=effective_trade_date)
        laggards = self._build_item_cards(list(reversed(known_ranking[-request.top_n:])), mode=("trade_date_review" if review_mode else "realtime_brief"), trade_date=effective_trade_date) if known_ranking and request.top_n else []
        rankings = self._build_rankings(known_ranking, request.top_n, effective_trade_date, review_mode)
        buckets = self._build_buckets(pools, request.top_n, effective_trade_date, review_mode)
        benchmark_summary = self._build_benchmark_summary(index_ranking)
        rotation = self._build_rotation(index_ranking, breadth, review_mode)
        structure = self._build_structure(
            index_ranking, breadth,
            covered_index_count=covered_index_count, expected_index_count=expected_index_count,
        )
        items = self._build_item_cards(index_ranking, mode=("trade_date_review" if review_mode else "realtime_brief"), trade_date=effective_trade_date)
        summary = self._build_summary(
            indices,
            pools,
            requested_trade_date=requested_trade_date,
            effective_trade_date=effective_trade_date,
            brief_type=request.brief_type,
            review_mode=review_mode,
            adjusted_to_previous_trading_day=calendar_meta.get("adjusted_to_previous_trading_day", False),
            sentiment=sentiment,
            highlights=highlights,
        )

        if missing_index_symbols:
            summary += f"已取得 {covered_index_count}/{expected_index_count} 个基准指数，指数统计仅基于已返回的样本。"
        if index_freshness is not None and (stale_indices := index_freshness["counts"]["stale"]):
            age_limit = index_freshness["max_quote_age_seconds"]
            summary += f"{stale_indices} 个基准指数的行情已超过 {age_limit} 秒；排名仅比较返回样本，不能视为全部当前行情。"

        partial_failure = bool(overview_meta.get("partial_failure")) or bool(pool_errors)
        errors = list(overview_meta.get("errors", []))
        errors.extend(pool_errors)

        return {
            "subject_type": "market",
            "subject_name": request.market,
            "brief_type": request.brief_type,
            "mode": "trade_date_review" if review_mode else "realtime_brief",
            "trade_date": effective_trade_date,
            "requested_trade_date": requested_trade_date,
            "start_date": None,
            "end_date": None,
            "member_count": len(index_ranking),
            "reviewed_count": len(index_ranking),
            "market": request.market,
            "overview": overview,
            "index_ranking": index_ranking,
            "breadth": breadth,
            "stats": stats,
            "sentiment": sentiment,
            "benchmark_summary": benchmark_summary,
            "continuity": continuity,
            "rotation": rotation,
            "structure": structure,
            "highlights": highlights,
            "leaders": leaders,
            "laggards": laggards,
            "rankings": rankings,
            "buckets": buckets,
            "items": items,
            "pools": pools,
            "summary": summary,
            "partial_failure": partial_failure,
            "errors": errors,
            "meta": {
                "review_envelope_schema": REVIEW_ENVELOPE_SCHEMA,
                "metric_schema": REVIEW_METRIC_SCHEMA,
                "sentiment_score_schema": SENTIMENT_SCORE_SCHEMA,
                "rotation_score_schema": {
                    "schema": "rotation_signal_v1",
                    "score": {
                        "higher_is_stronger": True,
                        "unit": "heuristic_point",
                        "note": "relative signal used only for market internal comparison; not normalized across tools",
                    },
                },
                "review_mode": review_mode,
                "calendar": calendar_meta,
                "overview": overview_meta,
                "pools": pools_meta,
                "partial_failure": partial_failure,
                **({"quote_freshness": index_freshness} if index_freshness is not None else {}),
            },
        }

    def _resolve_review_trade_date(self, market: str, requested_trade_date: str) -> tuple[str, dict]:
        provider = self.router.get_provider("akshare")
        calendar = provider.get_trading_calendar(
            market=market,
            date=requested_trade_date,
            recent_limit=5,
        )
        is_trading_day = calendar.get("is_trading_day")
        if not isinstance(is_trading_day, bool):
            raise ProviderError(
                "PROVIDER_UNAVAILABLE",
                f"Trading calendar does not cover {requested_trade_date}; no brief session selected",
                retryable=True,
            )
        effective_trade_date = requested_trade_date if is_trading_day else calendar.get("previous_trading_day")
        if not effective_trade_date:
            raise ProviderError(
                "INVALID_ARGUMENT",
                f"No effective trading day found for requested date: {requested_trade_date}",
                retryable=False,
            )
        return effective_trade_date, {
            "requested_trade_date": requested_trade_date,
            "effective_trade_date": effective_trade_date,
            "requested_is_trading_day": is_trading_day,
            "adjusted_to_previous_trading_day": effective_trade_date != requested_trade_date,
            "previous_trading_day": calendar.get("previous_trading_day"),
            "next_trading_day": calendar.get("next_trading_day"),
            "recent_trading_days": calendar.get("recent_trading_days", []),
            "source": calendar.get("source"),
        }

    def _build_historical_overview(self, market: str, trade_date: str, provider: str | None):
        previous_trade_date = self.router.get_provider("akshare").get_trading_calendar(
            market=market,
            date=trade_date,
            recent_limit=2,
        ).get("previous_trading_day")

        indices: list[Quote] = []
        per_index_meta: list[dict] = []
        errors: list[dict] = []

        preferred = None if provider == "mixed" else provider

        def usable_close(value) -> bool:
            return type(value) in (int, float) and isfinite(value) and value > 0

        def bars_for_session(bars, session: str | None):
            return [
                bar for bar in (bars or [])
                if session and str(bar.time)[:10] == session and usable_close(bar.close)
            ]

        def load_index_bars(provider, symbol: str):
            # Use only a reported previous close or a separately observed
            # bar from the exact preceding trading session for day change.
            fetch = getattr(provider, "get_index_history_for_day_change", provider.get_history)
            bars = fetch(
                symbol=symbol,
                sec_type="index",
                interval="1d",
                start=previous_trade_date or trade_date,
                end=trade_date,
                limit=2,
                adjust="none",
            )
            target_rows = bars_for_session(bars, trade_date)
            if len({bar.close for bar in target_rows}) > 1:
                raise ProviderError(
                    "PROVIDER_BAD_RESPONSE", f"Conflicting benchmark closes for {symbol} on {trade_date}",
                    retryable=True,
                )
            return bars, target_rows

        for symbol, name in self.REVIEW_INDICES:
            selection = self.router.choose_provider(
                tool_name="stock_history",
                symbol=symbol,
                sec_type="index",
                preferred=preferred,
            )
            try:
                (bars, target_rows), fallback_meta = run_with_fallback_meta(
                    self.router,
                    selection,
                    lambda p, _symbol=symbol: load_index_bars(p, _symbol),
                    should_fallback_result=lambda value: not value[1],
                )
                if not target_rows:
                    last_error = fallback_meta.last_error or {}
                    if last_error.get("error_code") == "PROVIDER_BAD_RESPONSE":
                        raise ProviderError("PROVIDER_BAD_RESPONSE", last_error["message"], retryable=True)
                    raise ProviderError(
                        "PROVIDER_EMPTY", f"No usable index close for {symbol} on {trade_date}", retryable=True
                    )
                target_bar = target_rows[-1]
                prev_candidates = {bar.prev_close for bar in target_rows if usable_close(bar.prev_close)}
                change_unavailable_reason = None
                if not prev_candidates:
                    prev_candidates = {bar.close for bar in bars_for_session(bars, previous_trade_date)}
                    if len(prev_candidates) > 1:
                        change_unavailable_reason = "conflicting_previous_session_closes"
                elif len(prev_candidates) > 1:
                    change_unavailable_reason = "conflicting_reported_previous_closes"
                prev_close = next(iter(prev_candidates)) if len(prev_candidates) == 1 else None
                change = None
                change_percent = None
                if prev_close is not None:
                    change = target_bar.close - prev_close
                    change_percent = (change / prev_close) * 100
                indices.append(
                    Quote(
                        symbol=symbol,
                        name=name,
                        sec_type="index",
                        exchange=symbol.split(".", 1)[1],
                        board="index",
                        price=target_bar.close,
                        open=target_bar.open,
                        high=target_bar.high,
                        low=target_bar.low,
                        prev_close=prev_close,
                        change=change,
                        change_percent=change_percent,
                        volume=target_bar.volume,
                        turnover=target_bar.turnover,
                        timestamp=target_bar.time,
                        source=fallback_meta.final_provider or selection.primary,
                    )
                )
                per_index_meta.append(
                    {
                        "symbol": symbol,
                        "name": name,
                        "selected_primary": fallback_meta.selected_primary,
                        "selected_fallback": fallback_meta.selected_fallback,
                        "attempted": fallback_meta.attempted,
                        "final_provider": fallback_meta.final_provider,
                        "used_fallback": fallback_meta.used_fallback,
                        **({"day_change_unavailable_reason": change_unavailable_reason}
                           if change_unavailable_reason else {}),
                    }
                )
            except Exception as exc:
                errors.append({
                    "symbol": symbol, "name": name, "error": redact_sensitive_text(exc),
                    **serialize_exception(exc),
                })

        return (
            {
                "market": market,
                "trade_date": trade_date,
                "indices": indices,
                "source": "historical-index-history",
            },
            {
                "mode": "historical",
                "history_interval": "1d",
                "trade_date": trade_date,
                "previous_trading_day": previous_trade_date,
                "per_index": per_index_meta,
                "partial_failure": len(errors) > 0,
                "errors": errors,
            },
        )

    def _build_index_ranking(self, indices: list[Quote]) -> list[dict]:
        ranked = []
        for q in indices:
            change_percent = q.change_percent
            ranked.append(
                {
                    "symbol": q.symbol,
                    "name": q.name,
                    "change_percent": change_percent if change_percent is not None and isfinite(change_percent) else None,
                    "change": q.change,
                    "price": q.price,
                    "source": q.source,
                }
            )
        ranked.sort(
            key=lambda x: (
                x["change_percent"] is None,
                0 if x["change_percent"] is None else -float(x["change_percent"]),
                x["symbol"],
            )
        )
        return ranked

    def _build_breadth(self, pools: dict[str, dict]) -> dict:
        def _count(pool_type: str):
            if pool_type not in pools:
                return None
            pool = pools.get(pool_type, {})
            if pool and pool.get("available", True) is False:
                return None
            return pool.get("count", 0)

        limit_up_count = _count("limit_up")
        limit_down_count = _count("limit_down")
        strong_count = _count("strong")
        # A zero denominator means the ratio is undefined; returning the raw
        # up-count here used to be misread as a 1:N ratio.
        ratio = round(limit_up_count / limit_down_count, 4) if limit_up_count is not None and limit_down_count else None
        spread = limit_up_count - limit_down_count if limit_up_count is not None and limit_down_count is not None else None
        return {
            "limit_up_count": limit_up_count,
            "limit_down_count": limit_down_count,
            "strong_count": strong_count,
            "limit_up_down_spread": spread,
            "limit_up_down_ratio": ratio,
            "limit_up_down_ratio_defined": ratio is not None,
        }

    def _build_sentiment(self, index_ranking: list[dict], breadth: dict) -> dict:
        score = 0.0
        up = breadth.get("limit_up_count")
        down = breadth.get("limit_down_count")
        strong = breadth.get("strong_count")
        known = [item for item in index_ranking if item.get("change_percent") is not None]
        if not known and up is None and down is None and strong is None:
            return {
                "score": None, "normalized_score": None, "label": "unknown", "label_zh": "未知",
                "score_semantics": SENTIMENT_SCORE_SCHEMA_NAME,
            }

        if up is not None:
            if up >= 80:
                score += 2.0
            elif up >= 40:
                score += 1.0

        if down is not None:
            if down <= 5:
                score += 1.0
            elif down >= 20:
                score -= 2.0
            elif down >= 10:
                score -= 1.0

        if strong is not None:
            if strong >= 300:
                score += 1.0
            elif strong >= 150:
                score += 0.5

        strongest = known[0].get("change_percent") if known else None
        weakest = known[-1].get("change_percent") if known else None
        if strongest is not None and strongest >= 1.5:
            score += 1.0
        if weakest is not None and weakest <= -1.5:
            score -= 1.0

        return build_sentiment_payload(score)

    def _build_highlights(self, index_ranking: list[dict], breadth: dict) -> dict:
        known = [item for item in index_ranking if item.get("change_percent") is not None]
        strongest = known[0] if known else None
        weakest = known[-1] if known else None
        spread = breadth.get("limit_up_down_spread")
        return {
            "strongest_index": strongest,
            "weakest_index": weakest,
            "limit_up_leads_limit_down": spread > 0 if spread is not None else None,
        }

    def _build_structure(
        self, index_ranking: list[dict], breadth: dict, *,
        covered_index_count: int, expected_index_count: int,
    ) -> dict:
        index_count = len(index_ranking)
        observed_count = sum(item.get("change_percent") is not None for item in index_ranking)
        advancing_count = sum(1 for item in index_ranking if item.get("change_percent") is not None and item.get("change_percent") > 0)
        declining_count = sum(1 for item in index_ranking if item.get("change_percent") is not None and item.get("change_percent") < 0)
        spread = breadth.get("limit_up_down_spread") or 0
        tags: list[str] = []

        if spread > 0:
            tags.append("limit_up_advantage")
        elif spread < 0:
            tags.append("limit_down_pressure")

        if (breadth.get("strong_count") or 0) >= 150:
            tags.append("broad_activity")

        if advancing_count >= max(3, index_count):
            tags.append("index_breadth_positive")
        elif declining_count >= max(3, index_count):
            tags.append("index_breadth_negative")

        return {
            "coverage_ratio": covered_index_count / expected_index_count if expected_index_count else None,
            "covered_index_count": covered_index_count,
            "expected_index_count": expected_index_count,
            "positive_ratio": (advancing_count / index_count) if index_count and observed_count == index_count else None,
            "stronger_ratio": None,
            "high_volume_ratio": None,
            "index_count": index_count,
            "index_change_observed_count": observed_count,
            "advancing_index_count": advancing_count,
            "declining_index_count": declining_count,
            "tags": tags,
        }

    def _build_stats(self, index_ranking: list[dict], breadth: dict) -> dict:
        changes = [float(item.get("change_percent")) for item in index_ranking if item.get("change_percent") is not None]
        return {
            "avg_return": (sum(changes) / len(changes)) if changes else None,
            "median_return": None,
            "avg_relative_strength": None,
            "median_relative_strength": None,
            "avg_volume_ratio": None,
            "median_volume_ratio": None,
            "max_drawdown_worst": None,
            "avg_max_drawdown": None,
            "best_return": max(changes) if changes else None,
            "worst_return": min(changes) if changes else None,
            "return_spread": ((max(changes) - min(changes)) if len(changes) >= 2 else None),
            "return_stddev": None,
            "relative_strength_stddev": None,
            "limit_up_count": breadth.get("limit_up_count"),
            "limit_down_count": breadth.get("limit_down_count"),
            "strong_count": breadth.get("strong_count"),
        }

    def _build_continuity(self, index_ranking: list[dict]) -> dict:
        return {
            "max_up_streak": None,
            "max_down_streak": None,
            "avg_up_streak": None,
            "avg_down_streak": None,
            "sustained_strength_count": None,
            "sustained_weakness_count": None,
            "applicable": False,
            "subject_size": len(index_ranking),
        }

    def _build_benchmark_summary(self, index_ranking: list[dict]) -> dict:
        return {
            "dominant_benchmark_symbol": None,
            "dominant_benchmark_name": None,
            "dominant_member_count": 0,
            "avg_benchmark_return": None,
            "benchmark_mix": [],
            "applicable": False,
            "subject_size": len(index_ranking),
        }

    def _build_rotation(self, index_ranking: list[dict], breadth: dict, review_mode: bool) -> dict:
        known = [item for item in index_ranking if item.get("change_percent") is not None]
        strongest = known[0].get("change_percent") if known else None
        weakest = known[-1].get("change_percent") if known else None
        observed_spread = breadth.get("limit_up_down_spread")
        has_observation = bool(known) or observed_spread is not None
        spread = observed_spread or 0
        score = 0.0
        if spread > 0:
            score += 1.0
        elif spread < 0:
            score -= 1.0
        if strongest is not None:
            score += strongest / 3.0
        if weakest is not None:
            score += weakest / 3.0

        if spread > 0 and strongest is not None and strongest > 0:
            label, label_zh = "broad_advance", "普涨轮动"
        elif spread < 0 and weakest is not None and weakest < 0:
            label, label_zh = "broad_decline", "普跌走弱"
        elif has_observation:
            label, label_zh = "mixed_rotation", "混合轮动"
        else:
            label, label_zh = "unknown", "未知"

        return {
            "label": label,
            "label_zh": label_zh,
            "score": round(score, 2) if has_observation else None,
            "positive_ratio": None,
            "negative_ratio": None,
            "outperform_ratio": None,
            "strong_trend_ratio": None,
            "weak_trend_ratio": None,
            "top1_return_contribution": None,
            "top3_return_contribution": None,
            "leader_symbols": [self._value(item, "symbol") for item in known[:1] if self._value(item, "symbol")],
            "laggard_symbols": [self._value(item, "symbol") for item in known[-1:] if self._value(item, "symbol")],
            "range_mode": review_mode,
            "applicable": review_mode,
        }

    def _value(self, item, key: str, default=None):
        if isinstance(item, dict):
            return item.get(key, default)
        return getattr(item, key, default)

    def _build_item_cards(self, ranking_items: list[dict], mode: str, trade_date: str) -> list[dict]:
        cards = []
        for item in ranking_items:
            cards.append(
                {
                    "symbol": self._value(item, "symbol"),
                    "name": self._value(item, "name"),
                    "mode": mode,
                    "trade_date": trade_date,
                    "start_date": None,
                    "end_date": None,
                    "close": self._value(item, "price"),
                    "relative_strength": None,
                    "return": self._value(item, "change_percent"),
                    "max_drawdown": None,
                    "volume_ratio": None,
                    "tags": [],
                    "benchmark": None,
                    "stats": {
                        "change": self._value(item, "change"),
                    },
                    "summary": None,
                    "source": self._value(item, "source"),
                }
            )
        return cards

    def _build_rankings(self, known_ranking: list[dict], top_n: int, trade_date: str, review_mode: bool) -> dict:
        # A verified point level without a change is still useful as a card,
        # but it cannot compete with measured returns in either direction.
        items = self._build_item_cards(known_ranking, mode=("trade_date_review" if review_mode else "realtime_brief"), trade_date=trade_date)
        sorted_by_return = sorted(items, key=lambda item: item["return"], reverse=True)
        sorted_by_return_asc = sorted(items, key=lambda item: item["return"])
        return {
            "leaders_by_return": sorted_by_return[:top_n],
            "laggards_by_return": sorted_by_return_asc[:top_n],
            "leaders_by_relative_strength": [],
            "leaders_by_volume_ratio": [],
            "drawdown_risk": [],
        }

    def _build_buckets(self, pools: dict[str, dict], top_n: int, trade_date: str, review_mode: bool) -> dict:
        def pool_cards(pool_type: str):
            top_items = pools.get(pool_type, {}).get("top_items", [])
            cards = []
            for item in top_items[:top_n]:
                cards.append(
                    {
                        "symbol": self._value(item, "symbol"),
                        "name": self._value(item, "name"),
                        "mode": "trade_date_review" if review_mode else "realtime_brief",
                        "trade_date": trade_date,
                        "start_date": None,
                        "end_date": None,
                        "close": self._value(item, "price"),
                        "relative_strength": None,
                        "return": self._value(item, "change_percent"),
                        "max_drawdown": None,
                        "volume_ratio": None,
                        "tags": [pool_type],
                        "benchmark": None,
                        "stats": {},
                        "summary": None,
                        "source": self._value(item, "source") or pools.get(pool_type, {}).get("source"),
                    }
                )
            return cards

        return {
            "strong_candidates": pool_cards("strong"),
            "weak_candidates": pool_cards("limit_down"),
            "volume_focus": [],
            "risk_alerts": pool_cards("limit_down"),
            "leaders": pool_cards("limit_up"),
            "followers": pool_cards("strong"),
            "draggers": pool_cards("limit_down"),
        }

    def _build_summary(
        self,
        indices,
        pools,
        requested_trade_date: str,
        effective_trade_date: str,
        brief_type: str,
        review_mode: bool,
        adjusted_to_previous_trading_day: bool,
        sentiment: dict,
        highlights: dict,
    ) -> str:
        index_parts = []
        for q in indices[:4]:
            name = getattr(q, "name", None) or getattr(q, "symbol", "指数")
            cp = getattr(q, "change_percent", None)
            if cp is None or not isfinite(cp):
                index_parts.append(f"{name} 涨跌幅未知")
            else:
                index_parts.append(f"{name} {cp:.2f}%")

        pool_part = ""
        if pools:
            def _display_count(pool_type: str):
                value = pools.get(pool_type, {}).get("count")
                return value if value is not None else "未知"

            up = _display_count("limit_up")
            down = _display_count("limit_down")
            strong = _display_count("strong")
            pool_part = f"；涨停 {up} 家，跌停 {down} 家，强势 {strong} 家"

        index_text = "，".join(index_parts) if index_parts else "指数概览暂不可用"

        strongest = highlights.get("strongest_index") or {}
        weakest = highlights.get("weakest_index") or {}
        strongest_text = strongest.get("name")
        strongest_cp = strongest.get("change_percent")
        weakest_text = weakest.get("name")
        weakest_cp = weakest.get("change_percent")
        extra = ""
        if strongest_text and weakest_text and strongest_cp is not None and weakest_cp is not None:
            extra = f"；最强指数 {strongest_text} {strongest_cp:.2f}%，最弱指数 {weakest_text} {weakest_cp:.2f}%，情绪 {sentiment.get('label_zh')}"
        elif sentiment.get("label_zh"):
            extra = f"；情绪 {sentiment.get('label_zh')}"

        if review_mode and adjusted_to_previous_trading_day:
            prefix = f"{requested_trade_date}（非交易日，按 {effective_trade_date} 复盘，{brief_type}）"
        elif review_mode:
            prefix = f"{effective_trade_date}（复盘，{brief_type}）"
        else:
            prefix = f"{effective_trade_date}（{brief_type}）"

        return f"{prefix}市场简报：{index_text}{pool_part}{extra}。"
