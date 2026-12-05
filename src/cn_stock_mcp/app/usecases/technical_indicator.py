from datetime import date, datetime
from json import dumps
from math import isfinite

from cn_stock_mcp.app.services.cache_service import CacheService
from cn_stock_mcp.app.services.fallback import run_with_fallback_meta
from cn_stock_mcp.app.services.market_session import as_shanghai_time
from cn_stock_mcp.app.services.provider_router import ProviderRouter
from cn_stock_mcp.app.services.symbol_resolver import SymbolResolver
from cn_stock_mcp.infra.config import get_settings


class TechnicalIndicatorUseCase:
    _shared_indicator_cache: CacheService | None = None

    def __init__(self) -> None:
        self.router = ProviderRouter()
        self.resolver = SymbolResolver()
        settings = get_settings()
        if TechnicalIndicatorUseCase._shared_indicator_cache is None:
            TechnicalIndicatorUseCase._shared_indicator_cache = CacheService(
                maxsize=2048, ttl=max(int(settings.cache_ttl_indicator_seconds or 300), 10)
            )
        self.indicator_cache = TechnicalIndicatorUseCase._shared_indicator_cache

    def execute(self, request):
        resolved = self.resolver.resolve(request.symbol, request.sec_type)
        start = date.fromisoformat(request.start_date) if request.start_date else None
        end = date.fromisoformat(request.end_date) if request.end_date else None
        selection = self.router.choose_provider(
            tool_name="technical_indicator",
            symbol=resolved.symbol,
            sec_type=resolved.sec_type,
            preferred=getattr(request, "provider", None),
        )
        # Every upstream argument and the effective provider chain affect
        # the result; date windows or provider switches must not share it.
        cache_key = dumps((
            resolved.symbol, resolved.sec_type, request.interval, request.indicator,
            start.isoformat() if start else None, end.isoformat() if end else None, request.limit,
            selection.primary, selection.fallback,
        ))
        cached = self.indicator_cache.get(cache_key)
        if cached is not None:
            return cached
        def load(provider):
            response = provider.get_indicator(
                symbol=resolved.symbol,
                sec_type=resolved.sec_type,
                interval=request.interval,
                indicator=request.indicator,
                start=start.isoformat() if start else None,
                end=end.isoformat() if end else None,
                limit=request.limit,
            )
            return self._bound_response(response, start, end, request.limit) if start or end else response

        result, fallback_meta = run_with_fallback_meta(
            self.router,
            selection,
            load,
            should_fallback_result=lambda value: not self._has_indicator_items(value),
        )
        payload = result.model_dump() if hasattr(result, "model_dump") else result
        if isinstance(payload, dict):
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
            if not self._has_indicator_items(payload):
                payload["items"] = []
                payload["meta"]["provider_empty_result"] = True
                return payload
        self.indicator_cache.set(cache_key, payload)
        return payload

    @staticmethod
    def _bound_response(value, start: date | None, end: date | None, limit: int):
        payload = value.model_dump() if hasattr(value, "model_dump") else value
        if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
            return payload
        retained = []
        for point in payload["items"]:
            raw_time = point.get("time") if isinstance(point, dict) else None
            if not isinstance(raw_time, str):
                continue
            try:
                local = as_shanghai_time(datetime.fromisoformat(raw_time))
            except (ValueError, OverflowError):
                continue
            if (start and local.date() < start) or (end and local.date() > end):
                continue
            retained.append((local, point))
        retained.sort(key=lambda pair: pair[0])
        return {**payload, "items": [point for _, point in retained[-limit:]]}

    @staticmethod
    def _has_indicator_items(value) -> bool:
        if hasattr(value, "model_dump"):
            value = value.model_dump()
        items = value.get("items") if isinstance(value, dict) else None
        if not isinstance(items, list):
            return False
        for point in items:
            if not isinstance(point, dict):
                continue
            time = point.get("time")
            if not isinstance(time, str):
                continue
            try:
                datetime.fromisoformat(time)
            except ValueError:
                continue
            values = point.get("values")
            if isinstance(values, dict) and any(
                not isinstance(number, bool) and isinstance(number, (int, float)) and isfinite(number)
                for number in values.values()
            ):
                return True
        return False
