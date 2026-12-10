# Tool Catalog (`cn-stock-mcp`)

> 本文件由当前 MCP registry 和 Pydantic schema 生成。请使用 `cn-stock-mcp --list-tools --json` 获取机器可读目录，或使用 `cn-stock-mcp --describe-tool <name>` 查询单个工具。

工具总数：**53**

## 工具索引

| Tool | Provider route | Description |
|---|---|---|
| `block_trade` | `akshare` | Get block trade (大宗交易) data: daily trade detail with buyer/seller broker, daily stock summary with discount rate, industry aggregation, broker success-rate ranking, and active stock tracking. Supports date range and period-based queries. |
| `capital_flow` | `akshare` | Get capital flow data: market-level, individual stock, or sector (industry/concept) fund flow ranking. |
| `convertible_bond` | `akshare` | Get convertible bond (可转债) data: real-time snapshot with double-low/premium/YTM, call/redeem monitoring, and bond index history. Supports double-low strategy screening and call-status filtering. |
| `derivatives_data` | `akshare` | Get derivatives data: a sample of Sina PTA futures quotes, daily futures history for a selected symbol, SSE/SZSE option contract lists, and QVIX for supported underlyings. |
| `disclosure_calendar` | `akshare` | Get disclosure calendar (披露日历): financial report disclosure schedule with first-scheduled date, change history, and actual disclosure date. Filter by market, period, status (disclosed/pending/changed). |
| `dividend_rank` | `akshare` | Get dividend data (股息率/分红排名): market-wide historical dividend ranking by cumulative/average yield, per-report-period dividend plan with yield/EPS/BVPS, and per-stock historical dividend detail. Supports sorting and filtering. |
| `dragon_tiger` | `akshare` | Get dragon-tiger board (龙虎榜) data: daily listed stocks with buy/sell detail, institution participation, active broker tracking, broker success-rate ranking, and stock board statistics. |
| `earnings_quality` | `akshare` | Evaluate earnings quality from financial snapshot (deduct ratio, growth consistency, cash conversion, ROE, leverage). |
| `etf_snapshot` | `akshare` | Get ETF market snapshot: real-time quotes with IOPV/discount rate/main net inflow, ETF share/scale, and NAV history. Supports full-market sorting and discount-rate filtering. |
| `event_calendar` | `zhitu` | Build event timeline (dividend/unlock/profit) for one or more stocks. |
| `fund_flow` | `akshare` | Get fund flow data (主力资金流向): Shanghai/Shenzhen market and individual stock daily series from Eastmoney, and industry rankings from THS through AKShare. |
| `hot_theme_tracker` | `composite: zhitu, akshare` | Track hot themes by combining sector rotation and pool snapshots. |
| `index_compose` | `akshare` | Get index constituents and weights for index benchmarking/enhanced strategy construction. |
| `index_enhance` | `composite: akshare, zhitu` | Compare an enhanced top-constituent portfolio against its benchmark index: benchmark return, weighted/equal enhanced return, excess return, member contribution and outperform/underperform counts. |
| `industry_chain` | `akshare` | Get industry chain data (产业链上下游): THS industry board summary with change/inflow/leaders, concept board summary with driver events/leaders. For understanding sector relationships and theme tracking. |
| `industry_valuation_rank` | `composite: zhitu, akshare` | Rank primary sectors by valuation percentile using member stock PE/PB aggregation. |
| `insider_trade` | `akshare` | Get insider/shareholder trade data (高管增减持): top 10 free-float shareholders with holding changes, and historical insider trade records (buy/sell by executives/controlling shareholders). Single-stock query. |
| `institute_hold` | `akshare` | Get institute holding (机构持仓) data: quarterly market-wide summary with institution count and holding ratio changes, and per-stock detail with individual institution breakdown. Supports auto-quarter detection. |
| `limit_stat` | `akshare` | Get limit statistics for a trading day: seal rate, consecutive board distribution, broken limit count, yesterday-continue rate, sector breakdown. |
| `limit_up_pool` | `akshare` | Get limit-up/limit-down pool analysis (涨停/跌停股池历史分析): limit-up, limit-down, strong/continuous, previous-day limit performance, sub-new, and broken-limit pools by trade date. EastMoney source. |
| `macro_indicator` | `akshare` | Get macro economic indicators (CPI/PPI/PMI/GDP/LPR/M2/etc.) for CN/USA/Euro/Global regions. Supports latest value, history, calendar, and overview modes. |
| `margin_trading` | `akshare` | Get margin trading (融资融券) data: market-level summary with financing/securities balance, and stock-level detail with financing buy/sell and securities volume. Supports SSE/SZSE exchanges. |
| `market_brief` | `composite: zhitu, akshare` | Generate a compact market brief by combining overview and pool data. |
| `market_overview` | `zhitu, akshare` | Get high-level overview of China market major indices. |
| `market_pool` | `zhitu, akshare` | Get market pools such as limit-up, limit-down, strong, sub-new, and broken-limit stocks. |
| `money_rate` | `akshare` | Get money market rates (货币市场利率): SHIBOR full-term curve (O/N~1Y), interbank rate by tenor, repo fixing rates (FR/FDR). Supports latest and historical modes. |
| `multi_timeframe_review` | `composite: zhitu, akshare` | Review a symbol across multiple timeframes and summarize alignment/conflicts. |
| `northbound` | `akshare` | Get northbound capital data: daily flow summary and historical trend. |
| `provider_health` | `composite: zhitu, akshare` | Run provider self checks for zhitu and akshare. |
| `sec_reveal` | `akshare` | Deep dragon-tiger seat reveal (龙虎榜机构席位深度): stock buy/sell seat detail, active broker seats, institution detail, and institution trace/ranking. EastMoney + Sina sources. |
| `sector_leaders` | `composite: zhitu, akshare` | Get leaders/followers/draggers snapshot for a sector. |
| `sector_lookup` | `zhitu` | Lookup sector lists and members. |
| `sector_review` | `composite: zhitu, akshare` | Generate a review summary for a sector by aggregating its member stocks. |
| `sector_rotation_review` | `composite: zhitu, akshare` | Compare multiple sectors and summarize cross-sector rotation signals. |
| `shareholder_change` | `akshare` | Get shareholder change data (股东变动): top 10 shareholders with holding changes per stock, and market-wide shareholder holding change summary (by shareholder type: fund/SSF/QFII/etc). Quarterly data. |
| `stock_candidate_scan` | `composite: zhitu, akshare` | Scan a stock universe and rank candidate setups. |
| `stock_compare` | `composite: zhitu, akshare` | Compare multiple stocks side-by-side (多股横向对比): real-time quote, PE/PB/market_cap valuation, financial indicators (ROE/margin/debt), dividend yield. 2-10 symbols, layered data loading minimizes API calls. |
| `stock_financial` | `akshare` | Get financial statement data for a stock: core metrics snapshot, history trend, and detailed income/balance/cashflow statements. |
| `stock_history` | `zhitu, akshare` | Get historical price bars for an instrument. |
| `stock_orderbook` | `zhitu` | Get order book data for supported instruments. |
| `stock_profile` | `zhitu` | Get company profile including basic info, dividends, unlocks, and quarterly profits. |
| `stock_quote` | `zhitu, akshare` | Get real-time quotes for one or more instruments. |
| `stock_repurchase` | `akshare` | Get stock repurchase data (回购明细): company buyback plans with price range, quantity, progress, and actual repurchase amount. Filter by progress status (董事会预案/股东大会通过/股东大会否决/实施中/停止实施/完成实施). |
| `stock_review` | `composite: akshare, zhitu` | Generate a review summary for a stock on a trade date or over a date range. |
| `stock_review_batch` | `composite: akshare, zhitu` | Batch review multiple stocks and rank the results for replay workflows. |
| `stock_screen` | `akshare` | Screen/filter A-share stocks by market, price range, change percent, volume, turnover, amplitude. Returns sorted results from real-time Sina source. Like a basic stock screener. |
| `stock_search` | `akshare, zhitu` | Search stocks, indices, funds, or sectors by keyword or code. |
| `stock_snapshot` | `composite: zhitu, akshare` | Get a bounded multi-source stock snapshot combining quote, recent history, financial summary, valuation, events, and risk tags; no trading actions. |
| `stock_warrant` | `akshare` | Get option snapshots: a limited ETF quote sample; commodity and index options require compatible AKShare endpoints. Check section_status for availability; quote freshness and field coverage are not guaranteed. |
| `technical_indicator` | `zhitu, akshare` | Get technical indicator series such as MACD, MA, BOLL, KDJ. |
| `trading_calendar` | `akshare` | Query China trading-day calendar for review and backtesting workflows. |
| `valuation_rank` | `composite: akshare, zhitu` | Rank stock valuation using PE/PB and combine with market valuation temperature (PE/PB quantiles, dividend yield). |
| `watchlist_review` | `composite: akshare, zhitu` | Review and prioritize a watchlist of symbols. |

## 统一说明

成功响应的顶层 `meta` 包含 freshness 和 `data_quality_v1`。freshness 的 `status=realtime` 只表示源数据带有时间级字段，不代表交易所当前处于交易时段。

常见错误：`INVALID_ARGUMENT`、`PROVIDER_TIMEOUT`、`PROVIDER_UNAVAILABLE`、`PROVIDER_AUTH_FAILED`、`UNSUPPORTED_MARKET`。

## 工具详情

### `block_trade`

Get block trade (大宗交易) data: daily trade detail with buyer/seller broker, daily stock summary with discount rate, industry aggregation, broker success-rate ranking, and active stock tracking. Supports date range and period-based queries.

Provider route: `akshare`; fallback: `none`

最小示例：

```json
{
  "include": [
    "daily_detail",
    "daily_stat"
  ],
  "period": "近一月",
  "industry_period": "近3日",
  "sort_by": "turnover",
  "descending": true,
  "provider": "akshare"
}
```

Input schema：

```json
{
  "properties": {
    "include": {
      "default": [
        "daily_detail",
        "daily_stat"
      ],
      "items": {
        "enum": [
          "daily_detail",
          "daily_stat",
          "industry_stat",
          "broker_rank",
          "active_stock"
        ],
        "type": "string"
      },
      "title": "Include",
      "type": "array"
    },
    "trade_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Trade Date"
    },
    "start_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Start Date"
    },
    "end_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "End Date"
    },
    "period": {
      "default": "近一月",
      "enum": [
        "近一月",
        "近三月",
        "近六月",
        "近一年"
      ],
      "title": "Period",
      "type": "string"
    },
    "industry_period": {
      "default": "近3日",
      "enum": [
        "近3日",
        "近5日",
        "近10日",
        "近30日"
      ],
      "title": "Industry Period",
      "type": "string"
    },
    "sort_by": {
      "default": "turnover",
      "enum": [
        "turnover",
        "discount_rate",
        "turnover_to_float_cap",
        "listed_count",
        "avg_return_5d"
      ],
      "title": "Sort By",
      "type": "string"
    },
    "descending": {
      "default": true,
      "title": "Descending",
      "type": "boolean"
    },
    "top_n": {
      "anyOf": [
        {
          "maximum": 500,
          "minimum": 1,
          "type": "integer"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Top N"
    },
    "provider": {
      "anyOf": [
        {
          "const": "akshare",
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "akshare",
      "title": "Provider"
    }
  },
  "title": "BlockTradeRequest",
  "type": "object"
}
```

### `capital_flow`

Get capital flow data: market-level, individual stock, or sector (industry/concept) fund flow ranking.

Provider route: `akshare`; fallback: `none`

大盘与个股的主力资金方向取所返回序列的最后一条记录。正净额为 `inflow`，负净额为 `outflow`，实测零为 `neutral`；没有有效净额时方向为 `null`（未知），不用更早记录替代。
大盘读取 `market_summary.main_inflow_direction`，个股读取 `main_inflow_direction`。

行业或概念资金流使用东财备用来源时，实测净额与涨跌幅的 0 仍返回 0；缺少可用数值的字段为 `null`，不把缺失当成持平或零净流入。

最小示例：

```json
{
  "flow_type": "market",
  "limit": 20,
  "sort_by": "net_amount",
  "descending": true,
  "allow_stale": false,
  "provider": "akshare"
}
```

Input schema：

```json
{
  "properties": {
    "flow_type": {
      "default": "market",
      "enum": [
        "market",
        "individual",
        "industry",
        "concept"
      ],
      "title": "Flow Type",
      "type": "string"
    },
    "symbol": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Symbol"
    },
    "start_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Start Date"
    },
    "end_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "End Date"
    },
    "limit": {
      "default": 60,
      "maximum": 500,
      "minimum": 1,
      "title": "Limit",
      "type": "integer"
    },
    "sort_by": {
      "default": "net_amount",
      "enum": [
        "net_amount",
        "inflow",
        "outflow",
        "sector_change_percent",
        "company_count"
      ],
      "title": "Sort By",
      "type": "string"
    },
    "descending": {
      "default": true,
      "title": "Descending",
      "type": "boolean"
    },
    "top_n": {
      "anyOf": [
        {
          "maximum": 200,
          "minimum": 1,
          "type": "integer"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Top N"
    },
    "allow_stale": {
      "default": false,
      "description": "Allow a clearly marked cached result when the upstream is unavailable",
      "title": "Allow Stale",
      "type": "boolean"
    },
    "provider": {
      "anyOf": [
        {
          "const": "akshare",
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "akshare",
      "title": "Provider"
    }
  },
  "title": "CapitalFlowRequest",
  "type": "object"
}
```

### `convertible_bond`

Get convertible bond (可转债) data: real-time snapshot with double-low/premium/YTM, call/redeem monitoring, and bond index history. Supports double-low strategy screening and call-status filtering.

Provider route: `akshare`; fallback: `none`

现券摘要中的“双低最低”只比较筛选后实际返回的样本（受 `top_n` 限制），与所选的展示排序无关。
缺失值不参与；并列时报告并列记录数，不指定唯一标的。这不是全市场排名或投资建议。

最小示例：

```json
{
  "include": [
    "spot"
  ],
  "sort_by": "double_low",
  "descending": false,
  "history_n": 60,
  "provider": "akshare"
}
```

Input schema：

