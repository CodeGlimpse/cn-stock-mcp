from __future__ import annotations

from bisect import bisect_left, bisect_right
from contextlib import redirect_stderr, redirect_stdout
from datetime import date, datetime, timedelta
from inspect import signature
from io import StringIO
from math import isfinite
from threading import Lock, RLock, local

import requests
import time

from cn_stock_mcp.infra.time_utils import normalize_qualified_search_symbol, normalize_symbol
from cn_stock_mcp.infra.config import Settings, get_settings
from cn_stock_mcp.app.services.circuit_breaker import EndpointCircuitBreaker
from cn_stock_mcp.providers.errors import ProviderError
from cn_stock_mcp.providers.akshare_tx_history import TencentStockHistoryVerification

try:
    import akshare as ak
except Exception:  # pragma: no cover
    ak = None


from cn_stock_mcp.app.models.bar import Bar, observed_trade_total
from cn_stock_mcp.app.models.instrument import Instrument
from cn_stock_mcp.app.models.quote import Quote
from cn_stock_mcp.app.models.stock_warrant import PartialEtfOptionSample
from cn_stock_mcp.providers.adapters.akshare_adapters import (
    adapt_akshare_fund_list_row,
    adapt_akshare_index_list_row,
    adapt_akshare_stock_list_row,
)
from cn_stock_mcp.providers.adapters.akshare_market_adapters import (
    adapt_akshare_bar_row,
    adapt_akshare_market_pool_row,
    adapt_akshare_quote_row,
    adapt_akshare_tx_bar_row,
    akshare_history_trade_total,
)
from cn_stock_mcp.providers.adapters.akshare_capital_flow_adapters import (
    adapt_akshare_individual_fund_flow,
    adapt_akshare_market_fund_flow,
    adapt_akshare_sector_fund_flow,
    adapt_akshare_sector_fund_flow_rank,
    build_market_fund_flow_summary,
)
from cn_stock_mcp.providers.adapters.akshare_financial_adapters import (
    adapt_akshare_financial_detail_row,
    build_financial_history_from_abstract,
    build_financial_snapshot_from_abstract,
    normalize_report_date,
)
from cn_stock_mcp.providers.adapters.akshare_limit_stat_adapters import (
    adapt_em_broken_limit_item,
    adapt_em_limit_up_item,
    adapt_em_previous_limit_item,
)
from cn_stock_mcp.providers.adapters.akshare_northbound_adapters import (
    adapt_em_hist_row,
    build_daily_summary_from_flow_summary,
)
from cn_stock_mcp.providers.adapters.akshare_stock_warrant_adapters import has_option_quote_observation
from cn_stock_mcp.app.models.capital_flow import CapitalFlowRecord, MarketFundFlowSummary, SectorFundFlowItem
from cn_stock_mcp.app.models.financial import FinancialDetailItem, FinancialSnapshot, FinancialHistoryPoint
from cn_stock_mcp.app.models.indicator import IndicatorPoint, IndicatorSeries
from cn_stock_mcp.app.models.limit_stat import BrokenLimitItem, LimitUpItem, PreviousDayLimitItem
from cn_stock_mcp.app.models.northbound import NorthboundFlowRecord, NorthboundDailySummary
from cn_stock_mcp.infra.time_utils import normalize_symbol


_request_timeout_state = local()
_request_patch_lock = Lock()
_ak_output_lock = RLock()
_original_session_request = requests.sessions.Session.request


def _request_with_thread_timeout(session, method, url, *args, **kwargs):
    timeout = getattr(_request_timeout_state, "timeout", None)
    if timeout is not None and kwargs.get("timeout") is None:
        kwargs["timeout"] = timeout
    proxies = getattr(_request_timeout_state, "proxies", None)
    if proxies is not None and "proxies" not in kwargs:
        # Requests merges environment settings into the mapping in place.
        kwargs["proxies"] = proxies.copy()
    response = _original_session_request(session, method, url, *args, **kwargs)
    validator = getattr(_request_timeout_state, "response_validator", None)
    if validator is not None:
        validator(method, url, kwargs.get("params"), response)
    return response


def _install_request_timeout_wrapper() -> None:
    global _original_session_request
    with _request_patch_lock:
        current = requests.sessions.Session.request
        if current is not _request_with_thread_timeout:
            _original_session_request = current
            requests.sessions.Session.request = _request_with_thread_timeout


