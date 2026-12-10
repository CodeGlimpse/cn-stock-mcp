from __future__ import annotations

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator, model_validator

from cn_stock_mcp.app.services.data_freshness import DEFAULT_MAX_QUOTE_AGE_SECONDS, MAX_QUOTE_AGE_SECONDS
from cn_stock_mcp.app.services.market_session import as_shanghai_time
from cn_stock_mcp.infra.time_utils import report_quarter_end

from ._helpers import dedupe_str_list, normalize_interval, validate_date_range
from ._types import AdjustType, ProviderName, SecType


class StockSearchRequest(BaseModel):
    query: Annotated[str, StringConstraints(min_length=1, strip_whitespace=True)]
    sec_types: list[SecType] | None = None
    market: Literal["CN"] = "CN"
    limit: int = Field(default=10, ge=1, le=50)
    provider: Literal["akshare", "zhitu"] | None = None


class _QuoteAgeRequest(BaseModel):
    max_quote_age_seconds: int = Field(
        default=DEFAULT_MAX_QUOTE_AGE_SECONDS, ge=1, le=MAX_QUOTE_AGE_SECONDS, strict=True,
        description="Classify quote ages against this limit, without changing the cache or refreshing the source.",
    )


class StockQuoteRequest(_QuoteAgeRequest):
    symbols: list[str] = Field(min_length=1, max_length=50)
    sec_type: Literal["stock", "index", "fund"] | None = None
    fields: list[str] | None = None
    provider: Literal["akshare", "zhitu"] | None = None
    provider_preference: list[Literal["akshare", "zhitu"]] | None = None

    @model_validator(mode="after")
    def validate_request(self):
        self.symbols = dedupe_str_list(self.symbols) or []
        if not self.symbols:
            raise ValueError("symbols must contain at least one non-empty symbol")
        if self.fields is not None:
            allowed = {
                "symbol", "name", "market", "exchange", "board", "sec_type",
                "price", "open", "high", "low", "prev_close", "change",
                "change_percent", "amplitude", "volume", "turnover",
                "turnover_rate", "pe", "pb", "market_cap", "float_market_cap",
                "currency", "trading_status", "timestamp", "source",
            }
            normalized = dedupe_str_list(self.fields) or []
            unknown = sorted(set(normalized) - allowed)
            if unknown:
                raise ValueError(f"unknown quote fields: {', '.join(unknown)}")
            self.fields = normalized or None
        if self.provider_preference:
            self.provider_preference = list(dict.fromkeys(self.provider_preference))
        return self


class StockSnapshotRequest(_QuoteAgeRequest):
    """Bounded multi-source snapshot; this tool never performs trading actions."""

    symbols: list[str] = Field(min_length=1, max_length=5)
    sec_type: Literal["stock"] = "stock"
    include: list[Literal["quote", "history", "financial", "valuation", "events", "risk"]] = Field(
        default_factory=lambda: ["quote", "history", "financial", "valuation", "events", "risk"]
    )
    history_interval: Literal["1d"] = "1d"
    history_limit: int = Field(default=20, ge=5, le=60)
    adjust: AdjustType = "none"
    max_total_timeout_seconds: int = Field(default=30, ge=5, le=60)
    provider: Literal["akshare", "zhitu"] | None = None

    @model_validator(mode="after")
    def normalize_request(self):
        normalized = dedupe_str_list(self.symbols)
        if not normalized:
            raise ValueError("symbols must contain at least 1 non-empty symbol")
        self.symbols = normalized
        self.include = list(dict.fromkeys(self.include))
        if not self.include:
            raise ValueError("include must contain at least one snapshot section")
        return self


class StockHistoryRequest(BaseModel):
    symbol: str
    interval: str
    sec_type: Literal["stock", "index", "fund"] | None = None
    start_date: str | None = None
    end_date: str | None = None
    limit: int = Field(default=200, ge=1, le=1000)
    adjust: AdjustType = "none"
    provider: Literal["akshare", "zhitu"] | None = None
    provider_preference: list[Literal["akshare", "zhitu"]] | None = None

    @model_validator(mode="after")
    def normalize_interval(self):
        self.interval = normalize_interval(self.interval)
        if self.interval == "1d":
            bounds = []
            for value in (self.start_date, self.end_date):
                if value is None:
                    bounds.append(None)
                    continue
                parsed = date.fromisoformat(value)
                if value not in (parsed.isoformat(), parsed.isoformat().replace("-", "")):
                    raise ValueError("daily history bounds must use YYYY-MM-DD or YYYYMMDD")
                bounds.append(parsed)
            if bounds[0] is not None and bounds[1] is not None and bounds[0] > bounds[1]:
                raise ValueError("start_date must be <= end_date")
        return self


