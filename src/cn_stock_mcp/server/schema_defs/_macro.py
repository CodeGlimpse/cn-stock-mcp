from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from cn_stock_mcp.app.services.market_session import as_shanghai_time

from ._helpers import dedupe_include, validate_date_order, validate_date_range


class MacroIndicatorRequest(BaseModel):
    indicator: str = Field(min_length=1)
    region: Literal["cn", "usa", "euro", "global"] = "cn"
    include: list[Literal["latest", "history", "calendar", "overview"]] = Field(default=["latest"])
    history_n: int = Field(default=12, ge=1, le=500)
    start_date: str | None = None
    end_date: str | None = None
    provider: Literal["akshare", "nbs"] | None = None

    @model_validator(mode="after")
    def validate_request(self):
        validate_date_order(self.start_date, self.end_date)
        if not self.include:
            raise ValueError("include must contain at least one of: latest, history, calendar, overview")
        self.include = dedupe_include(self.include)  # type: ignore[assignment]
        return self


class DragonTigerRequest(BaseModel):
    include: list[Literal["daily_detail", "institution", "active_broker", "broker_rank", "stock_stat"]] = Field(
        default=["daily_detail", "institution"]
    )
    trade_date: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    period: Literal["近一月", "近三月", "近六月", "近一年"] = "近一月"
    sort_by: Literal["net_buy_amount", "turnover_amount", "buy_amount", "inst_net_buy", "listed_count"] = "net_buy_amount"
    descending: bool = True
    top_n: int | None = Field(default=None, ge=1, le=500)
    provider: Literal["akshare"] | None = "akshare"

    @model_validator(mode="after")
    def validate_request(self):
        self.trade_date, self.start_date, self.end_date = validate_date_range(
            self.trade_date, self.start_date, self.end_date
        )
        if not self.include:
            raise ValueError("include must contain at least one of: daily_detail, institution, active_broker, broker_rank, stock_stat")
        self.include = dedupe_include(self.include)  # type: ignore[assignment]
        return self


class ETFSnapshotRequest(BaseModel):
    include: list[Literal["spot", "scale", "nav"]] = Field(default=["spot"])
    symbol: str | None = Field(
        default=None, min_length=1,
        description="ETF code such as 159919, 159919.SZ, or SZ159919; restricts all requested sections",
    )
    scale_date: str | None = Field(
        default=None,
        description="SSE ETF share statistic date (YYYY-MM-DD); required for scale, not a latest-date query",
    )
    sort_by: Literal["turnover", "change_percent", "discount_rate", "main_net_inflow", "volume", "total_market_cap"] = "turnover"
    descending: bool = True
    top_n: int = Field(default=20, ge=1, le=200)
    min_discount: float | None = Field(default=None, description="折价率下限筛选（负数=折价）")
    max_discount: float | None = Field(default=None, description="溢价率上限筛选（正数=溢价）")
    history_n: int = Field(default=30, ge=1, le=500)
    provider: Literal["akshare"] | None = "akshare"

    @model_validator(mode="after")
    def validate_request(self):
        if self.scale_date is not None:
            try:
                if date.fromisoformat(self.scale_date).isoformat() != self.scale_date:
                    raise ValueError
            except ValueError:
                raise ValueError("scale_date must be a valid YYYY-MM-DD date") from None
        if "nav" in self.include and not self.symbol:
            raise ValueError("symbol is required when include contains 'nav'")
        if not self.include:
            raise ValueError("include must contain at least one of: spot, scale, nav")
        self.include = dedupe_include(self.include)  # type: ignore[assignment]
        return self


class ConvertibleBondRequest(BaseModel):
    include: list[Literal["spot", "redeem", "index"]] = Field(default=["spot"])
    sort_by: Literal["double_low", "conv_premium", "ytm", "change_percent", "turnover", "remaining_years"] = "double_low"
    descending: bool = False
    top_n: int | None = Field(default=None, ge=1, le=500)
    min_double_low: float | None = Field(default=None, description="双低下限")
    max_double_low: float | None = Field(default=None, description="双低上限")
    max_conv_premium: float | None = Field(default=None, description="溢价率上限筛选")
    min_ytm: float | None = Field(default=None, description="到期收益率下限筛选")
    call_status_filter: Literal["all", "called", "near_call", "safe"] | None = Field(default=None, description="强赎状态筛选；safe 仅匹配明确不强赎或远离强赎的状态，不含未知或缺失状态，也不代表投资安全")
    history_n: int = Field(default=60, ge=1, le=500, description="最多返回来源中最新的有效已存在日期行，升序排列；不保证日期连续")
    provider: Literal["akshare"] | None = "akshare"

    @model_validator(mode="after")
    def validate_request(self):
        if not self.include:
            raise ValueError("include must contain at least one of: spot, redeem, index")
        self.include = dedupe_include(self.include)  # type: ignore[assignment]
        return self


