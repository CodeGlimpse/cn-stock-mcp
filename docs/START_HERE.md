# Start Here (`cn-stock-mcp`)

> **未发行候选文档（仅内部验收）**：本分支尚未发布新的安全修复版本。以下 v0.2.3 版本、链接及 SHA256 为历史发行依据，不是候选 wheel 的身份；旧发行锁定依赖已有安全公告，暂不据此新装旧版或使用实际行情凭据。新客户部署须等独立安全候选完成原生 Windows 验收、正式发行并更新对应版本与哈希后再执行。
> 适用版本：cn-stock-mcp 0.2.3。安装前核对同版本 PyPI、GitHub Release 与校验文件；缺失时停止，不改装 main。实际公开状态以发布平台为准。

如果你是第一次打开这个仓库，先看这页。

**[Windows + Codex：先验收接入（无需行情 Token）](HANDOFF_MINIMAL.md)**。待安全版正式发行后，先安装固定版本，在实际 Codex 客户端逐项核对 10 个工具；不执行行情查询。当前仅允许审核后的候选制品隔离验收。也可以直接 [复制给本地 Agent](AI_DEPLOY_PROMPT.md)。

这不是一个“只有开发者能看懂”的代码仓库；它现在更接近一个 **可安装、可自检、可接入多种 AI agent / MCP host 的工具项目**。

---

## 这个项目到底是什么？

`cn-stock-mcp` 的核心交付物是：

- **一个 MCP server**

它提供中国证券市场相关的数据能力，例如：
- 市场简报
- 板块复盘
- 个股复盘
- 实时行情
- 历史走势
- 技术指标
- 股池 / 热点 / 轮动分析

你可以把它理解成：

> 一个给 AI agent / MCP host 调用的中国股票市场数据工具。

---

## 你应该看哪份文档？

### 对外介绍与客户部署

- `PRODUCT_OVERVIEW.md`：产品定位、AI 分析亮点和典型使用场景
- `CUSTOMER_DEPLOYMENT.md`：固定版本安装、智兔 token 获取、Windows Agent 接入与排障
- [首发验收](RETAIL_ACCEPTANCE.md)：限定样本与实际 Codex 记录
- [首发状态](SALE_READINESS.md)：发布、数据权限与交付完成条件

### 1) 你是普通用户，只想先装起来
按这个顺序看：

1. [先验收接入（无需行情 Token）](HANDOFF_MINIMAL.md)
2. `HOST_CONFIG_TEMPLATES.md`
3. `FAQ.md`

这是最短路径。

---

### 2) 你已经知道自己用什么 AI 工具 / MCP host
直接看对应模板：

- OpenClaw → `OPENCLAW_HOST_TEMPLATE.md`
- Claude Desktop → `CLAUDE_DESKTOP_TEMPLATE.md`
- Claude Code → `CLAUDE_CODE_TEMPLATE.md`
- Continue → `CONTINUE_TEMPLATE.md`
- VS Code → `VSCODE_TEMPLATE.md`
- Cursor → `CURSOR_TEMPLATE.md`
- Cline → `CLINE_TEMPLATE.md`
- Windsurf → `WINDSURF_TEMPLATE.md`
- Hermes → `HERMES_TEMPLATE.md`
- Codex → `CODEX_TEMPLATE.md`
- OpenCode → [OPENCODE_TEMPLATE.md](OPENCODE_TEMPLATE.md)
- Gemini CLI → [GEMINI_CLI_TEMPLATE.md](GEMINI_CLI_TEMPLATE.md)
- Cherry Studio → [CHERRY_STUDIO_TEMPLATE.md](CHERRY_STUDIO_TEMPLATE.md)

以上 13 款均提供 Windows 指南。先看 [共同准备](WINDOWS_AGENT_SETUP.md)，依据与验证范围见 [官方来源](HOST_CONFIGURATION_SOURCES.md)。本轮按用户决定不执行真实测试。

---

### 3) 你在找“给各个 agent 用的 skill 在哪里”
先看：

- `AGENT_AND_SKILL_MAP.md`

这页专门回答：
- 哪些 agent / host 只是用 MCP 配置
- 哪些平台才有仓库内 skill
- skill 文件具体在哪个路径

---

### 4) 你是开发 / 集成 / 联调人员
按这个顺序看：

1. `INTEGRATION.md`
2. `COMPATIBILITY.md`
3. `IMPLEMENTATION_STATUS.md`
4. `INTERFACE_SCHEMA.md`

---

## 最短使用步骤

### 第 1 步：安装

当前候选尚未发行，不能通过版本号从 PyPI 安装并假定已经取得安全候选。仅内部验收人员可按 [候选制品验收提示词](AI_DEPLOY_PROMPT.md) 使用经审核的独立 wheel 及固定哈希依赖包；客户部署待新的正式安全版和原生验收完成。

缺少配置文件时运行 `cn-stock-mcp --init-config` 创建空模板；保留已有配置。首次接入无需申请、填写或提交 Token。

### 第 2 步：自检

```bash
cn-stock-mcp --version
cn-stock-mcp --doctor
```

### 第 3 步：挂到你的 MCP host

最小配置长这样：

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

如果你不确定该把这段放到哪里，回到：
- `HOST_CONFIG_TEMPLATES.md`

---

## 一个容易误解的点

很多人会把 **MCP server** 和 **skill** 混在一起。

在这个仓库里：

- **主产品是 MCP server**
- **大多数 agent / host 只需要 MCP 配置，不需要仓库内 skill**
- **仓库内真正附带的 skill 主要是 OpenClaw 用的**

也就是说：

- Claude Desktop / Cursor / Cline / VS Code / Continue / Codex 这些，通常是**接 MCP**
- 不是都要从这个仓库里找一个“skill 文件”再装上

如果你想看清楚这件事，直接看：
- `AGENT_AND_SKILL_MAP.md`
