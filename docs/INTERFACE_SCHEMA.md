# Interface Schema (`cn-stock-mcp`)

Last Updated: 2026-09-05

> 本文是当前对外契约（输入/输出与关键约束）。
> 若与历史文档冲突，以本文与代码实现为准。

---

## 1. Tool 列表（当前）

- stock_search
- stock_quote
- stock_snapshot
- stock_history
- stock_review
- stock_review_batch
- watchlist_review
- trading_calendar
- market_overview
- market_brief
- technical_indicator
- multi_timeframe_review
- market_pool
- stock_orderbook
- stock_candidate_scan
- stock_profile
- sector_lookup
- sector_review
- sector_rotation_review
- sector_leaders
- hot_theme_tracker
- provider_health
- event_calendar
- capital_flow
- stock_financial
- limit_stat
- northbound
- valuation_rank
- index_compose
- index_enhance
- industry_valuation_rank
- earnings_quality
- macro_indicator
- dragon_tiger
- etf_snapshot
- convertible_bond
- derivatives_data
- margin_trading
- block_trade
- institute_hold
- money_rate
- stock_screen
- insider_trade
- dividend_rank
- shareholder_change
- disclosure_calendar
- stock_repurchase
- stock_compare
- industry_chain
- stock_warrant
- fund_flow
- limit_up_pool
- sec_reveal

---

## 2. 通用约束

### market
- 默认/当前：`CN`

### sec_type
- `stock | index | fund | sector`

### interval（对外）
- `5m | 15m | 30m | 60m | 1d | 1w | 1M | 1y`
- 输入别名兼容：`5/15/30/60/d/w/m/y`
- `1m` 当前不支持（避免与 `1M` 混淆）

### adjust
- `none | qfq | hfq`

### indicator
- `macd | ma | boll | kdj`

### pool_type
- `limit_up | limit_down | strong | sub_new | broken_limit`
- 输入别名兼容：
  - `ztgc | up | 涨停 -> limit_up`
  - `dtgc | down | 跌停 -> limit_down`
  - `qsgc | 强势 -> strong`
  - `cxgc | 次新 -> sub_new`
  - `zbgc | 炸板 -> broken_limit`

### symbol
- 推荐 canonical：`000001.SZ`、`600519.SH`、`899050.BJ` 等。
- `stock_history` 中，显式交易所代码的已知类别与 `sec_type` 冲突时，在查询数据源前返回 `INVALID_ARGUMENT`；不会用同号其他类别或交易所的历史行情替代。裸代码和无法确认类别的代码保留既有行为。
- 输出中的 `symbol` 应为标准化结果。

---

## 3. 响应 envelope（统一）

成功：
```json
{
  "success": true,
  "data": {},
  "error": null,
  "meta": {
    "schema_version": "v1",
    "request_id": "req_xxx",
    "tool": "stock_quote",
    "freshness": {
      "observed_at": "2026-08-14T08:00:00Z",
      "as_of": "2026-08-14T07:59:55Z",
      "basis": "provider_timestamp",
      "status": "realtime",
      "age_seconds": 5
    },
    "data_quality": {
      "schema": "data_quality_v1",
      "score": 100,
      "label": "high",
      "flags": []
    }
  }
}
```

失败：
```json
{
  "success": false,
  "data": null,
  "error": {
    "error_code": "INVALID_ARGUMENT",
    "message": "Invalid request payload",
    "retryable": false,
    "provider": null
  },
  "meta": {
    "schema_version": "v1",
    "request_id": "req_xxx",
    "tool": "stock_quote"
  }
}
```

错误码详见 `ERROR_MODEL.md`。

### freshness（成功响应）

成功响应的顶层 `meta` 会附带 `freshness`，用于说明服务端观察响应的时间和业务数据可识别的新旧程度：

| 字段 | 类型 | 语义 |
|---|---|---|
| `observed_at` | ISO 8601 UTC 字符串 | MCP server 完成获取/组装本次响应的时间 |
| `as_of` | ISO 8601 UTC 或 `YYYY-MM-DD` 字符串，可为 `null` | 从源数据中识别出的最新时间点/日期；无法识别时为 `null` |
| `basis` | `provider_timestamp \| source_date \| unknown` | `as_of` 的来源口径 |
| `status` | `realtime \| dated \| unknown` | 有时间级源字段、只有日期级源字段、或无法识别；`realtime` 不等同于交易所当前正在交易 |
| `age_seconds` | int，可为 `null` | `observed_at - as_of` 的非负秒数；未知时为 `null` |
| `warnings` | list[str] | 时间字段被识别为异常时的提示；例如 `source_time_in_future` |

该字段只追加到统一响应 envelope 的 `meta`，不会删除或改写业务 `data` 字段。缓存命中时，`observed_at` 是本次返回时间；如果缓存数据没有可识别的源时间，`status` 会保持为 `unknown`。

### 可观测 meta（成功响应）

关键 tool 的业务 `data.meta` 中如果包含以下字段，统一响应层会将其提升到 envelope 的顶层 `meta`，方便 MCP 调用方直接读取；原有 `data.meta` 会继续保留以兼容旧调用方：

| 字段 | 类型 | 语义 |
|---|---|---|
| `provider_used` | str 或 list[str] | 实际产生本次结果的 provider |
| `fallback_chain` | list[str] | 本次尝试或可用的主备 provider 链路 |
| `latency_ms` | int | 本次调用耗时（毫秒） |
| `used_fallback` | bool | 是否使用了 fallback provider |
| `final_provider` | str | 最终成功的 provider |
| `attempted` | list[str] | 实际尝试过的 provider |
| `data_quality` | object | `data_quality_v1` 启发式数据质量评分；不表示投资信心或推荐 |

---

## 4. Provider 路由（当前策略）

