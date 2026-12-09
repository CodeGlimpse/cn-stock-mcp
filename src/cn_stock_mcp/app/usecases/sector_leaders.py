from __future__ import annotations

from math import isfinite
from types import SimpleNamespace

from cn_stock_mcp.app.services.provider_router import ProviderRouter
from cn_stock_mcp.app.services.review_sessions import summarize_range_samples, summarize_reviewed_sessions
from cn_stock_mcp.app.usecases.sector_lookup import SectorLookupUseCase
from cn_stock_mcp.app.usecases.stock_review_batch import StockReviewBatchUseCase
from cn_stock_mcp.providers.errors import ProviderError


class SectorLeadersUseCase:
    def __init__(self) -> None:
        self.router = ProviderRouter()
        self.sector_lookup = SectorLookupUseCase()
        self.batch_review = StockReviewBatchUseCase()

    @staticmethod
    def _rank(items: list[dict], key: str, descending: bool = True, top_n: int = 3) -> list[dict]:
        observed = [item for item in items if SectorLeadersUseCase._observed(item.get(key))]
        return sorted(observed, key=lambda item: item[key], reverse=descending)[:top_n]

    @staticmethod
    def _observed(value) -> bool:
        return isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value)

    def execute(self, request):
        members_resp = self.sector_lookup.execute(
            SimpleNamespace(
                mode="children",
                sector_type=getattr(request, "sector_type", "primary"),
                sector_name=request.sector_name,
                limit=request.limit,
                provider=request.provider,
            )
        )
        members = members_resp.get("items", [])
        symbols = [item.symbol for item in members if getattr(item, "symbol", None)]
        if not symbols:
            raise ProviderError("EMPTY_RESULT", f"No sector members found for {request.sector_name}", retryable=False)

        batch_resp = self.batch_review.execute(
            SimpleNamespace(
                symbols=symbols,
                trade_date=request.trade_date,
                start_date=request.start_date,
                end_date=request.end_date,
                adjust=request.adjust,
                provider="akshare",
                sort_by=request.sort_by,
                descending=request.descending,
                top_n=request.limit,
                min_relative_strength=request.min_relative_strength,
                min_return=request.min_return,
                max_drawdown_limit=request.max_drawdown_limit,
                min_volume_ratio=request.min_volume_ratio,
            )
        )

        items = batch_resp.get("items", [])
        mode = batch_resp.get("mode")
        requested_trade_date = batch_resp.get("requested_trade_date")
        trade_date = source_date = date_evidence = range_evidence = None
        # Both ranking groups and the review count still describe the
        # filtered sample, even when the displayed list is shortened.
        if mode == "trade_date_review":
            trade_date, date_evidence = summarize_reviewed_sessions(items)
            date_evidence["basis"] = "filtered_review_sample"
            source_date = trade_date
        elif mode == "range_review":
            range_evidence = summarize_range_samples(items)
            range_evidence["basis"] = "filtered_review_sample_observed_daily_bar_date_bounds"
            if range_evidence["status"] == "agreed":
                source_date = range_evidence["observed_ranges"][0]["end_date"]

        leaders = self._rank(items, key=request.sort_by, descending=request.descending, top_n=request.top_n)
        followers = [
            item
            for item in self._rank(items, key="relative_strength", descending=True, top_n=max(request.top_n * 3, 10))
            if item.get("symbol") not in {x.get("symbol") for x in leaders}
            and self._observed(item.get("return"))
            and item.get("return") > 0
        ][: request.top_n]
        draggers = self._rank(items, key="return", descending=False, top_n=request.top_n)
        summary = f"{request.sector_name} 龙头快照：龙头 {len(leaders)} 只，跟风 {len(followers)} 只，拖累 {len(draggers)} 只。"
        if date_evidence is not None:
            if trade_date is None:
                summary += "无法确认统一的实际复盘交易日。"
            elif trade_date != requested_trade_date:
                summary += f"按实际交易日 {trade_date} 复盘。"

        return {
            "subject_type": "sector_leaders",
            "subject_name": request.sector_name,
            "sector_name": request.sector_name,
            "sector_type": getattr(request, "sector_type", "primary"),
            "mode": mode,
            "trade_date": trade_date,
            "requested_trade_date": requested_trade_date,
            "start_date": batch_resp.get("requested_start_date"),
            "end_date": batch_resp.get("requested_end_date"),
            "member_count": len(symbols),
            "reviewed_count": len(items),
            "leaders": leaders,
            "followers": followers,
            "draggers": draggers,
            "items": items[: request.top_n] if getattr(request, "return_mode", "full") == "ranked_only" else items,
            "partial_failure": batch_resp.get("partial_failure", False),
            "errors": batch_resp.get("errors", []),
            "meta": {
                "sort_by": request.sort_by,
                "descending": request.descending,
                "top_n": request.top_n,
                "return_mode": getattr(request, "return_mode", "full"),
                "filtered_from": len(items),
                "filtered_count": len(items),
                "ranked_count": len(leaders),
                "lookup_meta": members_resp.get("meta", {}),
                "source_date": source_date,
                **({"trade_date_evidence": date_evidence} if date_evidence is not None else {}),
                **({"range_sample_evidence": range_evidence} if range_evidence is not None else {}),
            },
            "summary": summary,
        }