```json
{
  "properties": {
    "include": {
      "default": [
        "spot"
      ],
      "items": {
        "enum": [
          "spot",
          "redeem",
          "index"
        ],
        "type": "string"
      },
      "title": "Include",
      "type": "array"
    },
    "sort_by": {
      "default": "double_low",
      "enum": [
        "double_low",
        "conv_premium",
        "ytm",
        "change_percent",
        "turnover",
        "remaining_years"
      ],
      "title": "Sort By",
      "type": "string"
    },
    "descending": {
      "default": false,
      "title": "Descending",
      "type": "boolean"
    },
    "top_n": {
      "anyOf": [
        {
          "maximum": 500,
          "minimum": 1,
          "type": "integer"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Top N"
    },
    "min_double_low": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "description": "双低下限",
      "title": "Min Double Low"
    },
    "max_double_low": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "description": "双低上限",
      "title": "Max Double Low"
    },
    "max_conv_premium": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "description": "溢价率上限筛选",
      "title": "Max Conv Premium"
    },
    "min_ytm": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "description": "到期收益率下限筛选",
      "title": "Min Ytm"
    },
    "call_status_filter": {
      "anyOf": [
        {
          "enum": [
            "all",
            "called",
            "near_call",
            "safe"
          ],
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "description": "强赎状态筛选",
      "title": "Call Status Filter"
    },
    "history_n": {
      "default": 60,
      "maximum": 500,
      "minimum": 1,
      "title": "History N",
      "type": "integer"
    },
    "provider": {
      "anyOf": [
        {
          "const": "akshare",
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "akshare",
      "title": "Provider"
    }
  },
  "title": "ConvertibleBondRequest",
  "type": "object"
}
```

### `derivatives_data`

Each requested section is independent; `option_list.SSE` and `option_list.SZSE` are reported separately in `section_status`. A provider error does not erase a successful peer. `empty` means that section returned no rows, while `ok` can still have no displayed rows after an option-side filter. `error` is not evidence of an empty market.
`futures_symbol` selects only `futures_hist`. The spot rows and headline change counts cover only the returned PTA sample. They neither identify main contracts nor measure the whole futures market.

Get derivatives data: a sample of Sina PTA futures quotes, daily futures history for a selected symbol, SSE/SZSE option contract lists, and QVIX for supported underlyings.

Provider route: `akshare`; fallback: `none`

最小示例：

```json
{
  "include": [
    "futures_spot",
    "qvix"
  ],
  "futures_symbol": "RB0",
  "option_exchange": "both",
  "qvix_underlying": "50etf",
  "history_n": 60,
  "option_type_filter": "all",
  "provider": "akshare"
}
```

Input schema：

```json
{
  "properties": {
    "include": {
      "default": [
        "futures_spot",
        "qvix"
      ],
      "items": {
        "enum": [
          "futures_spot",
          "futures_hist",
          "option_list",
          "qvix"
        ],
        "type": "string"
      },
      "title": "Include",
      "type": "array"
    },
    "futures_symbol": {
      "default": "RB0",
      "description": "仅用于 futures_hist 的期货合约代码，如 RB0、I0、AU0；futures_spot 当前仅取新浪 PTA 品种",
      "title": "Futures Symbol",
      "type": "string"
    },
    "option_exchange": {
      "default": "both",
      "description": "期权交易所选择",
      "enum": [
        "SSE",
        "SZSE",
        "both"
      ],
      "title": "Option Exchange",
      "type": "string"
    },
    "qvix_underlying": {
      "default": "50etf",
      "enum": [
        "50etf",
        "300etf",
        "500etf",
        "100etf",
        "50index",
        "300index",
        "1000index",
        "kcb",
        "cyb"
      ],
      "title": "Qvix Underlying",
      "type": "string"
    },
    "history_n": {
      "default": 60,
      "maximum": 500,
      "minimum": 1,
      "title": "History N",
      "type": "integer"
    },
    "option_type_filter": {
      "default": "all",
      "description": "认购/认沽筛选",
      "enum": [
        "all",
        "call",
        "put"
      ],
      "title": "Option Type Filter",
      "type": "string"
    },
    "provider": {
      "anyOf": [
        {
          "const": "akshare",
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "akshare",
      "title": "Provider"
    }
  },
  "title": "DerivativesDataRequest",
  "type": "object"
}
```

### `disclosure_calendar`

Get disclosure calendar (披露日历): financial report disclosure schedule with first-scheduled date, change history, and actual disclosure date. Filter by market, period, status (disclosed/pending/changed).

Provider route: `akshare`; fallback: `none`

`latest_schedule` 是最后一次有有效日期的预约，按第三次、第二次、第一次变更再到首次预约判断，不取最大的日历日期。可用 `sort_by=latest_schedule` 按此预约时间排序。任何有效变更都属于 `changed`；有预约且未观测到实际披露日期的记录属于 `pending`，不代表预约日仍在未来。

最小示例：

```json
{
  "market": "沪深京",
  "period": "auto",
  "sec_type": "stock",
  "status": "all",
  "sort_by": "first_schedule",
  "descending": false,
  "provider": "akshare"
}
```

Input schema：

```json
{
  "properties": {
    "market": {
      "default": "沪深京",
      "enum": [
        "沪深京",
        "深市",
        "沪市",
        "京市"
      ],
      "title": "Market",
      "type": "string"
    },
    "period": {
      "default": "auto",
      "description": "报告期：YYYY年报/YYYY一季/YYYY半年/YYYY三季，如 '2024年报'/'2025一季'，或 'auto'",
      "title": "Period",
      "type": "string"
    },
    "symbol": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Symbol"
    },
    "sec_type": {
      "default": "stock",
      "title": "Sec Type",
      "type": "string"
    },
    "status": {
      "default": "all",
      "enum": [
        "all",
        "disclosed",
        "pending",
        "changed"
      ],
      "title": "Status",
      "type": "string"
    },
    "sort_by": {
      "default": "first_schedule",
      "enum": [
        "first_schedule",
        "actual_date"
      ],
      "title": "Sort By",
      "type": "string"
    },
    "descending": {
      "default": false,
      "title": "Descending",
      "type": "boolean"
    },
    "top_n": {
      "anyOf": [
        {
          "maximum": 1000,
          "minimum": 1,
          "type": "integer"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Top N"
    },
    "provider": {
      "anyOf": [
        {
          "const": "akshare",
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "akshare",
      "title": "Provider"
    }
  },
  "title": "DisclosureCalendarRequest",
  "type": "object"
}
```

### `dividend_rank`

For the plan section, `progress` is the source label. Exact `实施分配` is a reported implementation stage, not verification of payout or account receipt. `progress_status` distinguishes this label, other reported stages, and unknown; `plan_progress_evidence` covers only the returned plan rows after filters/limits, not payout confirmation.

The detail summary counts returned rows with a source-reported positive cash dividend amount, not completed payouts. Neither the progress label nor an announcement, record, or ex-dividend date verifies payment or receipt.

Get dividend data (股息率/分红排名): market-wide historical dividend ranking by cumulative/average yield, per-report-period dividend plan with yield/EPS/BVPS, and per-stock historical dividend detail. Supports sorting and filtering.

Provider route: `akshare`; fallback: `none`

最小示例：

```json
{
  "include": [
    "rank",
    "plan"
  ],
  "report_date": "latest",
  "sec_type": "stock",
  "sort_by": "avg_annual_dividend",
  "descending": true,
  "provider": "akshare"
}
```

Input schema：

```json
{
  "properties": {
    "include": {
      "default": [
        "rank",
        "plan"
      ],
      "items": {
        "enum": [
          "rank",
          "plan",
          "detail"
        ],
        "type": "string"
      },
      "title": "Include",
      "type": "array"
    },
    "report_date": {
      "default": "latest",
      "enum": [
        "latest",
        "20241231",
        "20231231",
        "20221231",
        "20211231",
        "20201231"
      ],
      "title": "Report Date",
      "type": "string"
    },
    "symbol": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Symbol"
    },
    "sec_type": {
      "default": "stock",
      "title": "Sec Type",
      "type": "string"
    },
    "sort_by": {
      "default": "avg_annual_dividend",
      "enum": [
        "avg_annual_dividend",
        "total_dividend",
        "dividend_count",
        "dividend_yield",
        "cash_dividend_ratio",
        "eps"
      ],
      "title": "Sort By",
      "type": "string"
    },
    "descending": {
      "default": true,
      "title": "Descending",
      "type": "boolean"
    },
    "top_n": {
      "anyOf": [
        {
          "maximum": 500,
          "minimum": 1,
          "type": "integer"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Top N"
    },
    "provider": {
      "anyOf": [
        {
          "const": "akshare",
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "akshare",
      "title": "Provider"
    }
  },
  "title": "DividendRankRequest",
  "type": "object"
}
```

### `dragon_tiger`

龙虎榜摘要的上榜明细数按返回行计数，不是证券数量：同一证券可在不同日期或原因下重复出现。`top_n` 限制的是明细行数，不保证查询范围完整覆盖。

Get dragon-tiger board (龙虎榜) data: daily listed stocks with buy/sell detail, institution participation, active broker tracking, broker success-rate ranking, and stock board statistics.

Provider route: `akshare`; fallback: `none`

最小示例：

```json
{
  "include": [
    "daily_detail",
    "institution"
  ],
  "period": "近一月",
  "sort_by": "net_buy_amount",
  "descending": true,
  "provider": "akshare"
}
```

Input schema：

```json
{
  "properties": {
    "include": {
      "default": [
        "daily_detail",
        "institution"
      ],
      "items": {
        "enum": [
          "daily_detail",
          "institution",
          "active_broker",
          "broker_rank",
          "stock_stat"
        ],
        "type": "string"
      },
      "title": "Include",
      "type": "array"
    },
    "trade_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Trade Date"
    },
    "start_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Start Date"
    },
    "end_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "End Date"
    },
    "period": {
      "default": "近一月",
      "enum": [
        "近一月",
        "近三月",
        "近六月",
        "近一年"
      ],
      "title": "Period",
      "type": "string"
    },
    "sort_by": {
      "default": "net_buy_amount",
      "enum": [
        "net_buy_amount",
        "turnover_amount",
        "buy_amount",
        "inst_net_buy",
        "listed_count"
      ],
      "title": "Sort By",
      "type": "string"
    },
    "descending": {
      "default": true,
      "title": "Descending",
      "type": "boolean"
    },
    "top_n": {
      "anyOf": [
        {
          "maximum": 500,
          "minimum": 1,
          "type": "integer"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Top N"
    },
    "provider": {
      "anyOf": [
        {
          "const": "akshare",
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "akshare",
      "title": "Provider"
    }
  },
  "title": "DragonTigerRequest",
  "type": "object"
}
```

### `earnings_quality`

Evaluate earnings quality from financial snapshot (deduct ratio, growth consistency, cash conversion, ROE, leverage).

Provider route: `akshare`; fallback: `none`

最小示例：

```json
{
  "symbol": "600519.SH",
  "provider": "akshare"
}
```

Input schema：

```json
{
  "properties": {
    "symbol": {
      "minLength": 1,
      "title": "Symbol",
      "type": "string"
    },
    "provider": {
      "anyOf": [
        {
          "const": "akshare",
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "akshare",
      "title": "Provider"
    }
  },
  "required": [
    "symbol"
  ],
  "title": "EarningsQualityRequest",
  "type": "object"
}
```

### `etf_snapshot`

Get ETF market snapshot: real-time quotes with IOPV/discount rate/main net inflow, ETF share/scale, and NAV history. Supports full-market sorting and discount-rate filtering.

Provider route: `akshare`; fallback: `none`

摘要中的最高主力净流入仅比较本次实际返回的 ETF，独立于显示排序；不代表全市场最高。正净流入记录的交易日期不同或缺失时，不作最高比较。同一日期并列时会明确标注。

最小示例：

```json
{
  "include": [
    "spot"
  ],
  "sort_by": "turnover",
  "descending": true,
  "top_n": 20,
  "history_n": 30,
  "provider": "akshare"
}
```

Input schema：

```json
{
  "properties": {
    "include": {
      "default": [
        "spot"
      ],
      "items": {
        "enum": [
          "spot",
          "scale",
          "nav"
        ],
        "type": "string"
      },
      "title": "Include",
      "type": "array"
    },
    "symbol": {
      "anyOf": [
        {
          "minLength": 1,
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Symbol"
    },
    "sort_by": {
      "default": "turnover",
      "enum": [
        "turnover",
        "change_percent",
        "discount_rate",
        "main_net_inflow",
        "volume",
        "total_market_cap"
      ],
      "title": "Sort By",
      "type": "string"
    },
    "descending": {
      "default": true,
      "title": "Descending",
      "type": "boolean"
    },
    "top_n": {
      "default": 20,
      "maximum": 200,
      "minimum": 1,
      "title": "Top N",
      "type": "integer"
    },
    "min_discount": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "description": "折价率下限筛选（负数=折价）",
      "title": "Min Discount"
    },
    "max_discount": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "description": "溢价率上限筛选（正数=溢价）",
      "title": "Max Discount"
    },
    "history_n": {
      "default": 30,
      "maximum": 500,
      "minimum": 1,
      "title": "History N",
      "type": "integer"
    },
    "provider": {
      "anyOf": [
        {
          "const": "akshare",
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "akshare",
      "title": "Provider"
    }
  },
  "title": "ETFSnapshotRequest",
  "type": "object"
}
```

### `event_calendar`

Build event timeline (dividend/unlock/profit) for one or more stocks.

Provider route: `zhitu`; fallback: `none`

