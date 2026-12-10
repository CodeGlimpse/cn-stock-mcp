from __future__ import annotations

import time
from collections import defaultdict, deque
from collections.abc import Mapping
from concurrent.futures import Future, ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from datetime import datetime, timezone
from math import isfinite
from threading import Lock
from typing import Any

from pydantic import BaseModel

from cn_stock_mcp.app.services.error_mapper import serialize_exception
from cn_stock_mcp.app.services.data_freshness import (
    VALUATION_SOURCE_QUOTE_SCOPE,
    build_data_freshness,
    build_quote_freshness,
)
from cn_stock_mcp.app.services.symbol_resolver import SymbolResolver
from cn_stock_mcp.app.usecases.stock_financial import StockFinancialUseCase
from cn_stock_mcp.app.usecases.stock_history import StockHistoryUseCase
from cn_stock_mcp.app.usecases.stock_profile import StockProfileUseCase
from cn_stock_mcp.app.usecases.stock_quote import StockQuoteUseCase
from cn_stock_mcp.providers.errors import ProviderError
from cn_stock_mcp.server.schemas import (
    StockFinancialRequest,
    StockHistoryRequest,
    StockProfileRequest,
    StockQuoteRequest,
)


class _SectionProgress:
    """A worker publishes only fully evaluated groups before the deadline."""

    def __init__(self, deadline: float) -> None:
        self.deadline = deadline
        self.lock = Lock()
        self.sections: dict[str, Any] = {}
        self.errors: list[dict[str, Any]] = []
        self.finished: set[str] = set()

    def publish(self, finished: set[str], sections: dict, errors: list[dict]) -> None:
        with self.lock:
            if time.monotonic() < self.deadline:
                self.sections = dict(sections)
                self.errors = list(errors)
                self.finished.update(finished)

    def snapshot(self) -> tuple[dict, list[dict], set[str]]:
        with self.lock:
            return dict(self.sections), list(self.errors), set(self.finished)


