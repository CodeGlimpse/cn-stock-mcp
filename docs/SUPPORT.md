# 部署与代码运行售后

GitHub 代码免费开源，收费仅针对约定的部署和代码运行售后，不是代码使用费、Token 费用或数据授权费。适用版本为 `0.2.3`；实际公开状态与文件校验以发布平台为准。

首发销售范围固定为 **Windows 11 x64、普通 CPython 3.13、Codex、本地 stdio、retail 10 工具**。每笔交付记录实际 Codex 客户端类型和版本。Claude Code、OpenClaw、Hermes 等模板保留供集成参考，不列入首发验收承诺。

验收后提供 **7 天部署及代码运行售后支持**，**2 个工作日内响应**。首次验收期 **3 天**；安装失败最多补救 **2 次**，累计不超过 **7 天**；在约定环境仍不能验收时按成交平台规则退款。研发阶段不做真实测试与交付后的客户验收分别记录，见 [COMMERCIAL_DELIVERY_TEMPLATE.md](COMMERCIAL_DELIVERY_TEMPLATE.md)。

支持覆盖安装、配置、连接、代码运行问题和本版本缺陷的诊断与修复安排。响应时限不等于修复时限；第三方服务、数据许可和范围外适配按各自条款及约定处理。新功能和系统迁移需另行约定。

报告问题时提供版本、复现步骤和脱敏错误类别；不提交 Token、完整配置、私人授权协议或原始日志。验收未通过时列明未完成项，不重复高频调用上游。


`--doctor-network` checks the enabled market data providers. If you intentionally run
with `ZHITU_ENABLED=false`, it does not resolve or require a Zhitu token and can test
AKShare alone. If both market data providers are disabled, the network check
fails with a configuration message rather than asking for a token. With Zhitu
enabled, a missing token still fails preflight.


Use `cn-stock-mcp --docs-path` to find the deployment guide and neighboring
verification tools for the runtime that was actually launched. For installed
wheels, the command follows the wheel installation records, including user
installations, rather than guessing from the Python prefix. Missing packaged
documents are reported instead of substituting documentation from a different
installation. Source checkouts still resolve their own `docs` directory.

The offline `--doctor-stdio` child also preserves `PYTHONUSERBASE` and
`PYTHONNOUSERSITE` so it starts with the same Python user-site policy; these
settings are not provider credentials.

A malformed `PROVIDER_PROXY_URL` is reported as an invalid setting without
printing its value. The offline doctor and preflight keep their diagnostic JSON
formats. On direct MCP startup, `--stdio` reports the setting on stderr and exits
without writing a protocol message to stdout.
