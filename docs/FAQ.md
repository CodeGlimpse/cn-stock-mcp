# FAQ (`cn-stock-mcp`)

如果你是第一次安装，先看：
- `docs/HANDOFF_MINIMAL.md`
- `docs/HOST_CONFIG_TEMPLATES.md`

---

## 1) 我已经安装了，为什么还是提示找不到 `cn-stock-mcp`？

先确认是终端找不到命令，还是宿主使用的 Python 里没有装包。全局安装不能修复另一个虚拟环境。

**Windows 客户交付：** 从[共同准备](WINDOWS_AGENT_SETUP.md#1-安装一次记录两个路径)取得已核验的启动器绝对路径 `$mcpExe`。下面从同一文件夹找 `python.exe`，不依赖 PATH，也不需要上一轮安装命令留在当前 PowerShell 会话中：

```powershell
if (-not $mcpExe -or -not (Test-Path -LiteralPath $mcpExe -PathType Leaf)) {
    throw '先按共同准备确认 cn-stock-mcp.exe 的绝对路径。'
}
$python = Join-Path (Split-Path -LiteralPath $mcpExe) 'python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) { throw '同一环境中找不到 python.exe。' }
& $python -m pip show cn-stock-mcp
if ($LASTEXITCODE -ne 0) { throw '该 Python 环境中找不到 cn-stock-mcp。' }
& $mcpExe --version
if ($LASTEXITCODE -ne 0) { throw '该启动器未能正常报告版本。' }
```

如果两处版本都是 `0.2.3`、绝对路径能启动，但直接键入 `cn-stock-mcp` 找不到，只需让宿主用这个绝对路径，不用改系统 PATH。若路径缺失、包没装或版本不对，回到[固定 wheel 安装流程](AI_DEPLOY_WINDOWS.md#2-固定版本安装)，核验 `cn-stock-mcp==0.2.3` 的 wheel 与依赖约束；校验失败就停止，不降级，也不覆盖现有已用环境。版本输出只用于定位问题，不能代替安装来源校验。

**其他平台或源码开发：** 用宿主配置里的 Python 检查 `python -m pip show cn-stock-mcp` 和 `python -m cn_stock_mcp.main --version`（将 `python` 替换为实际解释器路径）。若模块可运行但终端找不到启动器，可继续用模块方式；确需安装时，参照[通用安装](../README.md#安装)。

这些本地检查不会查询行情，也不需要 Token。

---

## 2) 为什么 `cn-stock-mcp --doctor` 返回的是 `WARN`，不是 `OK`？

这是当前设计的一部分，不一定代表程序坏了。

`--doctor` 默认只做：
- Python 环境检查
- 包版本检查
- 命令是否在 PATH
- 用户配置文件是否可读取、JSON 是否有效以及（可检查时）权限是否过宽
- token 是否能解析到
- tool registry 是否正常

它**不会默认联网**。

常见 `WARN` 包括：
- 本地源码环境里命令不在 PATH
- 你还没配置 token
- 联网检查被刻意跳过

如果你要进一步检查上游连通性，请运行：

```bash
cn-stock-mcp --doctor-network
```

---

## 3) `--doctor-network` 提示没有 token，怎么办？

说明用户配置文件中还没有 token。先运行：

```json
cn-stock-mcp --init-config
```

然后由用户手动填写 `%LOCALAPPDATA%\\cn-stock-mcp\\config.json`；不要把 token 写进宿主配置。

最简单的处理方式是直接参考：
- `.mcp.sample.json`
- `docs/HOST_CONFIG_TEMPLATES.md`

---

## 4) `provider_health` 失败，通常表示什么？

最常见有三类：
- token 无效
- 网络访问上游失败
- 上游服务临时异常

建议排查顺序：
1. 先确认 token 是否正确
2. 再跑 `cn-stock-mcp --doctor-network`
3. 再单独跑：

```bash
cn-stock-mcp --tool provider_health --payload '{}'
```

如果你在公司网络、代理环境或 VPS 上运行，还要检查代理变量是否影响了上游请求。`provider_health` 在 `retail_v1_preview` 中默认隐藏；优先使用 CLI 的 `--doctor-network`，或显式启用 `tool_profile=full` 后再从 Host 调用。

---

## 5) 宿主能启动进程，但看不到 tools，通常是什么问题？

最常见是下面几类：
- Python 解释器不对
- 依赖装在别的虚拟环境里
- `cwd` 错了
- 源码运行时漏了 `PYTHONPATH=src`
- 用户配置文件路径不存在或没有读取权限

如果你是源码目录方式挂载，优先对照：
- `docs/HOST_CONFIG_TEMPLATES.md`
- `docs/INTEGRATION.md`

---

## 6) 为什么不建议默认先跑 `provider_health`？

因为它会真的访问上游。

这意味着：
- 会增加延迟
- 会消耗上游额度
- 在离线/无 token 环境下没有意义

正常业务调用时：
- 直接用具体 tool 即可
- 只有在诊断上游问题时再调用 `provider_health`

---

## 7) `sector_lookup` 查“银行”“人工智能”这类板块成员时为什么报错？

因为当前 `children/members` 语义下，**必须显式传 `sector_type`**。

正确示例：

```json
{"mode":"children","sector_type":"primary","sector_name":"银行","limit":20}
```

错误示例：

```json
{"mode":"children","sector_name":"银行","limit":20}
```

---

## 8) 我是人类用户 / AI agent / 集成人员，应该分别先看哪份文档？

### 人类最终用户
1. `docs/HANDOFF_MINIMAL.md`
2. `docs/HOST_CONFIG_TEMPLATES.md`
3. `docs/FAQ.md`

### AI agent
1. `docs/AGENT_MINIMAL.md`
2. `docs/EXAMPLES_MINIMAL.md`
3. `docs/INTERFACE_SCHEMA.md`（需要详细契约时）

### 集成 / 联调人员
1. `docs/INTEGRATION.md`
2. `docs/COMPATIBILITY.md`
3. `docs/OPENCLAW_INTEGRATION.md`（如果你用 OpenClaw）

---

## 9) Windows 上为什么 `py` 会启动 Python 3.13t？

如果同时安装了普通 CPython 3.13 和 free-threaded 3.13t，Windows Python Launcher 会在 `py` 或 `py -3` 的“最新 3.x”选择中优先使用 3.13t。

本项目的 Windows/MCP 开发环境应使用普通 CPython 3.13：

```powershell
py -3.13 -V
& .\.venv\Scripts\python.exe -V
```

不要用 `py -3.13t` 运行本项目。当前 MCP 的 Windows stdio 依赖 `pywin32`，其可用发布物没有 `cp313t` wheel。完整兼容边界见 `docs/COMPATIBILITY.md`。