def _validate_stock_review_dates(
    trade_date: str | None, start_date: str | None, end_date: str | None,
) -> tuple[str | None, str | None, str | None]:
    trade_date, start_date, end_date = validate_date_range(
        trade_date, start_date, end_date, default_to_today=False
    )
    if not (trade_date or start_date or end_date):
        trade_date = as_shanghai_time().date().isoformat()
    return trade_date, start_date, end_date


class StockReviewRequest(BaseModel):
    symbol: str
    trade_date: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    adjust: AdjustType = "none"
    provider: Literal["akshare"] | None = "akshare"

    @model_validator(mode="after")
    def validate_request(self):
        self.trade_date, self.start_date, self.end_date = _validate_stock_review_dates(
            self.trade_date, self.start_date, self.end_date
        )
        return self


class StockReviewBatchRequest(BaseModel):
    symbols: list[str] = Field(min_length=1, max_length=50)
    trade_date: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    adjust: AdjustType = "none"
    provider: Literal["akshare"] | None = "akshare"
    sort_by: Literal["relative_strength", "return", "max_drawdown", "volume_ratio"] = "relative_strength"
    descending: bool = True
    top_n: int = Field(default=20, ge=1, le=50)
    min_relative_strength: float | None = None
    min_return: float | None = None
    max_drawdown_limit: float | None = None
    min_volume_ratio: float | None = None

    @model_validator(mode="after")
    def validate_request(self):
        self.trade_date, self.start_date, self.end_date = _validate_stock_review_dates(
            self.trade_date, self.start_date, self.end_date
        )
        return self


class StockOrderbookRequest(BaseModel):
    symbol: str
    sec_type: Literal["stock"] = "stock"
    provider: Literal["zhitu"] | None = "zhitu"


class StockProfileRequest(BaseModel):
    symbol: str = Field(min_length=1)
    include: list[Literal["profile", "dividends", "unlocks", "profits", "valuation"]] | None = None
    provider: Literal["zhitu"] | None = "zhitu"


class StockFinancialRequest(BaseModel):
    symbol: str = Field(min_length=1)
    include: list[Literal["snapshot", "history", "details"]] = Field(default=["snapshot", "history"])
    statement: Literal["income", "balance", "cashflow"] = "income"
    report_date: str | None = Field(default=None, description="Filter snapshot and details to this report date; history remains a separate recent series")
    history_n: int = Field(default=8, ge=1, le=30)
    provider: Literal["akshare"] | None = "akshare"

    @model_validator(mode="after")
    def validate_request(self):
        from ._helpers import dedupe_include
        if self.report_date:
            from datetime import date as dt_date
            self.report_date = dt_date.fromisoformat(self.report_date).isoformat()
        if not self.include:
            raise ValueError("include must contain at least one of: snapshot, history, details")
        self.include = dedupe_include(self.include)  # type: ignore[assignment]
        return self


class ValuationRankRequest(BaseModel):
    symbols: list[str] = Field(min_length=1, max_length=200)
    sec_type: Literal["stock"] = "stock"
    sort_by: Literal["pe", "pb", "market_cap"] = "pe"
    descending: bool = False
    top_n: int | None = Field(default=None, ge=1, le=200)
    provider: Literal["zhitu", "akshare"] | None = "zhitu"

    @model_validator(mode="after")
    def validate_request(self):
        normalized = dedupe_str_list(self.symbols)
        if not normalized:
            raise ValueError("symbols must contain at least 1 non-empty symbol")
        self.symbols = normalized
        return self


class EarningsQualityRequest(BaseModel):
    symbol: str = Field(min_length=1)
    provider: Literal["akshare"] | None = "akshare"


__all__ = [
    "StockSearchRequest", "StockQuoteRequest", "StockSnapshotRequest", "StockHistoryRequest",
    "StockReviewRequest", "StockReviewBatchRequest", "StockOrderbookRequest",
    "StockProfileRequest", "StockFinancialRequest", "ValuationRankRequest",
    "EarningsQualityRequest", "InsiderTradeRequest", "DividendRankRequest",
    "ShareholderChangeRequest",
    "StockRepurchaseRequest",
    "StockCompareRequest",
]


