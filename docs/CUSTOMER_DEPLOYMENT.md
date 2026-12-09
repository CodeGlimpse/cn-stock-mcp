# cn-stock-mcp 客户部署与排障说明

> 适用版本：cn-stock-mcp 0.2.3。安装前核对同版本 PyPI、GitHub Release 与校验文件；缺失时停止，不改装 main。实际公开状态以发布平台为准。

适用版本：`cn-stock-mcp==0.2.3`

本文件面向客户、交付人员和负责部署的 AI Agent。Windows 是首发版本的重点部署平台；完整的 Agent 执行合同见 [AI_DEPLOY_WINDOWS.md](AI_DEPLOY_WINDOWS.md)。

客户如需直接把任务交给自己的本地 AI Agent，可复制 [AI_DEPLOY_PROMPT.md](AI_DEPLOY_PROMPT.md)；销售范围与支持期应在成交前按 [COMMERCIAL_DELIVERY_TEMPLATE.md](COMMERCIAL_DELIVERY_TEMPLATE.md) 明确。

## 1. 先了解产品边界

`cn-stock-mcp` 是本机运行的 MCP stdio server：

- 不连接券商
- 不保存交易账户
- 不下单、不买卖、不自动交易
- 不提供投资参考、投资建议或风险建议
- 默认不启用遥测或远程管理服务

行情和分析数据来自 AKShare、智兔（Zhitu）及其下游公开接口，可能延迟、缺失、限流或发生字段变化。

## 2. 推荐部署方式：Windows 用户级虚拟环境

### 环境要求

- Windows x64
- 普通 CPython 3.13（不要使用 `3.13t` free-threaded 版本）
- 可访问 PyPI 的网络
- 能够运行 PowerShell

### 安装固定版本

正式交付统一按 [AI_DEPLOY_WINDOWS.md](AI_DEPLOY_WINDOWS.md) 的固定版本安装步骤执行：下载同版本 wheel、约束与校验清单，分别验证 SHA256，再安装并检查依赖。公开 Release 或校验项缺失时停止，不使用无版本安装或 GitHub main。