class DerivativesDataRequest(BaseModel):
    include: list[Literal["futures_spot", "futures_hist", "option_list", "qvix"]] = Field(
        default=["futures_spot", "qvix"]
    )
    futures_symbol: str = Field(default="RB0", description="仅用于 futures_hist 的期货合约代码，如 RB0、I0、AU0；futures_spot 当前仅取新浪 PTA 品种")
    option_exchange: Literal["SSE", "SZSE", "both"] = Field(default="both", description="期权交易所选择")
    qvix_underlying: Literal["50etf", "300etf", "500etf", "100etf", "50index", "300index", "1000index", "kcb", "cyb"] = Field(default="50etf")
    history_n: int = Field(default=60, ge=1, le=500)
    option_type_filter: Literal["all", "call", "put"] = Field(default="all", description="认购/认沽筛选")
    provider: Literal["akshare"] | None = "akshare"

    @model_validator(mode="after")
    def validate_request(self):
        if not self.include:
            raise ValueError("include must contain at least one of: futures_spot, futures_hist, option_list, qvix")
        self.include = dedupe_include(self.include)  # type: ignore[assignment]
        return self


class BlockTradeRequest(BaseModel):
    include: list[Literal["daily_detail", "daily_stat", "industry_stat", "broker_rank", "active_stock"]] = Field(
        default=["daily_detail", "daily_stat"]
    )
    trade_date: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    period: Literal["近一月", "近三月", "近六月", "近一年"] = "近一月"
    industry_period: Literal["近3日", "近5日", "近10日", "近30日"] = "近3日"
    sort_by: Literal["turnover", "discount_rate", "turnover_to_float_cap", "listed_count", "avg_return_5d"] = "turnover"
    descending: bool = True
    top_n: int | None = Field(default=None, ge=1, le=500)
    provider: Literal["akshare"] | None = "akshare"

    @model_validator(mode="after")
    def validate_request(self):
        self.trade_date, self.start_date, self.end_date = validate_date_range(
            self.trade_date, self.start_date, self.end_date
        )
        if not self.include:
            raise ValueError("include must contain at least one of: daily_detail, daily_stat, industry_stat, broker_rank, active_stock")
        self.include = dedupe_include(self.include)  # type: ignore[assignment]
        return self


class InstituteHoldRequest(BaseModel):
    include: list[Literal["summary", "detail"]] = Field(
        default=["summary"]
    )
    quarter: str = Field(
        default="auto",
        pattern=r"^(auto|[0-9]{4}[1-4])$",
        description="auto or a completed reporting quarter YYYYQ from 2005 onward (e.g. 20263). A supported quarter does not guarantee published data.",
    )
    symbol: str | None = None
    sec_type: str = "stock"
    sort_by: Literal["institute_count", "hold_ratio", "hold_ratio_change", "float_ratio", "float_ratio_change"] = "institute_count"
    descending: bool = True
    top_n: int | None = Field(default=None, ge=1, le=500)
    provider: Literal["akshare"] | None = "akshare"

    @model_validator(mode="after")
    def validate_request(self):
        if self.quarter != "auto":
            year, quarter = int(self.quarter[:4]), int(self.quarter[4])
            today = as_shanghai_time().date()
            current_quarter = (today.month - 1) // 3 + 1
            if year < 2005 or (year, quarter) >= (today.year, current_quarter):
                raise ValueError("quarter must be a completed reporting quarter from 2005 onward")
        if "detail" in self.include and not self.symbol:
            raise ValueError("symbol is required when include contains 'detail'")
        self.include = dedupe_include(self.include)  # type: ignore[assignment]
        return self