class _HoldingReportQuarterRequest(BaseModel):
    quarter: str = Field(
        default="auto",
        pattern=r"^(auto|[0-9]{4}[1-4])$",
        description="auto or completed Shanghai reporting quarter YYYYQ from 2024 Q1 onward. A valid date does not guarantee published data.",
    )

    @field_validator("quarter")
    @classmethod
    def _validate_completed_holding_quarter(cls, value: str) -> str:
        if value != "auto" and (int(value[:4]) < 2024 or report_quarter_end(value) >= as_shanghai_time().date()):
            raise ValueError("quarter must be a completed Shanghai reporting quarter from 2024 Q1 onward")
        return value


class InsiderTradeRequest(_HoldingReportQuarterRequest):
    include: list[Literal["top10", "change"]] = Field(
        default=["top10", "change"]
    )
    symbol: str
    sec_type: str = "stock"
    top_n: int | None = Field(default=None, ge=1, le=50, description="Maximum rows per section; change records are newest announcement first, unknown dates last")
    provider: Literal["akshare"] | None = "akshare"


class DividendRankRequest(BaseModel):
    include: list[Literal["rank", "plan", "detail"]] = Field(
        default=["rank", "plan"]
    )
    report_date: Literal["latest", "20241231", "20231231", "20221231", "20211231", "20201231"] = "latest"
    symbol: str | None = None
    sec_type: str = "stock"
    sort_by: Literal["avg_annual_dividend", "total_dividend", "dividend_count", "dividend_yield", "cash_dividend_ratio", "eps"] = "avg_annual_dividend"
    descending: bool = True
    top_n: int | None = Field(default=None, ge=1, le=500)
    provider: Literal["akshare"] | None = "akshare"

    @model_validator(mode="after")
    def validate_request(self):
        if "detail" in self.include and not self.symbol:
            raise ValueError("symbol is required when include contains 'detail'")
        return self


class ShareholderChangeRequest(_HoldingReportQuarterRequest):
    include: list[Literal["top10", "change"]] = Field(
        default=["top10", "change"]
    )
    symbol: str | None = None
    sec_type: str = "stock"
    shareholder_type: Literal["基金", "社保", "QFII", "券商", "保险", "信托", "个人", "其它", None] = None
    sort_by: Literal["total_hold", "new_hold", "increase_hold", "decrease_hold", "float_cap"] = "total_hold"
    descending: bool = True
    top_n: int | None = Field(default=None, ge=1, le=500)
    provider: Literal["akshare"] | None = "akshare"

    @model_validator(mode="after")
    def validate_request(self):
        if "top10" in self.include and not self.symbol:
            raise ValueError("symbol is required when include contains 'top10'")
        return self


class StockRepurchaseRequest(BaseModel):
    status: Literal[
        "all", "董事会预案", "股东大会通过", "股东大会否决", "实施中", "停止实施", "完成实施",
    ] = "all"
    symbol: str | None = None
    sec_type: str = "stock"
    sort_by: Literal["done_amount", "plan_amount_max", "plan_ratio_max", "latest_price", "start_date"] = "done_amount"
    descending: bool = True
    top_n: int | None = Field(default=None, ge=1, le=500)
    provider: Literal["akshare"] | None = "akshare"


class StockCompareRequest(BaseModel):
    symbols: list[str] = Field(..., min_length=2, max_length=10, description="2-10 stock symbols to compare, e.g. ['600519.SH', '000858.SZ']")
    sec_type: Literal["stock"] = "stock"
    include: list[Literal["quote", "valuation", "financial", "dividend"]] = Field(default_factory=lambda: ["quote", "valuation"])
    provider: Literal["zhitu", "akshare"] | None = None

    @model_validator(mode="after")
    def validate_request(self):
        normalized = dedupe_str_list(self.symbols) or []
        if len(normalized) < 2:
            raise ValueError("symbols must contain at least 2 distinct non-empty stock symbols")
        self.symbols = normalized
        self.include = list(dict.fromkeys(self.include))
        if not self.include:
            raise ValueError("include must contain at least one comparison layer")
        return self