- trading_calendar / stock_review：`akshare`
- stock_search：`akshare` 主，`zhitu` 备。查询词只去除首尾空白，内部空格原样保留；纯空白查询返回 `INVALID_ARGUMENT`，不访问数据源。显式交易所代码（如 `sz000001` 或 `000001.SZ`）只匹配该交易所，不使用同号的其他交易所标的替代；裸代码仍可用于查找多个类别。AKShare 返回匹配、但另一个已请求的目录读取失败时，保留匹配，并通过 `partial_failure` 和 `errors[].sec_type` 标明未能查询的类别。若 AKShare 没有找到结果且有请求的目录读取失败，将尝试备用源；如果所有尝试都未返回匹配、并且任一路由读取失败，返回结构化数据源错误，而不是返回成功的零结果。只有实际尝试的路由均正常返回空结果时才返回成功的零结果。智途目录的明示空列表与无效响应分别处理；同一类别和标准代码的重复记录不会占用返回限额。智途个股、指数或基金目录中，代码已明确标出的沪深北交易所若与记录另列的沪深北交易所冲突，不返回该记录；非空目录完全无可用记录时仍按不可用处理。智途按名称查找时，完整名称匹配优先于同名片段匹配，然后应用 `limit`；同级候选仍沿用目录顺序。
- market_overview：`mixed`
- sector_lookup：`zhitu`
- stock_history：
  - stock：`zhitu` 主，`akshare` 备
  - index：`zhitu` 主，`akshare` 备
  - 沪市主板 A 股的日线（`1d`）通过 `meta.volume_unit` 说明实际来源的成交量单位：智途为 `lots`（手），AKShare 为 `shares`（股）。备用源成功时以最终来源为准；原有成交量及成交额数值保持不变。不要把两种成交量直接比较；未标注单位的其他市场、证券类别及周期不由此推断。
- technical_indicator：
  - stock：`zhitu` 主，`akshare` 备
  - index：`zhitu` 主，`akshare` 备
  - fund：`akshare` 本地派生（基于基金历史 K 线计算）
- market_pool / stock_orderbook / stock_profile：`zhitu`
- capital_flow / stock_financial / limit_stat / northbound / index_compose：`akshare`
- earnings_quality：`akshare`（复用 `stock_financial` 快照）。缺失或非有限指标不参与计算；没有可评分指标时返回 `score: null`、`label: "unknown"`。
- macro_indicator：`akshare`
- dragon_tiger：`akshare`
- etf_snapshot：`akshare`
- convertible_bond：`akshare`
- derivatives_data：`akshare`
- margin_trading：`akshare`
- valuation_rank：市场估值快照使用 `akshare`；个股估值字段复用 `stock_quote`（`zhitu` 主，`akshare` 备）
- industry_valuation_rank：行业成员股来自 `sector_lookup(children, primary)`（`zhitu`），成员估值字段复用 `stock_quote`（`zhitu` 主，`akshare` 备）
- stock_quote：
  - stock-main：`zhitu` 主，`akshare` 备（批量请求使用 `/hs/public/ssjymore`，最多 20 支）
  - stock-bj：`zhitu` 主，`akshare` 备（AKShare 走 `stock_bj_a_spot_em()`，10s TTL 缓存）
  - index/fund：`zhitu` 主，`akshare` 备
  - stock-star：`zhitu`
  - **单位/口径说明（保持原始返回数值，不做归一化）：**
    - `volume`：Zhitu 股票实时行情口径为 **万手**；日线成交量的单位按 `stock_history` 的实际来源区分。
    - `turnover`：成交额，单位为 **元**。
    - `pe`：Zhitu 股票实时行情口径为 **动态市盈率**。
    - `market_cap` / `float_market_cap`：Zhitu 股票实时行情口径为 **百元**（即 `元口径市值 / 100`）；例如返回 `16692135830.84` 表示约 `1,669,213,583,084` 元，即约 `1.67` 万亿元。
- `stock_snapshot`：受控综合快照；默认最多 5 个股票标的、历史最多 60 根日线、总超时预算 30 秒。可组合行情、最近历史、财务摘要、估值、事件和风险标签。估值、事件及风险只请求各自所需的输入，不额外读取未展示的公司简介。行情与其他分区在同一总预算内并行调度，实际并行度取决于供应商；行情或同一标的的后续分区超时，不会丢掉已在期限内完成的历史等分区；快照超时错误中的 `pending_sections` 列出尚未完成的请求分区（如有）。逐标的/逐 section 失败写入 `errors`，不执行交易。已识别的指数、ETF 等非股票标的在 `resolve` 阶段逐标的返回 `INVALID_ARGUMENT`，不向供应商查询；混合请求中其他有效股票照常处理。财务源仅返回报表期间、没有可用数值时，保留原财务分区内容供查看，但覆盖为 false，并记录 `EMPTY_RESULT`；如有报表期间则放在错误的 `reported_period` 中，不把它当成数值的新鲜度或披露日。有效的零值和有数值的历史期仍计入分区覆盖。 已报告的解禁记录若缺少有效解禁日期，风险标签会标出 `unlock_schedule_uncertain`；公告日或批次不代替解禁日。没有可确认的未来记录且存在未定日期时，`has_future_unlock` 为 `null`，不表示没有未来解禁。超时取消是 best-effort；已经进入第三方同步调用的线程可能继续运行到 Provider 自身超时，响应会在 `meta.background_requests_may_continue` 标明这一点。
- `trading_calendar`：除交易日与最近交易日外，点查询返回 `session_context`，包括 `session_status`、`is_market_open`、`latest_valid_market_date`、`last_completed_trading_date` 和 `data_may_be_close_data`。上下文按 `Asia/Shanghai` 和 A 股 09:30–11:30、13:00–15:00 计算；显式过去日期标记为 `historical`，未来日期标记为 `future`。`query_date` 是此次查的日历日期；点查询可传 `YYYY-MM-DD` 或 `YYYYMMDD`，返回的 `date` 和 `query_date` 统一为 `YYYY-MM-DD`。未传任何日期时，按 `Asia/Shanghai` 的当日处理，并使用同一个市场时钟生成会话上下文；`latest_valid_market_date` 不超过最近已开市的交易日，`last_completed_trading_date` 不超过最近已收市的交易日。两者根据返回日历证据推算，缺少证据时可为 `null`，均不是实际行情时间。 点查询还提供 `calendar_coverage`，列出首末已知交易日和 `query_covered`。查询日期超出日历窗口（或日历为空）时，`is_trading_day`、`is_market_open` 及最新/已完成交易日推断均为 `null`，会话状态为 `unknown`，而不是确认休市。可用的上一个已知交易日仍由 `previous_trading_day` 提供，不能把它当作当前市场状态。 区间查询也返回同名 `calendar_coverage`，用 `range_status` 区分完全重合（`full`）、部分重合（`partial`）和无重合（`none`），并给出与该源已知窗口的交集日期。列表和 `count` 只统计返回的观测交易日；窗口外的空结果不证明休市，也不把窗口内的证据当作官方保证。
- hot_theme_tracker：当前通过上层聚合复用 `sector_rotation_review + market_pool`

