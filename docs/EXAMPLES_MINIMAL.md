# Minimal Examples (`cn-stock-mcp`)

以下命令使用已安装的 `cn-stock-mcp`，不依赖源码目录。先完成本地自检，再按当前工具档位选择示例。使用 `--init-config` 建立的配置默认是零售档 `retail_v1_preview`。 示例中固定的 `trade_date` 只演示参数格式，不保证该日有数据；实际按日查询时请换成所需的有效交易日。

## 本地自检（离线）

```bash
cn-stock-mcp --doctor --json
```

这条命令不检查上游网络。明确需要排查上游连通性时，两个档位都可使用 `cn-stock-mcp --doctor-network --json`；它会联系数据源。

## 默认零售档：请求预检（不查询数据）

`--validate-tool` 只验证当前档位和请求参数，不调用数据源。确认参数后，要实际查询再把命令中的 `--validate-tool` 改为 `--tool`。

### 实时行情

```bash
cn-stock-mcp --validate-tool stock_quote --payload '{"symbols":["600519.SH"],"sec_type":"stock"}'
```

### 历史走势

```bash
cn-stock-mcp --validate-tool stock_history --payload '{"symbol":"000001.SH","sec_type":"index","interval":"d","limit":30}'
```

### 市场简报

```bash
cn-stock-mcp --validate-tool market_brief --payload '{"brief_type":"close","trade_date":"2026-05-01","top_n":3}'
```

### 单板块复盘

```bash
cn-stock-mcp --validate-tool sector_review --payload '{"sector_name":"人工智能","sector_type":"concept","trade_date":"2026-04-30","top_n":3,"limit":20}'
```

## 仅完整档：已主动启用 `tool_profile=full`

以下工具不在默认零售档。这里的 `--tool` 命令会调用数据源；只检查请求时改用 `--validate-tool`。

### 数据源健康检查

```bash
cn-stock-mcp --tool provider_health --payload '{}'
```

### 板块成员股

```bash
cn-stock-mcp --tool sector_lookup --payload '{"mode":"children","sector_type":"primary","sector_name":"银行","limit":20}'
```

### 多板块轮动

```bash
cn-stock-mcp --tool sector_rotation_review --payload '{"sector_names":["1000信息","1000工业"],"sector_type":"primary","trade_date":"2026-05-06","top_n":2,"member_top_n":2,"limit":5}'
```
