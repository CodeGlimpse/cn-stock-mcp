from cn_stock_mcp.app.services.fallback import run_with_fallback_meta
from cn_stock_mcp.app.services.provider_router import ProviderRouter
from cn_stock_mcp.providers.errors import ProviderError


class StockSearchUseCase:
    def __init__(self) -> None:
        self.router = ProviderRouter()

    def execute(self, request):
        selection = self.router.choose_provider(
            tool_name="stock_search",
            sec_type=None,
            preferred=getattr(request, "provider", None),
        )
        def search(provider):
            arguments = {
                "query": request.query,
                "sec_types": request.sec_types,
                "market": request.market,
                "limit": request.limit,
            }
            with_status = getattr(provider, "search_instruments_with_catalog_status", None)
            if callable(with_status):
                return with_status(**arguments)
            return provider.search_instruments(**arguments), []

        (items, failed_catalogs), fallback_meta = run_with_fallback_meta(
            self.router, selection, search, should_fallback_result=lambda result: len(result[0]) == 0,
        )
        if not items and fallback_meta.last_error:
            # An attempted route failed, so the other provider's empty
            # result alone cannot establish that there were no matches.
            failure = fallback_meta.last_error
            raise ProviderError(
                failure["error_code"],
                "No match was returned and a requested search route was unavailable",
                retryable=failure["retryable"],
            )
        source = fallback_meta.final_provider or selection.primary
        result = {
            "items": items,
            "total": len(items),
            "source": source,
            "meta": {
                "selected_primary": fallback_meta.selected_primary,
                "selected_fallback": fallback_meta.selected_fallback,
                "attempted": fallback_meta.attempted,
                "final_provider": fallback_meta.final_provider,
                "used_fallback": fallback_meta.used_fallback,
            },
        }
        if items and failed_catalogs:
            result["partial_failure"] = True
            result["errors"] = [
                {
                    "scope": "search_catalog",
                    "sec_type": sec_type,
                    "provider": source,
                    "error_code": "PROVIDER_UNAVAILABLE",
                    "message": "A requested search catalog could not be read",
                    "retryable": True,
                }
                for sec_type in failed_catalogs
            ]
        return result
