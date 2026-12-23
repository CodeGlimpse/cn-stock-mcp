# 首发 retail 与 Codex 验收

版本 `0.2.3` 已正式发布，本页用于客户逐单验收。首发验收 Windows 11 x64、普通 CPython 3.13、Codex、retail 10 工具。研发本轮未执行真实行情查询或实际 Host 测试；客户验收结果另行记录。离线测试、MCP 客户端脚本与真实 Codex 客户端分别记录，不能互相代替。

## 1. 安装与协议检查

先按 [AI_DEPLOY_WINDOWS.md](AI_DEPLOY_WINDOWS.md) 验证 wheel 与依赖约束 SHA256，完成安装、`pip check`、`--version` 和本地 `--doctor`。安装包自带验收工具：

```powershell
$venv = Join-Path $env:LOCALAPPDATA "cn-stock-mcp\runtime\venv"
$python = Join-Path $venv "Scripts\python.exe"
$mcpExe = Join-Path $venv "Scripts\cn-stock-mcp.exe"
$docs = (& $mcpExe --docs-path).Trim()
$tools = Join-Path (Split-Path $docs -Parent) "tools"
$constraints = Join-Path (Split-Path $docs -Parent) "constraints-windows-py313.txt"
& $python (Join-Path $tools "verify_runtime_constraints.py") $constraints --installed
```

`verify_mcp_stdio.py` 检查 initialize、工具数量与 INVALID_ARGUMENT 错误响应，不访问行情，不能证明有效数据可用。单元测试中的成功响应使用固定样本，也不能充当真实数据证据。

### 客户端接入预演（不访问行情）

