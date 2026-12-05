from math import isfinite

from cn_stock_mcp.app.services.provider_router import ProviderRouter
from cn_stock_mcp.infra.config import get_settings
from cn_stock_mcp.infra.security import redact_sensitive_text


class ProviderHealthUseCase:
    def __init__(self) -> None:
        self.router = ProviderRouter()
        self.settings = get_settings()

    def execute(self, request=None):
        checks = []
        if self.settings.zhitu_enabled:
            zhitu_token = self.settings.resolve_zhitu_token()
            checks.append({
                "name": "zhitu_token",
                "status": "ok" if zhitu_token else "missing",
                "detail": "resolved" if zhitu_token else "not configured",
            })

            zhitu = self.router.get_provider("zhitu")
            try:
                quote = zhitu.get_quote("000001.SH", "index")
                price_observed = self._positive_price(quote.price)
                checks.append({
                    "name": "zhitu_quote_index",
                    "status": "ok" if price_observed else "error",
                    "detail": (quote.timestamp or "price observed; timestamp unavailable")
                    if price_observed else "no usable index quote price",
                })
            except Exception as exc:
                checks.append({
                    "name": "zhitu_quote_index",
                    "status": "error",
                    "detail": redact_sensitive_text(exc, self.settings.resolve_zhitu_tokens()),
                })

            try:
                bars = zhitu.get_history("000001.SH", "index", "1d", limit=2)
                checks.append(self._history_check("zhitu_history_index", bars))
            except Exception as exc:
                checks.append({
                    "name": "zhitu_history_index",
                    "status": "error",
                    "detail": redact_sensitive_text(exc, self.settings.resolve_zhitu_tokens()),
                })

            try:
                ob = zhitu.get_orderbook("688001.SH", "stock")
                checks.append({
                    "name": "zhitu_orderbook_star",
                    "status": "ok" if ob.bids or ob.asks else "error",
                    "detail": f"bids={len(ob.bids)},asks={len(ob.asks)}",
                })
            except Exception as exc:
                checks.append({
                    "name": "zhitu_orderbook_star",
                    "status": "error",
                    "detail": redact_sensitive_text(exc, self.settings.resolve_zhitu_tokens()),
                })

        else:
            checks.extend(self._disabled_checks("zhitu_token", "zhitu_quote_index", "zhitu_history_index", "zhitu_orderbook_star"))

        if self.settings.akshare_enabled:
            akshare = self.router.get_provider("akshare")
            try:
                items = akshare.search_instruments("平安银行", sec_types=["stock"], limit=1)
                matched = any(item.symbol == "000001.SZ" for item in items)
                checks.append({
                    "name": "akshare_search_stock",
                    "status": "ok" if matched else "error",
                    "detail": f"items={len(items)}" if matched else f"items={len(items)}; expected stock not observed",
                })
            except Exception as exc:
                checks.append({
                    "name": "akshare_search_stock",
                    "status": "error",
                    "detail": redact_sensitive_text(exc, self.settings.resolve_zhitu_tokens()),
                })

            try:
                bars = akshare.get_history("600519.SH", "stock", "1d", limit=2, adjust="none")
                checks.append(self._history_check("akshare_history_stock", bars))
            except Exception as exc:
                checks.append({
                    "name": "akshare_history_stock",
                    "status": "error",
                    "detail": redact_sensitive_text(exc, self.settings.resolve_zhitu_tokens()),
                })

        else:
            checks.extend(self._disabled_checks("akshare_search_stock", "akshare_history_stock"))

        overall = "ok"
        if any(item["status"] == "error" for item in checks):
            overall = "degraded"
        if any(item["status"] == "missing" for item in checks) or all(
            item["status"] == "skipped" for item in checks
        ):
            overall = "degraded"

        return {
            "overall": overall,
            "checks": checks,
        }

    @staticmethod
    def _positive_price(value) -> bool:
        return not isinstance(value, bool) and isinstance(value, (int, float)) and isfinite(value) and value > 0

    @classmethod
    def _history_check(cls, name, bars):
        usable = sum(cls._positive_price(bar.close) for bar in bars)
        return {
            "name": name,
            "status": "ok" if usable else "error",
            "detail": f"bars={len(bars)}" if usable and usable == len(bars) else f"bars={len(bars)}; usable_closes={usable}",
        }

    @staticmethod
    def _disabled_checks(*names: str) -> list[dict[str, str]]:
        return [
            {"name": name, "status": "skipped", "detail": "provider disabled by configuration"}
            for name in names
        ]