class AKShareProvider:
    name = "akshare"

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.akshare_timeout_seconds = max(int(self.settings.akshare_timeout_seconds or 20), 1)
        self._trade_dates_cache: list[str] | None = None
        self._trade_dates_cache_fetched_at: float | None = None
        self._cache_lock = RLock()
        self._bj_spot_cache: tuple[float, dict[str, dict]] | None = None  # (fetched_at, code->row)
        self._bj_spot_cache_ttl: int = 10  # seconds
        self._kc_spot_cache: tuple[float, dict[str, dict]] | None = None  # (fetched_at, code->row)
        self._kc_spot_cache_ttl: int = 10  # seconds
        self._capital_flow_breaker = EndpointCircuitBreaker(
            failure_threshold=getattr(self.settings, "capital_flow_circuit_failure_threshold", 3),
            reset_seconds=getattr(self.settings, "capital_flow_circuit_reset_seconds", 60),
        )
        # A provider is shared across MCP workers; each worker reads the
        # provenance of the synchronous capital-flow call it just completed.
        self._capital_flow_state = local()

    @property
    def last_capital_flow_meta(self) -> dict[str, object]:
        return dict(getattr(self._capital_flow_state, "last_meta", {}))

    @last_capital_flow_meta.setter
    def last_capital_flow_meta(self, metadata: dict[str, object]) -> None:
        self._capital_flow_state.last_meta = dict(metadata)

    def _require_ak(self):
        if ak is None:
            raise ProviderError("PROVIDER_UNAVAILABLE", "akshare is not installed", retryable=False)
        return ak

    def _call_capital_flow_endpoint(self, endpoint: str, fn, *args, **kwargs):
        if fn is None:
            raise ProviderError(
                "PROVIDER_UNAVAILABLE",
                f"AKShare endpoint is unavailable: {endpoint}",
                retryable=True,
            )
        return self._capital_flow_breaker.call(
            endpoint,
            lambda: self._call_ak_quietly(fn, *args, **kwargs),
        )

    def _call_ak_quietly(self, fn, *args, _response_validator=None, **kwargs):
        _install_request_timeout_wrapper()
        previous_timeout = getattr(_request_timeout_state, "timeout", None)
        previous_proxies = getattr(_request_timeout_state, "proxies", None)
        previous_validator = getattr(_request_timeout_state, "response_validator", None)
        _request_timeout_state.response_validator = _response_validator
        _request_timeout_state.timeout = self.akshare_timeout_seconds
        proxy_url = str(getattr(self.settings, "provider_proxy_url", "") or "").strip()
        trust_env = bool(getattr(self.settings, "provider_trust_env", False))
        _request_timeout_state.proxies = (
            {"http": proxy_url, "https": proxy_url}
            if proxy_url
            # An empty mapping inherits ambient proxies in Requests. Empty
            # values reserve these slots even across HTTP(S) redirects.
            else None if trust_env else {"http": "", "https": "", "all": ""}
        )
        sink = StringIO()
        try:
            # AKShare occasionally writes to process-global stdout/stderr;
            # serialize the redirection so concurrent MCP calls cannot mix
            # streams or restore another request's descriptors.
            with _ak_output_lock:
                with redirect_stdout(sink), redirect_stderr(sink):
                    return fn(*args, **kwargs)
        finally:
            if previous_validator is None:
                if hasattr(_request_timeout_state, "response_validator"):
                    del _request_timeout_state.response_validator
            else:
                _request_timeout_state.response_validator = previous_validator
            if previous_timeout is None:
                del _request_timeout_state.timeout
            else:
                _request_timeout_state.timeout = previous_timeout
            if previous_proxies is None:
                if hasattr(_request_timeout_state, "proxies"):
                    del _request_timeout_state.proxies
            else:
                _request_timeout_state.proxies = previous_proxies

    def _load_trade_dates(self) -> list[str]:
        ttl = max(int(getattr(self.settings, "cache_ttl_list_seconds", 86400) or 86400), 60)
        with self._cache_lock:
            now = time.time()
            if (
                self._trade_dates_cache is not None
                and self._trade_dates_cache_fetched_at is not None
                and now - self._trade_dates_cache_fetched_at < ttl
            ):
                return list(self._trade_dates_cache)
            lib = self._require_ak()
            try:
                endpoint = getattr(lib, "calendar_trade_date_hist_sina", None)
                if endpoint is None:
                    endpoint = lib.tool_trade_date_hist_sina
                df = self._call_ak_quietly(endpoint)
            except Exception as exc:
                raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare trading calendar failed: {exc}", retryable=True) from exc
            self._trade_dates_cache = [str(v) for v in df["trade_date"].tolist()]
            self._trade_dates_cache_fetched_at = now
            return list(self._trade_dates_cache)

    def _to_tx_symbol(self, normalized: str) -> str:
        code, exchange = normalized.split(".", 1)
        exchange_prefix = exchange.lower()
        return f"{exchange_prefix}{code}"

    def _to_index_symbol(self, normalized: str) -> str:
        return normalized.split(".", 1)[0]

    def _date_key(self, value) -> str | None:
        if value is None:
            return None
        if isinstance(value, datetime):
            return value.date().isoformat()
        if isinstance(value, date):
            return value.isoformat()
        text = str(value)
        if " " in text:
            text = text.split(" ", 1)[0]
        return text

    def _max_or_none(self, values: list[float | None]) -> float | None:
        # A maximum of a partial set does not establish the period's high.
        valid = [v for v in values if v is not None and isfinite(v)]
        return max(valid) if valid and len(valid) == len(values) else None

    def _min_or_none(self, values: list[float | None]) -> float | None:
        valid = [v for v in values if v is not None and isfinite(v)]
        return min(valid) if valid and len(valid) == len(values) else None

    def _fill_prev_close(self, bars: list[Bar]) -> list[Bar]:
        prev_close = None
        for bar in bars:
            if bar.prev_close is None:
                bar.prev_close = prev_close
            prev_close = bar.close if bar.close is not None else prev_close
        return bars

    @staticmethod
    def _fill_distinct_daily_prev_close(bars: list[Bar]) -> list[Bar]:
        """Derive prior close from a distinct, unambiguous observed provider day."""
        sessions: dict[date, list[Bar]] = {}
        for bar in bars:
            day_text = bar.time[:10]
            try:
                day = date.fromisoformat(day_text)
            except ValueError:
                continue
            if day.isoformat() == day_text:
                sessions.setdefault(day, []).append(bar)
        previous_close = None
        for day in sorted(sessions):
            group = sessions[day]
            for bar in group:
                if bar.prev_close is None:
                    bar.prev_close = previous_close
            close = group[0].close
            previous_close = (
                close if close is not None and isfinite(close) and close > 0
                and all(bar.close == close for bar in group)
                else None
            )
        return bars

    def _aggregate_bars(self, bars: list[Bar], interval: str) -> list[Bar]:
        if interval not in {"1w", "1M"}:
            raise ProviderError("UNSUPPORTED_INTERVAL", f"Unsupported stock interval: {interval}", retryable=False)
        if not bars:
            return []

        groups: list[list[Bar]] = []
        current_group: list[Bar] = []
        current_key = None

        for bar in bars:
            d = date.fromisoformat(str(bar.time)[:10])
            key = (d.isocalendar().year, d.isocalendar().week) if interval == "1w" else (d.year, d.month)
            if current_key is None or key == current_key:
                current_group.append(bar)
                current_key = key
                continue
            groups.append(current_group)
            current_group = [bar]
            current_key = key

        if current_group:
            groups.append(current_group)

        aggregated: list[Bar] = []
        for group in groups:
            first = group[0]
            last = group[-1]
            aggregated.append(
                Bar(
                    time=last.time,
                    open=first.open,
                    high=self._max_or_none([b.high for b in group]),
                    low=self._min_or_none([b.low for b in group]),
                    close=last.close,
                    volume=observed_trade_total(b.volume for b in group),
                    turnover=observed_trade_total(b.turnover for b in group),
                    prev_close=first.prev_close,
                )
            )

        return self._fill_prev_close(aggregated)

    def _matches_query(self, item: Instrument, query: str) -> bool:
        query_norm = (query or "").strip().lower()
        if not query_norm:
            return False
        symbol_text = (item.symbol or "").strip().lower()
        raw_symbol_text = (item.raw_symbol or "").strip().lower()
        name_text = (item.name or "").strip().lower()
        return (
            query_norm in symbol_text
            or query_norm in raw_symbol_text
            or query_norm in name_text
        )

    def _search_rank(self, item: Instrument, query: str) -> tuple:
        query_norm = (query or "").strip().lower()
        symbol_text = (item.symbol or "").strip().lower()
        raw_symbol_text = (item.raw_symbol or "").strip().lower()
        name_text = (item.name or "").strip().lower()

        exact_symbol = query_norm == symbol_text or query_norm == raw_symbol_text
        exact_name = query_norm == name_text
        symbol_prefix = symbol_text.startswith(query_norm) or raw_symbol_text.startswith(query_norm)
        name_prefix = name_text.startswith(query_norm)
        sec_type_priority = {"stock": 0, "index": 1, "fund": 2, "sector": 3}.get(item.sec_type, 9)
        return (
            0 if exact_symbol else 1,
            0 if exact_name else 1,
            0 if symbol_prefix else 1,
            0 if name_prefix else 1,
            sec_type_priority,
            len(name_text) if name_text else 9999,
            symbol_text,
        )

    def search_instruments(self, query: str, sec_types=None, market: str | None = None, limit: int = 10):
        items, _ = self.search_instruments_with_catalog_status(query, sec_types, market, limit)
        return items

    def search_instruments_with_catalog_status(
        self, query: str, sec_types=None, market: str | None = None, limit: int = 10,
    ) -> tuple[list[Instrument], list[str]]:
        """Return matches and any requested catalogs that could not be read."""
        lib = self._require_ak()
        sec_types = sec_types or ["stock", "index", "fund"]
        items: list[Instrument] = []
        seen: set[tuple[str, str]] = set()
        qualified = normalize_qualified_search_symbol(query)

        def add_item(item: Instrument):
            if qualified is not None and item.symbol != qualified:
                return
            if qualified is None and not self._matches_query(item, query):
                return
            key = (item.sec_type, item.symbol)
            if key in seen:
                return
            seen.add(key)
            items.append(item)

        catalogs = (
            ("stock", "stock_info_a_code_name", adapt_akshare_stock_list_row),
            ("index", "index_stock_info", adapt_akshare_index_list_row),
            ("fund", "fund_name_em", adapt_akshare_fund_list_row),
        )
        failed_catalogs = []
        for sec_type, endpoint, adapt in catalogs:
            if sec_type not in sec_types:
                continue
            try:
                df = self._call_ak_quietly(getattr(lib, endpoint))
                for row in df.to_dict(orient="records"):
                    add_item(adapt(row))
            except Exception:
                failed_catalogs.append(sec_type)

        # A missing match is only certain when the requested catalogs were
        # searched; a retryable failure lets the normal alternate source try.
        if not items and failed_catalogs:
            raise ProviderError(
                "PROVIDER_UNAVAILABLE",
                f"AKShare search could not read requested catalogs: {', '.join(failed_catalogs)}",
                retryable=True,
            )

        items.sort(key=lambda item: self._search_rank(item, query))
        return items[:limit], failed_catalogs

    def _get_bj_spot_map(self) -> dict[str, dict]:
        """Fetch full BJ spot table and return {code: row_dict}. Cached for _bj_spot_cache_ttl seconds."""
        import time as _time

        now = _time.time()
        if self._bj_spot_cache is not None and (now - self._bj_spot_cache[0]) < self._bj_spot_cache_ttl:
            return self._bj_spot_cache[1]

        lib = self._require_ak()
        try:
            df = self._call_ak_quietly(lib.stock_bj_a_spot_em)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare BJ spot failed: {exc}", retryable=True) from exc

        code_map: dict[str, dict] = {}
        for _, row in df.iterrows():
            code = str(row.get("代码", "")).strip()
            if code:
                code_map[code] = row.to_dict()
        self._bj_spot_cache = (now, code_map)
        return code_map

    @staticmethod
    def _renamed_market_data_api(lib, current_name: str, legacy_name: str):
        endpoint = getattr(lib, current_name, None)
        return endpoint if endpoint is not None else getattr(lib, legacy_name)

    def _get_kc_spot_map(self) -> dict[str, dict]:
        """Fetch full A-share spot table via Sina and return {code: row_dict} for 688xxx stocks.

        Uses the AKShare Sina spot endpoint which is more reliable than the
        Eastmoney source for KC stocks in proxy-restricted environments.
        Only 688-prefixed rows are kept to limit memory. Cached for _kc_spot_cache_ttl seconds.
        Missing fields (PE/PB/market_cap/turnover_rate/amplitude) will be None — acceptable for fallback.
        """
        import time as _time

        now = _time.time()
        if self._kc_spot_cache is not None and (now - self._kc_spot_cache[0]) < self._kc_spot_cache_ttl:
            return self._kc_spot_cache[1]

        lib = self._require_ak()
        try:
            endpoint = self._renamed_market_data_api(lib, "stock_zh_a_spot_sina", "stock_zh_a_spot")
            df = self._call_ak_quietly(endpoint)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare KC spot (Sina) failed: {exc}", retryable=True) from exc

        code_map: dict[str, dict] = {}
        for _, row in df.iterrows():
            # Sina reports an exchange-qualified security (e.g. sh688001).
            # Do not let a conflicting identity replace the Shanghai row.
            normalized = normalize_symbol(str(row.get("代码", "")))
            code, _, exchange = normalized.partition(".")
            if exchange == "SH" and code.startswith("688") and len(code) == 6 and code.isascii() and code.isdigit():
                code_map[code] = row.to_dict()
        self._kc_spot_cache = (now, code_map)
        return code_map

    @staticmethod
    def _require_observed_quote(quote: Quote, *, route: str) -> Quote:
        # A listed security's name is not quote evidence. Zero is observed
        # when the provider supplies it as a finite market value.
        market_values = (
            quote.price, quote.open, quote.high, quote.low, quote.prev_close,
            quote.change, quote.change_percent, quote.amplitude, quote.volume,
            quote.turnover, quote.turnover_rate, quote.pe, quote.pb,
            quote.market_cap, quote.float_market_cap,
        )
        if not any(value is not None and isfinite(value) for value in market_values):
            raise ProviderError(
                "PROVIDER_EMPTY", f"AKShare {route} quote has no usable market values for {quote.symbol}", retryable=True,
            )
        return quote

    def get_quote(self, symbol: str, sec_type: str):
        normalized = normalize_symbol(symbol)
        code = normalized.split(".", 1)[0]

        if sec_type == "stock" and code.startswith("688") and not normalized.endswith(".SH"):
            raise ProviderError("INVALID_ARGUMENT", "STAR Market quote requires a Shanghai security", retryable=False)

        if sec_type == "stock" and normalized.endswith(".BJ"):
            spot_map = self._get_bj_spot_map()
            row = spot_map.get(code)
            if row is None:
                raise ProviderError("UNSUPPORTED_MARKET", f"AKShare BJ quote: code {code} not found in spot data", retryable=False)
            return self._require_observed_quote(adapt_akshare_quote_row(row, normalized, sec_type), route="BJ")

        if sec_type == "stock" and code.startswith("688"):
            spot_map = self._get_kc_spot_map()
            row = spot_map.get(code)
            if row is None:
                raise ProviderError("UNSUPPORTED_MARKET", f"AKShare KC quote: code {code} not found in spot data", retryable=False)
            return self._require_observed_quote(adapt_akshare_quote_row(row, normalized, sec_type), route="KC")

        raise ProviderError("UNSUPPORTED_SEC_TYPE", "AKShare quote not implemented for this sec_type/market", retryable=False)

    def get_quotes(self, symbols: list[str], sec_type: str | None = None):
        resolved_sec_type = sec_type or "stock"

        # Fast path: all BJ stocks — one spot pull
        bj_symbols = []
        kc_symbols = []
        other_symbols = []
        for sym in symbols:
            normalized = normalize_symbol(sym)
            if resolved_sec_type == "stock" and normalized.startswith("688"):
                if normalized.endswith(".SH"):
                    kc_symbols.append(sym)
                else:
                    other_symbols.append(sym)
            elif resolved_sec_type == "stock" and normalized.endswith(".BJ"):
                bj_symbols.append(sym)
            else:
                other_symbols.append(sym)

        results: dict[str, Quote] = {}

        if bj_symbols:
            spot_map = self._get_bj_spot_map()
            for sym in bj_symbols:
                normalized = normalize_symbol(sym)
                code = normalized.split(".", 1)[0]
                row = spot_map.get(code)
                if row is not None:
                    results[sym] = adapt_akshare_quote_row(row, normalized, resolved_sec_type)

        if kc_symbols:
            spot_map = self._get_kc_spot_map()
            for sym in kc_symbols:
                normalized = normalize_symbol(sym)
                code = normalized.split(".", 1)[0]
                row = spot_map.get(code)
                if row is not None:
                    results[sym] = adapt_akshare_quote_row(row, normalized, resolved_sec_type)

        # Non-BJ symbols still not supported for quote
        for sym in other_symbols:
            try:
                results[sym] = self.get_quote(sym, resolved_sec_type)
            except ProviderError:
                pass

        return [results.get(sym) for sym in symbols if results.get(sym) is not None]

    @staticmethod
    def _prepush_start(start: str | None, days: int = 10) -> str:
        """Push start_date back by *days* calendar days to ensure at least one
        earlier bar is fetched for prev_close derivation."""
        if not start:
            return "19000101"
        d = date.fromisoformat(start.replace("-", ""))
        earlier = d - timedelta(days=days)
        return earlier.strftime("%Y%m%d")

    @staticmethod
    def _trim_before(bars: list[Bar], original_start: str | None) -> list[Bar]:
        """Drop bars before *original_start* (used after pre-pushing for prev_close)."""
        if not original_start or not bars:
            return bars
        cutoff = original_start.replace("-", "")
        return [b for b in bars if str(b.time)[:10].replace("-", "") >= cutoff]

    def get_daily_history_for_validation(self, **kwargs):
        # Retain all daily rows in the fetched payload for session validation.
        # This does not change the upstream limit or any other consumer.
        return self.get_history(**kwargs, apply_local_limit=False)

    def get_index_history_for_day_change(self, **kwargs):
        # Preserve received observations for comparison; the preceding row
        # need not be the previous trading day or its only returned record.
        return self.get_history(**kwargs, infer_index_prev_close=False, apply_local_limit=False)

    def get_history(self, symbol: str, sec_type: str, interval: str, start=None, end=None, limit=None, adjust=None,
                    *, apply_local_limit: bool = True, infer_index_prev_close: bool = True):
        lib = self._require_ak()

        original_start = start
        fill_prev_close = (
            self._fill_distinct_daily_prev_close
            if interval == "1d" and not apply_local_limit else self._fill_prev_close
        )

        if sec_type == "index":
            if interval not in {"1d", "1w", "1M"}:
                raise ProviderError("UNSUPPORTED_INTERVAL", "AKShare index history currently supports 1d/1w/1M only", retryable=False)
            normalized = normalize_symbol(symbol)
            index_symbol = self._to_index_symbol(normalized)
            period_map = {"1d": "daily", "1w": "weekly", "1M": "monthly"}
            try:
                df = self._call_ak_quietly(
                    self._renamed_market_data_api(lib, "index_zh_hist_em", "index_zh_a_hist"),
                    symbol=index_symbol,
                    period=period_map[interval],
                    start_date=self._prepush_start(start),
                    end_date=(end or "20500101").replace("-", ""),
                )
            except Exception as exc:
                raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare index history failed: {exc}", retryable=True) from exc
            rows = df.to_dict(orient="records")
            bars = [adapt_akshare_bar_row(row) for row in rows]
            if infer_index_prev_close:
                bars = fill_prev_close(bars)
            bars = self._trim_before(bars, original_start)
            if limit and (apply_local_limit or interval != "1d"):
                bars = bars[-limit:]
            return bars

        if sec_type == "fund":
            # ETF/LOF funds share the EastMoney historical-bar shape. Open
            # ended funds without a listed market code receive an explicit
            # provider error rather than a misleading empty success.
            if interval not in {"1d", "1w", "1M"}:
                raise ProviderError("UNSUPPORTED_INTERVAL", "AKShare fund history supports 1d/1w/1M only", retryable=False)
            normalized = normalize_symbol(symbol)
            code = normalized.split(".", 1)[0]
            endpoint = "fund_lof_hist_em" if code.startswith("16") else "fund_etf_hist_em"
            fn = getattr(lib, endpoint, None)
            if fn is None:
                raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare endpoint unavailable: {endpoint}", retryable=True)
            period_map = {"1d": "daily", "1w": "weekly", "1M": "monthly"}
            adjust_map = {"none": "", "qfq": "qfq", "hfq": "hfq"}
            try:
                frame = self._call_ak_quietly(
                    fn,
                    symbol=code,
                    period=period_map[interval],
                    start_date=self._prepush_start(start),
                    end_date=(end or "20500101").replace("-", ""),
                    adjust=adjust_map.get(adjust or "none", ""),
                )
            except Exception as exc:
                raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare fund history failed: {exc}", retryable=True) from exc
            rows = frame.to_dict(orient="records")
            bars = [adapt_akshare_bar_row(row) for row in rows]
            bars = fill_prev_close(bars)
            bars = self._trim_before(bars, original_start)
            if limit and (apply_local_limit or interval != "1d"):
                bars = bars[-limit:]
            return bars

        if sec_type != "stock":
            raise ProviderError("UNSUPPORTED_SEC_TYPE", "AKShare history minimal version supports stock only", retryable=False)
        if interval not in {"1d", "1w", "1M"}:
            raise ProviderError("UNSUPPORTED_INTERVAL", "AKShare review mode currently supports 1d/1w/1M only", retryable=False)

        normalized = normalize_symbol(symbol)
        tx_symbol = self._to_tx_symbol(normalized)
        tx_start = self._prepush_start(start)
        adjust_map = {"none": "", "qfq": "qfq", "hfq": "hfq"}
        tx_adjust = adjust_map.get(adjust or "none", "")
        verification = TencentStockHistoryVerification(tx_symbol, tx_adjust)
        try:
            tx_df = self._call_ak_quietly(
                lib.stock_zh_a_hist_tx,
                symbol=tx_symbol,
                start_date=tx_start,
                end_date=(end or "20500101").replace("-", ""),
                adjust=tx_adjust,
                _response_validator=verification,
            )
            if not tx_df.empty:
                verification.require_adjusted_evidence()
        except ProviderError:
            raise
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare TX history failed: {exc}", retryable=True) from exc

        tx_rows = tx_df.to_dict(orient="records")
        bars = [adapt_akshare_tx_bar_row(row) for row in tx_rows]

        try:
            daily_endpoint = getattr(lib, "stock_zh_a_hist_sina", None)
            daily_options = {"period": "daily"} if daily_endpoint is not None else {}
            if daily_endpoint is None:
                daily_endpoint = lib.stock_zh_a_daily
            daily_df = self._call_ak_quietly(
                daily_endpoint,
                symbol=tx_symbol,
                start_date=tx_start,
                end_date=(end or "20500101").replace("-", ""),
                adjust=adjust_map.get(adjust or "none", ""),
                **daily_options,
            )
            daily_map = {}
            for row in daily_df.to_dict(orient="records"):
                key = self._date_key(row.get("date") or row.get("日期"))
                if key:
                    daily_map[key] = row
            for bar in bars:
                row = daily_map.get(bar.time)
                if not row:
                    continue
                if bar.volume is None:
                    bar.volume = akshare_history_trade_total(row, "volume", "成交量")
                # Preserve existing Sina amount enrichment only for measured values.
                amount = akshare_history_trade_total(row, "amount", "成交额")
                if amount is not None:
                    bar.turnover = amount
        except Exception:
            pass

        bars = fill_prev_close(bars)
        bars = self._trim_before(bars, original_start)

        if interval == "1d":
            result = bars
        else:
            result = self._aggregate_bars(bars, interval)

        if limit and (apply_local_limit or interval != "1d"):
            result = result[-limit:]
        return result

    def get_orderbook(self, symbol: str, sec_type: str):
        raise ProviderError("UNSUPPORTED_MARKET", "AKShare orderbook not implemented", retryable=False)

    def get_indicator(self, symbol: str, sec_type: str, interval: str, indicator: str, start=None, end=None, limit=None):
        if indicator not in {"macd", "ma", "boll", "kdj"}:
            raise ProviderError("INVALID_ARGUMENT", f"Unsupported indicator: {indicator}", retryable=False)
        if interval not in {"1d", "1w", "1M"}:
            raise ProviderError("UNSUPPORTED_INTERVAL", "AKShare derived indicators support 1d/1w/1M only", retryable=False)

        requested_limit = max(int(limit or 200), 1)
        warmup = 80 if indicator in {"macd", "ma"} else 30
        # Leave start open while fetching a bounded tail so rolling indicators
        # have enough warm-up bars, then apply the requested range afterwards.
        bars = self.get_history(
            symbol=symbol,
            sec_type=sec_type,
            interval=interval,
            start=None,
            end=end,
            limit=min(requested_limit + warmup, 2000),
            adjust="none",
        )
        if not bars:
            raise ProviderError("PROVIDER_EMPTY", f"AKShare returned no history for {indicator}", retryable=True)

        values = self._calculate_indicator_values(bars, indicator)
        points = [IndicatorPoint(time=bar.time, values=row) for bar, row in zip(bars, values)]
        if start:
            start_key = str(start)[:10]
            points = [point for point in points if str(point.time)[:10] >= start_key]
        if end:
            end_key = str(end)[:10]
            points = [point for point in points if str(point.time)[:10] <= end_key]
        points = points[-requested_limit:]
        return IndicatorSeries(
            symbol=normalize_symbol(symbol),
            sec_type=sec_type,
            interval=interval,
            indicator=indicator,
            items=points,
            source="akshare_derived",
        )

    @staticmethod
    def _ema(values: list[float | None], period: int) -> list[float | None]:
        alpha = 2.0 / (period + 1)
        result: list[float | None] = []
        previous: float | None = None
        for value in values:
            if value is None:
                # Keep the accumulator for the next observation without
                # presenting it as an observation at this position.
                result.append(None)
                continue
            previous = float(value) if previous is None else alpha * float(value) + (1 - alpha) * previous
            result.append(previous)
        return result

    @classmethod
    def _calculate_indicator_values(cls, bars: list[Bar], indicator: str) -> list[dict[str, float | None]]:
        closes = [float(bar.close) if bar.close is not None else None for bar in bars]

        if indicator == "macd":
            observed_closes = [
                close if close is not None and isfinite(close) and close > 0 else None
                for close in closes
            ]
            ema12 = cls._ema(observed_closes, 12)
            ema26 = cls._ema(observed_closes, 26)
            dif = [
                (left - right) if left is not None and right is not None else None
                for left, right in zip(ema12, ema26)
            ]
            dea = cls._ema(dif, 9)
            return [
                {
                    "dif": d,
                    "dea": signal,
                    "macd": 2 * (d - signal) if d is not None and signal is not None else None,
                    "ema12": fast,
                    "ema26": slow,
                }
                for d, signal, fast, slow in zip(dif, dea, ema12, ema26)
            ]

        if indicator == "ma":
            periods = (5, 10, 20, 60)
            rows: list[dict[str, float | None]] = []
            for index in range(len(closes)):
                row = {}
                for period in periods:
                    window = closes[max(0, index - period + 1) : index + 1]
                    valid = [value for value in window if value is not None]
                    row[f"ma{period}"] = sum(valid) / len(valid) if len(valid) == period else None
                rows.append(row)
            return rows

        if indicator == "boll":
            rows = []
            for index in range(len(closes)):
                window = closes[max(0, index - 19) : index + 1]
                valid = [value for value in window if value is not None]
                if len(valid) < 20:
                    rows.append({"mid": None, "upper": None, "lower": None})
                    continue
                mid = sum(valid) / len(valid)
                std = (sum((value - mid) ** 2 for value in valid) / len(valid)) ** 0.5
                rows.append({"mid": mid, "upper": mid + 2 * std, "lower": mid - 2 * std})
            return rows

        def observed_price(value: float | None) -> float | None:
            return float(value) if value is not None and isfinite(value) and value > 0 else None

        def observed_hlc(bar: Bar) -> tuple[float | None, float | None, float | None]:
            high, low, close = (observed_price(value) for value in (bar.high, bar.low, bar.close))
            if (
                (high is not None and low is not None and high < low)
                or (high is not None and close is not None and close > high)
                or (low is not None and close is not None and close < low)
            ):
                # Contradictory prices cannot establish the day's range or
                # extend later rolling extrema. A merely missing field does
                # not invalidate an independently observed extreme.
                return None, None, None
            return high, low, close

        observed = [observed_hlc(bar) for bar in bars]
        rows = []
        k_value = 50.0
        d_value = 50.0
        for index, (high, low, close) in enumerate(observed):
            window = observed[max(0, index - 8) : index + 1]
            highs = [item[0] for item in window if item[0] is not None]
            lows = [item[1] for item in window if item[1] is not None]
            # Earlier extrema cannot stand in for an unobserved current range.
            if close is None or high is None or low is None or max(highs) == min(lows):
                rsv = None
            else:
                rsv = (close - min(lows)) / (max(highs) - min(lows)) * 100
                k_value = (2 * k_value + rsv) / 3
                d_value = (2 * d_value + k_value) / 3
            rows.append(
                {
                    "k": k_value if rsv is not None else None,
                    "d": d_value if rsv is not None else None,
                    "j": (3 * k_value - 2 * d_value) if rsv is not None else None,
                    "rsv": rsv,
                }
            )
        return rows

    def get_market_overview(self, market: str = "CN"):
        from cn_stock_mcp.providers.adapters.akshare_market_adapters import adapt_akshare_overview_index

        lib = self._require_ak()
        try:
            frame = self._call_ak_quietly(lib.index_zh_spot_em, symbol="沪深重要指数")
            rows = frame.to_dict(orient="records")
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare index overview failed: {exc}", retryable=True) from exc

        # Each code is scoped to its known index name; other exchanges can
        # reuse the same numeric code. Partial coverage is returned as-is.
        targets = {
            ("000001", "上证指数"): "000001.SH",
            ("399001", "深证成指"): "399001.SZ",
            ("399006", "创业板指"): "399006.SZ",
            ("899050", "北证50"): "899050.BJ",
        }
        quotes = {}
        for row in rows:
            identity = (str(row.get("代码", "")).strip().zfill(6), str(row.get("名称", "")).strip())
            symbol = targets.get(identity)
            if symbol is not None and symbol not in quotes:
                quote = adapt_akshare_overview_index({**row, "名称": identity[1]}, symbol)
                if quote is not None:
                    quotes[symbol] = quote
        return {
            "market": market,
            "indices": [quotes[symbol] for symbol in targets.values() if symbol in quotes],
            "source": "akshare",
            "source_timestamp_status": "unavailable",
        }

    def get_market_pool(self, pool_type: str, trade_date: str | None = None):
        endpoint_map = {
            "limit_up": "stock_zt_pool_em",
            "limit_down": "stock_zt_pool_dtgc_em",
            "strong": "stock_zt_pool_strong_em",
            "sub_new": "stock_zt_pool_sub_new_em",
            "broken_limit": "stock_zt_pool_zbgc_em",
        }
        endpoint = endpoint_map.get(pool_type)
        if not endpoint:
            raise ProviderError("INVALID_ARGUMENT", f"Unsupported pool_type: {pool_type}", retryable=False)
        lib = self._require_ak()
        fn = getattr(lib, endpoint, None)
        if fn is None:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare endpoint unavailable: {endpoint}", retryable=True)
        try:
            kwargs = {"date": trade_date.replace("-", "")} if trade_date else {}
            frame = self._call_ak_quietly(fn, **kwargs)
            rows = frame.to_dict(orient="records")
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare market pool ({pool_type}) failed: {exc}", retryable=True) from exc
        return [adapt_akshare_market_pool_row(row, pool_type) for row in rows]

    def get_trading_calendar(self, market: str = "CN", date: str | None = None, start_date: str | None = None, end_date: str | None = None, recent_limit: int = 5):
        if market != "CN":
            raise ProviderError("UNSUPPORTED_MARKET", f"Unsupported market: {market}", retryable=False)

        trade_dates = self._load_trade_dates()
        first_known = trade_dates[0] if trade_dates else None
        last_known = trade_dates[-1] if trade_dates else None

        if start_date and end_date:
            # Compare the date values accepted by the request schema, rather
            # than the original dash/compact spelling.
            start = datetime.fromisoformat(start_date).date().isoformat()
            end = datetime.fromisoformat(end_date).date().isoformat()
            left = bisect_left(trade_dates, start)
            right = bisect_right(trade_dates, end)
            items = trade_dates[left:right]
            covered_start = max(start, first_known) if first_known else None
            covered_end = min(end, last_known) if last_known else None
            if covered_start is None or covered_end is None or covered_start > covered_end:
                covered_start = covered_end = None
                range_status = "none"
            elif covered_start == start and covered_end == end:
                range_status = "full"
            else:
                range_status = "partial"
            return {
                "market": market,
                "start_date": start_date,
                "end_date": end_date,
                "items": items,
                "count": len(items),
                "calendar_coverage": {
                    "first_known_trading_date": first_known,
                    "last_known_trading_date": last_known,
                    "query_covered": range_status == "full",
                    "range_status": range_status,
                    "covered_start_date": covered_start,
                    "covered_end_date": covered_end,
                },
                "source": self.name,
            }

        target = date or datetime.now().date().isoformat()
        query_covered = first_known is not None and last_known is not None and first_known <= target <= last_known
        idx_left = bisect_left(trade_dates, target)
        is_trading_day = idx_left < len(trade_dates) and trade_dates[idx_left] == target
        previous_trading_day = trade_dates[idx_left - 1] if idx_left > 0 else None
        if is_trading_day:
            next_idx = idx_left + 1
        else:
            next_idx = idx_left
        next_trading_day = trade_dates[next_idx] if next_idx < len(trade_dates) else None

        recent_trading_days = trade_dates[max(0, idx_left - recent_limit):idx_left] if not is_trading_day else trade_dates[max(0, idx_left - recent_limit + 1):idx_left + 1]

        return {
            "market": market,
            "date": target,
            "is_trading_day": is_trading_day if query_covered else None,
            "calendar_coverage": {
                "first_known_trading_date": first_known,
                "last_known_trading_date": last_known,
                "query_covered": query_covered,
            },
            "previous_trading_day": previous_trading_day,
            "next_trading_day": next_trading_day,
            "recent_trading_days": recent_trading_days,
            "source": self.name,
        }

    @staticmethod
    def _fund_flow_api(lib, current_name: str, legacy_name: str):
        endpoint = getattr(lib, current_name, None)
        return (current_name, endpoint) if endpoint is not None else (legacy_name, getattr(lib, legacy_name, None))

    def _individual_fund_flow_api(self, lib, stock: str, market: str):
        name, endpoint = self._fund_flow_api(lib, "stock_fund_flow_individual_hist_em", "stock_individual_fund_flow")
        stock_arg = "symbol" if name == "stock_fund_flow_individual_hist_em" else "stock"
        return name, endpoint, {stock_arg: stock, "market": market}

    def _resolve_market_code(self, normalized: str) -> tuple[str, str]:
        """Resolve (code, market) for ak.stock_individual_fund_flow()."""
        code = normalized.split(".", 1)[0]
        exchange = normalized.split(".", 1)[1] if "." in normalized else "SZ"
        if exchange == "SH":
            return code, "sh"
        return code, "sz"

    def get_market_capital_flow(self, limit: int | None = None) -> tuple[list[CapitalFlowRecord], MarketFundFlowSummary]:
        self.last_capital_flow_meta = {}
        lib = self._require_ak()
        endpoint, fn = self._fund_flow_api(lib, "stock_fund_flow_market_em", "stock_market_fund_flow")
        self.last_capital_flow_meta = {"endpoint_used": endpoint, "used_fallback_endpoint": False}
        try:
            df = self._call_capital_flow_endpoint(endpoint, fn)
            if getattr(df, "empty", False):
                raise ProviderError("PROVIDER_EMPTY", f"AKShare endpoint returned no rows: {endpoint}", retryable=True)
        except ProviderError:
            raise
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare market fund flow failed: {exc}", retryable=True) from exc

        rows = df.to_dict(orient="records")
        records = [adapt_akshare_market_fund_flow(row) for row in rows]
        if limit:
            records = records[-limit:]
        summary = build_market_fund_flow_summary(records)
        return records, summary

    def get_individual_capital_flow(self, symbol: str, limit: int | None = None) -> list[CapitalFlowRecord]:
        self.last_capital_flow_meta = {}
        lib = self._require_ak()
        normalized = normalize_symbol(symbol)
        code, market = self._resolve_market_code(normalized)
        endpoint, fn, endpoint_kwargs = self._individual_fund_flow_api(lib, code, market)
        self.last_capital_flow_meta = {"endpoint_used": endpoint, "used_fallback_endpoint": False}
        try:
            df = self._call_capital_flow_endpoint(
                endpoint,
                fn,
                **endpoint_kwargs,
            )
            if getattr(df, "empty", False):
                raise ProviderError("PROVIDER_EMPTY", f"AKShare endpoint returned no rows: {endpoint}", retryable=True)
        except ProviderError:
            raise
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare individual fund flow failed for {symbol}: {exc}", retryable=True) from exc

        rows = df.to_dict(orient="records")
        records = [adapt_akshare_individual_fund_flow(row) for row in rows]
        if limit:
            records = records[-limit:]
        return records

    def get_sector_capital_flow(self, flow_type: str = "industry") -> list[SectorFundFlowItem]:
        self.last_capital_flow_meta = {}
        lib = self._require_ak()
        if flow_type == "concept":
            primary_endpoint, primary_fn = self._fund_flow_api(
                lib, "stock_fund_flow_concept_ths", "stock_fund_flow_concept"
            )
        else:
            primary_endpoint, primary_fn = self._fund_flow_api(
                lib, "stock_fund_flow_industry_ths", "stock_fund_flow_industry"
            )
        fallback_endpoint, fallback_fn = self._fund_flow_api(
            lib, "stock_fund_flow_sector_rank_em", "stock_sector_fund_flow_rank"
        )
        self.last_capital_flow_meta = {
            "endpoint_used": primary_endpoint,
            "used_fallback_endpoint": False,
        }
        endpoint_candidates = [
            (primary_endpoint, primary_fn, {}, False),
            (
                fallback_endpoint,
                fallback_fn,
                {
                    "indicator": "今日",
                    "sector_type": "概念资金流" if flow_type == "concept" else "行业资金流",
                },
                True,
            ),
        ]
        last_error: ProviderError | None = None

        for endpoint, fn, kwargs, is_fallback in endpoint_candidates:
            try:
                df = self._call_capital_flow_endpoint(endpoint, fn, **kwargs)
                if getattr(df, "empty", False):
                    raise ProviderError(
                        "PROVIDER_EMPTY",
                        f"AKShare endpoint returned no rows: {endpoint}",
                        retryable=True,
                    )
                rows = df.to_dict(orient="records")
                items = (
                    [adapt_akshare_sector_fund_flow_rank(row) for row in rows]
                    if is_fallback
                    else [adapt_akshare_sector_fund_flow(row) for row in rows]
                )
                if not items:
                    raise ProviderError(
                        "PROVIDER_EMPTY",
                        f"AKShare endpoint returned no usable rows: {endpoint}",
                        retryable=True,
                    )
                self.last_capital_flow_meta = {
                    "endpoint_used": endpoint,
                    "used_fallback_endpoint": is_fallback,
                    "primary_endpoint": primary_endpoint,
                    "fallback_endpoint": fallback_endpoint,
                }
                return items
            except ProviderError as exc:
                last_error = exc
                if not exc.retryable:
                    raise
            except Exception as exc:
                last_error = ProviderError(
                    "PROVIDER_UNAVAILABLE",
                    f"AKShare sector fund flow ({flow_type}) failed at {endpoint}: {exc}",
                    retryable=True,
                )

        if last_error:
            raise last_error
        raise ProviderError(
            "PROVIDER_UNAVAILABLE",
            f"AKShare sector fund flow ({flow_type}) has no available endpoint",
            retryable=True,
        )

    def _resolve_symbol_code(self, symbol: str) -> str:
        """Resolve the 6-digit code from a normalized symbol like 000001.SZ."""
        return normalize_symbol(symbol).split(".", 1)[0]

    def get_financial_abstract(
        self, symbol: str, *, history_n: int = 8,
    ) -> tuple[list[dict], FinancialSnapshot, list[FinancialHistoryPoint]]:
        """Fetch THS abstract financial metrics on the legacy or renamed AKShare API.

        Returns (raw_rows, snapshot, history).
        """
        lib = self._require_ak()
        code = self._resolve_symbol_code(symbol)
        try:
            legacy = getattr(lib, "stock_financial_abstract_new_ths", None)
            if callable(legacy):
                df = self._call_ak_quietly(legacy, symbol=code)
            else:
                df = self._call_ak_quietly(lib.stock_financial_key_indicator_ths, symbol=code, indicator="按报告期")
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare financial abstract failed for {symbol}: {exc}", retryable=True) from exc

        rows = df.to_dict(orient="records")
        snapshot = build_financial_snapshot_from_abstract(symbol, rows)
        history = build_financial_history_from_abstract(rows, recent_n=history_n)
        return rows, snapshot, history

    def get_financial_detail(self, symbol: str, statement: str = "income") -> list[FinancialDetailItem]:
        """Fetch detailed financial statement data.

        statement: "income" (利润表), "balance" (资产负债表), "cashflow" (现金流量表)
        """
        lib = self._require_ak()
        code = self._resolve_symbol_code(symbol)

        endpoints = {
            "income": ("stock_financial_benefit_ths", "stock_profit_sheet_ths"),
            "balance": ("stock_financial_debt_new_ths", "stock_balance_sheet_ths"),
            "cashflow": ("stock_financial_cash_new_ths", "stock_cash_flow_sheet_ths"),
        }.get(statement)
        if endpoints is None:
            raise ProviderError("INVALID_ARGUMENT", f"Unsupported statement type: {statement}", retryable=False)

        try:
            legacy = getattr(lib, endpoints[0], None)
            use_legacy = callable(legacy)
            if use_legacy:
                df = self._call_ak_quietly(legacy, symbol=code)
            else:
                modern = getattr(lib, endpoints[1])
                df = self._call_ak_quietly(modern, symbol=code, indicator="按报告期")
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare financial detail ({statement}) failed for {symbol}: {exc}", retryable=True) from exc

        if statement == "income" and use_legacy:
            # benefit_ths is wide format; convert to long format
            rows = df.to_dict(orient="records")
            items: list[FinancialDetailItem] = []
            for row in rows:
                report_date_raw = normalize_report_date(row.get("报告期"))
                if not report_date_raw:
                    continue
                for col_name, cell_value in row.items():
                    if col_name in ("报告期", "报表核心指标"):
                        continue
                    items.append(FinancialDetailItem(
                        report_date=report_date_raw,
                        report_name=row.get("报表核心指标", ""),
                        quarter_name="",
                        metric_name=col_name,
                        value=self._to_detail_float(cell_value),
                    ))
            return items
        else:
            # Legacy balance/cash-flow and all renamed endpoints emit long rows.
            rows = df.to_dict(orient="records")
            return [adapt_akshare_financial_detail_row(row) for row in rows]

    def _to_detail_float(self, value) -> float | None:
        if value is None or value == "" or value is False:
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    def get_limit_up_pool(self, trade_date: str) -> list[LimitUpItem]:
        """Fetch limit-up pool from ak.stock_zt_pool_em()."""
        lib = self._require_ak()
        date_str = trade_date.replace("-", "")
        try:
            df = self._call_ak_quietly(lib.stock_zt_pool_em, date=date_str)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare limit-up pool failed for {trade_date}: {exc}", retryable=True) from exc
        rows = df.to_dict(orient="records")
        return [adapt_em_limit_up_item(row) for row in rows]

    def get_broken_limit_pool(self, trade_date: str) -> list[BrokenLimitItem]:
        """Fetch broken limit pool from ak.stock_zt_pool_zbgc_em()."""
        lib = self._require_ak()
        date_str = trade_date.replace("-", "")
        try:
            df = self._call_ak_quietly(lib.stock_zt_pool_zbgc_em, date=date_str)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare broken limit pool failed for {trade_date}: {exc}", retryable=True) from exc
        rows = df.to_dict(orient="records")
        return [adapt_em_broken_limit_item(row) for row in rows]

    def get_previous_day_limit_pool(self, trade_date: str) -> list[PreviousDayLimitItem]:
        """Fetch yesterday's limit-up stocks' today performance from ak.stock_zt_pool_previous_em()."""
        lib = self._require_ak()
        date_str = trade_date.replace("-", "")
        try:
            df = self._call_ak_quietly(lib.stock_zt_pool_previous_em, date=date_str)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare previous limit pool failed for {trade_date}: {exc}", retryable=True) from exc
        rows = df.to_dict(orient="records")
        return [adapt_em_previous_limit_item(row) for row in rows]

    def get_northbound_history(self, symbol: str = "北向资金", limit: int | None = None) -> list[NorthboundFlowRecord]:
        """Fetch northbound historical flow from ak.stock_hsgt_hist_em()."""
        lib = self._require_ak()
        try:
            df = self._call_ak_quietly(lib.stock_hsgt_hist_em, symbol=symbol)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare northbound history failed: {exc}", retryable=True) from exc
        rows = df.to_dict(orient="records")
        records = []
        for row in rows:
            # AKShare sorts unparseable dates after valid dates. A missing
            # date cannot occupy a slot in the most recent dated history.
            try:
                datetime.fromisoformat(str(row.get("日期", "")))
            except ValueError:
                continue
            records.append(adapt_em_hist_row(row))
        if limit:
            records = records[-limit:]
        return records

    def get_northbound_daily_summary(self) -> NorthboundDailySummary:
        """Fetch today's northbound flow summary from ak.stock_hsgt_fund_flow_summary_em()."""
        lib = self._require_ak()
        try:
            df = self._call_ak_quietly(lib.stock_hsgt_fund_flow_summary_em)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare northbound daily summary failed: {exc}", retryable=True) from exc
        rows = df.to_dict(orient="records")
        return build_daily_summary_from_flow_summary(rows)

    def get_macro_raw(self, func_name: str, **kwargs) -> "pd.DataFrame":
        """Call an AKShare macro function by name and return the raw DataFrame."""
        lib = self._require_ak()
        fn = getattr(lib, func_name, None)
        if func_name == "macro_china_lpr" and fn is None:
            fn = getattr(lib, "interest_rate_lpr_em", None)
            if fn is None:
                raise ProviderError("PROVIDER_UNAVAILABLE", "AKShare LPR endpoint is unavailable", retryable=True)
        if fn is None:
            raise ProviderError("INVALID_ARGUMENT", f"AKShare has no function: {func_name}", retryable=False)
        try:
            df = self._call_ak_quietly(fn, **kwargs)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare macro {func_name} failed: {exc}", retryable=True) from exc
        return df

    # ── Dragon Tiger (龙虎榜) ──────────────────────────────

    def get_dragon_tiger_daily(self, start_date: str, end_date: str | None = None) -> list[dict]:
        """Fetch daily dragon-tiger board detail from ak.stock_lhb_detail_em()."""
        from cn_stock_mcp.providers.adapters.akshare_dragon_tiger_adapters import adapt_daily_detail_row
        lib = self._require_ak()
        start_date = start_date.replace("-", "")
        end_date = (end_date or start_date).replace("-", "")
        try:
            df = self._call_ak_quietly(lib.stock_lhb_detail_em, start_date=start_date, end_date=end_date)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare dragon_tiger_daily failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    def get_dragon_tiger_institution(self, start_date: str, end_date: str | None = None) -> list[dict]:
        """Fetch institution buy/sell stats from ak.stock_lhb_jgmmtj_em()."""
        lib = self._require_ak()
        start_date = start_date.replace("-", "")
        end_date = (end_date or start_date).replace("-", "")
        try:
            df = self._call_ak_quietly(lib.stock_lhb_jgmmtj_em, start_date=start_date, end_date=end_date)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare dragon_tiger_institution failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    def get_dragon_tiger_active_broker(self, start_date: str, end_date: str | None = None) -> list[dict]:
        """Fetch active broker data from ak.stock_lhb_hyyyb_em()."""
        lib = self._require_ak()
        start_date = start_date.replace("-", "")
        end_date = (end_date or start_date).replace("-", "")
        try:
            df = self._call_ak_quietly(lib.stock_lhb_hyyyb_em, start_date=start_date, end_date=end_date)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare dragon_tiger_active_broker failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    def get_dragon_tiger_broker_rank(self, period: str = "近一月") -> list[dict]:
        """Fetch broker success-rate ranking from ak.stock_lhb_yybph_em()."""
        lib = self._require_ak()
        try:
            df = self._call_ak_quietly(lib.stock_lhb_yybph_em, symbol=period)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare dragon_tiger_broker_rank failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    def get_dragon_tiger_stock_stat(self, period: str = "近一月") -> list[dict]:
        """Fetch stock board statistics from ak.stock_lhb_stock_statistic_em()."""
        lib = self._require_ak()
        try:
            df = self._call_ak_quietly(lib.stock_lhb_stock_statistic_em, symbol=period)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare dragon_tiger_stock_stat failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    # ── ETF Snapshot ──────────────────────────────────────

    def get_etf_spot_em(self) -> list[dict]:
        """Fetch full-market ETF real-time snapshot from ak.fund_etf_spot_em()."""
        lib = self._require_ak()
        try:
            df = self._call_ak_quietly(lib.fund_etf_spot_em)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare etf_spot failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    def get_etf_scale_sse(self, date: str) -> list[dict]:
        """Fetch SSE ETF share statistics for an explicit YYYYMMDD date."""
        lib = self._require_ak()
        try:
            df = self._call_ak_quietly(lib.fund_etf_scale_sse, date=date)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare etf_scale failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    def get_etf_nav(self, fund: str, start_date: str = "20000101", end_date: str = "20500101") -> list[dict]:
        """Fetch ETF NAV history across supported AKShare releases."""
        lib = self._require_ak()
        try:
            endpoint = getattr(lib, "fund_exchange_nav_hist_em", None)
            if endpoint is None:
                endpoint = lib.fund_etf_fund_info_em
            df = self._call_ak_quietly(endpoint, fund=fund, start_date=start_date, end_date=end_date)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare etf_nav failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    # ── Convertible Bond (可转债) ────────────────────────

    def get_cb_spot(self) -> list[dict]:
        """Fetch convertible bond snapshot from ak.bond_cb_jsl()."""
        lib = self._require_ak()
        try:
            df = self._call_ak_quietly(lib.bond_cb_jsl)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare cb_spot failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    def get_cb_redeem(self) -> list[dict]:
        """Fetch convertible bond call/redeem data from ak.bond_cb_redeem_jsl()."""
        lib = self._require_ak()
        try:
            df = self._call_ak_quietly(lib.bond_cb_redeem_jsl)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare cb_redeem failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    def get_cb_index(self) -> list[dict]:
        """Fetch convertible bond index from ak.bond_cb_index_jsl()."""
        lib = self._require_ak()
        try:
            df = self._call_ak_quietly(lib.bond_cb_index_jsl)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare cb_index failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    # ── Derivatives (期货/期权) ───────────────────────────

    def get_futures_spot(self) -> list[dict]:
        """Fetch the existing PTA spot series from Sina on old and new AKShare."""
        lib = self._require_ak()
        try:
            endpoint = self._renamed_market_data_api(lib, "futures_zh_realtime_sina", "futures_zh_realtime")
            df = self._call_ak_quietly(endpoint, symbol="PTA")
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare futures_spot failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    def get_futures_hist(self, symbol: str) -> list[dict]:
        """Fetch futures daily history from ak.futures_zh_daily_sina()."""
        lib = self._require_ak()
        try:
            df = self._call_ak_quietly(lib.futures_zh_daily_sina, symbol=symbol)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare futures_hist failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    def get_option_list_sse(self) -> list[dict]:
        """Fetch SSE option contracts from ak.option_current_day_sse()."""
        lib = self._require_ak()
        try:
            df = self._call_ak_quietly(lib.option_current_day_sse)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare option_list_sse failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    def get_option_list_szse(self) -> list[dict]:
        """Fetch SZSE option contracts from ak.option_current_day_szse()."""
        lib = self._require_ak()
        try:
            df = self._call_ak_quietly(lib.option_current_day_szse)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare option_list_szse failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    def get_qvix(self, underlying: str = "50etf") -> list[dict]:
        """Fetch QVIX implied volatility from ak.index_option_*_qvix()."""
        lib = self._require_ak()
        qvix_map = {
            "50etf": lib.index_option_50etf_qvix,
            "300etf": lib.index_option_300etf_qvix,
            "500etf": lib.index_option_500etf_qvix,
            "100etf": lib.index_option_100etf_qvix,
            "50index": lib.index_option_50index_qvix,
            "300index": lib.index_option_300index_qvix,
            "1000index": lib.index_option_1000index_qvix,
            "kcb": lib.index_option_kcb_qvix,
            "cyb": lib.index_option_cyb_qvix,
        }
        fn = qvix_map.get(underlying)
        if fn is None:
            available = "/".join(qvix_map.keys())
            raise ProviderError("INVALID_ARGUMENT", f"Unknown QVIX underlying '{underlying}'. Available: {available}", retryable=False)
        try:
            df = self._call_ak_quietly(fn)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare qvix({underlying}) failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    # ── Margin Trading (融资融券) ────────────────────────

    def get_margin_sse_summary(self, start_date: str, end_date: str | None = None) -> list[dict]:
        """Fetch SSE margin summary from ak.stock_margin_sse()."""
        lib = self._require_ak()
        kwargs = {"start_date": start_date}
        if end_date:
            kwargs["end_date"] = end_date
        try:
            df = self._call_ak_quietly(lib.stock_margin_sse, **kwargs)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare margin_sse_summary failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    def get_margin_szse_summary(self, date: str) -> list[dict]:
        """Fetch SZSE margin summary from ak.stock_margin_szse()."""
        lib = self._require_ak()
        try:
            df = self._call_ak_quietly(lib.stock_margin_szse, date=date)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare margin_szse_summary failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    def get_margin_sse_detail(self, date: str) -> list[dict]:
        """Fetch SSE margin detail from ak.stock_margin_detail_sse()."""
        lib = self._require_ak()
        try:
            df = self._call_ak_quietly(lib.stock_margin_detail_sse, date=date)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare margin_sse_detail failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    def get_margin_szse_detail(self, date: str) -> list[dict]:
        """Fetch SZSE margin detail from ak.stock_margin_detail_szse()."""
        lib = self._require_ak()
        try:
            df = self._call_ak_quietly(lib.stock_margin_detail_szse, date=date)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare margin_szse_detail failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    # ── Block Trade (大宗交易) ────────────────────────────

    def get_block_trade_daily(self, start_date: str, end_date: str | None = None) -> list[dict]:
        """Fetch A-share block trade details, not AKShare's fund default."""
        lib = self._require_ak()
        kwargs = {"start_date": start_date.replace("-", ""), "end_date": (end_date or start_date).replace("-", "")}
        try:
            df = self._call_ak_quietly(lib.stock_dzjy_mrmx, symbol="A股", **kwargs)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare block_trade_daily failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    def get_block_trade_daily_stat(self, start_date: str, end_date: str | None = None) -> list[dict]:
        """Fetch block trade daily stock summary from ak.stock_dzjy_mrtj()."""
        lib = self._require_ak()
        kwargs = {"start_date": start_date.replace("-", ""), "end_date": (end_date or start_date).replace("-", "")}
        try:
            df = self._call_ak_quietly(lib.stock_dzjy_mrtj, **kwargs)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare block_trade_daily_stat failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    def get_block_trade_industry(self, period: str = "近3日") -> list[dict]:
        """Fetch block trade industry summary from ak.stock_dzjy_hyyybtj()."""
        lib = self._require_ak()
        try:
            df = self._call_ak_quietly(lib.stock_dzjy_hyyybtj, symbol=period)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare block_trade_industry failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    def get_block_trade_broker_rank(self, period: str = "近一月") -> list[dict]:
        """Fetch block trade broker ranking from ak.stock_dzjy_yybph()."""
        lib = self._require_ak()
        try:
            df = self._call_ak_quietly(lib.stock_dzjy_yybph, symbol=period)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare block_trade_broker_rank failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    def get_block_trade_active_stock(self, period: str = "近一月") -> list[dict]:
        """Fetch block trade active stock ranking from ak.stock_dzjy_hygtj()."""
        lib = self._require_ak()
        try:
            df = self._call_ak_quietly(lib.stock_dzjy_hygtj, symbol=period)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare block_trade_active_stock failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    # ── Institute Hold (机构持仓) ──────────────────────────

    def get_institute_hold(self, quarter: str) -> list[dict]:
        """Fetch quarterly institute holding summary from ak.stock_institute_hold().

        quarter format: YYYYQ, e.g. "20243" for 2024Q3.
        """
        lib = self._require_ak()
        try:
            df = self._call_ak_quietly(lib.stock_institute_hold, symbol=quarter)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare institute_hold failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    def get_institute_hold_detail(self, stock: str, quarter: str) -> list[dict]:
        """Fetch per-stock institute holding detail from ak.stock_institute_hold_detail().

        stock: 6-digit code, e.g. "600519"
        quarter: YYYYQ, e.g. "20243"
        """
        lib = self._require_ak()
        try:
            endpoint = lib.stock_institute_hold_detail
            parameters = signature(endpoint).parameters
            stock_arg = "symbol" if "symbol" in parameters else "stock"
            df = self._call_ak_quietly(endpoint, **{stock_arg: stock, "quarter": quarter})
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare institute_hold_detail failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    # ── Money Rate (货币市场利率) ──────────────────────────

    def get_shibor_all(self) -> list[dict]:
        """Fetch SHIBOR full-term curve from ak.macro_china_shibor_all()."""
        lib = self._require_ak()
        try:
            endpoint = self._renamed_market_data_api(lib, "interest_rate_shibor_js", "macro_china_shibor_all")
            df = self._call_ak_quietly(endpoint)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare shibor_all failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    def get_interbank_rate(self, indicator: str = "隔夜") -> list[dict]:
        """Fetch interbank rate from ak.rate_interbank().

        indicator: 隔夜/1周/2周/1月/3月/6月/9月/1年
        """
        lib = self._require_ak()
        try:
            endpoint = self._renamed_market_data_api(lib, "interest_rate_interbank_em", "rate_interbank")
            df = self._call_ak_quietly(
                endpoint,
                market="上海银行同业拆借市场",
                symbol="Shibor人民币",
                indicator=indicator,
            )
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare interbank_rate failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    def get_repo_rate_latest(self) -> list[dict]:
        """Fetch latest repo fixing rates from ak.repo_rate_query()."""
        lib = self._require_ak()
        try:
            endpoint = self._renamed_market_data_api(lib, "interest_rate_repo_query_cm", "repo_rate_query")
            df = self._call_ak_quietly(endpoint, symbol="回购定盘利率")
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare repo_rate_latest failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    def get_repo_rate_hist(self, start_date: str, end_date: str) -> list[dict]:
        """Fetch repo rate history from ak.repo_rate_hist().

        start_date/end_date: YYYYMMDD format.
        """
        lib = self._require_ak()
        try:
            endpoint = self._renamed_market_data_api(lib, "interest_rate_repo_hist_cm", "repo_rate_hist")
            df = self._call_ak_quietly(
                endpoint,
                start_date=start_date.replace("-", ""),
                end_date=end_date.replace("-", ""),
            )
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare repo_rate_hist failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    # ── Stock Screen (选股筛选) ──────────────────────────────

    def get_a_share_spot_all(self) -> list[dict]:
        """Fetch the full A-share spot table from AKShare’s Sina endpoint."""
        lib = self._require_ak()
        try:
            endpoint = self._renamed_market_data_api(lib, "stock_zh_a_spot_sina", "stock_zh_a_spot")
            df = self._call_ak_quietly(endpoint)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare a_share_spot_all failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    # ── Insider Trade (高管增减持/十大股东) ────────────────

    def get_insider_top10(self, symbol: str, date: str) -> list[dict]:
        """Fetch top 10 free-float shareholders from ak.stock_gdfx_free_top_10_em().

        symbol: sh600519 format
        date: YYYYMMDD quarter-end, e.g. "20250930"
        """
        lib = self._require_ak()
        try:
            df = self._call_ak_quietly(lib.stock_gdfx_free_top_10_em, symbol=symbol, date=date)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare insider_top10 failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    def get_insider_change(self, symbol: str) -> list[dict]:
        """Fetch insider/shareholder trade changes from ak.stock_shareholder_change_ths().

        symbol: 6-digit code, e.g. "600519"
        """
        lib = self._require_ak()
        try:
            df = self._call_ak_quietly(lib.stock_shareholder_change_ths, symbol=symbol)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare insider_change failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    # ── Dividend Rank (股息率/分红排名) ──────────────────────

    def get_dividend_history_rank(self) -> list[dict]:
        """Fetch full-market historical dividend ranking from ak.stock_history_dividend()."""
        lib = self._require_ak()
        try:
            df = self._call_ak_quietly(lib.stock_history_dividend)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare dividend_history_rank failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    def get_dividend_plan(self, date: str) -> list[dict]:
        """Fetch dividend distribution plan by report period from ak.stock_fhps_em().

        date: YYYYMMDD, e.g. "20241231"
        """
        lib = self._require_ak()
        try:
            df = self._call_ak_quietly(lib.stock_fhps_em, date=date)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare dividend_plan failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    def get_dividend_detail(self, symbol: str) -> list[dict]:
        """Fetch per-stock historical dividend detail from ak.stock_history_dividend_detail().

        symbol: 6-digit code, e.g. "000002"
        indicator: "分红" for dividend history
        """
        lib = self._require_ak()
        try:
            df = self._call_ak_quietly(lib.stock_history_dividend_detail, symbol=symbol, indicator="分红")
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare dividend_detail failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    # ── Shareholder Change (股东变动) ──────────────────────

    def get_shareholder_top10(self, symbol: str, date: str) -> list[dict]:
        """Fetch top 10 shareholders from ak.stock_gdfx_top_10_em().

        symbol: sh600519 format
        date: YYYYMMDD, e.g. "20250930"
        """
        lib = self._require_ak()
        try:
            df = self._call_ak_quietly(lib.stock_gdfx_top_10_em, symbol=symbol, date=date)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare shareholder_top10 failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    def get_shareholder_change(self, date: str) -> list[dict]:
        """Fetch shareholder holding change summary from ak.stock_gdfx_free_holding_change_em().

        date: YYYYMMDD, e.g. "20250930"
        """
        lib = self._require_ak()
        try:
            df = self._call_ak_quietly(lib.stock_gdfx_free_holding_change_em, date=date)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare shareholder_change failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    # ── Disclosure Calendar (披露日历) ──────────────────────

    def get_disclosure_calendar(self, market: str = "沪深京", period: str = "2024年报") -> list[dict]:
        """Fetch disclosure calendar from ak.stock_report_disclosure().

        market: 沪深京/深市/沪市/京市
        period: YYYY年报/YYYY一季/YYYY半年/YYYY三季
        """
        lib = self._require_ak()
        normalized_period = period
        if period.endswith(("一季报", "三季报")):
            normalized_period = period[:-1]
        elif period.endswith("半年"):
            normalized_period = f"{period}报"
        try:
            df = self._call_ak_quietly(
                lib.stock_report_disclosure,
                market="北交所" if market == "京市" else market,
                period=normalized_period,
            )
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare disclosure_calendar failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    # ── Stock Repurchase (回购明细) ──────────────────────────

    def get_stock_repurchase(self) -> list[dict]:
        """Fetch stock repurchase data from ak.stock_repurchase_em()."""
        lib = self._require_ak()
        try:
            df = self._call_ak_quietly(lib.stock_repurchase_em)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare stock_repurchase failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    # ── Industry Chain (产业链上下游) ──────────────────────

    def get_industry_summary(self) -> list[dict]:
        """Fetch industry board summary from ak.stock_board_industry_summary_ths()."""
        lib = self._require_ak()
        try:
            df = self._call_ak_quietly(lib.stock_board_industry_summary_ths)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare industry_summary failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    def get_concept_summary(self) -> list[dict]:
        """Fetch concept board summary from ak.stock_board_concept_summary_ths()."""
        lib = self._require_ak()
        try:
            df = self._call_ak_quietly(lib.stock_board_concept_summary_ths)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare concept_summary failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    # ── Stock Warrant (权证/期权) ──────────────────────────

    def get_etf_option(self, symbol: str = "50ETF期权") -> list[dict] | PartialEtfOptionSample:
        """Fetch a bounded ETF option snapshot using current Sina APIs.

        Recent AKShare releases removed ``option_sina_sse``.  The replacement
        enumerates contract codes, then fetches each quote as a key/value
        table.  The fan-out is deliberately bounded for one tool call.
        """
        lib = self._require_ak()
        underlying_map = {
            "50ETF期权": ("50ETF", "510050"),
            "300ETF期权": ("300ETF", "510300"),
            "500ETF期权": ("500ETF", "510500"),
            "创业板ETF期权": ("创业板ETF", "159915"),
            "科创50ETF期权": ("科创50ETF", "588000"),
        }
        etf_name, underlying = underlying_map.get(symbol, ("50ETF", "510050"))
        try:
            months = self._call_ak_quietly(lib.option_sse_list_sina, symbol=etf_name, exchange="null")
            if hasattr(months, "to_dict"):
                months = [row["到期月份"] for row in months.to_dict(orient="records")]
            if not months:
                return []
            trade_month = str(months[0])
            codes_by_side: list[list[str]] = []
            for option_type in ("看涨期权", "看跌期权"):
                frame = self._call_ak_quietly(
                    lib.option_sse_codes_sina,
                    symbol=option_type,
                    trade_date=trade_month,
                    underlying=underlying,
                )
                codes: list[str] = []
                if frame is not None:
                    for row in frame.to_dict(orient="records"):
                        code = row.get("期权代码") or row.get("期权 代码")
                        if code and str(code) not in codes:
                            codes.append(str(code))
                codes_by_side.append(codes)
            # Keep the bounded fan-out without allowing one side to consume
            # the entire limit when both calls and puts are available.
            combined_codes: dict[str, None] = {}
            for i in range(20):
                for codes in codes_by_side:
                    if i < len(codes):
                        combined_codes.setdefault(codes[i], None)
            endpoint = self._renamed_market_data_api(
                lib, "option_sse_realtime_sina", "option_sse_spot_price_sina",
            )
            rows: list[dict] = []
            bounded_codes = list(combined_codes)[:20]
            for attempt, code in enumerate(bounded_codes, 1):
                try:
                    frame = self._call_ak_quietly(endpoint, symbol=code)
                except (requests.exceptions.Timeout, requests.exceptions.ConnectionError,
                        requests.exceptions.ChunkedEncodingError) as exc:
                    # Stop at the same failure as before. Do not treat proxy,
                    # TLS configuration, or contract metadata as quote evidence.
                    if isinstance(exc, (requests.exceptions.ProxyError, requests.exceptions.SSLError)):
                        raise
                    observed = [row for row in rows if has_option_quote_observation(row)]
                    if not observed:
                        raise
                    return PartialEtfOptionSample(observed, attempt, len(bounded_codes) - attempt)
                if frame is None:
                    continue
                quote_fields: dict[str, object] = {}
                for item in frame.to_dict(orient="records"):
                    key = str(item.get("字段", item.get("字 段", ""))).replace(" ", "")
                    if key:
                        quote_fields[key] = item.get("值")
                # Sina can reply with an empty string for a listed contract.
                # Its SDK returns a blank cell, not an empty DataFrame.
                if not any(
                    value is not None and str(value).strip().casefold() not in {"", "nan", "nat", "<na>"}
                    for value in quote_fields.values()
                ):
                    continue
                row = {"代码": code, "合约代码": code, **quote_fields}
                row["合约名称"] = row.get("期权合约简称") or code
                rows.append(row)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare etf_option failed: {exc}", retryable=True) from exc
        if combined_codes and not rows:
            raise ProviderError("PROVIDER_UNAVAILABLE", "ETF quotes are unavailable for the listed contracts", retryable=True)
        return rows

    def get_commodity_option(self, exchange: str = "郑商所") -> list[dict]:
        """Fetch commodity option quotes from ak.option_sina_sse().

        exchange: 郑商所/大商所/上期所/广期所
        """
        lib = self._require_ak()
        endpoint = getattr(lib, "option_sina_sse", None)
        if not callable(endpoint):
            raise ProviderError("PROVIDER_ENDPOINT_UNAVAILABLE", "Option endpoint is not available in the installed AKShare version")
        try:
            df = self._call_ak_quietly(endpoint, symbol="商品期权", exchange=exchange)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare commodity_option failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    def get_index_option(self, date: str = "") -> list[dict]:
        """Fetch CFFEX index option from ak.option_cffex_cks().

        date: YYYYMMDD, e.g. "20260513"
        """
        lib = self._require_ak()
        endpoint = getattr(lib, "option_cffex_cks", None)
        if not callable(endpoint):
            raise ProviderError("PROVIDER_ENDPOINT_UNAVAILABLE", "Option endpoint is not available in the installed AKShare version")
        try:
            kwargs = {"date": date} if date else {}
            df = self._call_ak_quietly(endpoint, **kwargs)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare index_option failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    # ── Fund Flow (主力资金流向) ───────────────────────────

    def get_market_fund_flow(self) -> list[dict]:
        """Fetch market-level fund flow from ak.stock_market_fund_flow()."""
        lib = self._require_ak()
        try:
            _, fn = self._fund_flow_api(lib, "stock_fund_flow_market_em", "stock_market_fund_flow")
            df = self._call_ak_quietly(fn)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare market_fund_flow failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    def get_industry_fund_flow(self, symbol: str = "即时") -> list[dict]:
        """Fetch industry fund flow from ak.stock_fund_flow_industry().

        symbol: 即时/3日/5日/10日
        """
        lib = self._require_ak()
        try:
            _, fn = self._fund_flow_api(lib, "stock_fund_flow_industry_ths", "stock_fund_flow_industry")
            period = f"{symbol}排行" if symbol in {"3日", "5日", "10日"} else symbol
            df = self._call_ak_quietly(fn, symbol=period)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare industry_fund_flow failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    def get_stock_fund_flow(self, stock: str, market: str = "sh") -> list[dict]:
        """Fetch individual stock fund flow from ak.stock_individual_fund_flow().

        stock: 6-digit code, e.g. "600519"
        market: sh/sz
        """
        lib = self._require_ak()
        try:
            _, fn, endpoint_kwargs = self._individual_fund_flow_api(lib, stock, market)
            df = self._call_ak_quietly(fn, **endpoint_kwargs)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare stock_fund_flow failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    # ── Limit Up Pool (涨停/跌停股池) ─────────────────────

    def get_limit_up_pool_raw(self, date: str = "") -> list[dict]:
        """Fetch raw limit-up pool from ak.stock_zt_pool_em()."""
        lib = self._require_ak()
        try:
            kwargs = {"date": date.replace("-", "")} if date else {}
            df = self._call_ak_quietly(lib.stock_zt_pool_em, **kwargs)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare limit_up_pool failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    def get_limit_down_pool(self, date: str = "") -> list[dict]:
        """Fetch limit-down pool from ak.stock_zt_pool_dtgc_em()."""
        lib = self._require_ak()
        try:
            kwargs = {"date": date.replace("-", "")} if date else {}
            df = self._call_ak_quietly(lib.stock_zt_pool_dtgc_em, **kwargs)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare limit_down_pool failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    def get_strong_pool(self, date: str = "") -> list[dict]:
        """Fetch strong/continuous limit-up pool from ak.stock_zt_pool_strong_em()."""
        lib = self._require_ak()
        try:
            kwargs = {"date": date.replace("-", "")} if date else {}
            df = self._call_ak_quietly(lib.stock_zt_pool_strong_em, **kwargs)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare strong_pool failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    def get_previous_limit_pool(self, date: str = "") -> list[dict]:
        """Fetch previous day limit-up performance from ak.stock_zt_pool_previous_em()."""
        lib = self._require_ak()
        try:
            kwargs = {"date": date.replace("-", "")} if date else {}
            df = self._call_ak_quietly(lib.stock_zt_pool_previous_em, **kwargs)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare previous_limit_pool failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    def get_sub_new_pool(self, date: str = "") -> list[dict]:
        """Fetch sub-new stock limit-up pool from ak.stock_zt_pool_sub_new_em()."""
        lib = self._require_ak()
        try:
            kwargs = {"date": date.replace("-", "")} if date else {}
            df = self._call_ak_quietly(lib.stock_zt_pool_sub_new_em, **kwargs)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare sub_new_pool failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    def get_broken_pool(self, date: str = "") -> list[dict]:
        """Fetch broken limit-up pool from ak.stock_zt_pool_zbgc_em()."""
        lib = self._require_ak()
        try:
            kwargs = {"date": date.replace("-", "")} if date else {}
            df = self._call_ak_quietly(lib.stock_zt_pool_zbgc_em, **kwargs)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare broken_pool failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    # ── Sec Reveal (龙虎榜机构席位深度) ───────────────────

    def get_lhb_stock_seat_detail(self, symbol: str, date: str, flag: str = "买入") -> list[dict]:
        """Fetch stock-level dragon-tiger seat details from ak.stock_lhb_stock_detail_em().

        symbol: 6-digit stock code, e.g. "300965"
        date: YYYYMMDD
        flag: 买入/卖出
        """
        lib = self._require_ak()
        try:
            df = self._call_ak_quietly(lib.stock_lhb_stock_detail_em, symbol=symbol, date=date, flag=flag)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare lhb_stock_seat_detail failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    def get_lhb_active_broker(self, start_date: str, end_date: str | None = None) -> list[dict]:
        """Fetch active broker seats from ak.stock_lhb_hyyyb_em()."""
        lib = self._require_ak()
        try:
            df = self._call_ak_quietly(lib.stock_lhb_hyyyb_em, start_date=start_date, end_date=end_date or start_date)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare lhb_active_broker failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    def get_lhb_institution_detail_sina(self) -> list[dict]:
        """Fetch recent institution dragon-tiger detail from ak.stock_lhb_jgmx_sina()."""
        lib = self._require_ak()
        try:
            df = self._call_ak_quietly(lib.stock_lhb_jgmx_sina)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare lhb_institution_detail_sina failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")

    def get_lhb_institution_trace_sina(self, period: str = "5") -> list[dict]:
        """Fetch institution tracking stats from ak.stock_lhb_jgzz_sina().

        period: 5/10/30/60
        """
        lib = self._require_ak()
        try:
            df = self._call_ak_quietly(lib.stock_lhb_jgzz_sina, symbol=period)
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", f"AKShare lhb_institution_trace_sina failed: {exc}", retryable=True) from exc
        return df.to_dict(orient="records")