[已发布 v0.2.3 的 Windows 作业](https://github.com/CodeGlimpse/cn-stock-mcp/actions/runs/34147728233/job/101906011510) 通过了干净环境装包、依赖/许可核对和 Python MCP SDK smoke。它不是 Windows 11 上真实 Codex 的验收，也不覆盖之后改动的候选分支。

1. 使用 Windows 11 x64 标准用户、普通 CPython 3.13 和隔离的测试客户端配置。记录 Windows、Python、**实际运行的 Codex 客户端类型和版本**、wheel 与约束文件的 SHA256、从开始安装到看到工具清单的耗时。桌面、CLI 与 IDE 扩展的版本分别记录。Desktop 还须记录设置中 Agent environment（Windows 原生或 WSL）；集成终端的 PowerShell 不能证明 Agent 运行于原生 Windows。不是原生 Windows 时，Windows 11 Desktop 项记未验收。参见 [Windows 官方说明](https://learn.chatgpt.com/docs/windows/windows-app#windows-subsystem-for-linux-wsl)。
2. 在没有其他项目 `.env` 或继承市场凭据的环境中，在独立空测试目录（绝对路径 `$testCwd`）中为测试子进程指定一个独立的 `CN_STOCK_MCP_CONFIG` 文件（绝对路径 `$testConfig`），内容仅为 `{"tool_profile":"retail_v1_preview"}`。不要修改日常 Codex 配置。空白凭据不等于禁止访问行情；只有能确认测试 MCP 子进程的外部联网被隔离时，才进行客户端预演。无法隔离则标记 `BLOCKED`，不要用真实请求来替代。Codex 本身需要联网时，不把本次记录称作整机离线。
3. 先使用下方“原始 stdio 工具目录”命令，独立连接同一安装包中的绝对入口、同一空测试目录与无 Token 配置，核对未经 Host 过滤的 10 个工具名。不符合则停止，不继续 Desktop 验收。仅核对工具数量或静态 `--list-tools` 不足以确认实际入口的协议目录。
4. 再在实际 Codex Desktop 会话中查看服务状态及工具列表，逐名核对同样的 10 个工具。保留正常的 `enabled_tools` 白名单；它可能遮住服务端的多余工具，所以 Desktop 可见目录与原始目录分别记账。只看到连接、没有工具名时，目录记 `NOT_RUN`。不要用模型文字回复、独立 CLI 或另行启动的 app-server 代替 Desktop 会话证据。
5. 只有确实能从客户端看到发出了空 `symbols` 的无效请求时，才记录客户端参数校验。应返回 `INVALID_ARGUMENT`，且不执行行情请求。如果客户端没发出该调用，或只看到了模型回复而没有协议证据，就填 `NOT_RUN`；不要改用有效行情请求。
6. 在同一测试作用域完成两轮「启用测试配置 → 重启并看到准确工具清单 → 恢复原状态 → 重启并确认恢复」，分别记录结果。保留脱敏清单、状态和耗时，不保存完整配置、凭据或原始日志。

#### 原始 stdio 工具目录

首发 v0.2.3 随包的 `verify_mcp_stdio.py` 只核对工具数量，不能证明准确名称。使用已校验、已安装版本的 Python MCP SDK 补做下面的协议目录检查；不安装开发版本，不调用任何工具。下面三个路径变量应已指向本次隔离测试的绝对入口、无 Token 配置和空工作目录；实际 Desktop 模板也须使用相同的入口、`--stdio`、配置路径、`cwd`、`TOOL_PROFILE=retail_v1_preview` 与 `PYTHONUTF8=1`。先确认测试 MCP 子进程外部联网隔离，不把该脚本视为联网隔离措施。

```powershell
@'
import json
import os
import sys
from pathlib import Path

import anyio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

EXPECTED = {
    "hot_theme_tracker", "market_brief", "sector_review", "stock_history",
    "stock_quote", "stock_review", "stock_search", "stock_snapshot",
    "trading_calendar", "watchlist_review",
}

async def check():
    command, config, cwd = (str(Path(p).resolve(strict=True)) for p in sys.argv[1:])
    params = StdioServerParameters(
        command=command, args=["--stdio"], cwd=cwd,
        env={
            "CN_STOCK_MCP_CONFIG": config,
            "TOOL_PROFILE": "retail_v1_preview",
            "PYTHONUTF8": "1",
        },
    )
    with open(os.devnull, 'w', encoding='utf-8') as errlog, anyio.fail_after(60):
        async with stdio_client(params, errlog=errlog) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                info = await session.initialize()
                inventory = await session.list_tools()
                names = [tool.name for tool in inventory.tools]
    ok = (
        info.server_info.name == "cn-stock-mcp"
        and info.server_info.version == "0.2.3"
        and inventory.next_cursor is None
        and len(names) == len(EXPECTED)
        and set(names) == EXPECTED
    )
    print(json.dumps({
        "raw_inventory": "PASS" if ok else "FAIL",
        "tools": sorted(EXPECTED) if ok else [],
        "count": len(names),
    }))
    return ok

if __name__ == "__main__":
    try:
        passed = anyio.run(check)
    except Exception:
        print('{"raw_inventory":"BLOCKED"}')
        sys.exit(3)
    sys.exit(0 if passed else 1)
'@ | & $python - $mcpExe $testConfig $testCwd
if ($LASTEXITCODE -ne 0) { throw "Raw MCP inventory was not verified; stop acceptance." }
```

标准输出仅记录脱敏状态、数量和通过时的确定工具名；不保存服务端原始诊断日志。脚本只做 initialize / tools/list，非零退出不继续，不证明无效参数、客户端或行情验收。连接和清理另行观察。若使用已发布版本之后的独立候选包，按该包的已验证版本和约定工具目录重新确认，不用同名开发 wheel 代替正式发行包。

| 证据 | 记录方式 |
| --- | --- |
| 托管 Windows / Python SDK smoke | 写明实际版本和作业链接，不能替代本次 Codex |
| 已装入口原始 stdio 目录 | 独立核对实际 tool names、数量、版本和是否完整；记录 PASS / FAIL / BLOCKED |
| Windows 11 上的真实 Codex Desktop | 记录 Agent environment；分列连接、可见工具目录、参数校验、两轮恢复；各填实际结果或 `NOT_RUN` / `BLOCKED` |
| 固定样本回放 | 单独记录用例与结果，不是实时报价或客户客户端证据 |
| 真实行情 | 此预演始终 `NOT_RUN`，不运行后文的真实查询 |

客户若另行授权真实行情验收，再按第 2～4 节处理。无数据预演通过不代表完成了客户的真实行情验收。

## 2. 先展示真实查询计划

```powershell
$configPath = Join-Path $env:LOCALAPPDATA "cn-stock-mcp\config.json"
$acceptance = Join-Path $tools "verify_retail_acceptance.py"
& $python $acceptance --command $mcpExe --config $configPath --expected-version 0.2.3
```

不加 `--run-live` 时只输出计划，不启动服务、不读取配置、不访问上游。确认客户自己的 Token 已手动配置，并获得本次真实请求授权后才能执行下一节。

| 顺序 | 工具 | 样本与限制 |
| --- | --- | --- |
| 1 | trading_calendar | 最近 5 个交易日，取得真实查询日期与交易时段 |
| 2 | stock_search | 平安银行，最多 5 项 |
| 3 | stock_quote | 000001.SZ，一只股票 |
| 4 | stock_history | 000001.SZ，日线 5 条，AKShare |
| 5 | stock_snapshot | 一只股票，仅行情和 5 条日线，30 秒等待预算 |
| 6 | stock_review | 一只股票，使用步骤 1 的最近交易日 |
| 7 | watchlist_review | 一只股票，top_n=1 |
| 8 | market_brief | close 简报，top_n=3，不包含股池 |
| 9 | hot_theme_tracker | 自动取 2 个一级行业，每行业最多 2 个成员，不包含股池 |
| 10 | sector_review | 使用步骤 9 的一个真实行业名，最多 2 个成员 |

总共最多 10 次顺序 MCP 工具调用；任何非 PASS 结果停止后续调用，不自动重试。不暴露 full 档工具，也不预设行业名。单次 MCP 等待默认 60 秒；超时关闭本次子进程。第三方同步调用在取消前可能仍消耗请求。

## 3. 执行与保存报告

选择新的报告文件，不覆盖以往证据：

```powershell
$reports = Join-Path $env:LOCALAPPDATA "cn-stock-mcp\acceptance"
New-Item -ItemType Directory -Path $reports -Force | Out-Null
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$report = Join-Path $reports "retail-0.2.3-$stamp.json"
& $python $acceptance --command $mcpExe --config $configPath --expected-version 0.2.3 --report $report --zhitu-budget 60 --run-live
```

脚本只让 MCP 子进程读取指定 Token 配置，并在空临时目录启动以避开其他项目的 `.env`。报告只保存允许的来源名、时间、状态、记录数量、耗时和错误类别，不保存 Token、错误原文、URL、原始行情或评分。

`--zhitu-budget 60` 仅限制本次进程中每个 Token 的智兔配额计数；有多个 Token 时上限分别计算。它不是整个账户、AKShare 或所有 HTTP 请求的硬上限，也不等于实际计费数。MCP 复合工具、fallback 和底层重试可能发出多个请求；实际消耗以供应商后台为准。报告明确写 `upstream_request_count: not_measured`。

| 状态 | 退出码 | 含义与处理 |
| --- | --- | --- |
| PASS | 0 | 本轮限定样本和元数据完整；不证明全部市场、全部参数或 Codex 客户端已通过 |
| PARTIAL | 2 | 部分缺失、空数据、旧数据、来源或时间无法核验；保留报告，人工复核后决定补测 |
| FAIL | 1 | 协议、版本、工具集或数据契约不符；停止并定位 |
| BLOCKED | 3 | 配置/程序缺失、连接、Token、额度、上游或超时阻塞；记录未执行项，处理后另开一份报告 |

计划模式本身退出 0 只表示计划生成成功，其报告状态仍是 BLOCKED。周末、节假日的 `aged_data` 也会保守标成 PARTIAL；结合最近交易日、数据时间和交易时段人工核验，不把服务端观察时间当作行情时间。部分成功不是自动通过，不循环重试以凑够成功次数。

## 4. 真实 Codex 客户端记录

按 [CODEX_TEMPLATE.md](CODEX_TEMPLATE.md) 完成配置和问答，保存下表。脚本的 `host_acceptance` 永远是 `NOT_RUN`，需要单独完成本项。

| 字段 | 实际验收记录 |
| --- | --- |
| 日期、验收人员、交付编号 | `[填写；不录入账户秘密]` |
| Windows / Python 版本、是否标准用户 | `[填写]` |
| 软件版本、wheel SHA256 | `[填写]` |
| Codex 客户端 | `[桌面 / CLI / IDE 扩展，填写实际版本]` |
| 配置备份与恢复验证 | `[本机记录，不上传完整配置]` |
| server 连接、10 工具列表 | `[PASS / FAIL / BLOCKED，附脱敏依据]` |
| 实际调用 | `[trading_calendar、stock_quote 的调用与结果]` |
| 回答核对 | `[symbol、来源、as_of、时段、fallback、partial_failure、data_quality、免责声明]` |
| retail 报告 | `[报告文件名、状态及未完成项]` |
| 升级/回滚 | `[约定版本安装与配置恢复结果]` |
| 最终结论 | `[通过 / 待补测 / 未通过，确认人员与时间]` |

只写“Codex 已配置”或粘贴模型自称成功不足以验收；必须看到实际工具调用和数据。不得把本机 CLI 版本推断成桌面或 IDE 扩展版本。