> `stock_orderbook` 当前已支持：
> - 沪深主板：`/hs/real/five/{code}`
> - 科创板：`/tech/real/mmwp/{code}`
> - 北交所：`/bj/stock/real/mmwp/{code}`

> 实际回退行为由实现与实时可用性决定。

---

## 5. 复盘类工具的关键输出约定（摘要）

- `stock_review`：单股复盘摘要（latest_bar/stats/benchmark/windows/summary）。只有日期或前收价、没有当日价格、成交量或成交额观测的占位日线不作为复盘证据；真实零成交和部分有效行情仍保留。明确识别为指数、基金或板块的代码不按股票处理；请求这些类别的记录请使用相应工具。 区间复盘的 `stats.avg_volume` 若有观测并属于已核验的沪市主板日线口径，`stats_units.avg_volume` 标明实际来源的 `lots`（手）或 `shares`（股）；批量及观察池的对应卡片保留该标注。数值和量比不作转换；没有标注的口径不作推断。
- `stock_review_batch`：批量排序与分组（items/groups/summary）。缺少所选排序指标的卡片仍可返回，摘要不会把它们当作首位或末位；真实零值仍参与排序。摘要只描述实际返回的卡片：首端或末端的指标同值时不指定唯一首末位；若 `top_n` 之外仍有具备该指标的已过滤卡片，摘要注明个数，在截取边界数值相同时也注明同值，不暴露未返回卡片的代码。原始排序及聚合计数不变。`data.meta.sort_metric_evidence` 的 `observed_count` 和 `missing_count` 只统计过滤和 `top_n` 截取后实际返回的卡片（`basis=returned_cards`），不代表所有请求标的。区间复盘另在 `data.meta.sort_metric_evidence.range_boundaries` 报告上述返回卡片中有当前排序指标的标的实际日线首尾日期。区间不一致或区间无法核验时，排序仍供查看，但摘要不宣称同区间首末位。首尾一致不代表中间交易日完整；未覆盖有效区间边界时摘要标明确按实际样本。全体返回卡片的日期证据和行情日期仍见 `data.meta.range_sample_evidence` 与 `data.meta.source_date`。
- `sector_review`：板块成员聚合（breadth/stats/sentiment/rotation/structure/rankings/buckets）；支持 `sector_type=primary`（一级行业）和 `sector_type=concept`（概念题材）。 成员名单查询不带复盘日期，`meta.sector_lookup.membership_basis` 为 `undated_provider_membership_lookup`，`membership_as_of` 为 `null`；这不是历史时点成分回测。该处 `total` 保留原有查询返回数，`returned_sample_count` 为送入复盘的成员样本数，受 `requested_member_limit` 限制，不代表板块全部成员数。基准均值只统计有观测的成员（含真实 0%，数量见 `benchmark_summary.observed_benchmark_return_count`）；若筛选后的复盘样本尚未全部完成基准比较，`structure.stronger_ratio` 与 `rotation.outperform_ratio` 为 `null`，比较覆盖见 `breadth.benchmark_comparison_count`，相对强弱榜不纳入无观测成员
- `stock_profile`：公司基本面（profile/dividends/unlocks/quarter_profits/valuation/dividend_summary/unlock_risk）
- `sector_rotation_review`：跨板块比较（rankings/buckets/rotation）
- `capital_flow`：资金流向（`flow_type=market/individual/industry/concept`）；其中 `flow_type=market` 返回 `records`（历史序列）和 `market_summary`（所选日期区间内最新可核验日期的单日摘要）。注意 `market_summary.avg_main_net_inflow_pct` 虽字段名带 `avg`，当前实际语义是 **当日主力资金净流入占比**，不是区间平均值。摘要按字段核对该日的全部观测，不受 `limit` 截断影响；同日一致的有限值（含零）可用，数值互相冲突的字段为 `null`，摘要提示冲突，主力净额冲突时方向也为 `null`。不借用其他日期的数据，原记录及顺序不变。`flow_type=industry/concept` 返回榜单型 `items`，其中 `rank` 表示**上游原始涨跌幅排名**，不是当前按 `net_amount` 重排后的序号。资金流结果带有进程内缓存：新鲜缓存直接返回；上游失败时默认 `allow_stale=false`，不返回旧缓存，只有显式传 `allow_stale=true` 且缓存未超过允许年龄时才返回，并在 `data.meta` 标记 `stale=true` 与 `stale_age_seconds`。板块资金流会在主 endpoint 返回空结果或失败时尝试备用 `stock_sector_fund_flow_rank`，并在 `data.meta` 记录 `endpoint_used` 与 `used_fallback_endpoint`。
- `fund_flow`：沪深市场摘要只使用最新返回日期的同日主力净额证据，判断时包含 `top_n` 截取前的同日记录；有限观测互相冲突时提示无法确认，缺值不覆盖一致的观测（包括零）。不使用其他日期或无日期记录的数值，原始返回行与排序不变。
- `northbound`：日摘要采用源数据中有沪股通或深股通记录的最新北向交易日。仅在该日两路成交净买额均已知时返回两路合计；缺一路为 `null`，抵销为 `0`。摘要中的成交净买卖额不等同于资金净流入。
- `disclosure_calendar`：省略 `period` 或传 `auto` 时，以北京时间的年月按现有规则选择报告期；显式报告期不受时区影响。
- `stock_financial`：财务数据三层视图（snapshot/history/details）。财务摘要及个股快照复用的同花顺报表数据按报告日和指标核对：重复行的缺失值不覆盖已观测的有效数值（含 0）；同一指标若出现不同的有效数值且不能确认版本，则该值为 `null`，并列入相应 `snapshot` 或 `history` 记录的 `conflicting_fields`。行顺序不作为修订依据。
- `limit_stat`：短线情绪统计（封板率/连板分布/炸板/昨涨停今继续率；返回 `partial_failure` + `errors` 标记跌停数据获取失败）。仅在交易日历明确确认休市时回退到上一交易日；请求日期不在日历覆盖范围内时返回可重试的 `PROVIDER_UNAVAILABLE`，不查询或返回其他交易日的股池。
- `block_trade`：摘要中的大宗交易日统计按返回记录计数；折价个股数按返回记录中可识别的证券代码去重。同一股票跨多个交易日只计为一只，缺失或无法识别的代码不计入个股数。日统计记录仍原样返回。
- `market_pool(limit_up)`：轻量涨停池快照；`extra.limit_count` 为当前连续涨停板数/连板高度（1=首板，2=二连板）；`extra.stat` 为涨停统计，格式通常为 `N/M`，表示 **N 天 M 板**（最近 N 个交易日内出现 M 次涨停）。数据源未报告可用连板数时，`limit_count` 为 `null`，不会用 N/M 代替。
- `northbound`：北向资金（当日流向/历史；持股排行因 AKShare/东方财富上游接口不可用已下线）
- `valuation_rank`：估值排名（市场估值温度 + 个股 PE/PB 排名）
- `index_compose`：指数成分与权重（支持集中度统计；返回 `used_fallback_endpoint` + `endpoint_note` 标记权重接口降级）。当 `top_n` 截取已匹配的成分记录时，摘要标明返回样本行数与截取前的匹配行数；权重统计仍只针对返回样本，匹配行数不代表完整指数。
- `industry_valuation_rank`：一级行业估值分位（成员股 PE/PB 聚合后横向排序）
- `earnings_quality`：盈利质量评估（扣非占比/增速一致性/现金转化/ROE/杠杆综合评分）
- `macro_indicator`：宏观经济指标（CPI/PPI/PMI/GDP/LPR/M2等，支持cn/usa/euro/global，latest/history/calendar/overview四种模式）
- `dragon_tiger`：龙虎榜明细（日榜明细/机构买卖/活跃营业部/营业部胜率排行/个股上榜统计）
- `etf_snapshot`：ETF行情快照（全市场实时行情+IOPV折溢价+资金流+份额+净值）
- `convertible_bond`：可转债数据（集思录快照/双低/溢价率/YTM/强赎监控/等权指数）
- `derivatives_data`：期货/期权数据（期货实时+历史/期权合约列表/QVIX隐含波动率）
- `margin_trading`：融资融券数据（两市汇总+个股明细，支持融资买入/融券卖出排序；返回 `partial_failure` + `errors` 标记部分交易所获取失败）

