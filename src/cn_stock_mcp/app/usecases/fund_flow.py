from __future__ import annotations

from cn_stock_mcp.app.models.fund_flow import FundFlowResult
from cn_stock_mcp.app.services.cache_service import CacheService
from cn_stock_mcp.app.services.provider_router import ProviderRouter
from cn_stock_mcp.infra.config import get_settings
from cn_stock_mcp.infra.time_utils import normalize_symbol
from cn_stock_mcp.providers.errors import ProviderError
from cn_stock_mcp.providers.adapters.akshare_fund_flow_adapters import (
    adapt_industry_fund_flow_row,
    adapt_market_fund_flow_row,
    adapt_stock_fund_flow_row,
    build_fund_flow_summary,
)


class FundFlowUseCase:
    _shared_cache: CacheService | None = None

    def __init__(self) -> None:
        self.router = ProviderRouter()
        settings = get_settings()
        if FundFlowUseCase._shared_cache is None:
            FundFlowUseCase._shared_cache = CacheService(maxsize=16, ttl=30)
        self.cache = FundFlowUseCase._shared_cache

    def execute(self, request) -> dict:
        include = request.include
        period = getattr(request, "period", "即时")
        symbol = getattr(request, "symbol", "")
        top_n = request.top_n

        if "stock" in include:
            if not symbol:
                raise ValueError("symbol is required when include contains 'stock'")
            code, market_code = self._stock_identity(symbol)

        provider = self.router.get_provider("akshare")

        market = []
        market_observations = []
        industry = []
        stock = []
        unknown_dates = {}

        if "market" in include:
            cache_key = "fundflow:market"
            raw_rows = self.cache.get(cache_key)
            if raw_rows is None:
                raw_rows = provider.get_market_fund_flow()
                self.cache.set(cache_key, raw_rows)
            market_observations = [adapt_market_fund_flow_row(r) for r in raw_rows]
            market, unknown_dates["market"] = self._select_time_series(market_observations, top_n)

        if "industry" in include:
            cache_key = f"fundflow:industry:{period}"
            raw_rows = self.cache.get(cache_key)
            if raw_rows is None:
                raw_rows = provider.get_industry_fund_flow(symbol=period)
                self.cache.set(cache_key, raw_rows)
            industry = [adapt_industry_fund_flow_row(r, period=period) for r in raw_rows]
            industry = self._sort_industry(industry, request)
            if top_n:
                industry = industry[:top_n]

        if "stock" in include:
            cache_key = f"fundflow:stock:{market_code}:{code}"
            raw_rows = self.cache.get(cache_key)
            if raw_rows is None:
                raw_rows = provider.get_stock_fund_flow(stock=code, market=market_code)
                self.cache.set(cache_key, raw_rows)
            stock = [adapt_stock_fund_flow_row(r) for r in raw_rows]
            stock, unknown_dates["stock"] = self._select_time_series(stock, top_n)

        summary = build_fund_flow_summary(market, industry, stock, market_observations=market_observations)

        result = FundFlowResult(
            market=market,
            market_count=len(market),
            industry=industry,
            industry_count=len(industry),
            stock=stock,
            stock_count=len(stock),
            summary=summary,
        )
        payload = result.model_dump()
        if unknown_dates:
            payload["meta"] = {"unknown_date_count": unknown_dates}
        return payload

    @staticmethod
    def _select_time_series(items: list, top_n: int | None) -> tuple[list, int]:
        dated = sorted((item for item in items if item.date is not None), key=lambda item: item.date)
        undated = [item for item in items if item.date is None]
        return (dated[-top_n:] if top_n else [*dated, *undated]), len(undated)

    @staticmethod
    def _sort_industry(items: list, request) -> list:
        sort_by = getattr(request, "sort_by", "net_inflow")
        descending = getattr(request, "descending", True)
        key_map = {
            "net_inflow": "net_inflow",
            "inflow": "inflow",
            "change_pct": "change_pct",
        }
        sort_key = key_map.get(sort_by, "net_inflow")

        def _get_val(item):
            v = getattr(item, sort_key, None)
            if v is None:
                return float("-inf") if descending else float("inf")
            return v

        return sorted(items, key=_get_val, reverse=descending)

    @staticmethod
    def _stock_identity(symbol: str) -> tuple[str, str]:
        code, _, market = normalize_symbol(symbol).partition(".")
        # Preserve supported bare B-share code families.
        if not market and "." not in symbol:
            if code.startswith("900"):
                market = "SH"
            elif code.startswith("200"):
                market = "SZ"
        if len(code) != 6 or not (code.isascii() and code.isdigit()) or market not in {"SH", "SZ", "BJ"}:
            raise ProviderError(
                "INVALID_ARGUMENT",
                "Stock fund flow requires a six-digit stock code for SH, SZ, or BJ",
            )
        return code, market.lower()
