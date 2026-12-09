from __future__ import annotations

from collections.abc import Mapping, Sequence

from cn_stock_mcp.app.models.financial import FinancialSnapshot
from cn_stock_mcp.app.models.stock_compare import StockCompareItem, StockCompareResult
from cn_stock_mcp.app.services.error_mapper import serialize_exception
from cn_stock_mcp.app.services.fallback import run_with_fallback_meta
from cn_stock_mcp.app.services.provider_router import ProviderRouter
from cn_stock_mcp.app.services.symbol_resolver import SymbolResolver
from cn_stock_mcp.infra.time_utils import normalize_symbol
from cn_stock_mcp.providers.adapters.akshare_dividend_rank_adapters import historical_average_dividend_yield
from cn_stock_mcp.providers.adapters.akshare_financial_adapters import normalize_report_date
from cn_stock_mcp.providers.errors import ProviderError
from cn_stock_mcp.providers.adapters.akshare_stock_compare_adapters import (
    build_compare_summary,
    merge_dividend,
    merge_financial,
    merge_quote,
    merge_valuation,
    observed_valuation_fields,
)


class StockCompareUseCase:
    def __init__(self) -> None:
        self.router = ProviderRouter()
        self.resolver = SymbolResolver()

    def execute(self, request) -> dict:
        symbols = request.symbols
        sec_type = getattr(request, "sec_type", "stock")
        include = request.include

        resolved_map = {}
        errors: list[dict] = []
        for sym in symbols:
            try:
                resolved = self.resolver.resolve(sym, sec_type)
                resolved_map[resolved.symbol] = resolved
            except Exception as exc:
                errors.append({"symbol": sym, **serialize_exception(exc)})

        items = [StockCompareItem(symbol=sym, name="") for sym in resolved_map]
        layer_meta: dict = {}
        summary_suffix = ""

        if "quote" in include:
            items, layer_errors, layer_info = self._merge_quote_layer(
                items,
                resolved_map,
                sec_type,
                getattr(request, "provider", None),
            )
            errors.extend(layer_errors)
            layer_meta["quote"] = layer_info

        if "valuation" in include:
            items, layer_errors, layer_info = self._merge_valuation_layer(
                items, resolved_map, sec_type, getattr(request, "provider", None)
            )
            errors.extend(layer_errors)
            layer_meta["valuation"] = layer_info

        if "financial" in include:
            items, layer_errors, report_periods = self._merge_financial_layer(items)
            errors.extend(layer_errors)
            layer_meta["financial"] = {"provider": "akshare", "report_periods_by_symbol": report_periods}
            dates = {period["financial_report_date"] for period in report_periods.values()
                     if period["financial_report_date"] is not None}
            if len(dates) > 1:
                summary_suffix = "；财务指标来自不同报告期结束日"

        if "dividend" in include:
            items, layer_errors, layer_info = self._merge_dividend_layer(items)
            errors.extend(layer_errors)
            layer_meta["dividend"] = layer_info

        result = StockCompareResult(
            items=items,
            total_count=len(items),
            symbols_compared=list(resolved_map.keys()),
            summary=build_compare_summary(items, include) + summary_suffix,
            partial_failure=bool(errors),
            errors=errors,
            meta={"layers": layer_meta},
        )
        return result.model_dump()

    def _merge_quote_layer(
        self,
        items: list[StockCompareItem],
        resolved_map: dict,
        sec_type: str,
        preferred: str | None = None,
    ) -> tuple[list[StockCompareItem], list[dict], dict]:
        """Use Sina's stock cache only when AKShare is the effective primary."""

        errors: list[dict] = []
        cached_count = 0
        fetched_count = 0
        raw_rows = None
        result = list(items)
        for index, item in enumerate(result):
            try:
                resolved = resolved_map.get(item.symbol)
                symbol_sec_type = getattr(resolved, "sec_type", sec_type)
                selection = self.router.choose_provider(
                    "stock_quote",
                    symbol=item.symbol,
                    sec_type=symbol_sec_type,
                    preferred=preferred,
                )
                if selection.primary == "akshare" and symbol_sec_type == "stock":
                    if raw_rows is None:
                        raw_rows = []
                        try:
                            from cn_stock_mcp.app.usecases.stock_screen import StockScreenUseCase

                            raw_rows = StockScreenUseCase().spot_cache.get("screen:spot_all") or []
                        except Exception as exc:
                            errors.append({"layer": "quote", **serialize_exception(exc)})
                    for row in raw_rows:
                        candidate = merge_quote(item, row)
                        if candidate.source_quote:
                            result[index] = candidate
                            cached_count += 1
                            break
                    if result[index].source_quote:
                        continue

                quote, _meta = run_with_fallback_meta(
                    self.router,
                    selection,
                    lambda provider, symbol=item.symbol, st=symbol_sec_type: provider.get_quote(symbol, st),
                    should_fallback_result=lambda quote: not merge_quote(item, quote).source_quote,
                )
                merged_item = merge_quote(item, quote)
                result[index] = merged_item
                if merged_item.source_quote:
                    fetched_count += 1
                else:
                    errors.append(
                        {
                            "layer": "quote",
                            "symbol": item.symbol,
                            "error_code": "PARTIAL_RESULT",
                            "message": "quote provider returned an unusable result",
                            "retryable": True,
                        }
                    )
            except Exception as exc:
                errors.append({"layer": "quote", "symbol": item.symbol, **serialize_exception(exc)})

        return result, errors, {"cached": cached_count, "fetched": fetched_count}

    def _merge_valuation_layer(
        self,
        items: list[StockCompareItem],
        resolved_map: dict,
        sec_type: str,
        preferred: str | None = None,
    ) -> tuple[list[StockCompareItem], list[dict], dict]:
        """Fetch valuation quotes through the declared route and fallback."""

        errors: list[dict] = []
        symbols_list = list(resolved_map.keys())
        try:
            selection = self.router.choose_provider(
                "stock_compare", sec_type=sec_type, preferred=preferred
            )
            first_quote_map = None

            def load(provider):
                nonlocal first_quote_map
                try:
                    quotes = provider.get_quotes(symbols_list, sec_type=sec_type)
                except ProviderError:
                    raise
                except Exception as exc:
                    if first_quote_map:
                        # Keep the already received quote-only data while
                        # reporting a bounded error for the failed fallback.
                        raise ProviderError(
                            "INTERNAL_ERROR", "Valuation fallback failed unexpectedly", retryable=False
                        ) from exc
                    raise
                if first_quote_map is None:
                    first_quote_map = self._quote_map(quotes)
                return quotes

            def has_valuations(quote_map):
                return any(symbol in resolved_map and observed_valuation_fields(quote)
                           for symbol, quote in quote_map.items())

            quotes, fallback_meta = run_with_fallback_meta(
                self.router,
                selection,
                load,
                should_fallback_result=lambda value: not has_valuations(self._quote_map(value)),
            )
            quote_map = self._quote_map(quotes)
            # If neither source could provide valuations, keep any first-source
            # price-only fields for legacy valuation-only responses. Those fields
            # still do not establish a valuation source.
            if not has_valuations(quote_map) and first_quote_map:
                quote_map = {**quote_map, **first_quote_map}
                if (fallback_meta.last_error and fallback_meta.final_provider == selection.primary
                        and selection.fallback):
                    failure = fallback_meta.last_error
                    errors.append({
                        "layer": "valuation",
                        **serialize_exception(ProviderError(
                            failure["error_code"], failure["message"], retryable=failure["retryable"]
                        ), provider=selection.fallback[0]),
                    })
            result: list[StockCompareItem] = []
            for item in items:
                quote = quote_map.get(item.symbol)
                if quote is None or not observed_valuation_fields(quote):
                    errors.append(
                        {
                            "layer": "valuation",
                            "symbol": item.symbol,
                            "error_code": "PARTIAL_RESULT",
                            "message": ("symbol missing from valuation provider result" if quote is None
                                        else "valuation provider returned no usable valuation fields for this symbol"),
                            "retryable": True,
                        }
                    )
                result.append(item if quote is None else merge_valuation(item, quote, source=fallback_meta.final_provider))
            return result, errors, {
                "selected_primary": fallback_meta.selected_primary,
                "selected_fallback": fallback_meta.selected_fallback,
                "attempted": fallback_meta.attempted,
                "final_provider": fallback_meta.final_provider,
                "used_fallback": fallback_meta.used_fallback,
            }
        except Exception as exc:
            errors.append({"layer": "valuation", **serialize_exception(exc)})
            return items, errors, {}

    def _merge_financial_layer(
        self, items: list[StockCompareItem],
    ) -> tuple[list[StockCompareItem], list[dict], dict[str, dict[str, str | None]]]:
        """Keep the period evidence of the exact snapshot used for each comparison row."""

        errors: list[dict] = []
        # A financial period end is not a quote date or a disclosure timestamp.
        periods: dict[str, dict[str, str | None]] = {
            item.symbol: {"financial_report_date": None, "financial_quarter_name": None}
            for item in items
        }
        try:
            provider = self.router.get_provider("akshare")
        except Exception as exc:
            return items, [{"layer": "financial", **serialize_exception(exc)}], periods

        result: list[StockCompareItem] = []
        for item in items:
            code = item.symbol.split(".", 1)[0]
            try:
                raw_result = provider.get_financial_abstract(symbol=code)
                merged = merge_financial(item, raw_result)
                if merged.source_financial:
                    if isinstance(raw_result, tuple):
                        snapshot = raw_result[1] if len(raw_result) > 1 else None
                    elif isinstance(raw_result, Mapping):
                        snapshot = raw_result.get("snapshot")
                    else:
                        snapshot = raw_result
                    if isinstance(snapshot, FinancialSnapshot):
                        label = snapshot.quarter_name
                        periods[item.symbol] = {
                            "financial_report_date": normalize_report_date(snapshot.report_date),
                            "financial_quarter_name": label if isinstance(label, str) and label.strip() else None,
                        }
                else:
                    errors.append(
                        {
                            "layer": "financial",
                            "symbol": item.symbol,
                            "error_code": "PARTIAL_RESULT",
                            "message": "financial provider returned no usable metrics",
                            "retryable": True,
                        }
                    )
                result.append(merged)
            except Exception as exc:
                result.append(item)
                errors.append({"layer": "financial", "symbol": item.symbol, **serialize_exception(exc)})
        return result, errors, periods

    @staticmethod
    def _quote_sequence(value) -> list:
        if isinstance(value, Mapping):
            return list(value.values())
        if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
            return list(value)
        return []

    @classmethod
    def _quote_map(cls, value) -> dict[str, object]:
        from cn_stock_mcp.infra.time_utils import normalize_symbol

        result: dict[str, object] = {}
        for quote in cls._quote_sequence(value):
            symbol = quote.get("symbol") if isinstance(quote, Mapping) else getattr(quote, "symbol", None)
            if not symbol:
                continue
            try:
                normalized = normalize_symbol(str(symbol))
            except Exception:
                normalized = str(symbol)
            result[normalized] = quote
        return result

    def _merge_dividend_layer(self, items: list[StockCompareItem]) -> tuple[list[StockCompareItem], list[dict], dict]:
        """Read Sina's reported historical annual-average percentage."""
        layer = {"provider": "akshare", "source": "sina", "basis": "historical_annual_average",
                 "unit": "percent", "cache_hit": False}
        if not items:
            return items, [], layer
        try:
            from cn_stock_mcp.app.usecases.dividend_rank import DividendRankUseCase

            # Even a previously warmed cache cannot bypass provider policy.
            provider = self.router.get_provider("akshare")
            raw_rows, cache_hit = DividendRankUseCase().get_history_rank_rows(provider)
        except Exception as exc:
            return items, [{
                "layer": "dividend",
                "error_code": exc.code if isinstance(exc, ProviderError) else "INTERNAL_ERROR",
                "message": "Historical dividend comparison data could not be loaded",
                "retryable": isinstance(exc, ProviderError) and exc.retryable,
                "provider": "akshare",
            }], layer

        layer.update(cache_hit=cache_hit, row_count=len(raw_rows))
        requested = {item.symbol for item in items}
        values = {}
        for row in raw_rows:
            raw_code = str(row.get("代码", "")).strip()
            symbol = normalize_symbol(raw_code) if raw_code else ""
            if symbol in requested and symbol not in values:
                values[symbol] = historical_average_dividend_yield(row)
        errors = []
        result = []
        for item in items:
            dividend_yield = values.get(item.symbol)
            result.append(merge_dividend(item, dividend_yield, None))
            if dividend_yield is None:
                errors.append({
                    "layer": "dividend", "symbol": item.symbol, "error_code": "PARTIAL_RESULT",
                    "message": "Historical annual-average dividend percentage not available for this symbol",
                    "retryable": True,
                })
        return result, errors, layer