补充（可观测性字段，已在关键工具 meta 中统一输出）：
- `provider_used`：本次实际使用的 provider（或集合）
- `fallback_chain`：本次可用的主备链路
- `latency_ms`：本次调用耗时（毫秒）
- `freshness`：本次响应的观察时间、源数据 as-of 时间/日期和可识别的新鲜度状态
- `data_quality`：本次响应的数据可用性启发式评分（`data_quality_v1`），不表示投资判断
- `stock_candidate_scan`：候选评分（candidate_score/candidate_label/reason_tags/risk_flags）
- `watchlist_review`：观察池评分（watchlist_score/status_label/reason_tags/risk_flags）；未指定日期或区间时按北京时间当天复盘，所有成员共用同一个请求日期。底层个股复盘日线无数据时使用已启用的备用源，不缓存空结果。 `breadth.benchmark_comparison_count` 只统计实际返回且有有效基准比较的标的。仅在非空的返回样本全部可比较时计算 `structure.stronger_ratio`，否则为 `null`，且不添加 `benchmark_outperform` 标签。实际相对收益为 0 是有效比较；`ranked_only` 以实际返回的子集为准。
- `multi_timeframe_review`：多周期一致性（trend_score/trend_label/signal_tags/conflict_notes；指标获取失败时记录 `partial_failure` + errors 含 interval/indicator）
- `etf_snapshot`：请求的行情、份额、净值分区独立获取。某个分区失败时保留其他已完成分区，并通过 `section_status`（`ok` / `empty` / `error` / `not_applicable`）、`partial_failure` 和 `errors` 区分；`empty` 只表示该分区在当前筛选下未返回记录，不表示故障。所有实际尝试均失败时返回结构化错误。
- `market_brief`：涨跌停任一池不可用时，涨跌停差、比值及 `highlights.limit_up_leads_limit_down` 为 `null`；仅当两池数据都可用且跌停数大于零时，`breadth.limit_up_down_ratio_defined` 为 `true`。已知跌停数为零时比值仍未定义，但可比较两边数量。智途返回缺失或为 null 的列表，不作为空池计数；明确的空列表才表示该响应观察到零只。只有点位但没有指数涨跌幅和股池证据时，情绪与轮动为未知，不推断为中性；有涨跌幅的指数数量见 `structure.index_change_observed_count`，返回的指数涨跌幅不齐时不计算上涨比例。 未指定日期的简报只用有可验证源时间、归属本次中国市场日期（Asia/Shanghai）且不晚于接收时刻的指数；被排除的指数原因见 `meta.overview.excluded_index_timestamps`，全部不可用时返回可重试的来源错误。日期相同不保证逐分钟刷新，也不证明市场正在交易。历史简报的 `trade_date` 支持 `YYYY-MM-DD` 或 `YYYYMMDD`；统一按日期查询。非法日期（包括空字符串和带时间的输入）返回 `INVALID_ARGUMENT`，不查询上游。仅省略日期或传 `null` 使用实时简报。历史简报的指数覆盖要求目标交易日确有可用收盘点位（有限且大于零）；无观测时尝试已启用的备用源，不用前一日点位补写目标日。可用收盘点位与前收相同仍表示有效的 0% 涨跌幅。 `structure.coverage_ratio` 是实际纳入简报的不同基准指数数（`covered_index_count`）除以固定基准指数数（`expected_index_count`，目前为 4），不是涨跌幅覆盖率或全市场覆盖率；已验证的点位即使没有涨跌幅也可计入基准覆盖。
- `hot_theme_tracker`：热点主线跟踪（themes/theme_score/theme_label/pool_snapshot）。板块样本的基准比较未完整覆盖时，跑赢比例保持未知，该主题不参加评分；可用的实际零值照常参与。区间模式在每个主题的 `range_sample_evidence` 和总体 `meta.range_sample_evidence` 披露参与计算的成员实际日线起止边界；样本范围不一致、证据不足或未覆盖有效区间边界时，摘要有明确提示，评分和排序不变。总体计数按主题内的成员样本，同一证券参与多个主题时重复计数；边界相同不代表期间每个交易日都有数据。若只有部分板块成员复盘失败，保留已复盘主题，并在 `errors` 中提供 `scope=sector_member_review`、板块名、证券代码和错误类型。池快照查询单日请求的 `trade_date` 或区间请求的 `end_date`；每个池的 `requested_trade_date` 为查询目标，`trade_date` 为实际快照交易日（如周末调整到上一交易日），未取得日期时为 `null`。每个池的 `count` 为数据源返回的完整池行数，不受 `pool_top_n` 限制。直接调用 `market_pool` 时，`count` 仍为实际返回行数，`total_count` 为截断前的行数。 智途明确返回空列表而备用源没有可用记录时，保留可用的 0 条观测和实际交易日；缺失、报错或无法区分空池与未返回的结果不按 0 条处理。

