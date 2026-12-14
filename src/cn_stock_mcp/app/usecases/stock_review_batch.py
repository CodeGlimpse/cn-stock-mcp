from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from types import SimpleNamespace

from cn_stock_mcp.app.services.error_mapper import serialize_exception
from cn_stock_mcp.app.services.metric_schema import REVIEW_METRIC_SCHEMA
from cn_stock_mcp.app.services.review_sessions import summarize_range_samples
from cn_stock_mcp.app.usecases.stock_review import StockReviewUseCase
from cn_stock_mcp.infra.config import get_settings


class StockReviewBatchUseCase:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.single = StockReviewUseCase()

    def execute(self, request):
        items = []
        errors = []

        reviews = self._collect_reviews(request)
        for symbol in request.symbols:
            review = reviews.get(symbol)
            if review is None:
                continue
            if isinstance(review, Exception):
                errors.append({"symbol": symbol, **serialize_exception(review)})
                continue
            card = self._to_card(review)
            items.append(card)
            if review.get("partial_failure"):
                nested_errors = review.get("errors") or [
                    {
                        "error_code": "PARTIAL_RESULT",
                        "message": "single-stock review reported a partial failure",
                        "retryable": True,
                    }
                ]
                for nested in nested_errors:
                    if isinstance(nested, dict):
                        errors.append({"symbol": symbol, **nested})

        filtered_items = self._apply_filters(items, request)
        sorted_items = self._sort_items(filtered_items, request.sort_by, request.descending)
        top_items = sorted_items[: request.top_n]
        # Missing values are retained at the end of the response for inspection,
        # but do not have an observed position in the sort summary.
        observed_items = [item for item in top_items if item.get(request.sort_by) is not None]
        missing_sort_count = len(top_items) - len(observed_items)
        omitted_items = sorted_items[len(top_items):]
        omitted_observed_count = sum(item.get(request.sort_by) is not None for item in omitted_items)
        cutoff_tied = bool(
            observed_items and omitted_items
            and observed_items[-1][request.sort_by] == omitted_items[0].get(request.sort_by)
        )
        groups = self._build_groups(top_items)
        mode = top_items[0]["mode"] if top_items else (
            "range_review" if request.start_date and request.end_date else "trade_date_review"
        )
        sort_evidence = {
            "basis": "returned_cards",
            "metric": request.sort_by,
            "observed_count": len(observed_items),
            "missing_count": missing_sort_count,
        }
        range_meta = {}
        sort_ranges = None
        if mode == "range_review":
            # The response freshness uses all returned cards. A rank comparison
            # instead needs dates for the cards that actually have the sort metric.
            sort_ranges = summarize_range_samples(observed_items)
            sort_ranges["basis"] = "returned_cards_with_observed_sort_metric"
            sort_evidence["range_boundaries"] = sort_ranges
            sample = summarize_range_samples(top_items)
            sample["basis"] = "returned_cards_observed_daily_bar_date_bounds"
            range_meta = {
                "source_date": max((bounds["end_date"] for bounds in sample["observed_ranges"]), default=None),
                "range_sample_evidence": sample,
            }

        return {
            "mode": mode,
            "requested_trade_date": request.trade_date,
            "requested_start_date": request.start_date,
            "requested_end_date": request.end_date,
            "sort_by": request.sort_by,
            "descending": request.descending,
            "filters": {
                "min_relative_strength": request.min_relative_strength,
                "min_return": request.min_return,
                "max_drawdown_limit": request.max_drawdown_limit,
                "min_volume_ratio": request.min_volume_ratio,
            },
            "items": top_items,
            "groups": groups,
            "count": len(top_items),
            "filtered_from": len(items),
            "total_symbols": len(request.symbols),
            "partial_failure": len(errors) > 0,
            "errors": errors,
            "summary": self._build_summary(
                observed_items, missing_sort_count, request.sort_by, groups, sort_ranges,
                omitted_observed_count=omitted_observed_count, cutoff_tied=cutoff_tied,
            ),
            "meta": {
                **range_meta,
                "sort_metric_evidence": sort_evidence,
                "metric_schema": REVIEW_METRIC_SCHEMA,
                "max_workers": max(1, min(len(request.symbols), int(getattr(self.settings, "stock_review_batch_max_workers", 4) or 4))),
                "completed_count": len(items),
                "score_fields": {
                    "relative_strength": "relative_strength_pct",
                    "return": "return_pct",
                    "max_drawdown": "max_drawdown_pct",
                    "volume_ratio": "volume_ratio",
                },
            },
        }

    def _collect_reviews(self, request) -> dict[str, dict | Exception]:
        symbols = list(request.symbols)
        if not symbols:
            return {}

        max_workers = max(1, min(len(symbols), int(getattr(self.settings, "stock_review_batch_max_workers", 4) or 4)))
        if max_workers == 1:
            return {symbol: self._run_single(symbol, request) for symbol in symbols}

        results: dict[str, dict | Exception] = {}
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_map = {executor.submit(self._run_single, symbol, request): symbol for symbol in symbols}
            for future in as_completed(future_map):
                symbol = future_map[future]
                try:
                    results[symbol] = future.result()
                except Exception as exc:  # pragma: no cover
                    results[symbol] = exc
        return results

    def _run_single(self, symbol: str, request):
        try:
            single_req = SimpleNamespace(
                symbol=symbol,
                trade_date=request.trade_date,
                start_date=request.start_date,
                end_date=request.end_date,
                adjust=request.adjust,
                provider=request.provider,
            )
            injected_single = getattr(self, "single", None)
            if injected_single is not None and injected_single.__class__ is not StockReviewUseCase:
                return injected_single.execute(single_req)
            return StockReviewUseCase().execute(single_req)
        except Exception as exc:
            return exc

    def _to_card(self, review: dict) -> dict:
        stats = review.get("stats", {})
        relative_strength = stats.get("relative_strength_pct")
        return_pct = stats.get("return_pct")
        max_drawdown = stats.get("max_drawdown_pct")
        volume_ratio = stats.get("volume_ratio")
        tags = self._build_tags(stats, relative_strength, return_pct, max_drawdown, volume_ratio)

        latest_bar = review.get("latest_bar")
        card = {
            "symbol": review.get("symbol"),
            "mode": review.get("mode"),
            "trade_date": review.get("trade_date"),
            "start_date": review.get("start_date"),
            "end_date": review.get("end_date"),
            "close": getattr(latest_bar, "close", None) if latest_bar is not None else None,
            "relative_strength": relative_strength,
            "return": return_pct,
            "max_drawdown": max_drawdown,
            "volume_ratio": volume_ratio,
            "tags": tags,
            "benchmark": review.get("benchmark"),
            "stats": stats,
            "summary": review.get("summary"),
            "source": review.get("source"),
        }
        if card["mode"] == "range_review":
            evidence = (review.get("meta") or {}).get("daily_session_evidence")
            if isinstance(evidence, dict):
                card["daily_session_evidence"] = dict(evidence)
            stats_units = review.get("stats_units")
            if isinstance(stats_units, dict) and "avg_volume" in stats_units:
                card["stats_units"] = {"avg_volume": stats_units["avg_volume"]}
        return card

    def _build_tags(self, stats: dict, relative_strength, return_pct, max_drawdown, volume_ratio):
        tags = []
        if relative_strength is not None and relative_strength > 0:
            tags.append("stronger_than_benchmark")
        if return_pct is not None and return_pct > 0:
            tags.append("positive_return")
        if max_drawdown is not None and max_drawdown >= 8:
            tags.append("drawdown_risk")
        if volume_ratio is not None and volume_ratio >= 1.2:
            tags.append("high_volume")
        if stats.get("up_streak", 0) >= 2:
            tags.append("up_streak")
        if stats.get("down_streak", 0) >= 2:
            tags.append("down_streak")
        return tags

    def _apply_filters(self, items: list[dict], request) -> list[dict]:
        filtered = []
        for item in items:
            if request.min_relative_strength is not None:
                if item.get("relative_strength") is None or item.get("relative_strength") < request.min_relative_strength:
                    continue
            if request.min_return is not None:
                if item.get("return") is None or item.get("return") < request.min_return:
                    continue
            if request.max_drawdown_limit is not None:
                if item.get("max_drawdown") is None or item.get("max_drawdown") > request.max_drawdown_limit:
                    continue
            if request.min_volume_ratio is not None:
                if item.get("volume_ratio") is None or item.get("volume_ratio") < request.min_volume_ratio:
                    continue
            filtered.append(item)
        return filtered

    def _sort_items(self, items: list[dict], sort_by: str, descending: bool) -> list[dict]:
        key_map = {
            "relative_strength": "relative_strength",
            "return": "return",
            "max_drawdown": "max_drawdown",
            "volume_ratio": "volume_ratio",
        }
        key_name = key_map[sort_by]
        return sorted(
            items,
            key=lambda item: self._sort_value(item.get(key_name), descending),
            reverse=descending,
        )

    def _sort_value(self, value, descending: bool):
        if value is None:
            return float("-inf") if descending else float("inf")
        return value

    def _build_groups(self, items: list[dict]) -> dict:
        return {
            "strong_candidates": sum(1 for item in items if "stronger_than_benchmark" in item.get("tags", []) and "positive_return" in item.get("tags", [])),
            "risk_candidates": sum(1 for item in items if "drawdown_risk" in item.get("tags", []) or "down_streak" in item.get("tags", [])),
            "volume_focus": sum(1 for item in items if "high_volume" in item.get("tags", [])),
            "up_streak_candidates": sum(1 for item in items if "up_streak" in item.get("tags", [])),
        }

    def _build_summary(self, observed_items: list[dict], missing_count: int, sort_by: str,
                       groups: dict, sort_ranges: dict | None = None, *,
                       omitted_observed_count: int = 0, cutoff_tied: bool = False) -> str:
        total_count = len(observed_items) + missing_count
        if not total_count:
            return "批量复盘无结果。"
        metric = {
            "relative_strength": "相对强弱",
            "return": "收益",
            "max_drawdown": "回撤",
            "volume_ratio": "量比",
        }.get(sort_by, sort_by)
        notes = []
        if len(observed_items) > 1:
            if sort_ranges is not None and sort_ranges["status"] != "agreed":
                reason = ("实际日线区间不一致" if sort_ranges["status"] == "mixed"
                          else "有标的的实际日线区间无法核验")
                ordering = f"仅按 {metric} 数值排序；{reason}，不作同区间比较"
            else:
                first, last = observed_items[0], observed_items[-1]
                first_value, last_value = first[sort_by], last[sort_by]
                ordering = f"按 {metric} 排序，返回卡片中"
                if first_value == last_value:
                    ordering += f"{len(observed_items)} 只指标同值，不区分名次"
                else:
                    first_count = sum(item[sort_by] == first_value for item in observed_items)
                    last_count = sum(item[sort_by] == last_value for item in observed_items)
                    head = f"前端 {first_count} 只同值" if first_count > 1 else f"首位 {first.get('symbol')}"
                    if last_count > 1:
                        tail = f"末端 {last_count} 只同值"
                    elif cutoff_tied:
                        tail = "末端同值"
                    else:
                        tail = f"末位 {last.get('symbol')}"
                    ordering += f"{head}，{tail}"
                if sort_ranges is not None and sort_ranges["missing_effective_boundary_count"]:
                    notes.append("实际日线未覆盖有效区间边界，按返回样本比较")
        elif observed_items:
            ordering = f"按 {metric} 排序，返回卡片中仅 {observed_items[0].get('symbol')} 有可用数据"
        else:
            ordering = f"返回卡片的排序指标 {metric} 无可用数据"
        if omitted_observed_count:
            notes.append(f"另有 {omitted_observed_count} 只有可用数据未返回")
        if cutoff_tied:
            notes.append("截取处另有相同数值")
        if missing_count:
            notes.append(f"{missing_count} 只缺少该指标，不计入排序摘要")
        if notes:
            ordering += f"（{'；'.join(notes)}）"
        return (
            f"批量复盘完成：共 {total_count} 只；{ordering}；"
            f"强势候选 {groups.get('strong_candidates', 0)}，风险候选 {groups.get('risk_candidates', 0)}，放量关注 {groups.get('volume_focus', 0)}。"
        )
