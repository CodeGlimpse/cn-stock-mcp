# cn-stock-mcp

> 适用版本：cn-stock-mcp 0.2.3。安装前核对同版本 PyPI、GitHub Release 与校验文件；缺失时停止，不改装 main。实际公开状态以发布平台为准。

中国证券市场行情 MCP 服务。核心交付物是 **通用 MCP server**；OpenClaw skill 只是仓库内附带的平台适配层。

**GitHub 代码免费开源，收费仅针对部署和代码运行售后。** 核心采用 MIT，客户的开源许可权利不因购买服务而受限制。见 [服务约定](docs/COMMERCIAL_DELIVERY_TEMPLATE.md)、[数据使用边界](docs/DATA_RIGHTS_REGISTER.md) 和 [第三方许可证](docs/THIRD_PARTY_LICENSES.md)。

> 本工具不提供任何投资参考、投资建议或风险建议，不连接券商，不保存交易账户，也不执行买卖或自动交易。第三方市场数据可能延迟、缺失或错误，用户必须独立核验。

> **如果你是人类用户：** 不要先通读整个仓库，先看 `docs/START_HERE.md`。

> **Windows + AI 自部署：** 先看 `docs/AI_DEPLOY_WINDOWS.md`；它是固定版本、token 脱敏和首次问答验收的执行合同。

> **如果你要把这个 MCP 教给 AI / 集成到 agent：** 先看 `docs/AI_ONBOARDING.md`。

> **如果你在找“给各个 agent 用的 skill 在哪里”：** 先看 `docs/AGENT_AND_SKILL_MAP.md`。

> **如果你是 AI agent：** 不要默认通读本 README。先读 `docs/AGENT_MINIMAL.md`，需要最小示例时再读 `docs/EXAMPLES_MINIMAL.md`。

## 最短开始路径

### 人类用户 / 接收方
- `docs/PRODUCT_OVERVIEW.md`：对外产品介绍与功能亮点
- `docs/CUSTOMER_DEPLOYMENT.md`：客户安装、智兔 token、Host 接入与排障
- `docs/AI_DEPLOY_PROMPT.md`：客户复制给本地 AI Agent 的固定版本部署提示词
- `docs/COMMERCIAL_DELIVERY_TEMPLATE.md`：一次性销售范围、验收、支持和开源边界模板
- `docs/SALE_READINESS.md`：一次性销售前的必须完成清单
- [retail 与 Codex 验收](docs/RETAIL_ACCEPTANCE.md)：限定查询计划、脱敏报告与实际客户端记录
- [数据使用边界](docs/DATA_RIGHTS_REGISTER.md)：公开条款、已知来源与使用范围
- `docs/START_HERE.md`：最友好的仓库入口
- `docs/HANDOFF_MINIMAL.md`：一页安装与接入
- [13 款 Windows Agent 配置](docs/HOST_CONFIG_TEMPLATES.md)：配置入口、模板、自查与恢复
- `docs/AI_ONBOARDING.md`：给 AI 集成人员 / agent 作者的使用说明
- `docs/AGENT_AND_SKILL_MAP.md`：各 agent / host 用什么、有没有 skill、skill 在哪里
- `docs/FAQ.md`：常见错误与排查

### 最终用户 / 本地 AI agent
- `docs/CUSTOMER_DEPLOYMENT.md`：客户部署与排障
- `docs/AI_DEPLOY_PROMPT.md`：复制给本地 AI Agent 的部署提示词
- `docs/HANDOFF_MINIMAL.md`：一页安装与接入
- [13 款 Windows Agent 配置](docs/HOST_CONFIG_TEMPLATES.md)：配置入口、模板、自查与恢复
- `docs/OPENCLAW_HOST_TEMPLATE.md`：OpenClaw 单独最终配置块
- `docs/CLAUDE_DESKTOP_TEMPLATE.md`：Claude Desktop 单独模板
- `docs/CLAUDE_CODE_TEMPLATE.md`：Claude Code 单独模板
- `docs/CONTINUE_TEMPLATE.md`：Continue 单独模板
- `docs/VSCODE_TEMPLATE.md`：VS Code 单独模板
- `docs/CURSOR_TEMPLATE.md`：Cursor 单独模板
- `docs/CLINE_TEMPLATE.md`：Cline 单独模板
- `docs/WINDSURF_TEMPLATE.md`：Windsurf 单独模板
- `docs/HERMES_TEMPLATE.md`：Hermes 单独模板
- `docs/CODEX_TEMPLATE.md`：Codex 单独模板
- [OpenCode](docs/OPENCODE_TEMPLATE.md)、[Gemini CLI](docs/GEMINI_CLI_TEMPLATE.md)、[Cherry Studio](docs/CHERRY_STUDIO_TEMPLATE.md)：Windows 新增指南
- `docs/FAQ.md`：常见错误与排查

