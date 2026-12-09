from __future__ import annotations

from datetime import date, datetime
from math import isfinite

from cn_stock_mcp.app.models.index_enhance import IndexEnhanceResult
from cn_stock_mcp.app.usecases.index_compose import IndexComposeUseCase
from cn_stock_mcp.app.usecases.stock_history import StockHistoryUseCase
from cn_stock_mcp.app.services.cache_service import CacheService
from cn_stock_mcp.app.services.market_session import as_shanghai_time
from cn_stock_mcp.app.services.provider_router import ProviderRouter
from cn_stock_mcp.providers.adapters.index_enhance_adapters import (
    build_enhance_members,
    build_index_enhance_summary,
    build_index_enhance_summary_text,
    build_industry_exposure,
    build_weight_exposure,
    calc_enhanced_return,
    calc_index_return,
    normalize_index_code,
    normalize_stock_symbol,
    positive_weight_quote_members,
)
from cn_stock_mcp.app.services.fallback import run_with_fallback


def _observation_day(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if len(text) == 8 and text.isascii() and text.isdigit():
        text = f"{text[:4]}-{text[4:6]}-{text[6:]}"
    try:
        if date.fromisoformat(text[:10]).isoformat() != text[:10]:
            return None
        if len(text) > 10 and text[10] not in {" ", "T"}:
            return None
        return as_shanghai_time(datetime.fromisoformat(text)).date().isoformat()
    except (ValueError, OverflowError):
        return None


class _HistoryRequest:
    def __init__(self, symbol: str, sec_type: str, interval: str, start_date, end_date, limit: int, adjust):
        self.symbol = symbol
        self.sec_type = sec_type
        self.interval = interval
        self.start_date = start_date
        self.end_date = end_date
        self.limit = limit
        self.adjust = adjust
        self.provider = None


class _ComposeRequest:
    def __init__(self, index_code: str, top_n: int, include_weight: bool, sort_by: str, descending: bool):
        self.index_code = index_code
        self.top_n = top_n
        self.include_weight = include_weight
        self.sort_by = sort_by
        self.descending = descending


class IndexEnhanceUseCase:
    _profile_cache: CacheService | None = None

    def __init__(self) -> None:
        self.router = ProviderRouter()
        self.index_compose = IndexComposeUseCase()
        self.stock_history = StockHistoryUseCase()
        if IndexEnhanceUseCase._profile_cache is None:
            IndexEnhanceUseCase._profile_cache = CacheService(maxsize=512, ttl=1800)
        self.profile_cache = IndexEnhanceUseCase._profile_cache

    def execute(self, request) -> dict:
        index_code = normalize_index_code(request.index_code)
        limit = request.top_n
        weighting = request.weighting
        historical = bool(request.start_date or request.end_date)

        compose = self.index_compose.execute(_ComposeRequest(
            index_code=index_code,
            top_n=limit,
            include_weight=True,
            sort_by="weight",
            descending=True,
        ))
        constituents = compose.get("items", [])

        index_symbol = self._index_symbol(index_code)
        history = self.stock_history.execute(_HistoryRequest(
            symbol=index_symbol,
            sec_type="index",
            interval="1d",
            start_date=request.start_date,
            end_date=request.end_date,
            # Keep enough bars to calculate the requested interval return;
            # limit=1 silently reduced range requests to a one-day snapshot.
            limit=1000 if historical else 2,
            adjust=None,
        ))
        history_items = history.get("items", [])
        benchmark_return = calc_index_return(history_items)

        symbols = [normalize_stock_symbol(self._field(c, "symbol"), self._field(c, "exchange")) for c in constituents]
        # Latest member quotes are not historical constituent returns.
        quotes = {} if historical else self._get_quotes(symbols)

        benchmark_day = None
        quote_days: set[str] = set()
        finite_quote_count = undated_quote_count = 0
        if not historical and benchmark_return is not None:
            # calc_index_return always terminates on the final returned bar.
            benchmark_day = _observation_day(self._field(history_items[-1], "time"))
            for symbol in symbols:
                quote = quotes.get(symbol)
                change = getattr(quote, "change_percent", None)
                if change is not None and isfinite(change):
                    # Finite member comparisons also include members that
                    # do not have a positive weight in the portfolio sample.
                    finite_quote_count += 1
                    day = _observation_day(getattr(quote, "timestamp", None))
                    if day is None:
                        undated_quote_count += 1
                    else:
                        quote_days.add(day)
        date_mismatch = benchmark_day is not None and any(day != benchmark_day for day in quote_days)
        date_unverified = (
            not historical and not date_mismatch
            and benchmark_return is not None and isfinite(benchmark_return)
            and finite_quote_count > 0 and (benchmark_day is None or undated_quote_count > 0)
        )
        comparison_benchmark = None if date_mismatch else benchmark_return

        industries = self._get_industries(symbols)
        members = build_enhance_members(constituents, quotes, comparison_benchmark, industries=industries)
        enhanced_return, total_weight = calc_enhanced_return(members, weighting)
        if weighting == "equal":
            total_weight = None

        eligible_count = len(positive_weight_quote_members(members)) if weighting == "weight" else None
        summary_obj = compose.get("summary")
        index_name = summary_obj.get("index_name") if isinstance(summary_obj, dict) else None
        summary = build_index_enhance_summary(
            index_code=index_code,
            index_name=index_name,
            benchmark_return=comparison_benchmark,
            enhanced_return=enhanced_return,
            members=members,
            total_weight=total_weight,
            weighting=weighting,
        )
        if date_mismatch:
            # Keep the separately observed benchmark without treating it as comparable.
            summary.benchmark_return = benchmark_return
        weight_exposure = build_weight_exposure(members)
        industry_exposure, industry_coverage = build_industry_exposure(members)
        weighted_unavailable = weighting == "weight" and enhanced_return is None
        if historical:
            summary.method = "historical_benchmark_only"
            summary_text = f"{index_code} 历史基准与当前成分暴露；缺少同期成分收益，不计算超额收益。"
        elif weighted_unavailable:
            summary.method = "weighted_quote_unavailable"
            summary_text = f"{index_code} 未计算指数权重收益：没有同时具备有效涨跌幅和正指数权重的返回成分。"
        elif date_unverified:
            summary_text = (
                f"{index_code} 日期未核实的快照估算：样本{enhanced_return:.2f}%，"
                f"基准{benchmark_return:.2f}%，估算差值{summary.excess_return:+.2f}个百分点"
            )
        elif not date_mismatch:
            summary_text = build_index_enhance_summary_text(summary)
        else:
            summary_text = f"{index_code} 成分报价日期与基准日期不一致，不计算超额收益"
        if date_mismatch:
            if weighted_unavailable:
                summary_text = summary_text.rstrip("。") + "；成分报价日期与基准日期不一致，不计算超额收益"
            if len(quote_days) > 1:
                summary_text += "；成分报价来自不同日期，样本收益和权重不代表同日组合"
        if date_unverified:
            if weighted_unavailable:
                summary_text = summary_text.rstrip("。") + "；成分比较仅为日期未核实的快照估算"
            reasons = []
            if benchmark_day is None:
                reasons.append("基准日期不可核实")
            if undated_quote_count:
                reasons.append(f"{undated_quote_count}/{finite_quote_count} 只参与成分比较的报价日期不可核实")
            summary_text += "；" + "，".join(reasons)
        if not historical and not weighted_unavailable and eligible_count is not None and eligible_count < len(members):
            summary_text += f"；加权收益仅使用本次返回的 {eligible_count}/{len(members)} 只成分"

        result = IndexEnhanceResult(
            summary=summary,
            members=members,
            weight_exposure=weight_exposure,
            industry_exposure=industry_exposure,
            industry_coverage=industry_coverage,
            summary_text=summary_text,
        )
        payload = result.model_dump()
        payload["compose_used_fallback_endpoint"] = compose.get("used_fallback_endpoint", False)
        if historical:
            payload["meta"] = {
                "comparison_mode": "historical_benchmark_only",
                "constituent_basis": "current_provider_snapshot",
                "member_performance_available": False,
                "comparison_unavailable_reason": "no_time_aligned_historical_constituent_returns",
                "benchmark_start_date": request.start_date,
                "benchmark_end_date": request.end_date,
            }
        elif weighting == "weight":
            payload["meta"] = {
                "weighting_scope": "returned_positive_index_weights_with_observed_quote_changes",
                "weighting_coverage": (
                    "unavailable" if not eligible_count else "complete_sample" if eligible_count == len(members) else "partial_sample"
                ),
                "weighted_member_count": eligible_count,
                "returned_member_count": len(members),
            }
        if date_mismatch:
            payload.setdefault("meta", {}).update({
                "comparison_unavailable_reason": "benchmark_quote_date_mismatch",
                "benchmark_observation_date": benchmark_day,
                "observed_member_quote_dates": sorted(quote_days),
                "compared_member_count": 0,
            })
        if date_unverified:
            payload.setdefault("meta", {})["comparison_date_evidence"] = {
                "status": "unverified",
                "benchmark_observation_date": benchmark_day,
                "observed_member_quote_dates": sorted(quote_days),
                "finite_member_quote_count": finite_quote_count,
                "undated_member_quote_count": undated_quote_count,
            }
        return payload

    def _get_quotes(self, symbols: list[str]) -> dict[str, object]:
        if not symbols:
            return {}
        results: dict[str, object] = {}
        for symbol in symbols:
            selection = self.router.choose_provider(tool_name="stock_quote", symbol=symbol, sec_type="stock")
            for provider_name in [selection.primary, *selection.fallback]:
                provider = self.router.get_provider(provider_name)
                try:
                    quote = provider.get_quote(symbol, "stock")
                    results[quote.symbol] = quote
                    break
                except Exception:
                    continue
        return results

    def _get_industries(self, symbols: list[str]) -> dict[str, str | None]:
        if not symbols:
            return {}
        out: dict[str, str | None] = {}
        for symbol in symbols:
            cached = self.profile_cache.get(f"index_enhance:industry:{symbol}")
            if cached is not None:
                out[symbol] = cached
                continue
            selection = self.router.choose_provider(tool_name="stock_profile", symbol=symbol, sec_type="stock")
            try:
                detail = run_with_fallback(
                    self.router,
                    selection,
                    lambda provider: provider.get_profile(symbol, include=["profile"]),
                )
                industry = getattr(getattr(detail, "profile", None), "industry", None)
            except Exception:
                industry = None
            self.profile_cache.set(f"index_enhance:industry:{symbol}", industry)
            out[symbol] = industry
        return out

    @staticmethod
    def _field(item, name: str):
        if isinstance(item, dict):
            return item.get(name)
        return getattr(item, name, None)

    @staticmethod
    def _index_symbol(index_code: str) -> str:
        if index_code.startswith(("399", "159")):
            return f"{index_code}.SZ"
        if index_code.startswith("899"):
            return f"{index_code}.BJ"
        return f"{index_code}.SH"
