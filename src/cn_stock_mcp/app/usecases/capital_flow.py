from __future__ import annotations

import json
import time
from datetime import date

from cn_stock_mcp.app.services.cache_service import CacheService
from cn_stock_mcp.app.services.provider_router import ProviderRouter
from cn_stock_mcp.app.models.capital_flow import CapitalFlowRecord, MarketFundFlowSummary, SectorFundFlowItem
from cn_stock_mcp.infra.config import get_settings
from cn_stock_mcp.providers.adapters.akshare_capital_flow_adapters import (
    classify_main_net_flow, observed_flow_amount, reconcile_capital_flow_day_fields, summarize_market_fund_flow_day,
)
from cn_stock_mcp.providers.errors import ProviderError


class CapitalFlowUseCase:
    _shared_cache: CacheService | None = None

    def __init__(self) -> None:
        self.router = ProviderRouter()
        settings = get_settings()
        self.cache_ttl_seconds = max(int(settings.cache_ttl_capital_flow_seconds or 300), 10)
        self.stale_max_age_seconds = max(int(settings.capital_flow_stale_max_age_seconds or 86400), self.cache_ttl_seconds)
        if CapitalFlowUseCase._shared_cache is None:
            CapitalFlowUseCase._shared_cache = CacheService(
                maxsize=512,
                ttl=self.stale_max_age_seconds,
            )
        self.cache = CapitalFlowUseCase._shared_cache

    def _cache_key(self, request) -> str:
        values = {
            "flow_type": request.flow_type,
            "symbol": getattr(request, "symbol", None),
            "start_date": getattr(request, "start_date", None),
            "end_date": getattr(request, "end_date", None),
            "limit": getattr(request, "limit", 60),
            "sort_by": getattr(request, "sort_by", "net_amount"),
            "descending": getattr(request, "descending", True),
            "top_n": getattr(request, "top_n", None),
        }
        return f"capital_flow:{json.dumps(values, ensure_ascii=False, sort_keys=True)}"

    @staticmethod
    def _with_cache_meta(payload: dict, age_seconds: int, stale: bool) -> dict:
        result = {**payload}
        meta = dict(payload.get("meta") or {})
        meta.update(
            {
                "provider_used": "cache",
                "cache_hit": True,
                "stale": stale,
                "stale_age_seconds": age_seconds if stale else None,
            }
        )
        result["meta"] = meta
        return result

    def _select_dated_records(
        self,
        records: list[CapitalFlowRecord],
        start_date: str | None,
        end_date: str | None,
        limit: int | None,
    ) -> tuple[list[CapitalFlowRecord], int]:
        start = date.fromisoformat(start_date) if start_date else None
        end = date.fromisoformat(end_date) if end_date else None
        dated: list[tuple[date, CapitalFlowRecord]] = []
        undated = 0
        for record in records:
            try:
                day = date.fromisoformat(record.date)
            except ValueError:
                undated += 1
                continue
            if day.isoformat() != record.date:
                undated += 1
                continue
            if (start is None or start <= day) and (end is None or day <= end):
                dated.append((day, record))
        # Rank verified dates first, even for a limit=1 unbounded query.
        # The stable sort does not change the source order of same-day rows.
        dated.sort(key=lambda pair: pair[0])
        selected = dated[-limit:] if limit else dated
        return [record for _, record in selected], undated

    def _sort_sector_items(
        self,
        items: list[SectorFundFlowItem],
        sort_by: str,
        descending: bool,
        top_n: int | None,
    ) -> list[SectorFundFlowItem]:
        sort_fields = {
            "net_amount", "inflow", "outflow", "sector_change_percent", "company_count",
        }
        sort_field = sort_by if sort_by in sort_fields else "net_amount"
        observed: list[tuple[SectorFundFlowItem, float]] = []
        unknown: list[SectorFundFlowItem] = []
        for item in items:
            amount = observed_flow_amount(getattr(item, sort_field))
            if amount is None:
                unknown.append(item)
            else:
                observed.append((item, amount))
        # Zero is a recorded value; missing values always follow recorded
        # values, regardless of the direction requested by the caller.
        observed.sort(key=lambda pair: pair[1], reverse=descending)
        items_sorted = [item for item, _ in observed] + unknown
        if top_n:
            items_sorted = items_sorted[:top_n]
        return items_sorted

    def _build_sector_summary(
        self, items: list[SectorFundFlowItem], *, amount_unit_verified: bool = True,
    ) -> str:
        if not items:
            return "无板块资金流向数据"
        observed = [
            (item.sector_name, amount)
            for item in items
            if (amount := observed_flow_amount(item.net_amount)) is not None
        ]
        # The displayed rows may be sorted or limited by another metric.
        # Rank net flows only within those rows, independently of their order.
        inflows = sorted((pair for pair in observed if pair[1] > 0), key=lambda pair: pair[1], reverse=True)
        outflows = sorted((pair for pair in observed if pair[1] < 0), key=lambda pair: pair[1])

        def display(name: str, amount: float) -> str:
            if amount_unit_verified:
                return f"{name}({amount:.1f}亿)"
            return name

        parts = []
        if inflows:
            top3 = ", ".join(display(*pair) for pair in inflows[:3])
            parts.append(f"主力净流入前三: {top3}")
        if outflows:
            bot3 = ", ".join(display(*pair) for pair in outflows[:3])
            parts.append(f"主力净流出前三: {bot3}")
        if not observed:
            parts.append("主力净额不可用，无法判断流向")
        elif not parts:
            parts.append("已披露的主力净额均为零")
        if observed and len(observed) < len(items):
            parts.append(f"{len(items) - len(observed)} 条主力净额不可用")
        summary = "返回样本：" + "；".join(parts)
        if not amount_unit_verified:
            summary += "；备用数据源金额单位未核实，摘要不显示金额"
        return summary

    def _build_flow_summary_text(
        self,
        flow_type: str,
        symbol: str | None,
        records: list[CapitalFlowRecord] | None,
        summary: MarketFundFlowSummary | None,
        sector_items: list[SectorFundFlowItem] | None,
        *,
        sector_amount_unit_verified: bool = True,
        undated_history_rows: int = 0,
        market_conflicts: tuple[str, ...] = (),
        individual_net_values: dict[str, float | None] | None = None,
        individual_conflicts: tuple[str, ...] = (),
    ) -> str:
        def amount_text(value: float | None) -> str:
            amount = observed_flow_amount(value)
            return f"{amount / 1e8:.2f}亿" if amount is not None else "N/A"

        def main_flow_text(value: float | None) -> str:
            direction = classify_main_net_flow(value)
            if direction == "inflow":
                return f"净流入{amount_text(value)}"
            if direction == "outflow":
                return f"净流出{amount_text(abs(value))}"
            return "净额为零" if direction == "neutral" else "方向未知（主力净额不可用）"

        def ratio_text(value: float | None) -> str:
            observed = observed_flow_amount(value)
            return f"{observed:.2f}%" if observed is not None else "N/A"

        def conflicts_text(conflicts: tuple[str, ...]) -> str:
            if not conflicts:
                return ""
            labels = {
                "main_net_inflow": "主力净额",
                "main_net_inflow_pct": "主力净额占比",
                "super_large_net_inflow": "超大单净额",
                "large_net_inflow": "大单净额",
                "medium_net_inflow": "中单净额",
                "small_net_inflow": "小单净额",
            }
            return "；同日记录冲突，未采用：" + "、".join(labels[field] for field in conflicts)

        if flow_type == "market":
            if not summary or not records:
                if undated_history_rows:
                    return "未找到符合查询条件且日期可确认的大盘资金流记录，无法判断流向"
                return "大盘资金流向数据暂无"
            text = (
                f"大盘 {records[-1].date} 主力资金{main_flow_text(summary.total_main_net_inflow)}"
                f"（占比{ratio_text(summary.avg_main_net_inflow_pct)}），"
                f"超大单{amount_text(summary.total_super_large_net_inflow)}，"
                f"大单{amount_text(summary.total_large_net_inflow)}"
            )
            return text + conflicts_text(market_conflicts)

        if flow_type in ("industry", "concept"):
            if not sector_items:
                return f"{'行业' if flow_type == 'industry' else '概念'}板块资金流向数据暂无"
            return self._build_sector_summary(sector_items, amount_unit_verified=sector_amount_unit_verified)

        if flow_type == "individual":
            if not records:
                if undated_history_rows:
                    return f"未找到符合查询条件且日期可确认的{symbol or '个股'}资金流记录，无法判断流向"
                return f"{symbol or '个股'}资金流向数据暂无"
            values = individual_net_values or {}
            return (
                f"{symbol or '个股'} {records[-1].date} 主力资金{main_flow_text(values.get('main_net_inflow'))}"
                f"（占比{ratio_text(values.get('main_net_inflow_pct'))}），"
                f"超大单{amount_text(values.get('super_large_net_inflow'))}"
                + conflicts_text(individual_conflicts)
            )

        return "资金流向数据暂无"

    def execute(self, request) -> dict:
        cache_key = self._cache_key(request)
        cache_entry = self.cache.get(cache_key)
        now = time.time()
        if isinstance(cache_entry, dict) and isinstance(cache_entry.get("payload"), dict):
            age_seconds = max(0, int(now - float(cache_entry.get("stored_at", now))))
            if age_seconds <= self.cache_ttl_seconds:
                return self._with_cache_meta(cache_entry["payload"], age_seconds, stale=False)

        flow_type = request.flow_type
        symbol = getattr(request, "symbol", None)
        start_date = getattr(request, "start_date", None)
        end_date = getattr(request, "end_date", None)
        limit = getattr(request, "limit", 60)
        sort_by = getattr(request, "sort_by", "net_amount")
        descending = getattr(request, "descending", True)
        top_n = getattr(request, "top_n", None)

        try:
            provider = self.router.get_provider("akshare")
        except ProviderError:
            raise

        records: list[CapitalFlowRecord] | None = None
        undated_history_rows = 0
        summary: MarketFundFlowSummary | None = None
        market_conflicts: tuple[str, ...] = ()
        individual_net_values: dict[str, float | None] = {}
        individual_conflicts: tuple[str, ...] = ()
        sector_items: list[SectorFundFlowItem] | None = None

        started_at = time.perf_counter()
        try:
            if flow_type == "market":
                # Neither an implicit nor an explicit date window may trust
                # the provider's arrival order to pick the latest records.
                history, _ = provider.get_market_capital_flow(limit=None)
                records, undated_history_rows = self._select_dated_records(history, start_date, end_date, limit)
                if records:
                    summary, market_conflicts = summarize_market_fund_flow_day(history, records[-1].date)
                else:
                    summary = MarketFundFlowSummary()

            elif flow_type == "individual":
                if not symbol:
                    raise ValueError("symbol is required when flow_type=individual")
                history = provider.get_individual_capital_flow(symbol=symbol, limit=None)
                records, undated_history_rows = self._select_dated_records(history, start_date, end_date, limit)
                if records:
                    # The latest selected day is already verified and in range.
                    # Keep all its peers as evidence even when the row limit hides them.
                    individual_net_values, individual_conflicts = reconcile_capital_flow_day_fields(
                        history, records[-1].date, ("main_net_inflow", "main_net_inflow_pct", "super_large_net_inflow"),
                    )

            elif flow_type in ("industry", "concept"):
                sector_items = provider.get_sector_capital_flow(flow_type=flow_type)
                sector_items = self._sort_sector_items(sector_items, sort_by, descending, top_n)

            else:
                raise ValueError(f"Unsupported flow_type: {flow_type}")
        except ProviderError as exc:
            if not exc.retryable or not getattr(request, "allow_stale", False):
                raise
            if isinstance(cache_entry, dict) and isinstance(cache_entry.get("payload"), dict):
                age_seconds = max(0, int(now - float(cache_entry.get("stored_at", now))))
                if age_seconds <= self.stale_max_age_seconds:
                    return self._with_cache_meta(cache_entry["payload"], age_seconds, stale=True)
            raise

        provider_meta = getattr(provider, "last_capital_flow_meta", {})
        if not isinstance(provider_meta, dict):
            provider_meta = {}
        sector_rank_fallback = flow_type in ("industry", "concept") and provider_meta.get("used_fallback_endpoint") is True
        summary_text = self._build_flow_summary_text(
            flow_type, symbol, records, summary, sector_items,
            sector_amount_unit_verified=not sector_rank_fallback,
            undated_history_rows=undated_history_rows,
            market_conflicts=market_conflicts,
            individual_net_values=individual_net_values,
            individual_conflicts=individual_conflicts,
        )
        if undated_history_rows:
            summary_text += f"；{undated_history_rows} 条日期不可用记录未纳入判断"

        result: dict = {
            "flow_type": flow_type,
            "source": "akshare",
            "summary": summary_text,
        }

        if flow_type in ("market", "individual"):
            result["records"] = records
            result["count"] = len(records)
            if summary is not None:
                result["market_summary"] = summary
            if flow_type == "individual":
                result["main_inflow_direction"] = classify_main_net_flow(individual_net_values.get("main_net_inflow"))

        if flow_type in ("industry", "concept"):
            result["items"] = sector_items
            result["count"] = len(sector_items or [])

        if symbol:
            result["symbol"] = symbol

        if start_date or end_date:
            result["date_range"] = {"start_date": start_date, "end_date": end_date}

        result["meta"] = {
            "provider_used": getattr(provider, "name", None) or "akshare",
            "fallback_chain": [getattr(provider, "name", None) or "akshare"],
            "latency_ms": int((time.perf_counter() - started_at) * 1000),
            "cache_hit": False,
            "stale": False,
            **provider_meta,
        }
        if records is not None:
            result["meta"]["history_date_evidence"] = {
                "latest_date": records[-1].date if records else None,
                "undated_rows_excluded": undated_history_rows,
            }
        if sector_rank_fallback:
            # Keep raw structured values; the EastMoney rank contract does
            # not establish the unit used by the primary THS summary.
            result["meta"]["sector_net_amount_unit"] = "unverified"
        self.cache.set(
            cache_key,
            {
                "payload": result,
                "stored_at": time.time(),
            },
        )

        return result