### AI agent / AI 集成人员
- `docs/AI_ONBOARDING.md`：人类可读的 AI 集成说明
- `docs/AGENT_MINIMAL.md`：最小规则与路由入口
- `docs/EXAMPLES_MINIMAL.md`：最小可工作示例
- `docs/INTERFACE_SCHEMA.md`：需要详细契约时再看

### 集成 / 联调 / 维护
- `docs/INTEGRATION.md`：完整挂载、自检与联调清单
- `docs/COMPATIBILITY.md`：MCP-only / rules-based / skill-based host 兼容说明
- [Windows 共同准备](docs/WINDOWS_AGENT_SETUP.md) 与 [官方来源](docs/HOST_CONFIGURATION_SOURCES.md)：本轮只做文档和离线核对
- `docs/IMPLEMENTATION_STATUS.md`：当前实现状态与限制
- `docs/OPENCLAW_INTEGRATION.md`：OpenClaw 专属适配说明

## 快速开始

### 安装

```bash
python -m pip install cn-stock-mcp==0.2.3
```

Windows 客户交付不要只执行上面的简化命令；请使用 `docs/AI_DEPLOY_WINDOWS.md`，它会核验固定 wheel 和 `constraints-windows-py313.txt`，再完成 Token 由客户本人填写、Host 配置备份和首次 MCP 验收。

### 本地自检

```bash
cn-stock-mcp --version
cn-stock-mcp --doctor
cn-stock-mcp --doctor-network
```

如果客户端无法启动 MCP 进程，可运行 `cn-stock-mcp --doctor-stdio --json` 做本机离线诊断。它启动实际 stdio 子进程，核对版本、当前工具档的工具名以及故意无效请求的错误响应，协议检查限时 15 秒（随后清理子进程）。通过退出码为 0，失败为 1。它不查询行情，不验证供应商或真实 Codex 客户端。 Linux 上已设置 `XDG_CONFIG_HOME` 时，诊断子进程使用同一个用户配置目录。

只检查参数、不调用数据商的离线预检（使用当前工具档）：

```bash
cn-stock-mcp --validate-tool stock_quote --payload '{"symbols":["600519.SH"],"max_quote_age_seconds":180}'
```

如果 shell 引号转义不方便，把同一个 JSON 对象放进文件，或由另一个程序通过标准输入传入：

```bash
cn-stock-mcp --validate-tool stock_quote --payload-file quote.json
cn-stock-mcp --validate-tool stock_quote --payload-file - < quote.json
```

PowerShell 建议直接使用文件示例，避免终端对管道编码重新转换。文件和标准输入支持 UTF-8（可带 BOM），上限 1 MiB；不能同时使用 `--payload` 和 `--payload-file`。

若要实际执行同一个已校验的请求，可复用文件：

```bash
cn-stock-mcp --tool stock_quote --payload-file quote.json
```

`--tool` 会调用工具，可能请求已配置的数据商；只检查参数时请选择 `--validate-tool`。

预检返回 JSON：通过退出码为 0，参数不符或工具不在当前档位退出码为 2。请求其他参数有效、但含会被忽略的未知顶层参数时，仍返回通过，并用 `warnings` 中的 `UNKNOWN_ARGUMENTS_IGNORED` 和 `count` 提示；不回显未知参数的名称或值，也不改变工具运行时的参数处理。它不执行工具，也不检查行情、令牌或联网状态；参数详情可用 `--describe-tool NAME` 查看。不要把令牌或凭据放入命令行参数。

### 最小 MCP 配置

```json
{
  "mcpServers": {
    "cn-stock-mcp": {
      "command": "cn-stock-mcp",
      "args": ["--stdio"]
    }
  }
}
```

更多模板见：
- `.mcp.sample.json`
- `docs/HOST_CONFIG_TEMPLATES.md`
- `docs/OPENCLAW_HOST_TEMPLATE.md`
- `docs/CLAUDE_DESKTOP_TEMPLATE.md`
- `docs/CLAUDE_CODE_TEMPLATE.md`
- `docs/CONTINUE_TEMPLATE.md`
- `docs/VSCODE_TEMPLATE.md`
- `docs/CURSOR_TEMPLATE.md`
- `docs/CLINE_TEMPLATE.md`
- `docs/WINDSURF_TEMPLATE.md`
- `docs/HERMES_TEMPLATE.md`
- `docs/CODEX_TEMPLATE.md`

