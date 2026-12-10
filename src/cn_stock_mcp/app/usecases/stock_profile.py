from __future__ import annotations

import time

from cn_stock_mcp.app.models.profile import StockProfile, StockProfileDetail
from cn_stock_mcp.app.services.error_mapper import serialize_exception
from cn_stock_mcp.app.services.fallback import run_with_fallback_meta
from cn_stock_mcp.app.services.provider_router import ProviderRouter
from cn_stock_mcp.app.services.symbol_resolver import SymbolResolver
from cn_stock_mcp.infra.time_utils import normalize_qualified_search_symbol
from cn_stock_mcp.providers.errors import ProviderError


class StockProfileUseCase:
    _SECTION_FIELDS = {
        "profile": ("profile",),
        "dividends": ("dividends", "dividend_summary"),
        "unlocks": ("unlocks", "unlock_risk"),
        "profits": ("quarter_profits",),
        "valuation": ("valuation",),
    }

    @classmethod
    def _load_sections(cls, provider, symbol, include):
        completed = {}
        failures = {}
        for section in include:
            try:
                completed[section] = provider.get_profile(symbol, include=[section])
            except Exception as exc:
                failures[section] = exc
        if not completed:
            raise next(iter(failures.values()))
        fields = {
            field: getattr(detail, field)
            for section, detail in completed.items() for field in cls._SECTION_FIELDS[section]
        }
        source = next(iter(completed.values())).source
        fields.setdefault("profile", StockProfile(symbol=symbol, source=source))
        assembled = StockProfileDetail(source=source, **fields)
        errors = [
            {"section": section, **serialize_exception(exc, provider=assembled.source)}
            for section, exc in failures.items()
        ]
        return assembled, errors, {section: "error" if section in failures else "ok" for section in include}

    def __init__(self) -> None:
        self.router = ProviderRouter()
        self.resolver = SymbolResolver()

    def execute(self, request):
        started_at = time.perf_counter()
        qualified = normalize_qualified_search_symbol(request.symbol)
        if qualified and self.resolver.infer_sec_type(qualified) in {"index", "fund"}:
            # Corporate data sources may strip the exchange and return a
            # different instrument's records for the same numeric code.
            raise ProviderError(
                "INVALID_ARGUMENT", "stock_profile requires a stock symbol", retryable=False,
            )
        resolved = self.resolver.resolve(request.symbol, "stock")
        selection = self.router.choose_provider(
            tool_name="stock_profile",
            symbol=resolved.symbol,
            sec_type="stock",
            preferred=getattr(request, "provider", None),
        )

        include = list(dict.fromkeys(
            getattr(request, "include", None) or ["profile", "dividends", "unlocks", "profits"]
        ))

        (profile, errors, sections), fallback_meta = run_with_fallback_meta(
            self.router,
            selection,
            lambda provider: self._load_sections(provider, resolved.symbol, include),
        )

        valuation = profile.valuation.model_dump() if profile.valuation else None
        if valuation is not None and valuation.get("source_quote_timestamp") is None:
            # Keep the existing payload shape when the supplier has no clock.
            valuation.pop("source_quote_timestamp", None)

        return {
            "symbol": request.symbol,
            "resolved_symbol": resolved.symbol,
            "profile": profile.profile.model_dump(),
            "dividends": [d.model_dump() for d in profile.dividends],
            "unlocks": [u.model_dump() for u in profile.unlocks],
            "quarter_profits": [p.model_dump() for p in profile.quarter_profits],
            "valuation": valuation,
            "dividend_summary": profile.dividend_summary,
            "unlock_risk": profile.unlock_risk,
            "source": profile.source,
            "partial_failure": bool(errors),
            "errors": errors,
            "meta": {
                "selected_primary": fallback_meta.selected_primary,
                "selected_fallback": fallback_meta.selected_fallback,
                "attempted": fallback_meta.attempted,
                "final_provider": fallback_meta.final_provider,
                "used_fallback": fallback_meta.used_fallback,
                "provider_used": fallback_meta.final_provider or selection.primary,
                "fallback_chain": [selection.primary, *selection.fallback],
                "latency_ms": int((time.perf_counter() - started_at) * 1000),
                "include": include,
                "sections": sections,
            },
        }