完成安装后记录通过验证的启动器绝对路径。每个 PowerShell 会话先完成 [Windows 共同准备第 1 节](WINDOWS_AGENT_SETUP.md#1-安装一次记录两个路径)，再使用检查过的 `$mcpExe`、它旁边的 `$python` 和独立的 `$configPath`：

```powershell
if (-not $mcpExe) { throw 'Run the shared preparation block first.' }
& $mcpExe --version
```

预期软件版本为 0.2.3。Windows 约束只适用于普通 CPython 3.13；其他平台或 Python 版本需另行约定和验收。

### 创建配置文件

仅当已选配置不存在时，由最终使用者在自己的 Windows 账号下运行；恢复安装继续使用原来的配置，不重新初始化：

```powershell
if (-not $mcpExe -or -not $configPath) { throw 'Run the shared preparation block first.' }
if (-not (Test-Path -LiteralPath $configPath)) { & $mcpExe --init-config }
```

默认配置文件：

```text
%LOCALAPPDATA%\cn-stock-mcp\config.json
```

程序会创建空 token 模板并尝试收紧 ACL，保留执行账号、可识别的交互用户账号和 `SYSTEM`。部署 Agent、MCP Host 和用户编辑配置文件时，最好使用同一个 Windows 账号；如果 Agent 在沙箱或服务账号中运行，仍应由最终用户确认自己可打开文件，见“权限问题”。

## 3. 如何获取智兔（Zhitu）token

智兔 token 不是本项目免费附带的凭据，需要客户自行向智兔官方申请或购买。

官方入口：

- [智兔证书获取页面](https://zhituapi.com/gettoken.html)
- [智兔接入说明](https://www.zhituapi.com/access.html)
- [智兔服务条款](https://zhituapi.com/termsofservice.html)

申请流程以智兔官网当前页面为准，通常包括：

1. 打开官方证书获取页面。
2. 查看当前可用证书类型、请求额度、频率、有效期和使用限制。
3. 按页面要求申请免费证书或购买适合自己的证书。
4. 按官方页面提示获取 Token 证书字符串。
5. 保存好 token；不要把它发送给销售、AI Agent、MCP Host、聊天窗口或工单附件。

智兔的套餐、价格、额度和申请流程可能变化，本文不承诺具体价格或额度。使用前请阅读智兔当前服务条款；token 可能有期限和次数限制，且不得超出上游条款进行转让、转售、再分发或第三方使用。

### 手动写入 token

用记事本打开配置文件。保存时请选择 UTF-8；带或不带 UTF-8 BOM 均可读取：

```powershell
notepad $configPath
```

只修改 `primary` 的值，结构类似：

```json
{
  "tool_profile": "retail_v1_preview",
  "zhitu": {
    "default": "primary",
    "tokens": {
      "primary": "在这里粘贴你自己的智兔 token"
    }
  }
}
```

`default` 是可选的优先令牌名称，应填 `tokens` 中的名称字符串，例如 `"primary"`，而不是 Token 值、列表或对象。
填错类型时本地 `--doctor` 会提示，但不会显示设置内容；工具会忽略该优先选择，并按原顺序使用可读的命名 Token。


配置路径应指向一个普通文件（如 `config.json`），不要填写目录或链接。初始化不会覆盖已有的普通配置文件；路径无效时会停止并提示检查文件名与目录权限。

上面的文字只是占位说明，不是有效 token。保存后不要把文件内容复制到聊天、截图、日志或 Host 配置中。服务启动时会自动读取该文件。

## 4. 安装后的检查

### 不需要 token 的本地检查

```powershell
& $mcpExe --doctor --json
& $mcpExe --list-tools --json
```

`--doctor` 在没有 token 或跳过网络检查时显示 `WARN` 可能是正常现象，但退出码应为 `0`。默认 `retail_v1_preview` 应返回 10 个工具。

### 客户按需进行的网络检查

本轮文档整理不执行此检查。客户自行需要确认上游时再运行；它不是复制配置片段的必要步骤。

```powershell
& $mcpExe --doctor-network --json
```

该命令会访问 Provider 和上游接口，可能消耗额度。如果 token 无效、过期、额度耗尽或网络受限，会报告相应错误。

### 首次问答

在 MCP Host 中重载 server 后，使用：

> 查询 `000001.SZ` 最新行情，给出数据来源、数据时间、交易时段和数据质量；不要提供投资建议。

验收应能看到代码、来源、`freshness/as_of`、交易时段或 `session_context`、`data_quality`，且没有 token、下单指令、收益承诺或荐股结论。

## 5. 接入 Windows Agent

先按 [Windows 共同准备](WINDOWS_AGENT_SETUP.md) 取得本机路径并备份配置，再从 [13 款软件配置总表](HOST_CONFIG_TEMPLATES.md) 选择客户端。每页给出本软件的配置结构、作用范围、重载、自查和恢复步骤。

指南覆盖 Codex、Claude Code、Claude Desktop、Cursor、VS Code/GitHub Copilot、Cline、Windsurf、Continue、OpenClaw、Hermes、OpenCode、Gemini CLI、Cherry Studio。首发合同的 Host 范围仍以 [交付约定](COMMERCIAL_DELIVERY_TEMPLATE.md) 为准。

本轮只进行官方资料和离线核对，没有实际连接 Host 或调用行情。客户需要进一步验证时，按 [RETAIL_ACCEPTANCE.md](RETAIL_ACCEPTANCE.md) 先查看计划再决定执行，并如实保留未执行或部分失败状态。

默认使用 `retail_v1_preview`。它包含 10 个高层工具；只有在用户明确需要时才切换 `full` 工具档。 配置文件显式填写 `tool_profile` 时使用这两个字符串之一；空值（包括 `null`）或其他无效值不会打开全量工具。未写该字段时，保留此前的工具档选择规则。

## 6. 常见问题排查

### `cn-stock-mcp` 找不到

虚拟环境的 Scripts 目录未必在 PATH 中。先在本会话完成 [共同准备](WINDOWS_AGENT_SETUP.md)，再调用记录的绝对路径，不检查原默认目录来替代恢复环境：

```powershell
& $mcpExe --version
& $mcpExe --docs-path
```

也可以确认安装：

```powershell
& $python -m pip show cn-stock-mcp
```

### 配置文件没有权限打开

`--init-config` 会移除继承 ACL，并尝试授权执行命令的账号、Windows 环境中可识别的交互用户账号和 `SYSTEM`。如果 AI Agent 使用隔离账号且无法识别最终用户，仍可能出现拒绝访问。

先在用户自己的 PowerShell 中确认身份和路径：

```powershell
whoami
$config = $configPath
icacls $config
```

如果确认该文件属于自己的部署环境，可在用户账号下补充当前用户权限：

```powershell
$me = (whoami).Trim()
icacls $config /grant:r "$($me):(F)" "SYSTEM:(F)"
```

如果仍然拒绝访问，请使用管理员 PowerShell，或让最终用户账号重新执行 `--init-config`。不要为了省事把 token 文件改成所有用户可读，也不要把 token 改放到 Host 配置中。

### `--doctor` 显示 token 缺失

确认客户填写的是共同准备块记录的 `$configPath`。如果约定了自定义路径，检查那个文件，不要改查默认位置。

并且 JSON 结构中存在 `zhitu.tokens.primary`。不要把 token 放到命令行或 Host 的 `env` 中。Agent 可以读取状态，但不应读取或回显 token 值。

### `PROVIDER_AUTH_FAILED`

通常表示 token 缺失、错误、过期或没有可用额度。请用户在智兔官方页面核验证书状态，并手动更新本地配置。不要把 token 发给排障人员。

### `PROVIDER_TIMEOUT`、`PROVIDER_UNAVAILABLE`

按顺序检查：

1. 能否访问 PyPI 和智兔 API 域名。
2. 公司代理、防火墙、VPN 或 DNS 是否拦截请求。
3. `--doctor-network --json` 的错误类别和 Provider 名称。
4. 稍后重试，确认是否为上游临时故障。

项目不保证第三方接口 SLA；不要因为一次上游失败就重复高频调用。

### Host 能启动但看不到工具

检查：

- Host 使用的是正确的绝对 `cn-stock-mcp.exe` 路径
- 参数是否为 `--stdio`
- Host 配置是否保留了正确的 JSON/TOML/YAML 结构
- 是否在修改前备份并重载了 Host
- 用户配置是否选择了 `retail_v1_preview` 或明确的 `full`

先运行 `--list-tools --json`，再排查 Host；不要把 token 放入 Host 配置。

### 返回 `partial_failure`、数据为空或 freshness unknown

这表示部分 Provider、字段或时间信息不可用，不一定是安装错误。查看响应中的：

- `error_code`
- `provider_used`
- `fallback_chain`
- `freshness`
- `data_quality`

`data_quality` 是数据可用性提示，不是投资置信度。

## 7. 升级、回滚和卸载

升级前备份 Host 配置，并保留 token 文件。安装新版本后重新运行 `--version`、`--doctor` 和 `--list-tools`。如果 Host 连接异常，先恢复 Host 配置备份。

如需卸载，先关闭使用该环境的 Host 连接，再由客户核对记录的安装路径，手动选择要移除的本项目虚拟环境。不要自动删除默认目录或恢复环境。Token 配置文件独立存放，由客户自行决定保留或删除；不要把它上传到工单、网盘或代码仓库。

## 8. 免责声明与数据授权边界

本工具仅提供证券市场数据查询、整理和分析接口，不构成任何投资参考、投资建议、风险建议、买卖指令、收益承诺或个性化投资服务。用户应独立判断并核验数据，不应仅凭 AI 输出进行投资决策。

数据可能延迟、缺失、错误、被限流或因第三方接口变更而不可用。`freshness`、`session_context` 和 `data_quality` 只描述数据状态，不代表投资置信度或未来表现。

AKShare、智兔及其下游数据的授权、缓存、展示、商业使用和再分发限制由相应权利方和服务条款决定。本项目不向客户转让第三方数据授权，也不保证任何数据可自由商用或再分发。请阅读：

- [项目数据来源声明](DATA_SOURCES.md)
- [数据权限证据登记](DATA_RIGHTS_REGISTER.md)
- [项目隐私说明](PRIVACY.md)
- [项目安全策略](SECURITY.md)
- [项目支持范围](SUPPORT.md)
- [智兔服务条款](https://zhituapi.com/termsofservice.html)
