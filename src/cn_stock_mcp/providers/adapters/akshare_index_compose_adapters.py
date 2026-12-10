from __future__ import annotations

from datetime import date
from math import isfinite
import re

from cn_stock_mcp.app.models.index_compose import IndexComposeSummary, IndexConstituentItem
from cn_stock_mcp.infra.time_utils import normalize_symbol


_SOURCE_VENUES = {
    "sh": "SH", "sse": "SH", "上海": "SH", "上交所": "SH", "上海证券交易所": "SH",
    "shanghai stock exchange": "SH",
    "sz": "SZ", "szse": "SZ", "深圳": "SZ", "深交所": "SZ", "深圳证券交易所": "SZ",
    "shenzhen stock exchange": "SZ",
    "bj": "BJ", "北京": "BJ", "北交所": "BJ", "北京证券交易所": "BJ",
    "beijing stock exchange": "BJ",
    # Hong Kong is venue evidence, not a mainland routing suffix.
    "hk": "HK", "hkex": "HK", "香港交易所": "HK", "香港联合交易所": "HK",
    "hong kong stock exchange": "HK", "stock exchange of hong kong": "HK",
}
_MAINLAND_VENUES = {"SH", "SZ", "BJ"}
_MISSING_EXCHANGE_LABELS = {"", "nan", "nat", "<na>", "none", "null", "n/a", "-", "--", "未知"}


def _exchange_label(value: object) -> str | None:
    if value is None:
        return None
    label = str(value)
    return label if label.strip().casefold() not in _MISSING_EXCHANGE_LABELS else None


def _normalize_constituent_symbol(code: str, exchange: str | None, english_exchange: str | None) -> str:
    if len(code) != 6 or not (code.isascii() and code.isdigit()):
        return code

    venue = _SOURCE_VENUES.get(" ".join(exchange.casefold().split())) if exchange else None
    english_venue = _SOURCE_VENUES.get(" ".join(english_exchange.casefold().split())) if english_exchange else None
    if exchange is not None:
        # A workbook can explicitly name a non-mainland venue. A ticker
        # prefix cannot override unsupported or contradictory source labels.
        if venue not in _MAINLAND_VENUES or (english_venue is not None and english_venue != venue):
            return code
        return normalize_symbol(code, venue)
    if english_exchange is not None:
        return normalize_symbol(code, english_venue) if english_venue in _MAINLAND_VENUES else code

    # Only use established mainland ticker families when both labels
    # are unreported, including the B-share families used elsewhere.
    if code.startswith("900"):
        return normalize_symbol(code, "SH")
    if code.startswith("200"):
        return normalize_symbol(code, "SZ")
    return normalize_symbol(code)


def _to_float(v):
    if v is None or v == "" or v is False:
        return None
    try:
        value = float(v)
        return value if isfinite(value) else None
    except Exception:
        return None


def normalize_csindex_code(value: object) -> str | None:
    """Unpad Excel integer-like values while preserving genuine CSI alphanumeric index IDs."""
    if value is None:
        return None
    raw = str(value).strip().upper()
    numeric = re.fullmatch(r"([0-9]{1,6})(?:\.0+)?", raw)
    if numeric:
        code = numeric.group(1).zfill(6)
        return code if code != "000000" else None
    if re.fullmatch(r"[A-Z][A-Z0-9]{5}", raw) and any(ch.isdigit() for ch in raw):
        return raw
    return None


def matching_csindex_rows(rows: list[dict], index_code: str) -> list[dict]:
    """A workbook URL selects a request; only row identity establishes its data."""
    expected = normalize_csindex_code(index_code)
    if expected is None:
        return []
    matched: list[dict] = []
    for row in rows:
        if normalize_csindex_code(row.get("指数代码")) != expected:
            continue
        member = normalize_csindex_code(row.get("成分券代码"))
        if member is None:
            continue
        matched.append({**row, "成分券代码": member, "指数代码": expected})
    return matched


def adapt_index_compose_rows(rows: list[dict], include_weight: bool = True) -> list[IndexConstituentItem]:
    items: list[IndexConstituentItem] = []
    for row in rows:
        code = str(row.get("成分券代码") or "").strip()
        exchange = _exchange_label(row.get("交易所"))
        english_exchange = _exchange_label(row.get("交易所英文名称"))
        symbol = _normalize_constituent_symbol(code, exchange, english_exchange)
        name = str(row.get("成分券名称") or "")
        weight = _to_float(row.get("权重")) if include_weight else None
        date = str(row.get("日期") or "")[:10] or None
        idx_code = str(row.get("指数代码") or "") or None
        idx_name = str(row.get("指数名称") or "") or None
        items.append(
            IndexConstituentItem(
                symbol=symbol,
                name=name,
                exchange=exchange if exchange is not None else english_exchange,
                weight=weight,
                date=date,
                index_code=idx_code,
                index_name=idx_name,
            )
        )
    return items


def _common_sample_date(items: list[IndexConstituentItem]) -> str | None:
    dates = {item.date for item in items}
    if len(dates) != 1:
        return None
    common = next(iter(dates))
    if not common:
        return None
    try:
        return common if date.fromisoformat(common).isoformat() == common else None
    except ValueError:
        return None


def build_index_compose_summary(index_code: str, items: list[IndexConstituentItem]) -> IndexComposeSummary:
    index_name = items[0].index_name if items else None
    as_of_date = _common_sample_date(items)
    weights = [it.weight for it in items if it.weight is not None]

    total_weight = sum(weights) if weights else None
    sorted_weights = sorted(weights, reverse=True) if weights else []
    top10_weight = sum(sorted_weights[:10]) if sorted_weights else None
    top5_weight = sum(sorted_weights[:5]) if sorted_weights else None
    max_weight = max(sorted_weights) if sorted_weights else None
    min_weight = min(sorted_weights) if sorted_weights else None

    return IndexComposeSummary(
        index_code=index_code,
        index_name=index_name,
        as_of_date=as_of_date,
        constituent_count=len(items),
        total_weight=total_weight,
        top10_weight=top10_weight,
        top5_weight=top5_weight,
        max_weight=max_weight,
        min_weight=min_weight,
    )


def build_index_compose_summary_text(
    summary: IndexComposeSummary, *, admitted_count: int | None = None,
) -> str:
    parts = [f"{summary.index_code}"]
    if summary.index_name:
        parts.append(summary.index_name)
    has_unknown_sample_date = summary.constituent_count > 0 and summary.as_of_date is None
    if summary.as_of_date:
        parts.append(summary.as_of_date)
    elif has_unknown_sample_date:
        parts.append("返回样本日期不一致或缺失，无法确认同一日期")
    truncated = admitted_count is not None and admitted_count > summary.constituent_count
    if truncated:
        parts.append(f"按 top_n 返回成分样本 {summary.constituent_count}/{admitted_count} 条")
    else:
        parts.append(f"成分股{summary.constituent_count}只")
    weight_scope = "样本" if truncated or has_unknown_sample_date else ""
    if summary.total_weight is not None:
        parts.append(f"{weight_scope}总权重{summary.total_weight:.2f}%")
    if summary.top10_weight is not None:
        parts.append(f"{weight_scope}前10权重{summary.top10_weight:.2f}%")
    if summary.max_weight is not None:
        parts.append(f"{weight_scope}最大权重{summary.max_weight:.2f}%")
    return "，".join(parts)
