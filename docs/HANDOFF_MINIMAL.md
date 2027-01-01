# Windows 最短接入流程：先验收接入，无需行情 Token

> **未发行候选文档（仅内部验收）**：本分支尚未发布新的安全修复版本。以下 v0.2.3 版本、链接及 SHA256 为历史发行依据，不是候选 wheel 的身份；旧发行锁定依赖已有安全公告，暂不据此新装旧版或使用实际行情凭据。新客户部署须等独立安全候选完成原生 Windows 验收、正式发行并更新对应版本与哈希后再执行。
适用 `cn-stock-mcp==0.2.3`，本机 stdio、普通 CPython 3.13、retail 10 工具。可 [复制部署提示词给本地 Agent](AI_DEPLOY_PROMPT.md)，也可以按下列步骤手动接入。不需要申请、填写或提交行情 Token。

## 1. 安装固定版本

按 [Windows 部署说明](AI_DEPLOY_WINDOWS.md) 核对正式发布的 wheel、依赖约束和校验文件并安装到独立 venv。缺少配置文件时用 `--init-config` 建立空模板，已有文件保留原样。按 [Windows 共同准备](WINDOWS_AGENT_SETUP.md) 记录本机路径和配置备份。

## 2. 分别验收本地安装和 SDK 协议

运行 `pip check`、`--version`、本地 `--doctor` 及 [随包 stdio 验收](RETAIL_ACCEPTANCE.md)。本地工具目录、stdio 握手和无效参数检查不触发真实行情，也不能替代实际客户端证据。

## 3. 在实际客户端查看 10 个工具

Windows + Codex 用户按 [Codex 配置指南](CODEX_TEMPLATE.md) 合并配置并重载；其他软件使用 [13 款客户端配置总表](HOST_CONFIG_TEMPLATES.md)。必须记录目标客户端类型和版本，并在该客户端逐名核对 [零售档工具](WINDOWS_AGENT_SETUP.md#4-查看工具与客户自查)。只看到“已连接”但看不到具体工具名，填写“连接已确认，工具目录未核验”，不写通过。

如需演练，优先使用独立 Windows 标准用户或一次性 VM。不退出日常 Codex 账号，不修改其模型提供方配置，也不动项目或会话记录。

## 4. 真实行情默认未执行

把本地安装、SDK 协议、实际客户端连接与工具目录、真实行情分开记录。不运行网络诊断或有效行情工具调用；以后确需查询，再按 [retail 验收计划](RETAIL_ACCEPTANCE.md) 单独确认权限、配置和范围。

遇到故障见 [共同排错](WINDOWS_AGENT_SETUP.md#5-常见问题) 和 [FAQ](FAQ.md)。实际交付和售后范围以 [交付约定](COMMERCIAL_DELIVERY_TEMPLATE.md) 为准。