同一证券的公司名称、分红、解禁及利润数据独立获取。单个分项不可用时，其他已取得的事件仍返回，并用
`partial_failure`、`errors` 和 `meta.per_symbol[].sections` 区分已有数据、上游返回空记录及请求失败。
`schedule_coverage` 仅表示已请求的分红/解禁来源是否都已响应，不保证发行人全部日程已公布；来源不全时，
`next_event_only` 返回的只是可用来源中已知的最近事件。
`data.meta.as_of_date` 是服务端按上海时区计算的日期，用于筛选当天及之后的已知安排，不是数据源的更新时间。
没有来源时效证据时，响应外层 `meta.freshness.as_of` 为 `null`；报告期、公告日或安排日不代替来源时效。
解禁数量与解禁股流通市值保留 [`stock_profile` 的来源单位](#stock_profile)，安排日不表示已成交。
完整分红时间线上，日期依次取可解析的除权除息日、股权登记日或公告日，并注明选用的日期类型。日期先确定再按查询区间筛选；有效的高优先级日期落在区间外时，不改用低优先级日期。原始分红字段仍保留。

最小示例：

```json
{
  "symbols": [
    "600519.SH"
  ],
  "next_event_only": false,
  "provider": "zhitu"
}
```

Input schema：

```json
{
  "properties": {
    "symbols": {
      "items": {
        "type": "string"
      },
      "maxItems": 100,
      "minItems": 1,
      "title": "Symbols",
      "type": "array"
    },
    "event_types": {
      "anyOf": [
        {
          "items": {
            "enum": [
              "dividend",
              "unlock",
              "profit"
            ],
            "type": "string"
          },
          "type": "array"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Event Types"
    },
    "start_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Start Date"
    },
    "end_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "End Date"
    },
    "next_event_only": {
      "default": false,
      "title": "Next Event Only",
      "type": "boolean"
    },
    "event_priority": {
      "anyOf": [
        {
          "items": {
            "enum": [
              "dividend",
              "unlock",
              "profit"
            ],
            "type": "string"
          },
          "type": "array"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Event Priority"
    },
    "provider": {
      "anyOf": [
        {
          "const": "zhitu",
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "zhitu",
      "title": "Provider"
    }
  },
  "required": [
    "symbols"
  ],
  "title": "EventCalendarRequest",
  "type": "object"
}
```

### `fund_flow`

Get fund flow data (主力资金流向): Shanghai/Shenzhen market and individual stock daily series from Eastmoney, and industry rankings from THS through AKShare.

Provider route: `akshare`; fallback: `none`

沪深市场和个股时序按有效日期排序，`top_n` 只选择最近的有日期记录。不设上限时仍返回无日期记录，并在 `meta.unknown_date_count` 中单独计数。市场摘要仅描述最近一个可核验日期的主力净额，不代表多日累计；当天净额缺失不使用旧值，实际零值也不标作净流出。

行业榜单的 `change_pct` 对应所选周期。选择 `3日`、`5日` 或 `10日` 时使用同花顺的阶段涨跌幅（例如 `3.5%` 返回 `3.5`）；若该周期涨跌幅缺失则为 `null`，不拿即时涨跌幅代替。

最小示例：

```json
{
  "include": [
    "market",
    "industry"
  ],
  "period": "即时",
  "sort_by": "net_inflow",
  "descending": true,
  "provider": "akshare"
}
```

Input schema：

```json
{
  "properties": {
    "include": {
      "default": [
        "market",
        "industry"
      ],
      "items": {
        "enum": [
          "market",
          "industry",
          "stock"
        ],
        "type": "string"
      },
      "title": "Include",
      "type": "array"
    },
    "period": {
      "default": "即时",
      "enum": [
        "即时",
        "3日",
        "5日",
        "10日"
      ],
      "title": "Period",
      "type": "string"
    },
    "symbol": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "description": "Stock code required when include='stock', e.g. 600519",
      "title": "Symbol"
    },
    "sort_by": {
      "default": "net_inflow",
      "enum": [
        "net_inflow",
        "inflow",
        "change_pct"
      ],
      "title": "Sort By",
      "type": "string"
    },
    "descending": {
      "default": true,
      "title": "Descending",
      "type": "boolean"
    },
    "top_n": {
      "anyOf": [
        {
          "maximum": 200,
          "minimum": 1,
          "type": "integer"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Top N"
    },
    "provider": {
      "anyOf": [
        {
          "const": "akshare",
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "akshare",
      "title": "Provider"
    }
  },
  "title": "FundFlowRequest",
  "type": "object"
}
```

### `hot_theme_tracker`

Track hot themes by combining sector rotation and pool snapshots.

Provider mode: `composite`; providers: `zhitu, akshare`

主题评分只比较本次返回且六项评分数据均可用的主题。真实的 0 参与计算；缺项或非有限值不会以 0 或中立值补齐。
这类主题仍保留在 `themes` 的末尾，`theme_score` 和 `theme_label` 为 `null`，`missing_score_components` 列出不可用的评分项。
`reviewed_count` 包含这些主题，`scored_count` 只统计可评分主题；排名和分组不包含未评分主题。

最小示例：

```json
{
  "sector_type": "primary",
  "adjust": "none",
  "provider": "zhitu",
  "sort_by": "avg_relative_strength",
  "descending": true,
  "top_n": 5,
  "sector_limit": 10,
  "member_limit": 20,
  "member_top_n": 3,
  "pool_top_n": 5,
  "include_pool_snapshot": true
}
```

Input schema：

```json
{
  "properties": {
    "sector_names": {
      "anyOf": [
        {
          "items": {
            "type": "string"
          },
          "maxItems": 20,
          "type": "array"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Sector Names"
    },
    "sector_type": {
      "default": "primary",
      "enum": [
        "concept",
        "primary"
      ],
      "title": "Sector Type",
      "type": "string"
    },
    "watch_name": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Watch Name"
    },
    "trade_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Trade Date"
    },
    "start_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Start Date"
    },
    "end_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "End Date"
    },
    "adjust": {
      "default": "none",
      "enum": [
        "none",
        "qfq",
        "hfq"
      ],
      "title": "Adjust",
      "type": "string"
    },
    "provider": {
      "anyOf": [
        {
          "const": "zhitu",
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "zhitu",
      "title": "Provider"
    },
    "sort_by": {
      "default": "avg_relative_strength",
      "enum": [
        "avg_relative_strength",
        "avg_return",
        "positive_ratio",
        "stronger_ratio",
        "sentiment_score",
        "rotation_score"
      ],
      "title": "Sort By",
      "type": "string"
    },
    "descending": {
      "default": true,
      "title": "Descending",
      "type": "boolean"
    },
    "top_n": {
      "default": 5,
      "maximum": 20,
      "minimum": 1,
      "title": "Top N",
      "type": "integer"
    },
    "sector_limit": {
      "default": 10,
      "maximum": 30,
      "minimum": 2,
      "title": "Sector Limit",
      "type": "integer"
    },
    "member_limit": {
      "default": 20,
      "maximum": 200,
      "minimum": 1,
      "title": "Member Limit",
      "type": "integer"
    },
    "member_top_n": {
      "default": 3,
      "maximum": 10,
      "minimum": 1,
      "title": "Member Top N",
      "type": "integer"
    },
    "pool_top_n": {
      "default": 5,
      "maximum": 20,
      "minimum": 1,
      "title": "Pool Top N",
      "type": "integer"
    },
    "include_pool_snapshot": {
      "default": true,
      "title": "Include Pool Snapshot",
      "type": "boolean"
    },
    "min_relative_strength": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Min Relative Strength"
    },
    "min_return": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Min Return"
    },
    "max_drawdown_limit": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Max Drawdown Limit"
    },
    "min_volume_ratio": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Min Volume Ratio"
    }
  },
  "title": "HotThemeTrackerRequest",
  "type": "object"
}
```

### `index_compose`

Get index constituents and weights for index benchmarking/enhanced strategy construction. CSI rows must identify the requested index. If the weight workbook is unavailable or has no matching members, the same CSI index may fall back to the constituents-only workbook without weights. `endpoint_evidence` reports which workbooks were used and which rows were discarded; it does not establish whole-index or historical completeness.

`summary.as_of_date` 只在本次返回的所有成分行都有同一有效日期时给出。若日期不一致或无法核验，则为 `null`；这时权重只汇总返回样本，不能当作同日或全指数权重。

Provider route: `akshare`; fallback: `none`

最小示例：

```json
{
  "index_code": "example",
  "include_weight": true,
  "sort_by": "weight",
  "descending": true,
  "provider": "akshare"
}
```

Input schema：

```json
{
  "properties": {
    "index_code": {
      "minLength": 1,
      "title": "Index Code",
      "type": "string"
    },
    "top_n": {
      "anyOf": [
        {
          "maximum": 1000,
          "minimum": 1,
          "type": "integer"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Top N"
    },
    "include_weight": {
      "default": true,
      "title": "Include Weight",
      "type": "boolean"
    },
    "sort_by": {
      "default": "weight",
      "enum": [
        "weight",
        "symbol"
      ],
      "title": "Sort By",
      "type": "string"
    },
    "descending": {
      "default": true,
      "title": "Descending",
      "type": "boolean"
    },
    "provider": {
      "anyOf": [
        {
          "const": "akshare",
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "akshare",
      "title": "Provider"
    }
  },
  "required": [
    "index_code"
  ],
  "title": "IndexComposeRequest",
  "type": "object"
}
```

### `index_enhance`

Compare an enhanced top-constituent portfolio against its benchmark index: benchmark return, weighted/equal enhanced return, excess return, member contribution and outperform/underperform counts.

Provider mode: `composite`; providers: `akshare, zhitu`

`weighting=weight` 只用本次返回且同时有正指数权重与有效报价涨跌幅的成分计算样本收益，不代表整个指数。
没有可用权重时，增强收益和超额收益为 `null`，不自动改为等权；需要等权时显式指定 `weighting=equal`。
`meta.weighting_coverage` 区分不可用、部分返回样本可用及整个返回样本可用，不表示全指数覆盖率。

如果返回成分的有效涨跌幅报价与基准最后一条日线的已知日期不一致，保留各自收益，不计算超额收益。日期和原因见 `meta`，`compared_member_count` 为 0，不代表持平。同一日期也不证明报价与基准是同一时刻采集的。
没有已知日期冲突、但基准或参与成分比较的有限涨跌幅报价日期无法核实时，数值保留为日期未核实的快照估算；日期及缺失报价数见 `meta.comparison_date_evidence`，权重覆盖率仍只代表数值样本覆盖。

最小示例：

```json
{
  "index_code": "example",
  "top_n": 50,
  "weighting": "weight",
  "provider": "akshare"
}
```

Input schema：

```json
{
  "properties": {
    "index_code": {
      "description": "Index code, e.g. 000300 or 000300.SH",
      "minLength": 1,
      "title": "Index Code",
      "type": "string"
    },
    "top_n": {
      "default": 50,
      "description": "Top-weight constituents used as the enhanced sample",
      "maximum": 300,
      "minimum": 1,
      "title": "Top N",
      "type": "integer"
    },
    "weighting": {
      "default": "weight",
      "description": "Use index weights or equal weights for the sample portfolio",
      "enum": [
        "weight",
        "equal"
      ],
      "title": "Weighting",
      "type": "string"
    },
    "start_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "description": "Optional YYYYMMDD start date for benchmark history lookup",
      "title": "Start Date"
    },
    "end_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "description": "Optional YYYYMMDD end date for benchmark history lookup",
      "title": "End Date"
    },
    "provider": {
      "anyOf": [
        {
          "const": "akshare",
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "akshare",
      "title": "Provider"
    }
  },
  "required": [
    "index_code"
  ],
  "title": "IndexEnhanceRequest",
  "type": "object"
}
```

### `industry_chain`

Get industry chain data (产业链上下游): THS industry board summary with change/inflow/leaders, concept board summary with driver events/leaders. For understanding sector relationships and theme tracking.

Provider route: `akshare`; fallback: `none`

最小示例：

```json
{
  "include": [
    "industry_list"
  ],
  "sort_by": "change_pct",
  "descending": true,
  "provider": "akshare"
}
```

Input schema：

```json
{
  "properties": {
    "include": {
      "default": [
        "industry_list"
      ],
      "items": {
        "enum": [
          "industry_list",
          "concept_list"
        ],
        "type": "string"
      },
      "title": "Include",
      "type": "array"
    },
    "sort_by": {
      "default": "change_pct",
      "enum": [
        "change_pct",
        "net_inflow",
        "turnover",
        "volume",
        "up_count"
      ],
      "title": "Sort By",
      "type": "string"
    },
    "descending": {
      "default": true,
      "title": "Descending",
      "type": "boolean"
    },
    "top_n": {
      "anyOf": [
        {
          "maximum": 200,
          "minimum": 1,
          "type": "integer"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Top N"
    },
    "provider": {
      "anyOf": [
        {
          "const": "akshare",
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "akshare",
      "title": "Provider"
    }
  },
  "title": "IndustryChainRequest",
  "type": "object"
}
```

### `industry_valuation_rank`

Valuation labels compare only the returned metric observations within the requested industry sample. Equal median P/E or P/B values share a rank and midpoint percentile; absent or non-finite observations do not change the metric distributions. This is not a whole-market valuation or a recommendation.

每个行业的 `extra.valuation_evidence` 说明估值实际用了多少条观测，和行情覆盖数 `quote_coverage_count` 不同：
`pe_observed_count` 是有限 PE 的条数，也是 `pe_positive_ratio` 的分母（包含 0 和负值）；`pe_positive_count` 是算 PE 均值和中位数的正 PE 条数；
`pb_observed_count` 是算 PB 均值、中位数及 `pb_below_one_ratio` 的有限 PB 条数。0 条表示返回样本没有该类观测，不代表全行业没有数据。

Rank primary sectors by valuation percentile using member stock PE/PB aggregation.

Provider mode: `composite`; providers: `zhitu, akshare`

最小示例：

```json
{
  "sector_names": [
    "银行",
    "证券"
  ],
  "sector_type": "primary",
  "sort_by": "pe_median",
  "descending": false,
  "member_limit": 200,
  "provider": "zhitu"
}
```

Input schema：

```json
{
  "properties": {
    "sector_names": {
      "items": {
        "type": "string"
      },
      "maxItems": 30,
      "minItems": 1,
      "title": "Sector Names",
      "type": "array"
    },
    "sector_type": {
      "default": "primary",
      "enum": [
        "concept",
        "primary"
      ],
      "title": "Sector Type",
      "type": "string"
    },
    "sort_by": {
      "default": "pe_median",
      "enum": [
        "pe_median",
        "pb_median",
        "valuation_percentile",
        "quote_coverage_count"
      ],
      "title": "Sort By",
      "type": "string"
    },
    "descending": {
      "default": false,
      "title": "Descending",
      "type": "boolean"
    },
    "top_n": {
      "anyOf": [
        {
          "maximum": 30,
          "minimum": 1,
          "type": "integer"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Top N"
    },
    "member_limit": {
      "default": 200,
      "maximum": 500,
      "minimum": 10,
      "title": "Member Limit",
      "type": "integer"
    },
    "provider": {
      "anyOf": [
        {
          "enum": [
            "zhitu",
            "akshare"
          ],
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "zhitu",
      "title": "Provider"
    }
  },
  "required": [
    "sector_names"
  ],
  "title": "IndustryValuationRankRequest",
  "type": "object"
}
```

### `insider_trade`

The quarter only selects the top-10 floating holders report. Insider trade announcements still use their independent latest-history endpoint. A completed quarter is a request, not proof of publication.

十大流通股东小结只统计返回记录：依据[东方财富的持股增减(股)和变动比例](https://emweb.securities.eastmoney.com/ShareholderResearch/)，将新进、持股变化和不变分开；缺少依据或数值方向冲突标为未知。只有比例为 0 不证明持股数未变；不把持股变化当作交易公告。

Get insider/shareholder trade data (高管增减持): top 10 free-float shareholders with holding changes, and historical insider trade records (buy/sell by executives/controlling shareholders). Single-stock query.

Provider route: `akshare`; fallback: `none`

最小示例：

```json
{
  "include": [
    "top10",
    "change"
  ],
  "symbol": "600519.SH",
  "sec_type": "stock",
  "quarter": "auto",
  "provider": "akshare"
}
```

Input schema：

```json
{
  "properties": {
    "include": {
      "default": [
        "top10",
        "change"
      ],
      "items": {
        "enum": [
          "top10",
          "change"
        ],
        "type": "string"
      },
      "title": "Include",
      "type": "array"
    },
    "symbol": {
      "title": "Symbol",
      "type": "string"
    },
    "sec_type": {
      "default": "stock",
      "title": "Sec Type",
      "type": "string"
    },
    "quarter": {
      "default": "auto",
      "description": "auto or completed Shanghai reporting quarter YYYYQ from 2024 Q1 onward. A valid date does not guarantee published data.",
      "pattern": "^(auto|[0-9]{4}[1-4])$",
      "title": "Quarter",
      "type": "string"
    },
    "top_n": {
      "anyOf": [
        {
          "maximum": 50,
          "minimum": 1,
          "type": "integer"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Top N"
    },
    "provider": {
      "anyOf": [
        {
          "const": "akshare",
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "akshare",
      "title": "Provider"
    }
  },
  "required": [
    "symbol"
  ],
  "title": "InsiderTradeRequest",
  "type": "object"
}
```

### `institute_hold`

Get institute holding (机构持仓) data: quarterly market-wide summary with institution count and holding ratio changes, and per-stock detail with individual institution breakdown. Supports auto-quarter detection.

Provider route: `akshare`; fallback: `none`

最小示例：

```json
{
  "include": [
    "summary"
  ],
  "quarter": "auto",
  "sec_type": "stock",
  "sort_by": "institute_count",
  "descending": true,
  "provider": "akshare"
}
```

Input schema：

```json
{
  "properties": {
    "include": {
      "default": [
        "summary"
      ],
      "items": {
        "enum": [
          "summary",
          "detail"
        ],
        "type": "string"
      },
      "title": "Include",
      "type": "array"
    },
    "quarter": {
      "default": "auto",
      "enum": [
        "auto",
        "20261",
        "20254",
        "20253",
        "20252",
        "20251",
        "20244",
        "20243",
        "20242",
        "20241"
      ],
      "title": "Quarter",
      "type": "string"
    },
    "symbol": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Symbol"
    },
    "sec_type": {
      "default": "stock",
      "title": "Sec Type",
      "type": "string"
    },
    "sort_by": {
      "default": "institute_count",
      "enum": [
        "institute_count",
        "hold_ratio",
        "hold_ratio_change",
        "float_ratio",
        "float_ratio_change"
      ],
      "title": "Sort By",
      "type": "string"
    },
    "descending": {
      "default": true,
      "title": "Descending",
      "type": "boolean"
    },
    "top_n": {
      "anyOf": [
        {
          "maximum": 500,
          "minimum": 1,
          "type": "integer"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Top N"
    },
    "provider": {
      "anyOf": [
        {
          "const": "akshare",
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "akshare",
      "title": "Provider"
    }
  },
  "title": "InstituteHoldRequest",
  "type": "object"
}
```

### `limit_stat`

Get limit statistics for a trading day: seal rate, consecutive board distribution, broken limit count, yesterday-continue rate, sector breakdown.

Provider route: `akshare`; fallback: `none`

“昨涨停今继续”只按昨日涨停池与今日涨停池的证券代码交集计算，不使用固定涨幅阈值。在 `include` 中同时请求 `summary` 和 `previous_day` 才能获得该指标；未请求昨日池、返回空池但无法区分数据缺失、或无法匹配代码时，相关未知指标为 `null`。两个都有记录且确定没有交集时才报告 0。未来日期不查询数据。

最小示例：

```json
{
  "include": [
    "summary",
    "limit_up",
    "broken_limit",
    "previous_day"
  ],
  "provider": "akshare"
}
```

Input schema：

```json
{
  "properties": {
    "trade_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Trade Date"
    },
    "include": {
      "default": [
        "summary",
        "limit_up",
        "broken_limit",
        "previous_day"
      ],
      "items": {
        "enum": [
          "summary",
          "limit_up",
          "broken_limit",
          "previous_day",
          "limit_down"
        ],
        "type": "string"
      },
      "title": "Include",
      "type": "array"
    },
    "min_consecutive_boards": {
      "anyOf": [
        {
          "maximum": 50,
          "minimum": 1,
          "type": "integer"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Min Consecutive Boards"
    },
    "top_n": {
      "anyOf": [
        {
          "maximum": 500,
          "minimum": 1,
          "type": "integer"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Top N"
    },
    "provider": {
      "anyOf": [
        {
          "const": "akshare",
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "akshare",
      "title": "Provider"
    }
  },
  "title": "LimitStatRequest",
  "type": "object"
}
```

### `limit_up_pool`

Get limit-up/limit-down pool analysis (涨停/跌停股池历史分析): limit-up, limit-down, strong/continuous, previous-day limit performance, sub-new, and broken-limit pools by trade date. EastMoney source.

Provider route: `akshare`; fallback: `none`

`sentiment.previous_up_ratio` 是完整昨日涨停股池中的续涨比例，仅当股池非空且每只股票都有可核实的今日涨跌幅时才返回。平盘（实际 0%）计为已观测，缺失不算平盘或下跌。`previous_observed_change_count` 与 `previous_missing_change_count` 描述完整股池，不受 `top_n` 影响；已返回空池时两者均为 0，未查询时均为 `null`。

最小示例：

```json
{
  "include": [
    "limit_up",
    "limit_down",
    "strong"
  ],
  "provider": "akshare"
}
```

Input schema：

```json
{
  "properties": {
    "include": {
      "default": [
        "limit_up",
        "limit_down",
        "strong"
      ],
      "items": {
        "enum": [
          "limit_up",
          "limit_down",
          "strong",
          "previous",
          "sub_new",
          "broken"
        ],
        "type": "string"
      },
      "title": "Include",
      "type": "array"
    },
    "trade_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "description": "YYYYMMDD, defaults to today",
      "title": "Trade Date"
    },
    "top_n": {
      "anyOf": [
        {
          "maximum": 500,
          "minimum": 1,
          "type": "integer"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Top N"
    },
    "provider": {
      "anyOf": [
        {
          "const": "akshare",
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "akshare",
      "title": "Provider"
    }
  },
  "title": "LimitUpPoolRequest",
  "type": "object"
}
```

### `macro_indicator`

Get macro economic indicators (CPI/PPI/PMI/GDP/LPR/M2/etc.) for CN/USA/Euro/Global regions. Supports latest value, history, calendar, and overview modes.

Provider route: `akshare` or `nbs` for official China headline CPI; no fallback between them.

新增信贷按[数据源的统计月份](https://data.eastmoney.com/cjsj/xzxd.html)排序，保留原月份标签；存准率按[公布日](https://data.eastmoney.com/cjsj/ckzbj.html)，不是生效日。日期无法识别的行可留在历史中，但不替代可确认的最新值，也不用于两期方向。

这两项直接查询可以限定日期。新增信贷匹配起止日期所在的月份（含首尾月）；例如 11 月 15 日至 17 日仍匹配 11 月统计值，不代表这三天的日度数据。存准率匹配公布日（含首尾日）；不能核实月份或日期的记录不纳入有界结果。

**中国 CPI：** 省略 `provider` 或使用 `nbs`，`cn:cpi`（同比）和 `cn:cpi_m`（环比）读取[国家统计局数据发布归档](https://www.stats.gov.cn/sj/zxfb/)中近期已公布的全国居民消费价格。日期筛选以北京时间实际发布日期为准，观测包含统计月份 `period`、发布时间 `published_at` 和 `source_url`。归档扫描限前三页及最多三期，`coverage` 的两端是已核实的实际发布日期，不保证中间连续。`unverified_periods` 是已索引但未核实的统计月份；`unindexed_period_ranges` 列出本次选中的统计月份之间未索引的月份区间（含首尾，跨年有效），只描述此次有界归档，不代表这些月份未发布，也不会推断最早或最近月份边界之外的缺口。两者是归档观察结果，不随请求的发布日期筛选改变。该数据源不提供预测、预期差或未来日程。中国概览默认逐项标记 CPI 的国家统计局来源；明确指定 `akshare` 不会自动换源。默认配置下才会自动选择固定的国家统计局 HTTPS 归档；`AKSHARE_ENABLED=false` 阻止自动使用该路径，仍可显式选择 `nbs`。设置 `NBS_CPI_ENABLED=false` 可完全禁用国家统计局 CPI 请求。

**数据可用性：** AKShare [1.20.42 变更记录](https://github.com/akfamily/akshare/blob/main/docs/changelog.md#12042-fix-remove-84-discontinued-jin10-macro-interfaces-and-rename-66-macro-interfaces)确认下列指标使用的旧金十数据源已停更：

- 中国：`cpi`、`cpi_m`、`ppi`、`pmi`、`pmi_non`、`pmi_cx`、`pmi_cx_svc`、`gdp`、`m2`、`exports`、`imports`、`fx_reserves`。
- 美国：`core_cpi`、`non_farm`、`pmi`、`jobless`、`rate`、`gdp`、`retail`；美国总体 `cpi` 不受此项变更影响。
- 欧元区：`cpi`、`pmi`、`rate`。

使用 `akshare` 直接查询上述指标会返回不可重试的 `PROVIDER_DISCONTINUED`，即使较旧 AKShare 仍能调用旧接口也不返回停更记录。概览仍返回可用指标，在 `unavailable` 中按指标标记已停更的数据源；`overview._errors` 仍提供文本说明。除上述国家统计局 CPI 路径外，不使用未经验证的替代源。其余指标不因这项停更而禁用，但仍取决于实际数据源和 AKShare 版本。

最小示例：

```json
{
  "indicator": "cpi",
  "region": "usa",
  "include": [
    "latest"
  ],
  "history_n": 12,
  "provider": "akshare"
}
```

Input schema：

```json
{
  "properties": {
    "indicator": {
      "minLength": 1,
      "title": "Indicator",
      "type": "string"
    },
    "region": {
      "default": "cn",
      "enum": [
        "cn",
        "usa",
        "euro",
        "global"
      ],
      "title": "Region",
      "type": "string"
    },
    "include": {
      "default": [
        "latest"
      ],
      "items": {
        "enum": [
          "latest",
          "history",
          "calendar",
          "overview"
        ],
        "type": "string"
      },
      "title": "Include",
      "type": "array"
    },
    "history_n": {
      "default": 12,
      "maximum": 500,
      "minimum": 1,
      "title": "History N",
      "type": "integer"
    },
    "start_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Start Date"
    },
    "end_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "End Date"
    },
    "provider": {
      "anyOf": [
        {
          "const": "akshare",
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "akshare",
      "title": "Provider"
    }
  },
  "required": [
    "indicator"
  ],
  "title": "MacroIndicatorRequest",
  "type": "object"
}
```

### `margin_trading`

Get margin trading (融资融券) data: market-level summary with financing/securities balance, and stock-level detail with financing buy/sell and securities volume. Supports SSE/SZSE exchanges.

Provider route: `akshare`; fallback: `none`

结构化金额保留数据源原始数值，请结合 `amount_unit` 读取：上交所汇总、两市明细为 `CNY`（元），深交所汇总为 `CNY_100M`（亿元）。深交所汇总的融券数量是 `shares_or_units_100M`（亿股/亿份），明细为 `shares_or_units`，不自动换算。文字摘要分交易所显示，不合并为全市场余额。

明确指定日期或区间时，上交所汇总只使用实际观测日期落在请求范围内的记录（包含端点）。来源返回了记录但日期全部不在范围内或无法核实，会标记该分区不可用，不把它视为余额为零。深交所汇总和个股明细不适用此日期核验。

最小示例：

```json
{
  "include": [
    "summary",
    "detail"
  ],
  "exchange": "both",
  "sort_by": "financing_buy",
  "descending": true,
  "provider": "akshare"
}
```

Input schema：

```json
{
  "properties": {
    "include": {
      "default": [
        "summary",
        "detail"
      ],
      "items": {
        "enum": [
          "summary",
          "detail"
        ],
        "type": "string"
      },
      "title": "Include",
      "type": "array"
    },
    "trade_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Trade Date"
    },
    "start_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Start Date"
    },
    "end_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "End Date"
    },
    "exchange": {
      "default": "both",
      "description": "交易所选择",
      "enum": [
        "SSE",
        "SZSE",
        "both"
      ],
      "title": "Exchange",
      "type": "string"
    },
    "sort_by": {
      "default": "financing_buy",
      "enum": [
        "financing_buy",
        "financing_balance",
        "securities_sell",
        "securities_volume"
      ],
      "title": "Sort By",
      "type": "string"
    },
    "descending": {
      "default": true,
      "title": "Descending",
      "type": "boolean"
    },
    "top_n": {
      "anyOf": [
        {
          "maximum": 500,
          "minimum": 1,
          "type": "integer"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Top N"
    },
    "provider": {
      "anyOf": [
        {
          "const": "akshare",
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "akshare",
      "title": "Provider"
    }
  },
  "title": "MarginTradingRequest",
  "type": "object"
}
```

### `market_brief`

Generate a compact market brief by combining overview and pool data.

Provider mode: `composite`; providers: `zhitu, akshare`

省略 `trade_date` 时，简报标签和可选股池请求使用同一次观测的上海日历日期，不随服务器时区变化。
此日期不是交易日、收盘完成或报价时效的证明；报价时间仍看来源记录。显式日期沿用已有交易日历复盘规则。
保留只有可用点位的指数卡片，但没有可核验涨跌幅时不进入涨跌幅榜单；榜单可少于 `top_n`，实际 0% 仍参与排名。

最小示例：

```json
{
  "brief_type": "close",
  "market": "CN",
  "include_pools": true,
  "top_n": 5,
  "provider": "mixed"
}
```

Input schema：

```json
{
  "properties": {
    "brief_type": {
      "default": "close",
      "enum": [
        "pre_open",
        "intraday",
        "close"
      ],
      "title": "Brief Type",
      "type": "string"
    },
    "market": {
      "const": "CN",
      "default": "CN",
      "title": "Market",
      "type": "string"
    },
    "trade_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Trade Date"
    },
    "include_pools": {
      "default": true,
      "title": "Include Pools",
      "type": "boolean"
    },
    "top_n": {
      "default": 5,
      "maximum": 50,
      "minimum": 1,
      "title": "Top N",
      "type": "integer"
    },
    "provider": {
      "anyOf": [
        {
          "enum": [
            "akshare",
            "zhitu",
            "mixed"
          ],
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "mixed",
      "title": "Provider"
    }
  },
  "title": "MarketBriefRequest",
  "type": "object"
}
```

### `market_overview`

Get high-level overview of China market major indices.

`meta.freshness.as_of` still describes the latest identifiable source timestamp, or a source date if no timestamp is available. The freshness `coverage`, `counts` and `per_item` apply only to returned indices (`coverage_scope: returned_indices`); they do not say which indices were expected or whether trading is active. Date-only or untimed quotes have unknown timestamp freshness.

Provider route: `zhitu`; fallback: `akshare`

最小示例：

```json
{
  "market": "CN",
  "provider": "mixed"
}
```

Input schema：

```json
{
  "properties": {
    "market": {
      "const": "CN",
      "default": "CN",
      "title": "Market",
      "type": "string"
    },
    "include": {
      "anyOf": [
        {
          "items": {
            "type": "string"
          },
          "type": "array"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Include"
    },
    "provider": {
      "anyOf": [
        {
          "enum": [
            "akshare",
            "zhitu",
            "mixed"
          ],
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "mixed",
      "title": "Provider"
    }
  },
  "title": "MarketOverviewRequest",
  "type": "object"
}
```

### `market_pool`

Get market pools such as limit-up, limit-down, strong, sub-new, and broken-limit stocks.

Provider route: `zhitu`; fallback: `akshare`

最小示例：

```json
{
  "pool_type": "limit_up",
  "limit": 5,
  "provider": "zhitu"
}
```

Input schema：

```json
{
  "properties": {
    "pool_type": {
      "title": "Pool Type",
      "type": "string"
    },
    "trade_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Trade Date"
    },
    "limit": {
      "default": 100,
      "maximum": 500,
      "minimum": 1,
      "title": "Limit",
      "type": "integer"
    },
    "provider": {
      "anyOf": [
        {
          "const": "zhitu",
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "zhitu",
      "title": "Provider"
    }
  },
  "required": [
    "pool_type"
  ],
  "title": "MarketPoolRequest",
  "type": "object"
}
```

### `money_rate`

Get money market rates (货币市场利率): SHIBOR full-term curve (O/N~1Y), interbank rate by tenor, repo fixing rates (FR/FDR). Supports latest and historical modes.

Provider route: `akshare`; fallback: `none`

最小示例：

```json
{
  "include": [
    "shibor",
    "repo"
  ],
  "shibor_days": 10,
  "interbank_indicator": "隔夜",
  "interbank_days": 30,
  "repo_mode": "latest",
  "provider": "akshare"
}
```

Input schema：

```json
{
  "properties": {
    "include": {
      "default": [
        "shibor",
        "repo"
      ],
      "items": {
        "enum": [
          "shibor",
          "interbank",
          "repo"
        ],
        "type": "string"
      },
      "title": "Include",
      "type": "array"
    },
    "shibor_days": {
      "default": 10,
      "description": "Number of recent days for SHIBOR curve",
      "maximum": 365,
      "minimum": 1,
      "title": "Shibor Days",
      "type": "integer"
    },
    "interbank_indicator": {
      "default": "隔夜",
      "enum": [
        "隔夜",
        "1周",
        "2周",
        "1月",
        "3月",
        "6月",
        "9月",
        "1年"
      ],
      "title": "Interbank Indicator",
      "type": "string"
    },
    "interbank_days": {
      "default": 30,
      "description": "Number of recent days for interbank rate",
      "maximum": 365,
      "minimum": 1,
      "title": "Interbank Days",
      "type": "integer"
    },
    "repo_mode": {
      "default": "latest",
      "enum": [
        "latest",
        "hist"
      ],
      "title": "Repo Mode",
      "type": "string"
    },
    "start_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Start Date"
    },
    "end_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "End Date"
    },
    "provider": {
      "anyOf": [
        {
          "const": "akshare",
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "akshare",
      "title": "Provider"
    }
  },
  "title": "MoneyRateRequest",
  "type": "object"
}
```

### `multi_timeframe_review`

Review a symbol across multiple timeframes and summarize alignment/conflicts.

Provider mode: `composite`; providers: `zhitu, akshare`

最小示例：

```json
{
  "symbol": "600519.SH",
  "intervals": [
    "1d",
    "1w"
  ],
  "sec_type": "stock",
  "limit": 120,
  "provider": "mixed"
}
```

Input schema：

```json
{
  "properties": {
    "symbol": {
      "title": "Symbol",
      "type": "string"
    },
    "intervals": {
      "items": {
        "type": "string"
      },
      "maxItems": 8,
      "minItems": 2,
      "title": "Intervals",
      "type": "array"
    },
    "indicators": {
      "anyOf": [
        {
          "items": {
            "enum": [
              "macd",
              "ma",
              "boll",
              "kdj"
            ],
            "type": "string"
          },
          "type": "array"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Indicators"
    },
    "sec_type": {
      "default": "stock",
      "enum": [
        "stock",
        "index",
        "fund"
      ],
      "title": "Sec Type",
      "type": "string"
    },
    "trade_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Trade Date"
    },
    "start_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Start Date"
    },
    "end_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "End Date"
    },
    "limit": {
      "default": 120,
      "maximum": 500,
      "minimum": 20,
      "title": "Limit",
      "type": "integer"
    },
    "provider": {
      "anyOf": [
        {
          "enum": [
            "akshare",
            "zhitu",
            "mixed"
          ],
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "mixed",
      "title": "Provider"
    }
  },
  "required": [
    "symbol",
    "intervals"
  ],
  "title": "MultiTimeframeReviewRequest",
  "type": "object"
}
```

### `northbound`

Get northbound capital data: daily flow summary and historical trend.

Provider route: `akshare`; fallback: `none`

`history_n` 仅计入日期可核验的历史记录；历史摘要不会使用日期缺失或无效的记录。

最小示例：

```json
{
  "include": [
    "daily_summary",
    "history"
  ],
  "history_n": 30,
  "provider": "akshare"
}
```

Input schema：

```json
{
  "properties": {
    "include": {
      "default": [
        "daily_summary",
        "history"
      ],
      "items": {
        "enum": [
          "daily_summary",
          "history"
        ],
        "type": "string"
      },
      "title": "Include",
      "type": "array"
    },
    "history_n": {
      "default": 30,
      "maximum": 500,
      "minimum": 1,
      "title": "History N",
      "type": "integer"
    },
    "provider": {
      "anyOf": [
        {
          "const": "akshare",
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "akshare",
      "title": "Provider"
    }
  },
  "title": "NorthboundRequest",
  "type": "object"
}
```

### `provider_health`

Run provider self checks for zhitu and akshare.

Provider mode: `composite`; providers: `zhitu, akshare`

健康探测要求收到可用观测：空结果、无有效指数价格或收盘价、股票搜索未返回预期标的，不会报告成功。禁用的数据源保持 `skipped`。这验证数据是否返回，不保证实时或完整覆盖。

最小示例：

```json
{}
```

Input schema：

```json
{
  "properties": {},
  "title": "EmptyRequest",
  "type": "object"
}
```

### `sec_reveal`

Deep dragon-tiger seat reveal (龙虎榜机构席位深度): stock buy/sell seat detail, active broker seats, institution detail, and institution trace/ranking. EastMoney + Sina sources.

Provider route: `akshare`; fallback: `none`

最小示例：

```json
{
  "include": [
    "institution_detail",
    "institution_trace"
  ],
  "period": "5",
  "sort_by": "net_amount",
  "descending": true,
  "top_n": 20,
  "provider": "akshare"
}
```

Input schema：

```json
{
  "properties": {
    "include": {
      "default": [
        "institution_detail",
        "institution_trace"
      ],
      "items": {
        "enum": [
          "stock_seat_detail",
          "active_broker",
          "institution_detail",
          "institution_trace"
        ],
        "type": "string"
      },
      "title": "Include",
      "type": "array"
    },
    "symbol": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "description": "Stock code required for stock_seat_detail, e.g. 300965",
      "title": "Symbol"
    },
    "trade_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "description": "YYYYMMDD, used for stock_seat_detail",
      "title": "Trade Date"
    },
    "start_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "description": "YYYYMMDD, used for active_broker",
      "title": "Start Date"
    },
    "end_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "description": "YYYYMMDD, used for active_broker",
      "title": "End Date"
    },
    "period": {
      "default": "5",
      "enum": [
        "5",
        "10",
        "30",
        "60"
      ],
      "title": "Period",
      "type": "string"
    },
    "sort_by": {
      "default": "net_amount",
      "enum": [
        "net_amount",
        "buy_amount",
        "sell_amount",
        "inst_net_amount",
        "inst_buy_amount",
        "total_buy_amount"
      ],
      "title": "Sort By",
      "type": "string"
    },
    "descending": {
      "default": true,
      "title": "Descending",
      "type": "boolean"
    },
    "top_n": {
      "anyOf": [
        {
          "maximum": 500,
          "minimum": 1,
          "type": "integer"
        },
        {
          "type": "null"
        }
      ],
      "default": 20,
      "title": "Top N"
    },
    "provider": {
      "anyOf": [
        {
          "const": "akshare",
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "akshare",
      "title": "Provider"
    }
  },
  "title": "SecRevealRequest",
  "type": "object"
}
```

### `sector_leaders`

Get leaders/followers/draggers snapshot for a sector.

Provider mode: `composite`; providers: `zhitu, akshare`

单日复盘的 `requested_trade_date` 是请求日期，`trade_date` 只有在纳入排行和样本计数的卡片实际交易日一致时才有值。区间的 `start_date` / `end_date` 仍是请求边界，实际返回行情的日期边界见 `meta.range_sample_evidence`。响应的 `meta.freshness.as_of` 只使用一致的实际交易日或实际区间结束日；日期缺失或不一致时为 `null`。

最小示例：

```json
{
  "sector_name": "银行",
  "sector_type": "primary",
  "adjust": "none",
  "provider": "zhitu",
  "sort_by": "relative_strength",
  "descending": true,
  "top_n": 3,
  "limit": 100,
  "return_mode": "full"
}
```

Input schema：

```json
{
  "properties": {
    "sector_name": {
      "minLength": 1,
      "title": "Sector Name",
      "type": "string"
    },
    "sector_type": {
      "default": "primary",
      "enum": [
        "primary",
        "concept"
      ],
      "title": "Sector Type",
      "type": "string"
    },
    "trade_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Trade Date"
    },
    "start_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Start Date"
    },
    "end_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "End Date"
    },
    "adjust": {
      "default": "none",
      "enum": [
        "none",
        "qfq",
        "hfq"
      ],
      "title": "Adjust",
      "type": "string"
    },
    "provider": {
      "anyOf": [
        {
          "const": "zhitu",
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "zhitu",
      "title": "Provider"
    },
    "sort_by": {
      "default": "relative_strength",
      "enum": [
        "relative_strength",
        "return",
        "volume_ratio",
        "max_drawdown"
      ],
      "title": "Sort By",
      "type": "string"
    },
    "descending": {
      "default": true,
      "title": "Descending",
      "type": "boolean"
    },
    "top_n": {
      "default": 3,
      "maximum": 20,
      "minimum": 1,
      "title": "Top N",
      "type": "integer"
    },
    "limit": {
      "default": 100,
      "maximum": 500,
      "minimum": 1,
      "title": "Limit",
      "type": "integer"
    },
    "return_mode": {
      "default": "full",
      "enum": [
        "full",
        "ranked_only"
      ],
      "title": "Return Mode",
      "type": "string"
    },
    "min_relative_strength": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Min Relative Strength"
    },
    "min_return": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Min Return"
    },
    "max_drawdown_limit": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Max Drawdown Limit"
    },
    "min_volume_ratio": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Min Volume Ratio"
    }
  },
  "required": [
    "sector_name"
  ],
  "title": "SectorLeadersRequest",
  "type": "object"
}
```

### `sector_lookup`

Lookup sector lists and members.

Provider route: `zhitu`; fallback: `none`

最小示例：

```json
{
  "mode": "list",
  "limit": 5,
  "provider": "zhitu",
  "sector_type": "primary"
}
```

Input schema：

```json
{
  "properties": {
    "mode": {
      "enum": [
        "list",
        "members",
        "children"
      ],
      "title": "Mode",
      "type": "string"
    },
    "sector_type": {
      "anyOf": [
        {
          "enum": [
            "concept",
            "primary"
          ],
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Sector Type"
    },
    "sector_name": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Sector Name"
    },
    "limit": {
      "default": 100,
      "maximum": 500,
      "minimum": 1,
      "title": "Limit",
      "type": "integer"
    },
    "provider": {
      "anyOf": [
        {
          "const": "zhitu",
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "zhitu",
      "title": "Provider"
    }
  },
  "required": [
    "mode"
  ],
  "title": "SectorLookupRequest",
  "type": "object"
}
```

### `sector_review`

Generate a review summary for a sector by aggregating its member stocks.

Provider mode: `composite`; providers: `zhitu, akshare`

板块成分按证券代码和交易所去重后再应用 `limit`，同一证券的不同代码写法不会重复占用名额或参与统计。供应商同一行的代码前缀或后缀与明确交易所字段冲突时，该行不作为可核验成员，也不占用返回限额。

单日复盘保留原始 `requested_trade_date`。只有纳入统计的复盘样本确认属于同一个交易日时，`trade_date` 才返回该实际日期；样本为空、证据不全或日期不一致时返回 `null`，详见 `meta.trade_date_evidence`。休市日请求不会被误写为实际交易日，`top_n` 展示限制不改变该判断。

区间复盘的 `meta.range_sample_evidence` 汇总实际参与统计和排行的筛选后样本，不受 `top_n` 展示限制。样本日期边界不一致或无法核验时会提示，统计仍使用各成员实际返回的日线。边界相同不表示区间内部每个交易日都有数据。

各项排行只纳入该指标有可用数值的成员，真实的零值仍参与排序。`top_n` 是上限，不会用缺少该指标的成员凑数；这些成员仍可出现在复盘明细中。摘要会提示收益覆盖不足，不会把缺少收益的成员称为领涨或落后。

最小示例：

```json
{
  "sector_name": "银行",
  "sector_type": "primary",
  "adjust": "none",
  "provider": "zhitu",
  "sort_by": "relative_strength",
  "descending": true,
  "top_n": 5,
  "limit": 5
}
```

Input schema：

```json
{
  "properties": {
    "sector_name": {
      "minLength": 1,
      "title": "Sector Name",
      "type": "string"
    },
    "sector_type": {
      "default": "primary",
      "enum": [
        "concept",
        "primary"
      ],
      "title": "Sector Type",
      "type": "string"
    },
    "trade_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Trade Date"
    },
    "start_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Start Date"
    },
    "end_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "End Date"
    },
    "adjust": {
      "default": "none",
      "enum": [
        "none",
        "qfq",
        "hfq"
      ],
      "title": "Adjust",
      "type": "string"
    },
    "provider": {
      "anyOf": [
        {
          "const": "zhitu",
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "zhitu",
      "title": "Provider"
    },
    "sort_by": {
      "default": "relative_strength",
      "enum": [
        "relative_strength",
        "return",
        "max_drawdown",
        "volume_ratio"
      ],
      "title": "Sort By",
      "type": "string"
    },
    "descending": {
      "default": true,
      "title": "Descending",
      "type": "boolean"
    },
    "top_n": {
      "default": 5,
      "maximum": 20,
      "minimum": 1,
      "title": "Top N",
      "type": "integer"
    },
    "limit": {
      "default": 100,
      "maximum": 500,
      "minimum": 1,
      "title": "Limit",
      "type": "integer"
    },
    "min_relative_strength": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Min Relative Strength"
    },
    "min_return": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Min Return"
    },
    "max_drawdown_limit": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Max Drawdown Limit"
    },
    "min_volume_ratio": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Min Volume Ratio"
    }
  },
  "required": [
    "sector_name"
  ],
  "title": "SectorReviewRequest",
  "type": "object"
}
```

### `sector_rotation_review`

Compare multiple sectors and summarize cross-sector rotation signals.

Provider mode: `composite`; providers: `zhitu, akshare`

最小示例：

```json
{
  "sector_names": [
    "银行",
    "证券"
  ],
  "sector_type": "primary",
  "adjust": "none",
  "provider": "zhitu",
  "sort_by": "avg_relative_strength",
  "descending": true,
  "top_n": 5,
  "limit": 100,
  "member_top_n": 3,
  "skip_member_detail": false
}
```

Input schema：

```json
{
  "properties": {
    "sector_names": {
      "items": {
        "type": "string"
      },
      "maxItems": 15,
      "minItems": 2,
      "title": "Sector Names",
      "type": "array"
    },
    "sector_type": {
      "default": "primary",
      "enum": [
        "concept",
        "primary"
      ],
      "title": "Sector Type",
      "type": "string"
    },
    "trade_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Trade Date"
    },
    "start_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Start Date"
    },
    "end_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "End Date"
    },
    "adjust": {
      "default": "none",
      "enum": [
        "none",
        "qfq",
        "hfq"
      ],
      "title": "Adjust",
      "type": "string"
    },
    "provider": {
      "anyOf": [
        {
          "const": "zhitu",
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "zhitu",
      "title": "Provider"
    },
    "sort_by": {
      "default": "avg_relative_strength",
      "enum": [
        "avg_relative_strength",
        "avg_return",
        "positive_ratio",
        "stronger_ratio",
        "sentiment_score",
        "rotation_score"
      ],
      "title": "Sort By",
      "type": "string"
    },
    "descending": {
      "default": true,
      "title": "Descending",
      "type": "boolean"
    },
    "top_n": {
      "default": 5,
      "maximum": 15,
      "minimum": 1,
      "title": "Top N",
      "type": "integer"
    },
    "limit": {
      "default": 100,
      "maximum": 500,
      "minimum": 1,
      "title": "Limit",
      "type": "integer"
    },
    "member_top_n": {
      "default": 3,
      "maximum": 10,
      "minimum": 1,
      "title": "Member Top N",
      "type": "integer"
    },
    "skip_member_detail": {
      "default": false,
      "description": "When true, look up only bounded sector memberships. No quotes, stock reviews, comparison scores, rankings or review filters.",
      "title": "Skip Member Detail",
      "type": "boolean"
    },
    "min_relative_strength": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Min Relative Strength"
    },
    "min_return": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Min Return"
    },
    "max_drawdown_limit": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Max Drawdown Limit"
    },
    "min_volume_ratio": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Min Volume Ratio"
    }
  },
  "required": [
    "sector_names"
  ],
  "title": "SectorRotationReviewRequest",
  "type": "object"
}
```

### `shareholder_change`

The quarter selects the top-10 holders report and the existing whole-market holders change report; it does not narrow the latter to the selected security. `data.report_date` is the requested quarter cutoff, not proof of publication or the source's update date. The outer `meta.freshness.as_of` is unknown unless there is separate source-date evidence.

Top-10 holdings expose each row’s `change_status` and `top10_change_evidence` totals scoped to the returned rows. A reported new/unchanged position is separate from a signed increase/decrease. Missing or conflicting direction remains unknown; the tool does not infer a percentage or classify a zero ratio without share-change evidence as unchanged.

Get shareholder change data (股东变动): top 10 shareholders with holding changes per stock, and market-wide shareholder holding change summary (by shareholder type: fund/SSF/QFII/etc). Quarterly data.

Provider route: `akshare`; fallback: `none`

最小示例：

```json
{
  "include": [
    "top10",
    "change"
  ],
  "sec_type": "stock",
  "quarter": "auto",
  "sort_by": "total_hold",
  "descending": true,
  "provider": "akshare",
  "symbol": "600519.SH"
}
```

Input schema：

```json
{
  "properties": {
    "include": {
      "default": [
        "top10",
        "change"
      ],
      "items": {
        "enum": [
          "top10",
          "change"
        ],
        "type": "string"
      },
      "title": "Include",
      "type": "array"
    },
    "symbol": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Symbol"
    },
    "sec_type": {
      "default": "stock",
      "title": "Sec Type",
      "type": "string"
    },
    "quarter": {
      "default": "auto",
      "description": "auto or completed Shanghai reporting quarter YYYYQ from 2024 Q1 onward. A valid date does not guarantee published data.",
      "pattern": "^(auto|[0-9]{4}[1-4])$",
      "title": "Quarter",
      "type": "string"
    },
    "shareholder_type": {
      "default": null,
      "enum": [
        "基金",
        "社保",
        "QFII",
        "券商",
        "保险",
        "信托",
        "个人",
        "其它",
        null
      ],
      "title": "Shareholder Type"
    },
    "sort_by": {
      "default": "total_hold",
      "enum": [
        "total_hold",
        "new_hold",
        "increase_hold",
        "decrease_hold",
        "float_cap"
      ],
      "title": "Sort By",
      "type": "string"
    },
    "descending": {
      "default": true,
      "title": "Descending",
      "type": "boolean"
    },
    "top_n": {
      "anyOf": [
        {
          "maximum": 500,
          "minimum": 1,
          "type": "integer"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Top N"
    },
    "provider": {
      "anyOf": [
        {
          "const": "akshare",
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "akshare",
      "title": "Provider"
    }
  },
  "title": "ShareholderChangeRequest",
  "type": "object"
}
```

### `stock_candidate_scan`

Scan a stock universe and rank candidate setups.

Provider mode: `composite`; providers: `zhitu, akshare`

未解析出任何候选证券时，仅在所有请求的输入都已处理且无报错的情况下返回 `EMPTY_RESULT`。
如输入查询失败，保留对应错误类型和可重试状态；如已有部分来源提供证券，仍返回可用的复盘结果和分项错误。

最小示例：

```json
{
  "sector_type": "primary",
  "adjust": "none",
  "provider": "mixed",
  "sort_by": "candidate_score",
  "descending": true,
  "top_n": 20,
  "limit": 20,
  "return_mode": "full",
  "symbols": [
    "600519.SH",
    "000858.SZ"
  ]
}
```

Input schema：

```json
{
  "properties": {
    "symbols": {
      "anyOf": [
        {
          "items": {
            "type": "string"
          },
          "maxItems": 100,
          "type": "array"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Symbols"
    },
    "sector_names": {
      "anyOf": [
        {
          "items": {
            "type": "string"
          },
          "maxItems": 10,
          "type": "array"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Sector Names"
    },
    "sector_type": {
      "default": "primary",
      "enum": [
        "concept",
        "primary"
      ],
      "title": "Sector Type",
      "type": "string"
    },
    "pool_type": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Pool Type"
    },
    "trade_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Trade Date"
    },
    "start_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Start Date"
    },
    "end_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "End Date"
    },
    "adjust": {
      "default": "none",
      "enum": [
        "none",
        "qfq",
        "hfq"
      ],
      "title": "Adjust",
      "type": "string"
    },
    "provider": {
      "anyOf": [
        {
          "enum": [
            "akshare",
            "zhitu",
            "mixed"
          ],
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "mixed",
      "title": "Provider"
    },
    "sort_by": {
      "default": "candidate_score",
      "enum": [
        "candidate_score",
        "relative_strength",
        "return",
        "volume_ratio",
        "max_drawdown"
      ],
      "title": "Sort By",
      "type": "string"
    },
    "descending": {
      "default": true,
      "title": "Descending",
      "type": "boolean"
    },
    "top_n": {
      "default": 20,
      "maximum": 100,
      "minimum": 1,
      "title": "Top N",
      "type": "integer"
    },
    "limit": {
      "default": 20,
      "maximum": 100,
      "minimum": 1,
      "title": "Limit",
      "type": "integer"
    },
    "min_candidate_score": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Min Candidate Score"
    },
    "min_relative_strength": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Min Relative Strength"
    },
    "min_return": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Min Return"
    },
    "max_drawdown_limit": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Max Drawdown Limit"
    },
    "min_volume_ratio": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Min Volume Ratio"
    },
    "min_up_streak": {
      "anyOf": [
        {
          "maximum": 50,
          "minimum": 0,
          "type": "integer"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Min Up Streak"
    },
    "max_down_streak": {
      "anyOf": [
        {
          "maximum": 50,
          "minimum": 0,
          "type": "integer"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Max Down Streak"
    },
    "require_source_tags": {
      "anyOf": [
        {
          "items": {
            "type": "string"
          },
          "maxItems": 20,
          "type": "array"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Require Source Tags"
    },
    "exclude_risk_flags": {
      "anyOf": [
        {
          "items": {
            "type": "string"
          },
          "maxItems": 20,
          "type": "array"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Exclude Risk Flags"
    },
    "must_have_reason_tags": {
      "anyOf": [
        {
          "items": {
            "type": "string"
          },
          "maxItems": 30,
          "type": "array"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Must Have Reason Tags"
    },
    "exclude_reason_tags": {
      "anyOf": [
        {
          "items": {
            "type": "string"
          },
          "maxItems": 30,
          "type": "array"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Exclude Reason Tags"
    },
    "return_mode": {
      "default": "full",
      "description": "full returns all filtered items; ranked_only returns only the top_n ranked items",
      "enum": [
        "full",
        "ranked_only"
      ],
      "title": "Return Mode",
      "type": "string"
    }
  },
  "title": "StockCandidateScanRequest",
  "type": "object"
}
```

### `stock_compare`

Compare multiple stocks side-by-side (多股横向对比): real-time quote, PE/PB/market_cap valuation, financial indicators (ROE/margin/debt), dividend yield. 2-10 symbols, layered data loading minimizes API calls.

Provider mode: `composite`; providers: `zhitu, akshare`

`valuation` 分层只在返回有限的估值字段（PE、PB、市值、流通市值或换手率）时标注该股票的估值来源。只有价格不代表估值成功；缺少估值观测的股票会有分层错误。主源没有任何所请求股票的估值观测时，才尝试已启用的备用源；不逐股混合主备估值。

在 `financial` 分层中，`roe`、`gross_margin` 和 `debt_ratio` 以百分数返回，150 表示 150%；缺失值为 `null`，不会补成 0。

显式请求 `dividend` 分层时，按需加载并复用 `dividend_rank` 的新浪历史分红表缓存，无需预先调用另一个工具。
`dividend_yield` 保留字段名，表示该来源报告的历史年均股息百分比，不是当前或过去 12 个月股息率。
来源和单位见 `meta.layers.dividend`，缺失数据保持 `null`，不补为零。

最小示例：

```json
{
  "symbols": [
    "600519.SH",
    "000858.SZ"
  ],
  "sec_type": "stock",
  "include": [
    "quote",
    "valuation"
  ]
}
```

Input schema：

```json
{
  "properties": {
    "symbols": {
      "description": "2-10 stock symbols to compare, e.g. ['600519.SH', '000858.SZ']",
      "items": {
        "type": "string"
      },
      "maxItems": 10,
      "minItems": 2,
      "title": "Symbols",
      "type": "array"
    },
    "sec_type": {
      "const": "stock",
      "default": "stock",
      "title": "Sec Type",
      "type": "string"
    },
    "include": {
      "items": {
        "enum": [
          "quote",
          "valuation",
          "financial",
          "dividend"
        ],
        "type": "string"
      },
      "title": "Include",
      "type": "array"
    },
    "provider": {
      "anyOf": [
        {
          "enum": [
            "zhitu",
            "akshare"
          ],
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Provider"
    }
  },
  "required": [
    "symbols"
  ],
  "title": "StockCompareRequest",
  "type": "object"
}
```

### `stock_financial`

Get financial statement data for a stock: core metrics snapshot, history trend, and detailed income/balance/cashflow statements.

Provider route: `akshare`; fallback: `none`

`stock_financial` 和 `stock_snapshot` 的财务摘要与历史记录会保留报告日期及可用数值。若数据源未给出有效的 `quarter_name`，该字段为 `null`；有可用指标的文字摘要改用报告日期，不由日期推断年报或季度标签。

最小示例：

```json
{
  "symbol": "600519.SH",
  "include": [
    "snapshot",
    "history"
  ],
  "statement": "income",
  "history_n": 8,
  "provider": "akshare"
}
```

Input schema：

```json
{
  "properties": {
    "symbol": {
      "minLength": 1,
      "title": "Symbol",
      "type": "string"
    },
    "include": {
      "default": [
        "snapshot",
        "history"
      ],
      "items": {
        "enum": [
          "snapshot",
          "history",
          "details"
        ],
        "type": "string"
      },
      "title": "Include",
      "type": "array"
    },
    "statement": {
      "default": "income",
      "enum": [
        "income",
        "balance",
        "cashflow"
      ],
      "title": "Statement",
      "type": "string"
    },
    "report_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Report Date"
    },
    "history_n": {
      "default": 8,
      "maximum": 30,
      "minimum": 1,
      "title": "History N",
      "type": "integer"
    },
    "provider": {
      "anyOf": [
        {
          "const": "akshare",
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "akshare",
      "title": "Provider"
    }
  },
  "required": [
    "symbol"
  ],
  "title": "StockFinancialRequest",
  "type": "object"
}
```

### `stock_history`

For an explicitly bounded daily request, bar dates must fall within the inclusive Shanghai window. Minute intervals (`5m`, `15m`, `30m`, `60m`) with explicit Shanghai calendar-day bounds (`YYYY-MM-DD` or `YYYYMMDD`) or clock bounds (`YYYYMMDDhhmmss`) require an actual bar timestamp inside the inclusive window before the local limit. A request may mix day and clock bounds. For clock bounds, `date_scope` reports the applicable `start_timestamp` and `end_timestamp` with their Shanghai offset. A date alone does not verify an intraday timestamp. For bounded stock minute history, a timestamp and previous close alone do not establish a bar; a finite OHLC, volume or turnover value is required. A recorded zero remains valid. Invalid or out-of-range bars cannot satisfy the provider route; `date_scope` describes the applied bounds, not guaranteed coverage. For unbounded daily history with verifiable times on all retained observations, the received bars are ordered chronologically before the local limit, without changing the upstream limit or inferring unseen bars. Unbounded daily samples with unverifiable times, other intervals, and minute requests using other bound formats retain their original behavior.

Get historical price bars for an instrument.

Provider route: `zhitu`; fallback: `akshare`

响应的 `data.adjust` 表示实际用于请求数据源的复权模式。现有分钟线和指数线路不应用股票复权；如果请求 `qfq` 或 `hfq`，仍返回不复权数据，并在 `data.meta.adjustment` 说明请求值、使用值和降级原因。

AKShare 的腾讯个股线路会核对返回价格序列的复权类型。如果 SDK 从响应中实际选择的类型与请求不同，不会把价格标为请求的类型；按现有规则尝试备用数据源，或返回数据源错误。

周线、月线通过 `meta.bar_origin` 区分来源。只有实际使用 AKShare 个股日线在本工具内聚合时，才提供 `derived_from`、聚合方式和区间边缘提示。数据源直接返回的周期线不推断其日线组成或边界完整性；发生切换时按最终数据源判断。
对于本地聚合的股票周线和月线，最高价和最低价分别要求每条参与聚合的日线都有可用的对应价格。若缺失或非有限，只将对应的周期最高价或最低价返回为 `null`，不会以其他日线或收盘价补齐；这不验证是否缺少整条日线。

最小示例：

```json
{
  "symbol": "600519.SH",
  "interval": "1d",
  "limit": 200,
  "adjust": "none"
}
```

Input schema：

```json
{
  "properties": {
    "symbol": {
      "title": "Symbol",
      "type": "string"
    },
    "interval": {
      "title": "Interval",
      "type": "string"
    },
    "sec_type": {
      "anyOf": [
        {
          "enum": [
            "stock",
            "index",
            "fund"
          ],
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Sec Type"
    },
    "start_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Start Date"
    },
    "end_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "End Date"
    },
    "limit": {
      "default": 200,
      "maximum": 1000,
      "minimum": 1,
      "title": "Limit",
      "type": "integer"
    },
    "adjust": {
      "default": "none",
      "enum": [
        "none",
        "qfq",
        "hfq"
      ],
      "title": "Adjust",
      "type": "string"
    },
    "provider": {
      "anyOf": [
        {
          "enum": [
            "zhitu",
            "akshare"
          ],
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Provider"
    },
    "provider_preference": {
      "anyOf": [
        {
          "items": {
            "enum": [
              "akshare",
              "zhitu"
            ],
            "type": "string"
          },
          "type": "array"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Provider Preference"
    }
  },
  "required": [
    "symbol",
    "interval"
  ],
  "title": "StockHistoryRequest",
  "type": "object"
}
```

### `stock_orderbook`

Get order book data for supported instruments.

Provider route: `zhitu`; fallback: `none`

五档只返回价格和挂单量均为正且有限的档位。空档占位和缺少有效价格或数量的记录不会当成报价；只有一侧有有效档位时仍返回该侧。两侧均无有效档位返回可重试的 `PROVIDER_EMPTY`，不等同于确认停牌或无成交。

最小示例：

```json
{
  "symbol": "600519.SH",
  "sec_type": "stock",
  "provider": "zhitu"
}
```

Input schema：

```json
{
  "properties": {
    "symbol": {
      "title": "Symbol",
      "type": "string"
    },
    "sec_type": {
      "const": "stock",
      "default": "stock",
      "title": "Sec Type",
      "type": "string"
    },
    "provider": {
      "anyOf": [
        {
          "const": "zhitu",
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "zhitu",
      "title": "Provider"
    }
  },
  "required": [
    "symbol"
  ],
  "title": "StockOrderbookRequest",
  "type": "object"
}
```

### `stock_profile`

Get company profile including basic info, dividends, unlocks, and quarterly profits.

Provider route: `zhitu`; fallback: `none`

各个已请求栏目相互独立。部分失败时保留读到的栏目，返回 `partial_failure: true`、分栏目 `errors`，以及 `meta.sections` 中的 `ok` / `error`。不要把失败栏目的空列表当成确认没有数据；未请求的栏目也不出现在 `meta.sections`。所有请求栏目均失败时返回工具错误。

基本资料栏目必须有至少一项可用的供应商资料才标为 `ok`。仅有请求证券代码的空资料不算成功，与上游错误一样按该栏目失败处理。

[智兔解禁限售字段](https://zhituapi.com/hsstockapi.html) 保留源数值，不自动换算：`unlock_amount_unit` 为 `shares_10K`（万股），`unlock_value_unit` 为 `CNY_100M`（亿元）。`unlock_value` 是解禁股流通市值，不是单股价格或实际成交金额。`total_unlock_value` 仍仅合计日期已知且尚未过去的返回记录；有可用合计且其来源单位一致时，`total_unlock_value_unit` 标注该单位。已知单位不表示数值或日期已知。

最小示例：

```json
{
  "symbol": "600519.SH",
  "provider": "zhitu"
}
```

Input schema：

```json
{
  "properties": {
    "symbol": {
      "minLength": 1,
      "title": "Symbol",
      "type": "string"
    },
    "include": {
      "anyOf": [
        {
          "items": {
            "enum": [
              "profile",
              "dividends",
              "unlocks",
              "profits",
              "valuation"
            ],
            "type": "string"
          },
          "type": "array"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Include"
    },
    "provider": {
      "anyOf": [
        {
          "const": "zhitu",
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "zhitu",
      "title": "Provider"
    }
  },
  "required": [
    "symbol"
  ],
  "title": "StockProfileRequest",
  "type": "object"
}
```

### `stock_quote`

Get real-time quotes for one or more instruments.

Provider route: `zhitu`; fallback: `akshare`

智兔批量行情带有明确交易所标识时，须与请求证券匹配；不会把不同交易所的返回记录改贴为请求证券。
不匹配的记录不用于行情或名称；该证券仍按原有单股查询及回退规则处理。

最小示例：

```json
{
  "symbols": [
    "600519.SH"
  ]
}
```

Input schema：

```json
{
  "properties": {
    "symbols": {
      "items": {
        "type": "string"
      },
      "maxItems": 50,
      "minItems": 1,
      "title": "Symbols",
      "type": "array"
    },
    "sec_type": {
      "anyOf": [
        {
          "enum": [
            "stock",
            "index",
            "fund"
          ],
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Sec Type"
    },
    "fields": {
      "anyOf": [
        {
          "items": {
            "type": "string"
          },
          "type": "array"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Fields"
    },
    "provider": {
      "anyOf": [
        {
          "enum": [
            "zhitu",
            "akshare"
          ],
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Provider"
    },
    "provider_preference": {
      "anyOf": [
        {
          "items": {
            "enum": [
              "akshare",
              "zhitu"
            ],
            "type": "string"
          },
          "type": "array"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Provider Preference"
    }
  },
  "required": [
    "symbols"
  ],
  "title": "StockQuoteRequest",
  "type": "object"
}
```

### `stock_repurchase`

Get stock repurchase data (回购明细): company buyback plans with price range, quantity, progress, and actual repurchase amount. Filter by progress status (董事会预案/股东大会通过/股东大会否决/实施中/停止实施/完成实施).

Provider route: `akshare`; fallback: `none`

最小示例：

```json
{
  "status": "all",
  "sec_type": "stock",
  "sort_by": "done_amount",
  "descending": true,
  "provider": "akshare"
}
```

Input schema：

```json
{
  "properties": {
    "status": {
      "default": "all",
      "enum": [
        "all",
        "董事会预案",
        "股东大会通过",
        "股东大会否决",
        "实施中",
        "停止实施",
        "完成实施"
      ],
      "title": "Status",
      "type": "string"
    },
    "symbol": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Symbol"
    },
    "sec_type": {
      "default": "stock",
      "title": "Sec Type",
      "type": "string"
    },
    "sort_by": {
      "default": "done_amount",
      "enum": [
        "done_amount",
        "plan_amount_max",
        "plan_ratio_max",
        "latest_price",
        "start_date"
      ],
      "title": "Sort By",
      "type": "string"
    },
    "descending": {
      "default": true,
      "title": "Descending",
      "type": "boolean"
    },
    "top_n": {
      "anyOf": [
        {
          "maximum": 500,
          "minimum": 1,
          "type": "integer"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Top N"
    },
    "provider": {
      "anyOf": [
        {
          "const": "akshare",
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "akshare",
      "title": "Provider"
    }
  },
  "title": "StockRepurchaseRequest",
  "type": "object"
}
```

### `stock_review`

区间复盘的 `start_date` / `end_date` 是交易日历调整后的查询边界；`meta.daily_session_evidence` 分别报告实际返回的首末日线日期及是否观测到两端，`meta.source_date` 为末条日线日期。缺少边界时，摘要会注明实际样本，区间指标仍仅根据返回样本计算；观测到两端也不保证中间交易日完整。

Relative strength compares first-to-last observed closing prices for the stock and benchmark over the same observed endpoints, not the stock’s standalone window return basis. `benchmark.comparison` identifies that scope; missing or unusable endpoints leave relative strength unknown. Matching endpoints does not prove a complete trading-session series.

Generate a review summary for a stock on a trade date or over a date range.

Provider mode: `composite`; providers: `akshare, zhitu`

复盘涨跌幅只使用可核实、有限且大于零的价格：依次使用首条前收、首条开盘，若均不可用，仅在存在不同交易日的首末收盘时用两者比较。缺失价格不填零，实际持平仍是 0%。

仅接受个股代码。已识别为指数、基金或板块的代码不会发送到个股盘口端点，例如 `000001.SH`（指数）与 `000001.SZ`（个股）不可互换。

收益窗口若只有一个收盘观测且没有可用的前收或开盘价，则收益为 `null`（未知），不把同一个收盘价同时作为起点和终点。
同一交易日的重复记录不能替代另一交易日的收盘观测。源数据确实提供相同起止价格时，收益仍可为 0。

最小示例：

```json
{
  "symbol": "600519.SH",
  "adjust": "none",
  "provider": "akshare"
}
```

Input schema：

```json
{
  "properties": {
    "symbol": {
      "title": "Symbol",
      "type": "string"
    },
    "trade_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Trade Date"
    },
    "start_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Start Date"
    },
    "end_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "End Date"
    },
    "adjust": {
      "default": "none",
      "enum": [
        "none",
        "qfq",
        "hfq"
      ],
      "title": "Adjust",
      "type": "string"
    },
    "provider": {
      "anyOf": [
        {
          "const": "akshare",
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "akshare",
      "title": "Provider"
    }
  },
  "required": [
    "symbol"
  ],
  "title": "StockReviewRequest",
  "type": "object"
}
```

### `stock_review_batch`

Batch review multiple stocks and rank the results for replay workflows.

Provider mode: `composite`; providers: `akshare, zhitu`

区间复盘的 `data.meta.source_date` 和响应外层 `meta.freshness.as_of` 是筛选及截取后实际返回的卡片中，可核实股票日线的最新日期。没有可核实股票日期时为 `null`，不以请求区间或基准日期替代。这个日期不表示所有股票共用同一天或区间完整；各卡片的具体区间和汇总日期证据仍分别保留。

最小示例：

```json
{
  "symbols": [
    "600519.SH"
  ],
  "adjust": "none",
  "provider": "akshare",
  "sort_by": "relative_strength",
  "descending": true,
  "top_n": 20
}
```

Input schema：

```json
{
  "properties": {
    "symbols": {
      "items": {
        "type": "string"
      },
      "maxItems": 50,
      "minItems": 1,
      "title": "Symbols",
      "type": "array"
    },
    "trade_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Trade Date"
    },
    "start_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Start Date"
    },
    "end_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "End Date"
    },
    "adjust": {
      "default": "none",
      "enum": [
        "none",
        "qfq",
        "hfq"
      ],
      "title": "Adjust",
      "type": "string"
    },
    "provider": {
      "anyOf": [
        {
          "const": "akshare",
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "akshare",
      "title": "Provider"
    },
    "sort_by": {
      "default": "relative_strength",
      "enum": [
        "relative_strength",
        "return",
        "max_drawdown",
        "volume_ratio"
      ],
      "title": "Sort By",
      "type": "string"
    },
    "descending": {
      "default": true,
      "title": "Descending",
      "type": "boolean"
    },
    "top_n": {
      "default": 20,
      "maximum": 50,
      "minimum": 1,
      "title": "Top N",
      "type": "integer"
    },
    "min_relative_strength": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Min Relative Strength"
    },
    "min_return": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Min Return"
    },
    "max_drawdown_limit": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Max Drawdown Limit"
    },
    "min_volume_ratio": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Min Volume Ratio"
    }
  },
  "required": [
    "symbols"
  ],
  "title": "StockReviewBatchRequest",
  "type": "object"
}
```

### `stock_screen`

Screen/filter A-share stocks by market, price range, change percent, volume, turnover, amplitude. Returns sorted results from real-time Sina source. Like a basic stock screener.

Provider route: `akshare`; fallback: `none`

NaN 或无穷等无效行情值按未知处理，不满足针对该字段的筛选条件，也不会排在有有效观测的记录前。有效的 0（例如涨跌幅或振幅）与未知不同。

振幅仅在昨收为正且日内最低价和最高价满足 `0 < 最低价 <= 最高价` 时计算。有效的最高价与最低价相等时，振幅为 0；缺失、非正或颠倒的价格区间不会通过振幅筛选。

最小示例：

```json
{
  "market": "all",
  "sort_by": "change_pct",
  "descending": true,
  "provider": "akshare"
}
```

Input schema：

```json
{
  "properties": {
    "market": {
      "default": "all",
      "enum": [
        "all",
        "sh",
        "sz",
        "bj",
        "main",
        "star",
        "gem"
      ],
      "title": "Market",
      "type": "string"
    },
    "min_price": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "description": "Minimum latest price (inclusive)",
      "title": "Min Price"
    },
    "max_price": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "description": "Maximum latest price (inclusive)",
      "title": "Max Price"
    },
    "min_change_pct": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "description": "Minimum change percent (inclusive)",
      "title": "Min Change Pct"
    },
    "max_change_pct": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "description": "Maximum change percent (inclusive)",
      "title": "Max Change Pct"
    },
    "min_volume": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "description": "Minimum volume (inclusive)",
      "title": "Min Volume"
    },
    "min_turnover": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "description": "Minimum turnover (CNY, inclusive)",
      "title": "Min Turnover"
    },
    "min_amplitude": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "description": "Minimum amplitude percent (inclusive)",
      "title": "Min Amplitude"
    },
    "sort_by": {
      "default": "change_pct",
      "enum": [
        "change_pct",
        "turnover",
        "volume",
        "latest_price",
        "amplitude"
      ],
      "title": "Sort By",
      "type": "string"
    },
    "descending": {
      "default": true,
      "title": "Descending",
      "type": "boolean"
    },
    "top_n": {
      "anyOf": [
        {
          "maximum": 500,
          "minimum": 1,
          "type": "integer"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Top N"
    },
    "provider": {
      "anyOf": [
        {
          "const": "akshare",
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "akshare",
      "title": "Provider"
    }
  },
  "title": "StockScreenRequest",
  "type": "object"
}
```

### `stock_search`

Search stocks, indices, funds, or sectors by keyword or code.

Provider route: `akshare`; fallback: `zhitu`

最小示例：

```json
{
  "query": "贵州茅台",
  "market": "CN",
  "limit": 10
}
```

Input schema：

```json
{
  "properties": {
    "query": {
      "minLength": 1,
      "title": "Query",
      "type": "string"
    },
    "sec_types": {
      "anyOf": [
        {
          "items": {
            "enum": [
              "stock",
              "index",
              "fund",
              "sector"
            ],
            "type": "string"
          },
          "type": "array"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Sec Types"
    },
    "market": {
      "const": "CN",
      "default": "CN",
      "title": "Market",
      "type": "string"
    },
    "limit": {
      "default": 10,
      "maximum": 50,
      "minimum": 1,
      "title": "Limit",
      "type": "integer"
    },
    "provider": {
      "anyOf": [
        {
          "enum": [
            "zhitu",
            "akshare"
          ],
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Provider"
    }
  },
  "required": [
    "query"
  ],
  "title": "StockSearchRequest",
  "type": "object"
}
```

### `stock_snapshot`

Get a bounded multi-source stock snapshot combining quote, recent history, financial summary, valuation, events, and risk tags; no trading actions.

Provider mode: `composite`; providers: `zhitu, akshare`

事件、风险和估值分区会保留已取得的数据。若其上游的分红、解禁、利润或估值分项失败，
`partial_failure` 和 `errors[].profile_section` 会标明缺项；此时空的事件列表不表示已经确认没有相关事件。
若行情只有涨跌幅或成交量等字段，而价格、市盈率、市净率和市值字段均不可用，行情仍可返回，
但估值分区会标为缺失，不会把空的估值对象计为有效数据。
解禁记录和风险汇总保留 [`stock_profile` 的来源单位](#stock_profile)，不把解禁股流通市值当作实际成交金额。

最小示例：

```json
{
  "symbols": [
    "600519.SH"
  ],
  "sec_type": "stock",
  "include": [
    "quote",
    "history",
    "financial",
    "valuation",
    "events",
    "risk"
  ],
  "history_interval": "1d",
  "history_limit": 20,
  "adjust": "none",
  "max_total_timeout_seconds": 30
}
```

Input schema：

```json
{
  "description": "Bounded multi-source snapshot; this tool never performs trading actions.",
  "properties": {
    "symbols": {
      "items": {
        "type": "string"
      },
      "maxItems": 5,
      "minItems": 1,
      "title": "Symbols",
      "type": "array"
    },
    "sec_type": {
      "const": "stock",
      "default": "stock",
      "title": "Sec Type",
      "type": "string"
    },
    "include": {
      "items": {
        "enum": [
          "quote",
          "history",
          "financial",
          "valuation",
          "events",
          "risk"
        ],
        "type": "string"
      },
      "title": "Include",
      "type": "array"
    },
    "history_interval": {
      "const": "1d",
      "default": "1d",
      "title": "History Interval",
      "type": "string"
    },
    "history_limit": {
      "default": 20,
      "maximum": 60,
      "minimum": 5,
      "title": "History Limit",
      "type": "integer"
    },
    "adjust": {
      "default": "none",
      "enum": [
        "none",
        "qfq",
        "hfq"
      ],
      "title": "Adjust",
      "type": "string"
    },
    "max_total_timeout_seconds": {
      "default": 30,
      "maximum": 60,
      "minimum": 5,
      "title": "Max Total Timeout Seconds",
      "type": "integer"
    },
    "provider": {
      "anyOf": [
        {
          "enum": [
            "zhitu",
            "akshare"
          ],
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Provider"
    }
  },
  "required": [
    "symbols"
  ],
  "title": "StockSnapshotRequest",
  "type": "object"
}
```

### `stock_warrant`

Get option snapshots: a limited ETF quote sample; commodity and index options require compatible AKShare endpoints. Check section_status for availability; quote freshness and field coverage are not guaranteed.

Provider route: `akshare`; fallback: `none`

多分段请求中，失败的分段不会抹掉其他分段已经返回的期权数据。
`section_status` 只含请求的分段：`ok` 有返回记录，`empty` 为已响应但未返回记录，`error` 为不可用；ETF 采样有已取得的行情但提前停止时为 `partial`。
`partial_failure` 和 `errors` 说明部分不可用；不可用分段的空数组和零条计数不代表市场没有合约。所有请求分段均失败时返回错误。已安装的 AKShare 版本缺少相应接口时，返回不可重试的 `PROVIDER_ENDPOINT_UNAVAILABLE`，不改用口径不同的数据源。

ETF 行情采样中途遇到传输故障时，保留已取得的行情并标记 `partial_failure`；不重试或缓存这一结果。`etf_quote_coverage` 区分已尝试、已取得行情、失败尝试、没有确认行情的尝试和未尝试的合约数，统计的是本次有界采样，不是市场完整覆盖；请求的 `top_n` 不改变这组统计。

最小示例：

```json
{
  "include": [
    "etf_option"
  ],
  "etf_type": "50ETF期权",
  "commodity_exchange": "郑商所",
  "provider": "akshare"
}
```

Input schema：

```json
{
  "properties": {
    "include": {
      "default": [
        "etf_option"
      ],
      "items": {
        "enum": [
          "etf_option",
          "commodity_option",
          "index_option"
        ],
        "type": "string"
      },
      "title": "Include",
      "type": "array"
    },
    "etf_type": {
      "default": "50ETF期权",
      "enum": [
        "50ETF期权",
        "300ETF期权",
        "500ETF期权",
        "创业板ETF期权",
        "科创50ETF期权"
      ],
      "title": "Etf Type",
      "type": "string"
    },
    "commodity_exchange": {
      "default": "郑商所",
      "enum": [
        "郑商所",
        "大商所",
        "上期所",
        "广期所"
      ],
      "title": "Commodity Exchange",
      "type": "string"
    },
    "top_n": {
      "anyOf": [
        {
          "maximum": 500,
          "minimum": 1,
          "type": "integer"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Top N"
    },
    "provider": {
      "anyOf": [
        {
          "const": "akshare",
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "akshare",
      "title": "Provider"
    }
  },
  "title": "StockWarrantRequest",
  "type": "object"
}
```

### `technical_indicator`

Get technical indicator series such as MACD, MA, BOLL, KDJ.

Provider route: `zhitu`; fallback: `akshare`

提供起止日期时，工具先按上海日期筛选观测，再决定是否需要切换数据源；边界当日包含在内。无法核验日期的记录不进入指定窗口，窗口内结果按时间取最近 `limit` 条。筛选不代表数据源覆盖了整个区间。
AKShare 派生的 MACD 只使用有限且为正的收盘价。收盘价不可用的位置不返回指标值，也不更新平滑状态；后续观测继续使用上一个有效状态。实际观测得到的零值保留。

AKShare 派生的 KDJ 不使用最高价、最低价、收盘价彼此矛盾的记录：该行不计算 KDJ、不改变平滑状态，也不影响后续窗口的价格极值。有效价格得到的零值保留。

最小示例：

```json
{
  "symbol": "600519.SH",
  "interval": "1d",
  "indicator": "ma",
  "sec_type": "index",
  "limit": 200
}
```

Input schema：

```json
{
  "properties": {
    "symbol": {
      "title": "Symbol",
      "type": "string"
    },
    "interval": {
      "title": "Interval",
      "type": "string"
    },
    "indicator": {
      "title": "Indicator",
      "type": "string"
    },
    "sec_type": {
      "default": "index",
      "enum": [
        "stock",
        "index",
        "fund"
      ],
      "title": "Sec Type",
      "type": "string"
    },
    "start_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Start Date"
    },
    "end_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "End Date"
    },
    "limit": {
      "default": 200,
      "maximum": 2000,
      "minimum": 1,
      "title": "Limit",
      "type": "integer"
    },
    "provider": {
      "anyOf": [
        {
          "enum": [
            "zhitu",
            "akshare"
          ],
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Provider"
    }
  },
  "required": [
    "symbol",
    "interval",
    "indicator"
  ],
  "title": "TechnicalIndicatorRequest",
  "type": "object"
}
```

### `trading_calendar`

Query China trading-day calendar for review and backtesting workflows.

Provider route: `akshare`; fallback: `none`

最小示例：

```json
{
  "market": "CN",
  "recent_limit": 5,
  "provider": "akshare"
}
```

Input schema：

```json
{
  "properties": {
    "market": {
      "const": "CN",
      "default": "CN",
      "title": "Market",
      "type": "string"
    },
    "date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Date"
    },
    "start_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Start Date"
    },
    "end_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "End Date"
    },
    "recent_limit": {
      "default": 5,
      "maximum": 60,
      "minimum": 1,
      "title": "Recent Limit",
      "type": "integer"
    },
    "provider": {
      "anyOf": [
        {
          "const": "akshare",
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "akshare",
      "title": "Provider"
    }
  },
  "title": "TradingCalendarRequest",
  "type": "object"
}
```

### `valuation_rank`

Rank stock valuation using PE/PB and combine with market valuation temperature (PE/PB quantiles, dividend yield).

Provider mode: `composite`; providers: `akshare, zhitu`

最小示例：

```json
{
  "symbols": [
    "600519.SH"
  ],
  "sec_type": "stock",
  "sort_by": "pe",
  "descending": false,
  "provider": "zhitu"
}
```

Input schema：

```json
{
  "properties": {
    "symbols": {
      "items": {
        "type": "string"
      },
      "maxItems": 200,
      "minItems": 1,
      "title": "Symbols",
      "type": "array"
    },
    "sec_type": {
      "const": "stock",
      "default": "stock",
      "title": "Sec Type",
      "type": "string"
    },
    "sort_by": {
      "default": "pe",
      "enum": [
        "pe",
        "pb",
        "market_cap"
      ],
      "title": "Sort By",
      "type": "string"
    },
    "descending": {
      "default": false,
      "title": "Descending",
      "type": "boolean"
    },
    "top_n": {
      "anyOf": [
        {
          "maximum": 200,
          "minimum": 1,
          "type": "integer"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Top N"
    },
    "provider": {
      "anyOf": [
        {
          "enum": [
            "zhitu",
            "akshare"
          ],
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "zhitu",
      "title": "Provider"
    }
  },
  "required": [
    "symbols"
  ],
  "title": "ValuationRankRequest",
  "type": "object"
}
```

### `watchlist_review`

Review and prioritize a watchlist of symbols.

Provider mode: `composite`; providers: `akshare, zhitu`

区间复盘保留每只股票的 `daily_session_evidence`。汇总的 `meta.range_sample_evidence`
描述实际参与统计和排行的返回条目；样本区间不一致时会提示按各自样本计算，不能当作同区间比较。
一致仅表示日线样本的首尾日期一致，不表示中间每个交易日的数据齐全。

最小示例：

```json
{
  "symbols": [
    "600519.SH"
  ],
  "adjust": "none",
  "provider": "akshare",
  "sort_by": "watchlist_score",
  "descending": true,
  "top_n": 20,
  "return_mode": "full"
}
```

Input schema：

```json
{
  "properties": {
    "symbols": {
      "items": {
        "type": "string"
      },
      "maxItems": 100,
      "minItems": 1,
      "title": "Symbols",
      "type": "array"
    },
    "watchlist_name": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Watchlist Name"
    },
    "trade_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Trade Date"
    },
    "start_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Start Date"
    },
    "end_date": {
      "anyOf": [
        {
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "End Date"
    },
    "adjust": {
      "default": "none",
      "enum": [
        "none",
        "qfq",
        "hfq"
      ],
      "title": "Adjust",
      "type": "string"
    },
    "provider": {
      "anyOf": [
        {
          "const": "akshare",
          "type": "string"
        },
        {
          "type": "null"
        }
      ],
      "default": "akshare",
      "title": "Provider"
    },
    "sort_by": {
      "default": "watchlist_score",
      "enum": [
        "watchlist_score",
        "relative_strength",
        "return",
        "max_drawdown",
        "volume_ratio"
      ],
      "title": "Sort By",
      "type": "string"
    },
    "descending": {
      "default": true,
      "title": "Descending",
      "type": "boolean"
    },
    "top_n": {
      "default": 20,
      "maximum": 100,
      "minimum": 1,
      "title": "Top N",
      "type": "integer"
    },
    "min_watchlist_score": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Min Watchlist Score"
    },
    "min_relative_strength": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Min Relative Strength"
    },
    "min_return": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Min Return"
    },
    "max_drawdown_limit": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Max Drawdown Limit"
    },
    "min_volume_ratio": {
      "anyOf": [
        {
          "type": "number"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "title": "Min Volume Ratio"
    },
    "return_mode": {
      "default": "full",
      "description": "full returns all filtered items; ranked_only returns only the top_n ranked items",
      "enum": [
        "full",
        "ranked_only"
      ],
      "title": "Return Mode",
      "type": "string"
    }
  },
  "required": [
    "symbols"
  ],
  "title": "WatchlistReviewRequest",
  "type": "object"
}
```