详细字段以实现返回为准，新增字段遵循向后兼容（尽量只增不删）。

---

## 6. 统一响应契约

所有 MCP tool 返回值遵循以下共享字段约定：

### 通用字段（跨 tool）

| 字段 | 类型 | 语义 | 产出 tool |
|---|---|---|---|
| `partial_failure` | bool | 本次调用存在部分数据获取失败 | margin_trading, limit_stat, multi_timeframe_review, stock_quote, stock_candidate_scan, watchlist_review 等 |
| `errors` | list[dict] | 失败条目列表；每条含 `error_code`, `message`, `retryable`, 上下文字段（如 `exchange`, `section`, `interval`, `indicator`, `symbol`） | 同上 |
| `provider_used` | str 或 list[str] | 实际使用的 provider；有实现证据时由业务 `data.meta` 提升到顶层 `meta`，否则为 unknown/缺省 | 按 tool 能力提供 |
| `fallback_chain` | list[str] | 主备 provider 链路；有实现证据时由业务 `data.meta` 提升到顶层 `meta`，否则为 unknown/缺省 | 按 tool 能力提供 |
| `latency_ms` | int | 调用耗时（毫秒）；统一 envelope 中优先从业务 `data.meta` 提升到顶层 `meta` | 所有 tool |
| `freshness` | object | 成功响应的观察时间、源数据 as-of 和新鲜度状态 | 所有成功 tool |
| `data_quality` | object | `data_quality_v1` 评分、标签、因素和 flags；仅表示数据可用性启发式 | 所有成功 tool |

### 降级字段（tool-specific）

| 字段 | 类型 | 语义 | 产出 tool |
|---|---|---|---|
| `used_fallback_endpoint` | bool | 降级到了备用接口；对 `capital_flow` 表示板块资金流是否使用备用 endpoint | index_compose, capital_flow |
| `endpoint_note` | str | 降级原因说明 | index_compose |
| `cache_hit` | bool | 是否使用缓存；不替代数据源，也不保证行情本身新鲜 | capital_flow、stock_quote |
| `stale` | bool | 是否在显式允许下返回旧缓存 | capital_flow |
| `stale_age_seconds` | int | 旧缓存距当前的秒数；仅 stale 结果提供 | capital_flow |
| `endpoint_used` | str | 本次资金流实际使用的上游 endpoint | capital_flow |

### errors 条目通用结构

```json
{
  "error_code": "PROVIDER_UNAVAILABLE",
  "message": "...",
  "retryable": true,
  "provider": "zhitu"
}
```

tool-specific 上下文字段按需附加（如 `exchange`, `section`, `interval`, `indicator`, `symbol`）。

---

## 7. tool ↔ usecase 文件命名映射

