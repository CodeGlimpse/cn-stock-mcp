from __future__ import annotations

from datetime import date

from cn_stock_mcp.app.models.macro import (
    DISCONTINUED_MACRO_FUNCTIONS,
    INDICATOR_REGISTRY,
    OVERVIEW_PRESETS,
    MacroDataFormat,
    MacroDataPoint,
    MacroEntry,
    MacroIndicatorResult,
    MacroOverviewItem,
)
from cn_stock_mcp.infra.config import get_settings
from cn_stock_mcp.providers.errors import ProviderError
from cn_stock_mcp.providers.nbs_cpi import fetch_cpi_releases
from cn_stock_mcp.app.services.provider_router import ProviderRouter
from cn_stock_mcp.providers.adapters.akshare_macro_adapters import (
    build_calendar_items,
    build_macro_summary_text,
    build_overview_item,
    format_b_period_key,
    normalize_macro_df,
)


class MacroIndicatorUseCase:
    def __init__(self) -> None:
        self.router = ProviderRouter()

    def execute(self, request) -> dict:
        indicator = request.indicator.strip().lower()
        region = request.region
        include = request.include
        history_n = request.history_n
        provider_preference = getattr(request, "provider", None)
        official_cpi = region == "cn" and indicator in {"cpi", "cpi_m"}
        settings = get_settings()
        automatic_nbs = provider_preference is None and settings.akshare_enabled and settings.nbs_cpi_enabled
        if provider_preference == "nbs" and (not official_cpi or "overview" in include):
            raise ProviderError("INVALID_ARGUMENT", "Provider nbs supports direct cn:cpi and cn:cpi_m only", retryable=False)

        if provider_preference == "nbs" and not settings.nbs_cpi_enabled:
            raise ProviderError("PROVIDER_DISABLED", "Provider nbs is disabled by configuration", retryable=False)

        # ── Overview mode ──────────────────────────────────
        if "overview" in include:
            return self._execute_overview(region, history_n, automatic_nbs)

        # ── Single indicator ────────────────────────────────
        key = (region, indicator)
        entry = INDICATOR_REGISTRY.get(key)
        if entry is None:
            available = sorted(f"{r}:{i}" for r, i in INDICATOR_REGISTRY)
            raise ValueError(
                f"Unknown indicator '{indicator}' for region '{region}'. "
                f"Available: {', '.join(available)}"
            )

        if official_cpi and (automatic_nbs or provider_preference == "nbs"):
            return self._execute_nbs_cpi(request, indicator, entry)

        self._ensure_source_available(entry)
        provider = self.router.get_provider("akshare")
        df = provider.get_macro_raw(entry.func)
        all_points = normalize_macro_df(df, entry)

        # Filter by date range if specified
        if request.start_date or request.end_date:
            if entry.format == MacroDataFormat.B:
                all_points = self._filter_format_b_by_date(
                    all_points, entry, request.start_date, request.end_date,
                )
            else:
                all_points = self._filter_by_date(all_points, request.start_date, request.end_date)

        result = MacroIndicatorResult(
            indicator=indicator,
            indicator_name=entry.name,
            region=region,
            unit=entry.unit,
            frequency=entry.freq,
        )

        # latest
        if "latest" in include and all_points:
            latest = self._find_latest(all_points, entry)
            result.latest = latest

        # history
        if "history" in include:
            history_points = all_points[-history_n:]
            result.history = history_points
            result.history_count = len(history_points)

        # calendar
        if "calendar" in include:
            result.calendar = build_calendar_items(all_points, indicator, entry.name, region)

        summary_history = result.history
        if entry.format == MacroDataFormat.B:
            summary_history = [
                point for point in summary_history if format_b_period_key(point.date, entry) is not None
            ]
            if all_points and all(format_b_period_key(point.date, entry) is None for point in all_points):
                result.summary = f"{entry.name}：有返回记录，但无法确认日期或最新值"
                return result.model_dump()
        result.summary = build_macro_summary_text(entry.name, entry.unit, result.latest, summary_history)
        return result.model_dump()

    @staticmethod
    def _nbs_point(release, indicator):
        return {
            **MacroDataPoint(
                date=release.published_at.date().isoformat(),
                actual=release.yoy if indicator == "cpi" else release.mom,
            ).model_dump(),
            "period": release.period,
            "published_at": release.published_at.isoformat(),
            "source_url": release.url,
        }

    def _execute_nbs_cpi(self, request, indicator, entry):
        releases, coverage = fetch_cpi_releases()
        points = [self._nbs_point(release, indicator) for release in releases]
        filtered = [
            point for point in points
            if (not request.start_date or point["date"] >= request.start_date)
            and (not request.end_date or point["date"] <= request.end_date)
        ]
        result = MacroIndicatorResult(
            indicator=indicator, indicator_name=entry.name, region="cn",
            unit=entry.unit, frequency=entry.freq, source="nbs",
        ).model_dump()
        if "latest" in request.include and filtered:
            result["latest"] = filtered[-1]
        if "history" in request.include:
            result["history"] = filtered[-request.history_n:]
            result["history_count"] = len(result["history"])
        result["coverage"] = coverage
        result["summary"] = (
            f"{entry.name}：国家统计局有限归档范围内核验 {len(filtered)} 条发布。"
            if filtered else f"{entry.name}：有限归档范围内未核验到符合日期条件的发布，不代表历史无数据。"
        )
        if "history" in request.include and coverage["unindexed_period_ranges"]:
            result["summary"] += "有限归档未索引部分相邻统计月份，不代表未发布。此次历史结果不保证连续。"
        return result

    def _execute_overview(self, region: str, history_n: int, allow_nbs: bool = False) -> dict:
        preset = OVERVIEW_PRESETS.get(region, [])
        if not preset:
            raise ValueError(f"No overview preset for region '{region}'")

        provider = None
        unavailable = {}
        overview_items: dict[str, MacroOverviewItem] = {}
        official_evidence = {}
        errors: list[str] = []

        for rgn, ind in preset:
            entry = INDICATOR_REGISTRY.get((rgn, ind))
            if not entry:
                continue
            try:
                if allow_nbs and (rgn, ind) == ("cn", "cpi"):
                    releases, coverage = fetch_cpi_releases()
                    point = self._nbs_point(releases[-1], ind)
                    overview_items[ind] = build_overview_item(MacroDataPoint(**point), ind, entry, rgn)
                    official_evidence[ind] = {"source": "nbs", **point, "coverage": coverage}
                    continue
                self._ensure_source_available(entry)
                if provider is None:
                    provider = self.router.get_provider("akshare")
                df = provider.get_macro_raw(entry.func)
                points = normalize_macro_df(df, entry)
                latest = self._find_latest(points, entry) if points else None
                overview_items[ind] = build_overview_item(latest, ind, entry, rgn) if latest else MacroOverviewItem(
                    indicator=ind, indicator_name=entry.name, unit=entry.unit, freq=entry.freq,
                )
            except ProviderError as exc:
                if exc.code == "PROVIDER_DISCONTINUED" or (allow_nbs and (rgn, ind) == ("cn", "cpi")):
                    unavailable[ind] = {
                        "error_code": exc.code,
                        "indicator_name": entry.name,
                        "message": str(exc),
                        "retryable": exc.retryable,
                    }
                errors.append(f"{entry.name}: {exc}")
            except Exception as exc:
                errors.append(f"{entry.name}: {exc}")

        summary = build_macro_summary_text("", "", None, [], overview_items=overview_items)

        result = MacroIndicatorResult(
            indicator="overview",
            indicator_name=f"{region} 宏观概览",
            region=region,
            overview=overview_items,
            summary=summary,
        )
        if errors:
            result.overview = {**result.overview, "_errors": errors}
        payload = result.model_dump()
        for ind, evidence in official_evidence.items():
            payload["overview"][ind].update(evidence)
        if official_evidence:
            payload["source"] = "mixed" if any(ind not in official_evidence for ind in overview_items) else "nbs"
        if unavailable:
            payload["unavailable"] = unavailable
        return payload

    @staticmethod
    def _ensure_source_available(entry: MacroEntry) -> None:
        if entry.func in DISCONTINUED_MACRO_FUNCTIONS:
            raise ProviderError(
                "PROVIDER_DISCONTINUED",
                f"{entry.name}: the legacy Jin10 feed was discontinued; no equivalent source is configured",
                retryable=False,
            )

    @staticmethod
    def _find_latest(points: list[MacroDataPoint], entry: MacroEntry) -> MacroDataPoint | None:
        for p in reversed(points):
            if p.actual is None:
                continue
            if entry.format == MacroDataFormat.B and format_b_period_key(p.date, entry) is None:
                continue
            return p
        # An unpublished observation may be visible in history/calendar,
        # but it is not the latest released reading.
        return None

    @staticmethod
    def _filter_format_b_by_date(
        points: list[MacroDataPoint], entry: MacroEntry, start: str | None, end: str | None,
    ) -> list[MacroDataPoint]:
        def bound(value: str | None) -> tuple[int, int, int] | None:
            if not value:
                return None
            day = date.fromisoformat(value)
            # Match source precision without assigning a day to a monthly row.
            return day.year, day.month, 0 if entry.b_date_col == "月份" else day.day

        lower, upper = bound(start), bound(end)
        result = []
        for point in points:
            key = format_b_period_key(point.date, entry)
            if key is not None and (lower is None or key >= lower) and (upper is None or key <= upper):
                result.append(point)
        return result

    @staticmethod
    def _filter_by_date(points: list[MacroDataPoint], start: str | None, end: str | None) -> list[MacroDataPoint]:
        filtered = points
        if start:
            filtered = [p for p in filtered if p.date >= start]
        if end:
            filtered = [p for p in filtered if p.date <= end]
        return filtered
