from __future__ import annotations

from collections.abc import Mapping
from math import isfinite
from types import SimpleNamespace

from cn_stock_mcp.app.services.metric_schema import (
    REVIEW_ENVELOPE_SCHEMA,
    SENTIMENT_SCORE_SCHEMA,
)
from cn_stock_mcp.app.services.review_sessions import range_sample_warning
from cn_stock_mcp.app.usecases.market_pool import MarketPoolUseCase
from cn_stock_mcp.app.usecases.sector_lookup import SectorLookupUseCase
from cn_stock_mcp.app.usecases.sector_rotation_review import SectorRotationReviewUseCase
from cn_stock_mcp.providers.errors import ProviderError
from cn_stock_mcp.infra.config import get_settings
from cn_stock_mcp.app.services.error_mapper import serialize_exception


class HotThemeTrackerUseCase:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.sector_lookup = SectorLookupUseCase()
        self.sector_rotation = SectorRotationReviewUseCase()
        self.market_pool = MarketPoolUseCase()

    def execute(self, request):
        sector_names = self._resolve_sector_names(request)
        if len(sector_names) < 2:
            raise ProviderError("INVALID_ARGUMENT", "hot_theme_tracker requires at least 2 sector names", retryable=False)

        total_member_budget = max(
            len(sector_names),
            int(getattr(self.settings, "hot_theme_total_member_budget", 300) or 300),
        )
        effective_member_limit = min(
            request.member_limit,
            max(1, total_member_budget // len(sector_names)),
        )

        rot_req = SimpleNamespace(
            sector_names=sector_names,
            sector_type=request.sector_type,
            trade_date=request.trade_date,
            start_date=request.start_date,
            end_date=request.end_date,
            adjust=request.adjust,
            provider=request.provider,
            sort_by=request.sort_by,
            descending=request.descending,
            top_n=max(request.top_n, 3),
            limit=effective_member_limit,
            member_top_n=request.member_top_n,
            min_relative_strength=request.min_relative_strength,
            min_return=request.min_return,
            max_drawdown_limit=request.max_drawdown_limit,
            min_volume_ratio=request.min_volume_ratio,
        )
        rotation = self.sector_rotation.execute(rot_req)

        items = list(rotation.get("items", []))
        if not items:
            raise ProviderError("EMPTY_RESULT", "No sector rotation items returned", retryable=False)

        theme_items = [self._to_theme_item(it) for it in items]
        ranked = sorted(
            (item for item in theme_items if item["theme_score"] is not None),
            key=lambda item: item["theme_score"],
            reverse=True,
        )
        unscored = [item for item in theme_items if item["theme_score"] is None]

        pools, pool_errors = self._build_pool_snapshot(request)
        errors = [*rotation.get("errors", []), *self._sector_member_errors(items), *pool_errors]
        leaders = ranked[: request.top_n]
        laggards = list(reversed(ranked[-request.top_n:])) if len(ranked) > 1 else []
        summary = self._build_summary(ranked, len(unscored), rotation.get("trade_date"), pools)
        range_evidence = None
        if rotation.get("mode") == "range_review":
            range_evidence = self._range_sample_evidence(items)
            warning = range_sample_warning(range_evidence)
            if warning:
                summary += f"；{warning}"

        return {
            "subject_type": "hot_theme_tracker",
            "subject_name": request.watch_name,
            "mode": rotation.get("mode"),
            "trade_date": rotation.get("trade_date"),
            "requested_trade_date": request.trade_date,
            "start_date": rotation.get("start_date"),
            "end_date": rotation.get("end_date"),
            "member_count": len(sector_names),
            "reviewed_count": len(theme_items),
            "scored_count": len(ranked),
            "themes": [*ranked, *unscored],
            "leaders": leaders,
            "laggards": laggards,
            "buckets": {
                "mainline_themes": [x for x in ranked if x["theme_label"] in {"hot", "warm"}][: request.top_n],
                "watchlist_themes": [x for x in ranked if x["theme_label"] == "neutral"][: request.top_n],
                "risk_themes": [x for x in ranked if x["theme_label"] in {"cool", "cold"}][: request.top_n],
            },
            "rotation": rotation.get("rotation"),
            "sentiment": rotation.get("sentiment"),
            "pool_snapshot": pools,
            "summary": summary,
            "partial_failure": bool(rotation.get("partial_failure", False)) or bool(errors),
            "errors": errors,
            "meta": {
                **({"range_sample_evidence": range_evidence} if range_evidence is not None else {}),
                "review_envelope_schema": REVIEW_ENVELOPE_SCHEMA,
                "sentiment_score_schema": SENTIMENT_SCORE_SCHEMA,
                "theme_score_schema": {
                    "schema": "theme_score_v1",
                    "score": {
                        "range": [0, 100],
                        "higher_is_stronger": True,
                        "unit": "point",
                    },
                    "ranking_scope": "returned_themes_with_all_score_components",
                    "missing_component_policy": "unscored",
                    "components": [
                        "avg_return",
                        "avg_relative_strength",
                        "positive_ratio",
                        "stronger_ratio",
                        "rotation_score",
                        "sentiment_normalized",
                    ],
                },
                "upstream": {
                    "sector_rotation_review": True,
                    "market_pool": request.include_pool_snapshot,
                },
                "source_sector_names": sector_names,
                "requested_member_limit": request.member_limit,
                "effective_member_limit": effective_member_limit,
                "total_member_budget": total_member_budget,
            },
        }

    @staticmethod
    def _range_sample_evidence(items: list[dict]) -> dict:
        # Aggregate the verified bounds for all reviewed theme members, not
        # just the displayed leaders and laggards. Shared members count once
        # for each theme that used their sample.
        observed = set()
        dated_count = missing_boundary_count = 0
        for item in items:
            evidence = item.get("range_sample_evidence")
            if evidence is not None:
                observed.update((row["start_date"], row["end_date"]) for row in evidence["observed_ranges"])
                dated_count += evidence["dated_card_count"]
                missing_boundary_count += evidence["missing_effective_boundary_count"]
        total_count = sum(item.get("reviewed_count", 0) for item in items)
        if not observed:
            status = "unavailable"
        elif len(observed) > 1:
            status = "mixed"
        elif dated_count != total_count:
            status = "partial"
        else:
            status = "agreed"
        return {
            "basis": "returned_theme_members_observed_daily_bar_date_bounds",
            "status": status,
            "sample_card_count": total_count,
            "dated_card_count": dated_count,
            "missing_effective_boundary_count": missing_boundary_count,
            "observed_ranges": [{"start_date": start, "end_date": end} for start, end in sorted(observed)],
        }

    @staticmethod
    def _sector_member_errors(items: list[dict]) -> list[dict]:
        # The rotation's top-level errors cover whole sectors. A partially
        # reviewed sector can carry independently failed members on its card.
        return [
            {
                "scope": "sector_member_review",
                "sector_name": item.get("sector_name"),
                "symbol": error.get("symbol"),
                "error_code": error.get("error_code") or "PARTIAL_RESULT",
                "message": "A member of this sector could not be reviewed",
                "retryable": error.get("retryable") is True,
                "provider": error.get("provider"),
            }
            for item in items
            for error in (item.get("errors") or [])
            if isinstance(error, Mapping)
        ]

    def _resolve_sector_names(self, request) -> list[str]:
        if request.sector_names:
            return request.sector_names

        lookup_req = SimpleNamespace(mode="list", sector_type=request.sector_type, sector_name=None, limit=request.sector_limit, provider="zhitu")
        data = self.sector_lookup.execute(lookup_req)
        items = data.get("items", [])
        names: list[str] = []
        for item in items:
            raw_name = item.get("name") if isinstance(item, Mapping) else getattr(item, "name", None)
            if isinstance(raw_name, str) and (name := raw_name.strip()) and name not in names:
                names.append(name)
        return names[: request.sector_limit]

    def _to_theme_item(self, item: dict) -> dict:
        raw_components = {
            "avg_return": item.get("avg_return"),
            "avg_relative_strength": item.get("avg_relative_strength"),
            "positive_ratio": item.get("positive_ratio"),
            "stronger_ratio": item.get("stronger_ratio"),
            "rotation_score": (item.get("rotation") or {}).get("score"),
            "sentiment_normalized": (item.get("sentiment") or {}).get("normalized_score"),
        }
        components = {
            name: float(value)
            for name, value in raw_components.items()
            if isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value)
        }
        missing = [name for name in raw_components if name not in components]
        score = label = None
        if not missing:
            score = (
                40.0
                + components["avg_return"] * 3.0
                + components["avg_relative_strength"] * 4.0
                + components["positive_ratio"] * 20.0
                + components["stronger_ratio"] * 20.0
                + components["rotation_score"] * 2.0
                + (components["sentiment_normalized"] - 50.0) * 0.2
            )
            score = max(0.0, min(100.0, round(score, 2)))
            if score >= 75:
                label = "hot"
            elif score >= 60:
                label = "warm"
            elif score >= 45:
                label = "neutral"
            elif score >= 30:
                label = "cool"
            else:
                label = "cold"

        return {
            "sector_name": item.get("sector_name"),
            **({"range_sample_evidence": item.get("range_sample_evidence")}
               if item.get("mode") == "range_review" else {}),
            "theme_score": score,
            "theme_label": label,
            "missing_score_components": missing,
            "avg_return": item.get("avg_return"),
            "avg_relative_strength": item.get("avg_relative_strength"),
            "positive_ratio": item.get("positive_ratio"),
            "stronger_ratio": item.get("stronger_ratio"),
            "rotation": item.get("rotation"),
            "sentiment": item.get("sentiment"),
            "structure_tags": item.get("structure_tags", []),
            "leaders": item.get("leaders", []),
            "laggards": item.get("laggards", []),
            "summary": item.get("summary"),
        }

    def _build_pool_snapshot(self, request) -> tuple[dict | None, list[dict]]:
        if not request.include_pool_snapshot:
            return None, []

        # A historical range has no point date. Its pool snapshot should
        # represent the range endpoint, not the day this request is run.
        target_date = request.trade_date or request.end_date
        result: dict[str, dict] = {}
        errors: list[dict] = []
        for pool_type in ("limit_up", "strong"):
            req = SimpleNamespace(
                pool_type=pool_type, trade_date=target_date, limit=request.pool_top_n, provider="zhitu"
            )
            try:
                pool_result = self.market_pool.execute(req)
            except Exception as exc:
                errors.append({"scope": "market_pool", "pool_type": pool_type, **serialize_exception(exc)})
                result[pool_type] = {
                    "count": None, "top_items": [], "available": False,
                    "requested_trade_date": target_date, "trade_date": None,
                }
                continue
            if isinstance(pool_result, dict):
                items = list(pool_result.get("items", []))
                count = int(pool_result.get("total_count", pool_result.get("count", len(items))))
            else:
                items = list(pool_result or [])
                count = len(items)
            result[pool_type] = {
                "count": count,
                "top_items": items[: request.pool_top_n],
                "available": True,
                "requested_trade_date": target_date,
                "trade_date": pool_result.get("trade_date") if isinstance(pool_result, dict) else None,
            }
        return result, errors

    def _build_summary(self, ranked: list[dict], unscored_count: int, trade_date: str | None, pools: dict | None) -> str:
        top = ranked[0] if len(ranked) > 1 else None
        weak = ranked[-1] if len(ranked) > 1 else None
        parts = [f"热点跟踪{trade_date or ''}".strip()]
        if top:
            parts.append(f"主线偏向 {top['sector_name']}({top['theme_label']}, {top['theme_score']})")
        if weak:
            parts.append(f"相对偏弱 {weak['sector_name']}({weak['theme_label']}, {weak['theme_score']})")
        if len(ranked) == 1:
            parts.append(f"仅 {ranked[0]['sector_name']} 可评分，不作相对比较")
        if unscored_count:
            parts.append(f"{unscored_count} 个主题因评分数据不足未参与比较")
        if pools:
            parts.append(f"涨停池{pools.get('limit_up', {}).get('count', 0)}，强势池{pools.get('strong', {}).get('count', 0)}")
        return "；".join(parts)