| MCP tool 名 | usecase 文件 | 备注 |
|---|---|---|
| stock_search | stock_search.py | 1:1 |
| stock_quote | stock_quote.py | 1:1 |
| stock_history | stock_history.py | 1:1 |
| stock_review | stock_review.py | 1:1 |
| stock_review_batch | stock_review_batch.py | 1:1 |
| stock_orderbook | stock_orderbook.py | 1:1 |
| stock_profile | stock_profile.py | 1:1 |
| stock_financial | stock_financial.py | 1:1 |
| stock_candidate_scan | stock_candidate_scan.py | 1:1 |
| technical_indicator | technical_indicator.py | 1:1 |
| trading_calendar | trading_calendar.py | 1:1 |
| market_overview | market_overview.py | 1:1 |
| market_brief | market_brief.py | 1:1 |
| market_pool | market_pool.py | 1:1 |
| sector_review | sector_review.py | 1:1 |
| sector_rotation_review | sector_rotation_review.py | 1:1 |
| sector_lookup | sector_lookup.py | 1:1 |
| sector_leaders | sector_leaders.py | 1:1 |
| watchlist_review | watchlist_review.py | 1:1 |
| multi_timeframe_review | multi_timeframe_review.py | 1:1 |
| hot_theme_tracker | hot_theme_tracker.py | 1:1 |
| event_calendar | event_calendar.py | 1:1 |
| capital_flow | capital_flow.py | 1:1 |
| limit_stat | limit_stat.py | 1:1 |
| northbound | northbound.py | 1:1 |
| valuation_rank | valuation_rank.py | 1:1 |
| index_compose | index_compose.py | 1:1 |
| index_enhance | index_enhance.py | 1:1 |
| industry_valuation_rank | industry_valuation_rank.py | 1:1 |
| earnings_quality | earnings_quality.py | 1:1 |
| macro_indicator | macro_indicator.py | 1:1 |
| dragon_tiger | dragon_tiger.py | 1:1 |
| etf_snapshot | etf_snapshot.py | 1:1 |
| convertible_bond | convertible_bond.py | 1:1 |
| derivatives_data | derivatives_data.py | 1:1 |
| margin_trading | margin_trading.py | 1:1 |
| provider_health | provider_health.py | 1:1 |
| block_trade | block_trade.py | 1:1 |
| institute_hold | institute_hold.py | 1:1 |
| money_rate | money_rate.py | 1:1 |
| stock_screen | stock_screen.py | 1:1 |
| insider_trade | insider_trade.py | 1:1 |
| dividend_rank | dividend_rank.py | 1:1 |
| shareholder_change | shareholder_change.py | 1:1 |
| disclosure_calendar | disclosure_calendar.py | 1:1 |
| stock_repurchase | stock_repurchase.py | 1:1 |
| stock_compare | stock_compare.py | 1:1 |
| industry_chain | industry_chain.py | 1:1 |
| stock_warrant | stock_warrant.py | 1:1 |
| fund_flow | fund_flow.py | 1:1 |
| limit_up_pool | limit_up_pool.py | 1:1 |
| sec_reveal | sec_reveal.py | 1:1 |

---

## 8. 上游数据源文档入口

### AKShare
- https://akshare.akfamily.xyz/

### Zhitu API
- A 股：https://www.zhituapi.com/hsstockapi.html
- 沪深指数：https://www.zhituapi.com/hsindexapi.html
- 北交所：https://www.zhituapi.com/bjdataapi.html
- 科创板：https://www.zhituapi.com/kcdataapi.html
- 基金：https://www.zhituapi.com/fundmarketapi.html


## 9. 榜单语义统一（v1）
适用工具：`stock_candidate_scan`、`watchlist_review`、`sector_leaders`
- 输入：`sort_by/descending/top_n/return_mode`（三个工具都支持 `return_mode=full|ranked_only`）
- 输出 meta：`filtered_from/filtered_count/ranked_count`


`watchlist_review` 的 `structure.coverage_ratio` = 成功生成复盘卡片的数量 / 请求成员数，不受筛选或 `top_n` 影响；`structure.returned_ratio` = 实际返回的卡片数量 / 请求成员数。部分失败仍读 `partial_failure` / `errors`；宽度、统计与其他结构比率仍基于实际返回的卡片。 卡片仍可保留已取得的行情，但若没有可用于评分的有限指标或持续涨跌记录，`watchlist_score` 为 `null`、`status_label` 为 `unknown`；该卡片不进入评分榜或评分阈值结果，计入 `breadth.unknown_count`。没有可评分的返回卡片时，情绪为 `unknown`，分数保持 `null`，不按中性计算。命名榜单只对该指标有有限观测值的卡片排名，保留有效零值；榜单可以少于 `top_n`。 `ranked_only` 的主卡片列表也只保留当前 `sort_by` 有有限观测值的前 `top_n` 条，`meta.ranked_count` 为实际条数；若该指标均未知，则为空，不拿未知值补齐。 `full` 的主卡片列表与计数约定不变。

单日观察池复盘中，`requested_trade_date` 是请求的日历日期；`trade_date` 是所有成功复盘卡片一致采用的交易日，节假日可能不同。筛选和 `top_n` 不改变这个日期；无已知日期、部分卡片无日期或日期冲突时返回 `null`，分别用 `meta.trade_date_evidence.status` 的 `unavailable`、`partial`、`mixed` 区分；一致时为 `agreed`。成员失败仍见 `partial_failure` / `errors`，该日期不表示所有成员都已成功复盘。区间复盘继续使用 `start_date` / `end_date`。

区间 `watchlist_review` 的 `data.meta.source_date` 和响应外层 `meta.freshness.as_of` 取实际返回卡片的股票日线中最新的可核验日期。筛选与 `ranked_only` 可改变该样本；没有可核验的返回卡片时为 `null`，不以指数基准日期或请求日期代替。该日期不表示所有卡片共用同一天或区间完整；各卡片的实际区间及基准数据仍分别保留。

