from __future__ import annotations

from datetime import date as dt_date
from typing import Callable

from cn_stock_mcp.app.services.error_mapper import serialize_exception
from cn_stock_mcp.app.services.fallback import run_with_fallback_meta
from cn_stock_mcp.app.services.market_session import as_shanghai_time
from cn_stock_mcp.app.services.provider_router import ProviderRouter
from cn_stock_mcp.app.services.symbol_resolver import SymbolResolver
from cn_stock_mcp.providers.errors import ProviderError


class EventCalendarUseCase:
    _SCHEDULE_DATES = {"ex_dividend_date", "record_date", "unlock_date"}

    def __init__(self, today_provider: Callable[[], dt_date] | None = None) -> None:
        self.router = ProviderRouter()
        self.resolver = SymbolResolver()
        self._today_provider = today_provider or (lambda: as_shanghai_time().date())

    @staticmethod
    def _priority_rank(event_type: str, event_priority: list[str]) -> int:
        try:
            return event_priority.index(event_type)
        except ValueError:
            return len(event_priority) + 99

    @staticmethod
    def _in_range(value: str | None, start_date: str | None, end_date: str | None) -> bool:
        if not value:
            return False
        try:
            d = dt_date.fromisoformat(value)
        except Exception:
            return False
        if start_date:
            if d < dt_date.fromisoformat(start_date):
                return False
        if end_date:
            if d > dt_date.fromisoformat(end_date):
                return False
        return True

    @staticmethod
    def _load_sections(provider, symbol: str, event_types: set[str]):
        names = {"dividend": ("dividends", "dividends"),
                 "unlock": ("unlocks", "unlocks"),
                 "profit": ("profits", "quarter_profits")}
        status = {}
        errors = []
        name = None
        events = {}
        for section in ("profile", *[key for key in names if key in event_types]):
            endpoint, field = names.get(section, ("profile", "profile"))
            try:
                detail = provider.get_profile(symbol, include=[endpoint])
                value = getattr(detail, field)
                if section == "profile":
                    name = value.name
                    status[section] = "ok" if name else "empty"
                else:
                    events[section] = value
                    status[section] = "ok" if value else "empty"
            except Exception as exc:
                status[section] = "error"
                errors.append({
                    "section": section,
                    "error_code": exc.code if isinstance(exc, ProviderError) else "INTERNAL_ERROR",
                    "message": "Event calendar section could not be loaded",
                    "retryable": isinstance(exc, ProviderError) and exc.retryable,
                    "provider": provider.name,
                })
        return name, events, status, errors

    def execute(self, request):
        event_types = set(getattr(request, "event_types", None) or ["dividend", "unlock", "profit"])
        next_event_only = bool(getattr(request, "next_event_only", False))
        event_priority = list(getattr(request, "event_priority", None) or ["unlock", "dividend", "profit"])
        today = self._today_provider()
        today_iso = today.isoformat()
        errors = []
        items = []
        per_symbol = []

        for raw_symbol in request.symbols:
            try:
                resolved = self.resolver.resolve(raw_symbol, "stock")
                selection = self.router.choose_provider(
                    tool_name="event_calendar",
                    symbol=resolved.symbol,
                    sec_type="stock",
                    preferred=getattr(request, "provider", None),
                )
                (name, events, sections, section_errors), fallback_meta = run_with_fallback_meta(
                    self.router,
                    selection,
                    lambda provider: self._load_sections(provider, resolved.symbol, event_types),
                )
                errors.extend({"symbol": raw_symbol, **error} for error in section_errors)
                schedule_sections = event_types & {"dividend", "unlock"}
                schedule_coverage = (
                    "not_requested" if not schedule_sections
                    else "incomplete" if any(sections[key] == "error" for key in schedule_sections)
                    else "complete"
                )

                symbol_events = []
                if "dividend" in event_types:
                    for d in events.get("dividend", []):
                        if next_event_only:
                            dates = (
                                (d.ex_dividend_date, "ex_dividend_date"),
                                (d.record_date, "record_date"),
                            )
                        else:
                            candidates = (
                                (d.ex_dividend_date, "ex_dividend_date"),
                                (d.record_date, "record_date"),
                                (d.announce_date, "announcement"),
                            )
                            # Choose the event's date before applying the
                            # caller's window: invalid is not out of range.
                            dates = tuple(pair for pair in candidates if self._in_range(pair[0], None, None))[:1]
                        for date_val, date_kind in dates:
                            if self._in_range(date_val, request.start_date, request.end_date):
                                symbol_events.append(
                                    {
                                        "symbol": resolved.symbol,
                                        "name": name,
                                        "event_type": "dividend",
                                        "event_date": date_val,
                                        "event_date_kind": date_kind,
                                        "announce_date": d.announce_date,
                                        "record_date": d.record_date,
                                        "progress": d.progress,
                                        "payload": d.model_dump(),
                                    }
                                )

                if "unlock" in event_types:
                    for u in events.get("unlock", []):
                        if self._in_range(u.unlock_date, request.start_date, request.end_date):
                            symbol_events.append(
                                {
                                    "symbol": resolved.symbol,
                                    "name": name,
                                    "event_type": "unlock",
                                    "event_date": u.unlock_date,
                                    "event_date_kind": "unlock_date",
                                    "announce_date": u.announce_date,
                                    "record_date": None,
                                    "progress": None,
                                    "payload": u.model_dump(),
                                }
                            )

                if "profit" in event_types:
                    for p in events.get("profit", []):
                        if self._in_range(p.period, request.start_date, request.end_date):
                            symbol_events.append(
                                {
                                    "symbol": resolved.symbol,
                                    "name": name,
                                    "event_type": "profit",
                                    "event_date": p.period,
                                    "event_date_kind": "report_period",
                                    "announce_date": None,
                                    "record_date": None,
                                    "progress": None,
                                    "payload": p.model_dump(),
                                }
                            )

                symbol_events.sort(key=lambda x: x.get("event_date") or "")
                if next_event_only:
                    future_events = [
                        e for e in symbol_events
                        if e["event_date_kind"] in self._SCHEDULE_DATES
                        and dt_date.fromisoformat(e["event_date"]) >= today
                    ]
                    if future_events:
                        nearest_date = min(dt_date.fromisoformat(e["event_date"]) for e in future_events)
                        nearest_same_day = [e for e in future_events if dt_date.fromisoformat(e["event_date"]) == nearest_date]
                        nearest_same_day.sort(key=lambda e: self._priority_rank(e.get("event_type") or "", event_priority))
                        symbol_events = nearest_same_day[:1]
                    else:
                        symbol_events = []
                items.extend(symbol_events)
                per_symbol.append(
                    {
                        "symbol": raw_symbol,
                        "resolved_symbol": resolved.symbol,
                        "selected_primary": fallback_meta.selected_primary,
                        "selected_fallback": fallback_meta.selected_fallback,
                        "attempted": fallback_meta.attempted,
                        "final_provider": fallback_meta.final_provider,
                        "used_fallback": fallback_meta.used_fallback,
                        "provider_used": fallback_meta.final_provider or selection.primary,
                        "sections": sections,
                        "schedule_coverage": schedule_coverage,
                    }
                )
            except Exception as exc:
                errors.append({"symbol": raw_symbol, **serialize_exception(exc)})
                per_symbol.append(
                    {
                        "symbol": raw_symbol,
                        "resolved_symbol": None,
                        "selected_primary": None,
                        "selected_fallback": None,
                        "attempted": [],
                        "final_provider": None,
                        "used_fallback": False,
                        "provider_used": None,
                        "sections": {},
                        "schedule_coverage": "incomplete" if event_types & {"dividend", "unlock"} else "not_requested",
                    }
                )

        items.sort(key=lambda x: (x.get("event_date") or "", x.get("symbol") or ""))

        return {
            "items": items,
            "count": len(items),
            "partial_failure": len(errors) > 0,
            "errors": errors,
            "meta": {
                "per_symbol": per_symbol,
                "event_types": sorted(event_types),
                "start_date": request.start_date,
                "end_date": request.end_date,
                "provider_used": sorted({m.get("provider_used") for m in per_symbol if m.get("provider_used")}),
                "next_event_only": next_event_only,
                "event_priority": event_priority,
                "as_of_date": today_iso,
            },
        }
