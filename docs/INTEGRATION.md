# Integration Guide (`cn-stock-mcp`)

Last Updated: 2026-09-05

## 1) 本地运行与自检

> Windows 客户端的 AI 自部署以 `docs/AI_DEPLOY_WINDOWS.md` 为准。开发联调时，AI agent 建议先读 `docs/AGENT_MINIMAL.md` 与 `docs/EXAMPLES_MINIMAL.md`。

以下源码命令假定当前目录已是仓库根目录。公开安装用户应运行固定版本的 `cn-stock-mcp==0.2.2`，不需要源码目录或 `PYTHONPATH`。

### 列出 tools
```bash
PYTHONPATH=src python -m cn_stock_mcp.main --list-tools
```

### provider 健康检查
```bash
HTTP_PROXY= HTTPS_PROXY= ALL_PROXY= http_proxy= https_proxy= all_proxy= \
PYTHONPATH=src python -m cn_stock_mcp.main --tool provider_health --payload '{}'
```

### 启动 stdio MCP 服务
```bash
PYTHONPATH=src python -m cn_stock_mcp.main --stdio
```

### 非 live 稳定回归
```bash
.venv/bin/python -m pytest -q -m "not live"
```

在提供 `make` 的环境，也可以运行 `make PYTHON=.venv/bin/python test`。不必激活虚拟环境；默认安装和测试都使用 `PYTHON` 指定的解释器。`test` 和 `ci` 排除 live 用例，`test-all` 不排除。

### live smoke（推荐）
```bash
bash scripts/smoke_live.sh
```

> 说明：`scripts/smoke_live.sh` 是对 `pytest -q tests/live -m "live and smoke" --maxfail=1 -rA` 的薄包装；与 `.github/workflows/live-smoke.yml` 使用同一命令。

> 约束：stdio 模式不要向 stdout 打普通日志，调试日志写 stderr 或文件。

### Windows 开发环境（推荐）

本项目在 Windows 上使用普通 CPython 3.13.2 验证通过。若机器同时安装了 Python 3.13t，不要使用默认的 `py` 或 `py -3`；请使用 `py -3.13`，或直接调用项目虚拟环境中的解释器：

```powershell
cd F:\agents\code\cn-stock-mcp
& .\.venv\Scripts\python.exe -V
& .\.venv\Scripts\python.exe -m pip check
& .\.venv\Scripts\cn-stock-mcp.exe --doctor
& .\.venv\Scripts\cn-stock-mcp.exe --doctor-network
```

PowerShell 如果禁止执行 `Activate.ps1`，不需要修改全局执行策略，直接使用上述 `.venv\Scripts` 路径即可。

运行本地回归时，如果系统临时目录没有写权限，可将 pytest 临时目录放到项目临时目录，并关闭 pytest cache：

```powershell
$env:TEMP = "F:\agents\code\temp\cn-stock-mcp-pytest"
$env:TMP = $env:TEMP
& .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider -m "not live"
```

当前 Provider 已在进程内复用；首次 MCP registry 构建约 0.33 秒，后续构建约 0.06 秒。

---

## 2) 通用 MCP 挂载配置

### 方案 A：项目虚拟环境 Python（推荐）

```json
{
  "command": "/tmp/cn-stock-mcp-venv/bin/python",
  "args": ["-m", "cn_stock_mcp.main", "--stdio"],
  "cwd": "/path/to/cn-stock-mcp",
  "env": {
    "PYTHONPATH": "src",
    "HTTP_PROXY": "",
    "HTTPS_PROXY": "",
    "ALL_PROXY": "",
    "http_proxy": "",
    "https_proxy": "",
    "all_proxy": ""
  }
}
```

### 方案 B：系统 Python（依赖已安装）

```json
{
  "command": "python3",
  "args": ["-m", "cn_stock_mcp.main", "--stdio"],
  "cwd": "/path/to/cn-stock-mcp",
  "env": {
    "PYTHONPATH": "src",
    "HTTP_PROXY": "",
    "HTTPS_PROXY": "",
    "ALL_PROXY": "",
    "http_proxy": "",
    "https_proxy": "",
    "all_proxy": ""
  }
}
```

Windows 源码目录方式对应配置（将路径替换为实际项目目录）：

```json
{
  "command": "C:\\path\\to\\cn-stock-mcp\\.venv\\Scripts\\python.exe",
  "args": ["-m", "cn_stock_mcp.main", "--stdio"],
  "cwd": "C:\\path\\to\\cn-stock-mcp",
  "env": {
    "PYTHONPATH": "src"
  }
}
```

---

## 3) 联调清单

目标：确认宿主能拉起服务、识别 tools、完成核心调用。

### Step 1 - 识别工具（full 档联调）
至少应看到：
- stock_search
- stock_quote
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
- sector_lookup
- sector_review
- sector_rotation_review
- provider_health

完整 `full` 档当前注册 53 个工具；`retail_v1_preview` 只暴露 10 个高层工具。上面的清单是 full 档联调清单；如果客户使用 retail 档，Host 只应看到该 10 个工具，不能把隐藏工具当成故障。

### Step 2 - 调用回归（建议顺序）
1. `provider_health`（full 档；retail 档请使用 CLI `--doctor-network`）
2. `stock_quote`（stock-main / index / BJ）
3. `stock_history`（stock）
4. `market_overview`
5. `sector_lookup`（先 list；`children/members` 现在要求显式传 `sector_type=primary|concept`，缺少参数会直接报错，不会请求上游）
6. `stock_review`（优先使用最近有效交易日，不要长期写死旧 `trade_date`）
7. `market_pool` 或 provider 直连最小路径
8. 更重的 `sector_review` / `sector_rotation_review` / `stock_candidate_scan` / `watchlist_review` / `multi_timeframe_review` 放到 extended live 回归

### Step 3 - 常见风险点
- 环境变量未透传（尤其 token）
- cwd 或 PYTHONPATH 错误
- 宿主注入代理变量导致上游请求异常
- Python 解释器与依赖环境不一致
- live 测试写死旧 `trade_date` 或脆弱 `sector_name`，导致 smoke 偶发失败
- 把 smoke 和 extended live 回归混在一起，导致 CI 信号噪声过大

---

## 4) 验收标准

满足以下条件即可判定挂载可用：
1. `--list-tools` 与宿主看到的工具集一致。
2. full 档的 `provider_health` 成功；retail 档由 `--doctor-network` 完成同等上游诊断。
3. `live smoke` 命令（`bash scripts/smoke_live.sh`）至少能稳定跑通核心链路。
4. 更重的 live extended 用例可单独执行，不与默认 smoke 混跑。
5. stdio 模式下协议输出正常，无 stdout 杂日志干扰。

本次 P2 验证的具体结果见：`docs/P2_DELIVERY_RECORD_2026-08-13.md`。