同一证券的不同代码写法只参与一次 `watchlist_review`。成员数及覆盖率按唯一证券计算；`meta.watchlist.requested_symbols` 保留输入写法，`resolved_symbols` 给出实际复盘的去重标准代码。

`index_enhance` 指定任意日期边界时，历史查询仅提供基准指数收益，并将组合成分与暴露标注为当前数据源快照。当前快照不是历史成分记录；同期成分收益及超额收益不可用（`summary.method=historical_benchmark_only`）。不传日期仍是快照模式；可计算数值但缺少可核实的基准或成分报价日期时，`meta.comparison_date_evidence.status=unverified` 标记日期未核实的估算。

未指定日期或区间的 `stock_review` 和 `stock_review_batch` 使用北京时间当天，批量复盘的所有证券共用同一个请求日期。单日及区间 `stock_review` 可用 `YYYY-MM-DD` 或 `YYYYMMDD` 查询，同一日期按同一日历口径处理并在复盘中统一返回 `YYYY-MM-DD`。只有日历明确确认边界休市时才调整有效交易日，未覆盖日期保持可重试错误。单日复盘必须取得有效交易日的日线；区间复盘至少需要一笔范围内日线，并不据此认定区间数据完整。单个来源只返回目标范围以外的行时，按配置尝试备用源，不会缓存该结果。若所有来源均未给出目标交易日行情，单日复盘返回 `PROVIDER_EMPTY`；批量和自选股复盘仍保留有数据的成员。

在 `market_brief` 内，同一股池中同一标准证券代码的完全相同行只计一次，并在截取 `top_n` 前去重，保留首行顺序。字段不同的记录和其他股池中的同一证券不作合并；这不替代数据源对冲突记录的核验。

历史 `market_brief` 的日涨跌只用供应商明确给出的当日前收价，或交易日历确认的上一交易日收盘价。若两者都缺失，保留目标日可用点位，但涨跌额和涨跌幅为 `null`，不进入涨跌排名或上涨计数。不能用更早的日线补作前收价。 同一数据源在目标交易日返回相互冲突的有效指数收盘价时，不按记录顺序选择；允许时尝试备用数据源，仍无可核验收盘价时不纳入覆盖或排名。目标收盘价可确认、但供应商前收价互相冲突，或没有明确前收且上一交易日收盘价互相冲突时，仍保留点位，日涨跌为 `null`；原因见 `meta.overview.per_index[].day_change_unavailable_reason`。

`stock_review` 的 `volume_ratio` 和 `turnover_ratio` 分别用复盘样本最后一根日线的成交量、成交额除以之前 5 根日线的相应平均值。任一字段在这 6 根日线中缺失、非有限或为负，或前 5 根平均值为零，仅该字段的比率返回 `null`。真实零值仍计入平均，分母为正时当日真实零值返回 0；比率不证明样本包含完整的交易日历。

`stock_review` 的单日和区间模式均按北京时间的交易日归并同一数据源返回的重复日线，每个交易日只进入统计一次。同一字段的有效观测值相互矛盾时，该日该字段为 `null`，不按行序选择；观测一致的其他字段仍保留（含真实零成交量或成交额）。冲突会在摘要中提示，具体日期、原始行数和字段见 `meta.history.daily.session_conflicts`；无冲突时不返回该字段。目标日收盘冲突时，日涨跌及以该收盘为终点的收益不计算。区间和周/月最高或最低值不跳过该字段有冲突的交易日，区间成交量、成交额均值同理；其他区间及字段不受影响。

`capital_flow` 的市场与个股日期区间先筛选数据源实际提供的记录，再返回区间内最近的 `limit` 条。日期筛选不扩充数据源历史覆盖范围。

`limit_up_pool` 省略交易日时按北京时间当天查询东方财富股池，不自动切换到上一交易日；显式日期用 `YYYYMMDD`。

`market_pool` 的交易日接受 `YYYY-MM-DD` 或 `YYYYMMDD`，按统一日期查找；省略日期时使用北京时间当天。只在交易日历明确判定休市时回退上一交易日。日历未覆盖请求日期时，返回可重试的数据源错误，避免把旧榜单当成当前请求的数据。

### ETF 份额统计日期（全量工具档）

`etf_snapshot` 的 `scale` 是上交所指定统计日的基金份额，不是实时或最新份额。请求 `include: ["scale"]` 时填写 `scale_date: "YYYY-MM-DD"`；日期只作用于份额，不影响同时请求的 `spot` 或 `nav`。若未提供日期，程序不会查询 AKShare 的内置示例日：仅请求份额时返回 `INVALID_ARGUMENT`；若其他分区可用，则保留它们并通过 `section_status.scale: "date_required"` 和 `errors` 报告。若提供了非法日期，整个请求在访问数据源前被拒绝。只返回证实属于指定日期的份额记录；不补填历史日期，也不推断该日是最新统计日。


单股复盘的基准收益只用同一数据源在个股真实起止交易日上的有效收盘价。若首选基准数据缺少任一端点或端点价格不可靠，只在配置允许时尝试备用源；不拼接不同数据源的日期或价格。两路都无法比较时，基准收益和相对强弱仍为 `null`，来源和尝试顺序见基准元数据。


`multi_timeframe_review` 的周期收益要求已纳入样本的首尾 K 线均有有限收盘价，且首价非零。首尾缺失时该周期收益为 `null`，不以内侧 K 线替代；最近斜率同样只比较最后两根 K 线。真实的 0% 仍计入。均值和中位数只统计有效周期，`stats.observed_return_count` 表示这些周期的数量，可与 `reviewed_count` 对照；这不代表历史 K 线完整覆盖请求日期范围。

