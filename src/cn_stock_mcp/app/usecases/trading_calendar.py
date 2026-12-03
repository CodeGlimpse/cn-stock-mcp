from cn_stock_mcp.app.services.fallback import run_with_fallback_meta
from cn_stock_mcp.app.services.market_session import as_shanghai_time, build_trading_session_context
from cn_stock_mcp.app.services.provider_router import ProviderRouter


class TradingCalendarUseCase:
    def __init__(self, now_provider=None) -> None:
        self.router = ProviderRouter()
        self._now_provider = now_provider

    def execute(self, request):
        is_point_query = request.start_date is None and request.end_date is None
        # Use one Shanghai observation for both the default date and the
        # returned session so a provider call crossing midnight cannot disagree.
        market_now = as_shanghai_time(self._now_provider() if self._now_provider else None) if is_point_query else None
        target_date = request.date
        if target_date is None and market_now is not None:
            target_date = market_now.date().isoformat()

        selection = self.router.choose_provider(
            tool_name="trading_calendar",
            preferred=getattr(request, "provider", None),
        )
        result, fallback_meta = run_with_fallback_meta(
            self.router,
            selection,
            lambda provider: provider.get_trading_calendar(
                market=request.market,
                date=target_date,
                start_date=request.start_date,
                end_date=request.end_date,
                recent_limit=request.recent_limit,
            ),
        )
        payload = result if isinstance(result, dict) else {"data": result}
        payload.setdefault("meta", {})
        payload["meta"].update(
            {
                "selected_primary": fallback_meta.selected_primary,
                "selected_fallback": fallback_meta.selected_fallback,
                "attempted": fallback_meta.attempted,
                "final_provider": fallback_meta.final_provider,
                "used_fallback": fallback_meta.used_fallback,
            }
        )
        if market_now is not None:
            payload["session_context"] = build_trading_session_context(
                payload,
                now=market_now,
                target_date=payload.get("date"),
            )
        payload["source"] = fallback_meta.final_provider or selection.primary
        return payload