class StockSnapshotUseCase:
    """Bounded composition of existing stock data use cases."""

    MAX_SYMBOLS = 5
    MAX_WORKERS = 3

    def __init__(self) -> None:
        self.resolver = SymbolResolver()
        self.quote = StockQuoteUseCase()
        self.history = StockHistoryUseCase()
        self.financial = StockFinancialUseCase()
        self.profile = StockProfileUseCase()

    @staticmethod
    def _to_dict(value: Any) -> Any:
        if isinstance(value, BaseModel):
            return value.model_dump(mode="python")
        if isinstance(value, dict):
            return {key: StockSnapshotUseCase._to_dict(child) for key, child in value.items()}
        if isinstance(value, list):
            return [StockSnapshotUseCase._to_dict(child) for child in value]
        return value

    @staticmethod
    def _error(symbol: str, section: str, exc: Exception | dict[str, Any]) -> dict[str, Any]:
        detail = serialize_exception(exc) if isinstance(exc, Exception) else dict(exc)
        return {"symbol": symbol, "section": section, **detail}

    @staticmethod
    def _timeout_error(symbol: str, section: str) -> dict[str, Any]:
        return {
            "symbol": symbol,
            "section": section,
            "error_code": "PROVIDER_TIMEOUT",
            "message": "stock_snapshot total timeout budget was exceeded",
            "retryable": True,
        }

    @staticmethod
    def _quote_provenance(raw_symbol: str, quote: dict[str, Any], meta: Mapping[str, Any]) -> dict[str, Any]:
        """Keep provenance from the matching row instead of the batch-wide route."""
        row = next(
            (entry for entry in (meta.get("per_symbol") or [])
             if isinstance(entry, Mapping) and entry.get("symbol") == raw_symbol),
            {},
        )
        return {
            "source": quote.get("source"),
            "provider_used": row.get("provider_used"),
            "selected_primary": row.get("selected_primary"),
            "cache_hit": row.get("cache_hit"),
            "used_fallback": row.get("used_fallback"),
            "missing_fields": list(row.get("missing_fields") or []),
        }

    def _profile_sections(self, include: set[str]) -> set[str]:
        sections = set()
        if "valuation" in include:
            sections.add("valuation")
        if "events" in include:
            sections.add("events")
        if "risk" in include:
            sections.add("risk")
        return sections

    @staticmethod
    def _profile_section_errors(
        raw_symbol: str, profile: dict[str, Any], requested_sections: set[str],
    ) -> list[dict[str, Any]]:
        affected_sections = {
            "dividends": ("events",),
            "unlocks": ("events", "risk"),
            "profits": ("events",),
            "valuation": ("valuation",),
        }
        failures = []
        for error in profile.get("errors") or []:
            if not isinstance(error, Mapping) or not isinstance(upstream := error.get("section"), str):
                continue
            # The company profile itself is not rendered in this snapshot.
            # Only promote failures of inputs the caller actually receives.
            for section in affected_sections.get(upstream, ()):
                if section in requested_sections:
                    failures.append({
                        "symbol": raw_symbol,
                        "section": section,
                        "profile_section": upstream,
                        "error_code": error.get("error_code") or "PARTIAL_RESULT",
                        "message": "A stock-profile input for this snapshot section could not be loaded",
                        "retryable": error.get("retryable") is True,
                        "provider": error.get("provider"),
                    })
        return failures

    @staticmethod
    def _event_coverage(item: Mapping[str, Any]) -> dict[str, Any]:
        events = item["events"]
        failed = {
            error.get("profile_section") for error in item["errors"]
            if error["section"] == "events"
        }
        inputs = {}
        for field, upstream in (
            ("dividends", "dividends"), ("unlocks", "unlocks"), ("quarter_profits", "profits"),
        ):
            if events is None or upstream in failed:
                inputs[field] = "unavailable"
            else:
                inputs[field] = "reported" if events[field] else "confirmed_empty"

        # Arrays for failed profile inputs are compatibility placeholders.
        completed = sum(state != "unavailable" for state in inputs.values())
        status = "complete" if completed == len(inputs) else "partial" if completed else "unavailable"
        return {"present": bool(completed), "status": status, "inputs": inputs}

    @staticmethod
    def _has_financial_metrics(row: Any) -> bool:
        # Normalized financial rows have numeric metrics and string metadata
        # (symbol, report period, quarter name, source).
        return isinstance(row, Mapping) and any(
            type(value) in (int, float) and isfinite(value) for value in row.values()
        )

    def _load_symbol_sections(
        self, raw_symbol: str, resolved_symbol: str, request, include: set[str], progress: _SectionProgress,
    ) -> None:
        sections: dict[str, Any] = {}
        errors: list[dict[str, Any]] = []

        if "history" in include and time.monotonic() < progress.deadline:
            try:
                history = self.history.execute(
                    StockHistoryRequest(
                        symbol=resolved_symbol,
                        interval=request.history_interval,
                        sec_type=request.sec_type,
                        limit=request.history_limit,
                        adjust=request.adjust,
                        provider=request.provider,
                    )
                )
                sections["history"] = {
                    "interval": history.get("interval"),
                    "items": self._to_dict(history.get("items", [])),
                    "count": history.get("count", 0),
                    "source": history.get("source"),
                    "meta": history.get("meta", {}),
                }
            except Exception as exc:
                errors.append(self._error(raw_symbol, "history", exc))
            progress.publish({"history"}, sections, errors)

        if "financial" in include and time.monotonic() < progress.deadline:
            try:
                financial = self.financial.execute(
                    StockFinancialRequest(
                        symbol=resolved_symbol,
                        include=["snapshot", "history"],
                        history_n=4,
                    )
                )
                snapshot = self._to_dict(financial.get("snapshot"))
                history = self._to_dict(financial.get("history", []))
                sections["financial"] = {
                    "snapshot": snapshot,
                    "history": history,
                    "summary": financial.get("summary"),
                    "source": financial.get("source"),
                }
                if not self._has_financial_metrics(snapshot) and not any(
                    self._has_financial_metrics(row) for row in history
                ):
                    error = {
                        "symbol": raw_symbol,
                        "section": "financial",
                        "error_code": "EMPTY_RESULT",
                        "message": "No usable numeric financial metrics were returned",
                        "retryable": False,
                        "provider": financial.get("source"),
                    }
                    if isinstance(snapshot, Mapping) and snapshot.get("report_date"):
                        # A reported period is diagnostic, not evidence of the
                        # freshness of a financial metric or a publication date.
                        error["reported_period"] = snapshot["report_date"]
                    errors.append(error)
            except Exception as exc:
                errors.append(self._error(raw_symbol, "financial", exc))
            progress.publish({"financial"}, sections, errors)

        profile_sections = self._profile_sections(include)
        if profile_sections and time.monotonic() < progress.deadline:
            # Snapshot never renders the company introduction. Do not
            # spend its quota or deadline budget on that independent lookup.
            profile_include: list[str] = []
            if "valuation" in profile_sections:
                profile_include.append("valuation")
            if "events" in profile_sections:
                profile_include.extend(["dividends", "unlocks", "profits"])
            elif "risk" in profile_sections:
                profile_include.append("unlocks")
            try:
                profile = self.profile.execute(
                    StockProfileRequest(
                        symbol=resolved_symbol,
                        include=list(dict.fromkeys(profile_include)),
                        provider="zhitu",
                    )
                )
                errors.extend(self._profile_section_errors(raw_symbol, profile, profile_sections))
                if "valuation" in profile_sections:
                    sections["valuation"] = profile.get("valuation")
                if "events" in profile_sections:
                    sections["events"] = {
                        "dividends": profile.get("dividends", []),
                        "unlocks": profile.get("unlocks", []),
                        "quarter_profits": profile.get("quarter_profits", []),
                    }
                if "risk" in profile_sections:
                    unlock_risk = profile.get("unlock_risk")
                    risk_tags = []
                    if unlock_risk is None:
                        profile_sections_status = (profile.get("meta") or {}).get("sections") or {}
                        if profile_sections_status.get("unlocks") == "ok" and profile.get("unlocks") == []:
                            # Only a completed empty listing is positive evidence about this source.
                            risk_tags.append("unlock_listing_confirmed_empty")
                        else:
                            risk_tags.append("risk_data_unavailable")
                    else:
                        has_future_unlock = unlock_risk.get("has_future_unlock")
                        if has_future_unlock is True:
                            risk_tags.append("future_unlock")
                        if has_future_unlock is None or unlock_risk.get("unknown_unlock_date_count"):
                            risk_tags.append("unlock_schedule_uncertain")
                    sections["risk"] = {
                        "unlock_risk": unlock_risk,
                        "risk_tags": risk_tags,
                    }
            except Exception as exc:
                for section in sorted(profile_sections):
                    errors.append(self._error(raw_symbol, section, exc))

            progress.publish(profile_sections, sections, errors)

    def _load_quote_result(self, request: StockQuoteRequest) -> tuple[dict, float]:
        result = self.quote.execute(request)
        return result, time.monotonic()

    def execute(self, request) -> dict[str, Any]:
        started_at = time.perf_counter()
        include = set(request.include)
        deadline = time.monotonic() + request.max_total_timeout_seconds
        items = [
            {
                "symbol": raw_symbol,
                "resolved_symbol": None,
                "quote": None,
                "history": None,
                "financial": None,
                "valuation": None,
                "events": None,
                "risk": None,
                "errors": [],
            }
            for raw_symbol in request.symbols
        ]
        top_errors: list[dict[str, Any]] = []
        quote_provenance: dict[str, dict[str, Any]] = {}
        resolved_items: list[tuple[int, str, str]] = []

        for index, raw_symbol in enumerate(request.symbols):
            try:
                resolved = self.resolver.resolve(raw_symbol, None)
                if resolved.sec_type != request.sec_type:
                    # Some stock-only suppliers accept bare codes and could
                    # return another security's corporate records.
                    raise ProviderError(
                        "INVALID_ARGUMENT", "stock_snapshot requires a stock symbol", retryable=False,
                    )
                items[index]["resolved_symbol"] = resolved.symbol
                resolved_items.append((index, raw_symbol, resolved.symbol))
            except Exception as exc:
                error = self._error(raw_symbol, "resolve", exc)
                items[index]["errors"].append(error)
                top_errors.append(error)

        quote_requested = "quote" in include and bool(resolved_items)
        other_sections = include - {"quote"}
        task_count = int(quote_requested) + (len(resolved_items) if other_sections else 0)
        executor = ThreadPoolExecutor(
            max_workers=min(self.MAX_WORKERS, max(1, task_count)),
            thread_name_prefix="stock-snapshot",
        )
        timed_out = False
        try:
            quote_future: Future | None = None
            if quote_requested and time.monotonic() < deadline:
                quote_future = executor.submit(
                    self._load_quote_result,
                    StockQuoteRequest(
                        symbols=[raw for _, raw, _ in resolved_items],
                        sec_type=request.sec_type,
                        provider=request.provider,
                    ),
                )
            elif quote_requested:
                timed_out = True
                for index, raw_symbol, _ in resolved_items:
                    error = self._timeout_error(raw_symbol, "quote")
                    items[index]["errors"].append(error)
                    top_errors.append(error)

            # Admit independent work before waiting on the quote. A completed
            # section can still be collected after a slow quote reaches deadline.
            section_futures: list[tuple[int, Future, _SectionProgress]] = []
            section_items = resolved_items if other_sections else []
            for index, raw_symbol, resolved_symbol in section_items:
                if time.monotonic() >= deadline:
                    timed_out = True
                    error = self._timeout_error(raw_symbol, "snapshot")
                    items[index]["errors"].append(error)
                    top_errors.append(error)
                    continue
                progress = _SectionProgress(deadline)
                section_futures.append(
                    (
                        index,
                        executor.submit(
                            self._load_symbol_sections,
                            raw_symbol,
                            resolved_symbol,
                            request,
                            other_sections,
                            progress,
                        ),
                        progress,
                    )
                )

            if quote_future is not None:
                try:
                    quote_result, finished_at = quote_future.result(timeout=max(0, deadline - time.monotonic()))
                    # A ready future can be returned even when timeout=0.
                    # Use the worker's completion, not the collector's clock.
                    if finished_at >= deadline:
                        raise FuturesTimeoutError
                    quotes_by_symbol: dict[str, deque[dict[str, Any]]] = defaultdict(deque)
                    for item in quote_result.get("items", []):
                        quote = self._to_dict(item)
                        if isinstance(quote, dict) and isinstance(symbol := quote.get("symbol"), str):
                            quotes_by_symbol[symbol.upper()].append(quote)
                    quote_meta = quote_result.get("meta") or {}
                    quote_errors = {
                        error.get("symbol"): error
                        for error in quote_result.get("errors", [])
                        if isinstance(error, dict)
                    }
                    for index, raw_symbol, resolved_symbol in resolved_items:
                        # Quote errors are keyed by the original request. Do not
                        # overwrite a failed alias with another alias's result.
                        candidates = quotes_by_symbol.get(resolved_symbol.upper())
                        quote = candidates.popleft() if candidates and raw_symbol not in quote_errors else None
                        if quote is not None:
                            items[index]["quote"] = quote
                            quote_provenance[raw_symbol] = self._quote_provenance(raw_symbol, quote, quote_meta)
                        else:
                            error = quote_errors.get(raw_symbol) or {
                                "symbol": raw_symbol,
                                "section": "quote",
                                "error_code": "PARTIAL_RESULT",
                                "message": "quote was not returned for the requested symbol",
                                "retryable": True,
                            }
                            error = {**error, "section": "quote"}
                            items[index]["errors"].append(error)
                            top_errors.append(error)
                except FuturesTimeoutError:
                    timed_out = True
                    quote_future.cancel()
                    for index, raw_symbol, _ in resolved_items:
                        error = self._timeout_error(raw_symbol, "quote")
                        items[index]["errors"].append(error)
                        top_errors.append(error)

            for index, future, progress in section_futures:
                raw_symbol = items[index]["symbol"]
                try:
                    future.result(timeout=max(0, deadline - time.monotonic()))
                except FuturesTimeoutError:
                    future.cancel()

                sections, errors, finished = progress.snapshot()
                for section, value in sections.items():
                    items[index][section] = value
                items[index]["errors"].extend(errors)
                top_errors.extend(errors)
                if pending := other_sections - finished:
                    timed_out = True
                    error = {**self._timeout_error(raw_symbol, "snapshot"), "pending_sections": sorted(pending)}
                    items[index]["errors"].append(error)
                    top_errors.append(error)
        finally:
            executor.shutdown(wait=False, cancel_futures=True)

        missing_fields = []
        observed_at = datetime.now(timezone.utc)
        # Align counts to the request, including unavailable quotes, and never
        # let the timestamps of history, financials or events serve as quote evidence.
        quote_freshness = None
        if "quote" in include:
            quote_freshness = build_quote_freshness({"items": [
                {"symbol": item["symbol"], "timestamp": (item["quote"] or {}).get("timestamp"),
                 "present": item["quote"] is not None}
                for item in items
            ]}, observed_at, max_quote_age_seconds=request.max_quote_age_seconds)
            missing_fields.extend(
                f"{symbol}.quote.{field}"
                for symbol, evidence in quote_provenance.items()
                for field in evidence["missing_fields"]
            )
        section_freshness: dict[str, dict[str, dict[str, Any]]] = {}
        section_coverage: dict[str, dict[str, Any]] = {}
        for index, item in enumerate(items):
            symbol_key = str(item["symbol"])
            section_freshness[symbol_key] = {}
            section_coverage[symbol_key] = {}
            unavailable_financial = any(
                error["section"] == "financial" and error["error_code"] == "EMPTY_RESULT"
                for error in item["errors"]
            )
            for section in include:
                if section == "events":
                    coverage = self._event_coverage(item)
                elif section == "risk":
                    risk = item["risk"] or {}
                    status = "unavailable"
                    if risk.get("unlock_risk") is not None:
                        status = "reported"
                    elif "unlock_listing_confirmed_empty" in (risk.get("risk_tags") or []):
                        status = "confirmed_empty"
                    coverage = {"present": status != "unavailable", "status": status}
                else:
                    coverage = {"present": item.get(section) is not None and not (
                        section == "financial" and unavailable_financial
                    )}
                section_coverage[symbol_key][section] = coverage
                if not coverage["present"]:
                    missing_fields.append(f"{item['symbol']}.{section}")
                if section == "quote" and quote_freshness is not None:
                    section_freshness[symbol_key][section] = {
                        key: value for key, value in quote_freshness["per_item"][index].items() if key != "symbol"
                    }
                elif (
                    section == "valuation" and coverage["present"]
                    and isinstance(valuation := item["valuation"], Mapping)
                    and isinstance(quote_clock := valuation.get("source_quote_timestamp"), str)
                    and quote_clock.strip()
                ):
                    from_quote = build_quote_freshness(
                        {"items": [{"timestamp": quote_clock}]},
                        observed_at, max_quote_age_seconds=request.max_quote_age_seconds,
                    )
                    section_freshness[symbol_key][section] = {
                        **{key: from_quote[key] for key in (
                            "observed_at", "as_of", "basis", "status", "age_seconds", "warnings",
                            "max_quote_age_seconds",
                        )},
                        "scope": VALUATION_SOURCE_QUOTE_SCOPE,
                        "state": from_quote["per_item"][0]["state"],
                        "present": True,
                    }
                else:
                    section_freshness[symbol_key][section] = build_data_freshness(
                        item.get(section) if coverage["present"] else None, observed_at,
                    )

        quote_evidence = {
            "quote_freshness": quote_freshness,
            "quote_provenance": quote_provenance,
            "used_fallback": any(evidence["used_fallback"] for evidence in quote_provenance.values()),
            "cache_hit": any(evidence["cache_hit"] for evidence in quote_provenance.values()),
        } if quote_freshness is not None else {}
        successful_items = sum(1 for item in items if not item["errors"])
        return {
            "symbols": request.symbols,
            "items": items,
            "count": len(items),
            "reviewed_count": successful_items,
            "partial_failure": bool(top_errors),
            "errors": top_errors,
            "meta": {
                "requested_sections": sorted(include),
                "history_interval": request.history_interval,
                "history_limit": request.history_limit,
                "max_total_timeout_seconds": request.max_total_timeout_seconds,
                "timed_out": timed_out,
                "missing_fields": missing_fields,
                "section_freshness": section_freshness,
                "section_coverage": section_coverage,
                **quote_evidence,
                "latency_ms": int((time.perf_counter() - started_at) * 1000),
                # Python cannot force-stop a synchronous third-party call
                # that is already running in a worker thread.  Make this
                # explicit so a timed-out response is not mistaken for proof
                # that every upstream request has stopped.
                "cancellation": "best_effort",
                "background_requests_may_continue": timed_out,
                "transaction_support": False,
            },
        }
