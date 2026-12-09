from __future__ import annotations

from math import isfinite

from cn_stock_mcp.app.models.earnings_quality import EarningsQualityMetrics, EarningsQualityResult
from cn_stock_mcp.app.models.financial import FinancialSnapshot


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def _finite(value: float | None) -> float | None:
    return value if value is not None and isfinite(value) else None


def _ratio(numerator: float | None, denominator: float | None) -> float | None:
    # These scoring ratios assume a positive base. Dividing one loss by
    # another could otherwise make it look like positive quality evidence.
    if numerator is None or denominator is None or denominator <= 0:
        return None
    return _finite(numerator / denominator)


def build_metrics(snapshot: FinancialSnapshot, symbol: str) -> EarningsQualityMetrics:
    # Pandas represents some missing upstream numeric cells as NaN. Treat
    # them as absent before calculating or scoring any financial evidence.
    observed = {
        name: _finite(getattr(snapshot, name))
        for name in (
            "net_profit", "deduct_net_profit", "net_profit_yoy", "deduct_net_profit_yoy",
            "operating_revenue", "revenue_yoy", "basic_eps", "per_operating_cash_flow",
            "roe_weighted", "sale_net_margin", "assets_debt_ratio",
        )
    }
    profit_growth, deduct_growth = observed["net_profit_yoy"], observed["deduct_net_profit_yoy"]
    growth_gap = (
        _finite(profit_growth - deduct_growth) if profit_growth is not None and deduct_growth is not None else None
    )

    return EarningsQualityMetrics(
        symbol=symbol,
        report_date=snapshot.report_date,
        quarter_name=snapshot.quarter_name,
        deduct_profit_ratio=_ratio(observed["deduct_net_profit"], observed["net_profit"]),
        profit_growth_gap=growth_gap,
        cash_eps_ratio=_ratio(observed["per_operating_cash_flow"], observed["basic_eps"]),
        **observed,
    )


def score_earnings_quality(metrics: EarningsQualityMetrics) -> tuple[float | None, str | None, list[str], dict]:
    # Scoring range: 0-100
    tags: list[str] = []
    diagnostics = {}

    if metrics.net_profit is None and metrics.deduct_net_profit is None:
        return None, "unknown", ["missing_profit_data"], {"reason": "missing net/deduct profit"}

    if all(value is None for value in (
        metrics.deduct_profit_ratio, metrics.profit_growth_gap, metrics.cash_eps_ratio,
        metrics.roe_weighted, metrics.assets_debt_ratio,
    )):
        return None, "unknown", ["missing_score_inputs"], {"reason": "no usable scoring metrics"}

    score = 50.0

    # 1) 扣非占比质量（最高 +20）
    if metrics.deduct_profit_ratio is not None:
        r = metrics.deduct_profit_ratio
        diagnostics["deduct_profit_ratio"] = r
        if r >= 0.95:
            score += 20
            tags.append("high_deduct_ratio")
        elif r >= 0.85:
            score += 12
            tags.append("good_deduct_ratio")
        elif r >= 0.70:
            score += 4
        else:
            score -= 12
            tags.append("low_deduct_ratio")

    # 2) 扣非增速与净利增速一致性（最高 +15，最低 -15）
    if metrics.profit_growth_gap is not None:
        gap = metrics.profit_growth_gap
        diagnostics["profit_growth_gap"] = gap
        if abs(gap) <= 0.05:
            score += 15
            tags.append("profit_growth_consistent")
        elif abs(gap) <= 0.15:
            score += 8
        elif abs(gap) <= 0.30:
            score -= 3
        else:
            score -= 15
            tags.append("profit_growth_divergent")

    # 3) 经营现金流/每股收益匹配（最高 +20，最低 -20）
    if metrics.cash_eps_ratio is not None:
        c = metrics.cash_eps_ratio
        diagnostics["cash_eps_ratio"] = c
        if c >= 1.2:
            score += 20
            tags.append("strong_cash_conversion")
        elif c >= 1.0:
            score += 12
            tags.append("cash_conversion_ok")
        elif c >= 0.7:
            score += 2
        elif c >= 0.4:
            score -= 8
        else:
            score -= 20
            tags.append("weak_cash_conversion")

    # 4) ROE质量（最高 +15，最低 -15）
    if metrics.roe_weighted is not None:
        roe = metrics.roe_weighted
        diagnostics["roe_weighted"] = roe
        if roe >= 0.15:
            score += 15
            tags.append("high_roe")
        elif roe >= 0.10:
            score += 8
            tags.append("good_roe")
        elif roe >= 0.05:
            score += 2
        elif roe >= 0.0:
            score -= 4
        else:
            score -= 15
            tags.append("negative_roe")

    # 5) 资产负债率约束（最高 +5，最低 -12）
    if metrics.assets_debt_ratio is not None:
        debt = metrics.assets_debt_ratio
        diagnostics["assets_debt_ratio"] = debt
        if debt <= 0.45:
            score += 5
        elif debt <= 0.65:
            score += 2
        elif debt <= 0.80:
            score -= 4
        else:
            score -= 12
            tags.append("high_leverage")

    # clamp and label
    score = _clamp(score, 0, 100)
    if score >= 80:
        label = "excellent"
    elif score >= 65:
        label = "good"
    elif score >= 45:
        label = "fair"
    elif score >= 30:
        label = "weak"
    else:
        label = "poor"

    return score, label, tags, diagnostics


def build_summary_text(result: EarningsQualityResult) -> str:
    if result.score is None:
        return f"{result.symbol} 盈利质量数据不足"
    return (
        f"{result.symbol} 盈利质量{result.label}（{result.score:.1f}分）"
        f"，标签：{','.join(result.reason_tags) if result.reason_tags else '无'}"
    )
