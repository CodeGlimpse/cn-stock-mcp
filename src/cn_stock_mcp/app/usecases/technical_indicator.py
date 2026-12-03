from json import dumps

from cn_stock_mcp.app.services.cache_service import CacheService
from cn_stock_mcp.app.services.fallback import run_with_fallback_meta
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
            request.start_date, request.end_date, request.limit,
            selection.primary, selection.fallback,
        ))
        cached = self.indicator_cache.get(cache_key)
        if cached is not None:
            return cached
        result, fallback_meta = run_with_fallback_meta(
            self.router,
            selection,
            lambda provider: provider.get_indicator(
                symbol=resolved.symbol,
                sec_type=resolved.sec_type,
                interval=request.interval,
                indicator=request.indicator,
                start=request.start_date,
                end=request.end_date,
                limit=request.limit,
            ),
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
            if not self._has_indicator_items(result):
                payload["meta"]["provider_empty_result"] = True
        self.indicator_cache.set(cache_key, payload)
        return payload

    @staticmethod
    def _has_indicator_items(value) -> bool:
        if hasattr(value, "model_dump"):
            value = value.model_dump()
        if isinstance(value, dict):
            return bool(value.get("items"))
        return bool(getattr(value, "items", None))
