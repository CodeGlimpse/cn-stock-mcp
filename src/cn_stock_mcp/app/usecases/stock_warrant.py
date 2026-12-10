from __future__ import annotations

from collections.abc import Callable

from cn_stock_mcp.app.models.stock_warrant import OptionItem, PartialEtfOptionSample, StockWarrantResult
from cn_stock_mcp.app.services.cache_service import CacheService
from cn_stock_mcp.app.services.provider_router import ProviderRouter
from cn_stock_mcp.providers.errors import ProviderError
from cn_stock_mcp.providers.adapters.akshare_stock_warrant_adapters import (
    adapt_option_row,
    build_warrant_summary,
)


class StockWarrantUseCase:
    _shared_cache: CacheService | None = None

    def __init__(self) -> None:
        self.router = ProviderRouter()
        if StockWarrantUseCase._shared_cache is None:
            StockWarrantUseCase._shared_cache = CacheService(maxsize=16, ttl=30)
        self.cache = StockWarrantUseCase._shared_cache

    def execute(self, request) -> dict:
        include = request.include
        etf_type = getattr(request, "etf_type", "50ETF期权")
        commodity_exchange = getattr(request, "commodity_exchange", "郑商所")
        top_n = request.top_n

        provider = self.router.get_provider("akshare")

        sections: dict[str, str] = {}
        failures: list[tuple[str, ProviderError]] = []
        partial_etf: PartialEtfOptionSample | None = None

        def load(
            section: str, cache_key: str, fetch: Callable[[], list[dict] | PartialEtfOptionSample],
        ) -> list[OptionItem]:
            nonlocal partial_etf
            if section not in include:
                return []
            try:
                raw_rows = self.cache.get(cache_key)
                if raw_rows is None:
                    raw_rows = fetch()
                    if isinstance(raw_rows, PartialEtfOptionSample):
                        items = [adapt_option_row(row) for row in raw_rows.rows]
                        partial_etf = raw_rows
                    else:
                        items = [adapt_option_row(row) for row in raw_rows]
                        self.cache.set(cache_key, raw_rows)
                else:
                    items = [adapt_option_row(row) for row in raw_rows]
            except Exception as exc:
                sections[section] = "error"
                code = exc.code if isinstance(exc, ProviderError) else "INTERNAL_ERROR"
                failures.append((section, ProviderError(
                    code,
                    "Option endpoint is not available in the installed AKShare version"
                    if code == "PROVIDER_ENDPOINT_UNAVAILABLE" else "Option section could not be loaded",
                    retryable=isinstance(exc, ProviderError) and exc.retryable,
                )))
                return []
            if section == "etf_option" and partial_etf is not None:
                sections[section] = "partial"
            else:
                sections[section] = "ok" if items else "empty"
            return items[:top_n] if top_n else items

        etf = load("etf_option", f"warrant:etf:{etf_type}", lambda: provider.get_etf_option(symbol=etf_type))
        commodity = load("commodity_option", f"warrant:commodity:{commodity_exchange}",
                         lambda: provider.get_commodity_option(exchange=commodity_exchange))
        index = load("index_option", "warrant:index:latest", lambda: provider.get_index_option())
        if failures and len(failures) == len(sections):
            raise failures[0][1]

        summary = build_warrant_summary(etf, commodity, index)
        if failures:
            if not (etf or commodity or index):
                summary = "已响应的期权分段未返回观测"
            summary += "；部分请求分段不可用：" + "、".join(name for name, _ in failures)

        if partial_etf is not None:
            summary += "；ETF期权采样因传输中断提前停止，仅包含已取得的行情"

        result = StockWarrantResult(
            etf_option=etf,
            etf_option_count=len(etf),
            commodity_option=commodity,
            commodity_option_count=len(commodity),
            index_option=index,
            index_option_count=len(index),
            summary=summary,
        )
        payload = {
            **result.model_dump(),
            "section_status": sections,
            "partial_failure": bool(failures) or partial_etf is not None,
            "errors": [
                {
                    "section": section, "error_code": error.code, "message": error.message,
                    "retryable": error.retryable, "provider": "akshare",
                }
                for section, error in failures
            ],
        }
        if partial_etf is not None:
            payload["etf_quote_coverage"] = {
                "attempted": partial_etf.attempted,
                "observed_quotes": len(partial_etf.rows),
                "failed_attempts": 1,
                "unobserved_attempts": partial_etf.attempted - len(partial_etf.rows) - 1,
                "not_attempted": partial_etf.not_attempted,
            }
            payload["errors"].append({
                "section": "etf_option", "error_code": "PROVIDER_UNAVAILABLE",
                "message": "ETF quote sampling stopped after a transport error",
                "retryable": True, "provider": "akshare",
            })
        return payload