同一工具的价格趋势信号需要实际收盘价。若均线窗口内有收盘价缺失，对应均线比较不计分、不加方向标签，也不跳过缺失位置缩短窗口。短窗独立有数据时仍可用于比较，斜率信号仍只看最后两根 K 线；指标信号及评分阈值不变。

`sec_reveal` 的个股席位、机构明细与机构追踪按不带市场后缀的证券代码匹配。若显式市场与已识别的 A 股代码冲突（例如用 `000001.SH` 请求个股席位），会在查询或读取缓存前返回 `INVALID_ARGUMENT`，不会把同号的其他市场股票当成目标。单独请求活跃营业部不使用 `symbol`。

`convertible_bond` 的行情、强赎和指数历史分区独立。通过 `section_status` 区分 `ok`、请求筛选后没有记录的 `empty` 和加载失败的 `error`；部分失败保留其他分区，并在 `errors` 中列出失败分区与错误类型。所有请求分区均失败时返回结构化错误。失败或空结果均不能当作没有强赎事件。


`valuation_rank` 的 PE 只比较有限正数。负值或零仍保留为供应商原始 PE，但不占 PE 排名，也不作为“样本内相对估值较低”的证据；按 PE 展示时排在有效 PE 之后。若另有可比 PB，仍能按样本内 PB 相对位置分类。 PE、PB 分别计算排名：相同可比值并列，下一名按实际位置编号（如 1、1、3），分类使用并列位置的中点分位。并列条目的显示顺序和 `top_n` 截取规则不变。`pe_available_count` 是返回样本的非空 PE 数，`pe_comparable_count` 是其中可参与 PE 比较的数量。


智途分红、解禁与季度业绩源只有返回明确的列表（可为空）才算完成查询。应用错误、空载荷或没有可识别记录的非空载荷会标为分区失败，不会被当作“没有事件”。事件日历仍保留其他可用分区；最近事件的覆盖状态以 `schedule_coverage` 为准。

`stock_snapshot` 的 `meta.section_coverage.<symbol>.events` 用 `status` 区分三个事件输入全部完成（`complete`）、部分完成（`partial`）和均不可用（`unavailable`）。`inputs` 按 `dividends`、`unlocks`、`quarter_profits` 标注供应商已返回记录（`reported`）、已确认空列表（`confirmed_empty`）或不可用（`unavailable`）。旧的事件数组仍保留；不可用的空数组不表示没有事件。至少一个输入完成时 `present` 为 true，不代表覆盖全部市场事件或确认事件日期。错误详情仍见 `errors`。

`stock_snapshot` 的 `meta.section_coverage.<symbol>.risk` 单独记录解禁风险分区的数据覆盖。`reported` 表示取得了解禁记录，即使个别解禁日未知；`confirmed_empty`（`risk_tags` 含 `unlock_listing_confirmed_empty`）只说明已查询数据源明确返回空列表，不表示没有未来解禁或其他风险。`unavailable` 的 `present` 为 false，并列入 `missing_fields`，即使其他分区正常、为兼容性仍返回带 `risk_data_unavailable` 的风险对象。


命令行 `--tool --payload` 与 `--validate-tool` 都要求 JSON 对象，拒绝 `NaN`、`Infinity` 等非法 JSON 常量以及在运行时溢出为非有限值的数字（例如 `1e999`）。无效输入不发起查询；合法的 `0` 仍用于筛选与计算。


本地按日线聚合的股票周/月成交量和成交额（`stock_history` 的本地聚合路径及 `stock_review` 的周/月窗口）各自要求所有参与聚合的日线都有有效非负值。任一已返回日线缺值，该项总量为 `null`，真实零值照常计入；这不验证整个交易日历是否有缺失日线，不改变供应商直接提供的周/月数据。


`stock_history` 返回日线时，同一上海交易日且行情字段完全一致的重复记录只显示一次。一个供应商同日给出相互冲突的行情字段时，不会任意挑一条或跨来源拼接；若配置允许，会尝试备用供应商。日线区间之外的记录仍不参与日期或重复判断。检查覆盖适配器实际收到的日线，并在本地截取 `limit` 之前执行；上游请求上限不变，不能判断未返回的记录或保证区间日期完整。AKShare 日线缺失前收时，只用上一个不同且收盘价一致的已观测日期补足，不用同日重复记录补足。


日线缺少全部当日价格、成交量和成交额观测时，不计入 `stock_history` 的记录或占用 `limit`，仅有前收价也不能证明该日有行情。有限的部分行情仍保留，包括真实零成交量或成交额。存在这类占位行时，可在 `meta.unobserved_daily_rows_across_attempts` 查看已剔除数量；没有有效记录且没有更具体的供应商错误时，这类响应返回 `PROVIDER_BAD_RESPONSE`，区别于真正的空返回（`PROVIDER_EMPTY`）。


有 `section_status` 的返回中，未请求分区为兼容接口保留的空数组不会触发 `data_quality.flags` 中的 `empty_result`；失败分区由 `partial_failure` 单独反映。已请求且确实没有返回记录（包括已响应但被条件筛空的结果），或所有请求分区均不适用时，仍会标为结果为空。该标记不代表市场中没有相关事件。


`stock_candidate_scan` 缺乏有限评分指标及可计分连续涨跌证据时保留复盘卡片，但分数为 `null`、标签为 `unknown`，不进入评分榜或通过最低分阈值。命名榜单和 `ranked_only` 只展开相应排序指标有观测的卡片，可能少于 `top_n`；真实零值仍可参与。没有可评分卡片时，候选池情绪为未知，而非中性。


个股复盘保留源提供的原始日线。零、负数或非有限收盘价不作为日涨跌、连续涨跌、波动率或回撤的价格证据；波动率只用有可比较收盘与前收的日收益，回撤在窗口内已有日线缺少有效收盘价时保持未知。这不补填缺失交易日，真实的零涨跌和零回撤仍可显示。
