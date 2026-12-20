from math import isfinite

from cn_stock_mcp.app.services.provider_router import ProviderRouter
from cn_stock_mcp.infra.config import get_settings
from cn_stock_mcp.infra.security import redact_sensitive_text



def _positive_observation(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value) and value > 0


class ProviderHealthUseCase:
    def __init__(self) -> None:
        self.router = ProviderRouter()
        self.settings = get_settings()

    def execute(self, request=None):
        checks = []
        zhitu_token = self.settings.resolve_zhitu_token()
        checks.append({
            "name": "zhitu_token",
            "status": "ok" if zhitu_token else "missing",
            "detail": "resolved" if zhitu_token else "not configured",
        })

        zhitu = self.router.get_provider("zhitu")
        try:
            quote = zhitu.get_quote("000001.SH", "index")
            observed = _positive_observation(quote.price)
            checks.append({
                "name": "zhitu_quote_index",
                "status": "ok" if observed else "error",
                "detail": (quote.timestamp or "price observed; timestamp unavailable")
                if observed else "no usable index quote price",
            })
        except Exception as exc:
            checks.append({
                "name": "zhitu_quote_index",
                "status": "error",
                "detail": redact_sensitive_text(exc, self.settings.resolve_zhitu_tokens()),
            })

        try:
            bars = zhitu.get_history("000001.SH", "index", "1d", limit=2)
            usable_closes = sum(_positive_observation(bar.close) for bar in bars)
            checks.append({
                "name": "zhitu_history_index",
                "status": "ok" if usable_closes else "error",
                "detail": f"usable closes={usable_closes}; bars={len(bars)}",
            })
        except Exception as exc:
            checks.append({
                "name": "zhitu_history_index",
                "status": "error",
                "detail": redact_sensitive_text(exc, self.settings.resolve_zhitu_tokens()),
            })

        try:
            ob = zhitu.get_orderbook("688001.SH", "stock")
            usable_levels = sum(
                _positive_observation(level.price) and _positive_observation(level.volume)
                for level in (*ob.bids, *ob.asks)
            )
            checks.append({
                "name": "zhitu_orderbook_star",
                "status": "ok" if usable_levels else "error",
                "detail": f"usable levels={usable_levels}; bids={len(ob.bids)},asks={len(ob.asks)}",
            })
        except Exception as exc:
            checks.append({
                "name": "zhitu_orderbook_star",
                "status": "error",
                "detail": redact_sensitive_text(exc, self.settings.resolve_zhitu_tokens()),
            })

        akshare = self.router.get_provider("akshare")
        try:
            items = akshare.search_instruments("平安银行", sec_types=["stock"], limit=1)
            observed = any(item.symbol == "000001.SZ" for item in items)
            checks.append({
                "name": "akshare_search_stock",
                "status": "ok" if observed else "error",
                "detail": f"items={len(items)}" if observed else "expected stock not returned",
            })
        except Exception as exc:
            checks.append({
                "name": "akshare_search_stock",
                "status": "error",
                "detail": redact_sensitive_text(exc, self.settings.resolve_zhitu_tokens()),
            })

        try:
            bars = akshare.get_history("600519.SH", "stock", "1d", limit=2, adjust="none")
            usable_closes = sum(_positive_observation(bar.close) for bar in bars)
            checks.append({
                "name": "akshare_history_stock",
                "status": "ok" if usable_closes else "error",
                "detail": f"usable closes={usable_closes}; bars={len(bars)}",
            })
        except Exception as exc:
            checks.append({
                "name": "akshare_history_stock",
                "status": "error",
                "detail": redact_sensitive_text(exc, self.settings.resolve_zhitu_tokens()),
            })

        overall = "ok"
        if any(item["status"] == "error" for item in checks):
            overall = "degraded"
        if any(item["status"] == "missing" for item in checks):
            overall = "degraded"

        return {
            "overall": overall,
            "checks": checks,
        }