## 当前状态

当前已具备：
- MCP Python SDK stdio transport
- AKShare / 智兔双源与 fallback
- 核心市场数据 / 复盘 / 板块 / 技术指标 / 股池能力
- 打包构建、非 live 回归、provider_health 自检

详细能力与限制见：`docs/IMPLEMENTATION_STATUS.md`

## 文档导航

- `docs/PRODUCT_OVERVIEW.md`：对外产品介绍与功能亮点
- `docs/CUSTOMER_DEPLOYMENT.md`：客户部署、智兔 token 获取、Host 接入与免责声明
- `docs/START_HERE.md`：给人类用户的最友好入口
- `docs/AI_ONBOARDING.md`：给 AI 集成人员 / agent 作者的说明
- `docs/AGENT_AND_SKILL_MAP.md`：各 agent / host 的使用方式与 skill 对照
- `docs/README_DOCS.md`：文档总览与阅读顺序
- `docs/HANDOFF_MINIMAL.md`：给最终用户 / 本地 AI agent 的一页接入说明
- [13 款 Windows Agent 配置](docs/HOST_CONFIG_TEMPLATES.md)：配置入口、模板、自查与恢复
- `docs/OPENCLAW_HOST_TEMPLATE.md`：OpenClaw 单独最终配置块
- `docs/CLAUDE_DESKTOP_TEMPLATE.md`：Claude Desktop 单独模板
- `docs/CLAUDE_CODE_TEMPLATE.md`：Claude Code 单独模板
- `docs/CONTINUE_TEMPLATE.md`：Continue 单独模板
- `docs/VSCODE_TEMPLATE.md`：VS Code 单独模板
- `docs/CURSOR_TEMPLATE.md`：Cursor 单独模板
- `docs/CLINE_TEMPLATE.md`：Cline 单独模板
- `docs/WINDSURF_TEMPLATE.md`：Windsurf 单独模板
- `docs/HERMES_TEMPLATE.md`：Hermes 单独模板
- `docs/CODEX_TEMPLATE.md`：Codex 单独模板
- [OpenCode](docs/OPENCODE_TEMPLATE.md)、[Gemini CLI](docs/GEMINI_CLI_TEMPLATE.md)、[Cherry Studio](docs/CHERRY_STUDIO_TEMPLATE.md)：Windows 新增指南
- `docs/FAQ.md`：常见错误与排查
- `SECURITY.md`、`SUPPORT.md`：漏洞报告与支持边界
- `docs/AI_DEPLOY_WINDOWS.md`：交给 Windows AI agent 的自部署与验收流程
- `docs/AI_DEPLOY_PROMPT.md`：客户可直接复制的部署提示词
- `docs/COMMERCIAL_DELIVERY_TEMPLATE.md`：一次性销售与交付条款模板（非法律意见）
- `docs/SALE_READINESS.md`：一次性销售准备闸门（非法律意见）
- `docs/WINDOWS_ACCEPTANCE_v0.2.0.md`：首发 wheel 的 Windows 验收记录与干净 runner 门禁
- `docs/WINDOWS_ACCEPTANCE_POST_RELEASE_2026-08-20.md`：公开 PyPI 安装与真实 MCP stdio 验收补充记录
- `docs/SECURITY.md`、`docs/PRIVACY.md`、`docs/DATA_SOURCES.md`：安全、隐私和数据来源边界
- `docs/COMPATIBILITY.md`：MCP-only / rules-based / skill-based host 兼容说明
- `docs/AGENT_MINIMAL.md`：给 AI agent 的最小入口
- `docs/EXAMPLES_MINIMAL.md`：最小可工作的调用示例
- `docs/EXAMPLES_FULL.md`：完整调用样例（按需展开）
- `docs/IMPLEMENTATION_STATUS.md`：当前实现状态与限制（事实源）
- `docs/INTERFACE_SCHEMA.md`：对外输入/输出契约与路由约束
- `docs/ERROR_MODEL.md`：统一错误码与 retry/fallback 语义
- `docs/INTEGRATION.md`：通用 MCP 挂载、自检与联调清单
- `docs/OPENCLAW_INTEGRATION.md`：OpenClaw 专属适配说明

## OpenClaw adapter

仓库内附带 OpenClaw skill adapter：
- `skills/newsbot-stock-routing/`

OpenClaw 专属加载与验证说明见：
- `docs/OPENCLAW_INTEGRATION.md`
- `skills/MIGRATION_NEWSBOT_SKILL.md`