class MoneyRateRequest(BaseModel):
    include: list[Literal["shibor", "interbank", "repo"]] = Field(
        default=["shibor", "repo"]
    )
    shibor_days: int = Field(default=10, ge=1, le=365, description="Number of recent days for SHIBOR curve")
    interbank_indicator: Literal["隔夜", "1周", "2周", "1月", "3月", "6月", "9月", "1年"] = "隔夜"
    interbank_days: int = Field(default=30, ge=1, le=365, description="Number of recent days for interbank rate")
    repo_mode: Literal["latest", "hist"] = "latest"
    start_date: str | None = Field(default=None, description="Required for historical repo; YYYY-MM-DD or YYYYMMDD")
    end_date: str | None = Field(default=None, description="Historical repo end; keep within one month of start_date. If omitted, at most 28 days inclusive through today (Asia/Shanghai).")
    provider: Literal["akshare"] | None = "akshare"

    @model_validator(mode="after")
    def validate_request(self):
        if "repo" in self.include and self.repo_mode == "hist":
            if not self.start_date:
                raise ValueError("start_date is required when repo_mode is 'hist'")
            for field in ("start_date", "end_date"):
                raw = getattr(self, field)
                if raw is not None:
                    try:
                        canonical = date.fromisoformat(raw).isoformat()
                    except ValueError:
                        canonical = None
                    if canonical is None or raw not in (canonical, canonical.replace("-", "")):
                        raise ValueError(f"{field} must be YYYY-MM-DD or YYYYMMDD")
            validate_date_order(self.start_date, self.end_date)
        self.include = dedupe_include(self.include)  # type: ignore[assignment]
        return self


__all__ = [
    "MacroIndicatorRequest", "DragonTigerRequest", "ETFSnapshotRequest",
    "ConvertibleBondRequest", "DerivativesDataRequest", "BlockTradeRequest",
    "InstituteHoldRequest", "MoneyRateRequest", "StockWarrantRequest", "SecRevealRequest",
]


class StockWarrantRequest(BaseModel):
    include: list[Literal["etf_option", "commodity_option", "index_option"]] = Field(
        default=["etf_option"]
    )
    etf_type: Literal["50ETF期权", "300ETF期权", "500ETF期权", "创业板ETF期权", "科创50ETF期权"] = "50ETF期权"
    commodity_exchange: Literal["郑商所", "大商所", "上期所", "广期所"] = "郑商所"
    top_n: int | None = Field(default=None, ge=1, le=500)
    provider: Literal["akshare"] | None = "akshare"


class SecRevealRequest(BaseModel):
    include: list[Literal["stock_seat_detail", "active_broker", "institution_detail", "institution_trace"]] = Field(
        default=["institution_detail", "institution_trace"]
    )
    symbol: str | None = Field(default=None, description="Stock code required for stock_seat_detail, e.g. 300965")
    trade_date: str | None = Field(default=None, description="YYYYMMDD or YYYY-MM-DD, used for stock_seat_detail")
    start_date: str | None = Field(default=None, description="YYYYMMDD or YYYY-MM-DD, used for active_broker")
    end_date: str | None = Field(default=None, description="YYYYMMDD or YYYY-MM-DD, used for active_broker")
    period: Literal["5", "10", "30", "60"] = "5"
    sort_by: Literal["net_amount", "buy_amount", "sell_amount", "inst_net_amount", "inst_buy_amount", "total_buy_amount"] = "net_amount"
    descending: bool = True
    top_n: int | None = Field(default=20, ge=1, le=500)
    provider: Literal["akshare"] | None = "akshare"

    @model_validator(mode="after")
    def validate_request(self):
        for name in ("trade_date", "start_date", "end_date"):
            raw = getattr(self, name)
            if raw is None:
                continue
            try:
                iso = date.fromisoformat(raw).isoformat()
            except ValueError:
                raise ValueError(f"{name} must be YYYYMMDD or YYYY-MM-DD") from None
            compact = iso.replace("-", "")
            if raw not in (iso, compact):
                raise ValueError(f"{name} must be YYYYMMDD or YYYY-MM-DD")
            setattr(self, name, compact)
        range_start = self.start_date or self.trade_date
        validate_date_order(range_start, self.end_date)
        if "stock_seat_detail" in self.include and not self.symbol:
            raise ValueError("symbol is required when include contains 'stock_seat_detail'")
        self.include = dedupe_include(self.include)  # type: ignore[assignment]
        return self
