# 客户复制给任意本地 Agent 的通用安装部署提示词

> **未发行候选文档（仅内部验收）**：本分支尚未发布新的安全修复版本。以下 v0.2.3 版本、链接及 SHA256 为历史发行依据，不是候选 wheel 的身份；旧发行锁定依赖已有安全公告，暂不据此新装旧版或使用实际行情凭据。新客户部署须等独立安全候选完成原生 Windows 验收、正式发行并更新对应版本与哈希后再执行。

更新日期：2027-01-02（候选文档）。历史版的 SHA256 记录见本页末尾；候选制品必须单独核验，不可沿用。

仅获准的内部验收人员可把下面代码块交给具备本机文件和 PowerShell 执行能力的 Agent，必须随附经过审核的准确候选制品及 SHA256，也不限定执行安装的软件品牌。Agent 会先确认客户想在哪个客户端使用 MCP，再选择该软件的配置指南；例如让 Codex 配置 OpenClaw，或让 OpenClaw 配置 Codex，都按实际目标处理。首发服务范围和验收期限按[交付约定](COMMERCIAL_DELIVERY_TEMPLATE.md)执行，通用提示词和其他客户端指南不自动扩大售后或实测承诺。

```text
这是尚未发行的安全候选部署提示词草案，请先核对版本及安全发行状态；在新的正式安全版本、制品哈希和原生 Windows 验收确认之前，不得安装历史 cn-stock-mcp==0.2.3 或使用实际凭据。当前仅允许指定候选 wheel 的隔离、无行情凭据验收，若没有经审核的候选制品，则停止。正式发行资料更新并取得本机授权后，才执行部署。本提示词不限定执行安装的 Agent 软件；你可以是 Codex、OpenClaw 或其他具备本机操作能力的 Agent。

请始终区分两个角色：“执行部署的 Agent”是你；“使用股票 MCP 的目标客户端”由我指定，两者可以相同也可以不同。不要因为当前对话发生在 Codex、OpenClaw 或某个编辑器，就自动把它当成接入目标。

一、先确认环境与授权
先确认你能在我的 Windows 电脑上执行 PowerShell、操作目标本地文件。没有本机执行能力时明确说明，不能宣称已安装。

若为原生 Windows/Codex 演练，优先使用独立标准用户或一次性 VM。不要退出日常 Codex 账号，不修改其模型提供方配置，不动项目或会话记录。

再确认实际接入的软件、客户端类型和版本；我尚未指定目标时，先问我想在哪款软件里使用这个 MCP，不擅自选择或安装 Host。已提供的信息不用重复询问。Codex 要区分桌面、CLI、IDE 扩展；OpenClaw 要确认实际 Gateway 和活动 Profile，不能只识别浏览器里的 Control UI。

确认负责启动 MCP 的后端位于哪台机器、以哪个 Windows 用户运行。本提示词只覆盖 Windows 原生本地 stdio：OpenClaw 界面在 Windows 上，不代表 Gateway 也在 Windows 原生进程中；若目标后端在 WSL、Linux、容器、SSH 或远程服务器，先说明范围不符并暂停，不把 Windows 的 exe 或配置路径直接写入远程环境，也不擅自改成远程 HTTP 服务。

本次范围是 Windows 11 x64、普通 CPython 3.13（非 free-threaded）、独立 venv、本机 stdio、retail_v1_preview 10 工具。先只读检查环境；安装、联网下载或处理 Host 配置前，一次列清准确路径、拟执行命令、网络来源、备份及影响，取得我的确认后连续完成已授权步骤。遇到新的权限边界再申请，不关闭权限审批、沙箱或安全设置。缺少 Python 时另行说明官方用户级安装方案；不修改系统 PATH、全局 Python 包或全局执行策略。

二、核对本次候选制品与固定版本资料
只接受维护者明确指定的候选提交、wheel、完整运行时约束、校验清单及独立提供的 SHA256。若缺少任一项，或者实际 wheel 与批准的提交、哈希不一致，停止验收；不回退到公开 v0.2.3，不从 main 安装，不自行重新解析依赖。先核对清单哈希，再核对 wheel 和约束，并记录实际版本；同样的 0.2.3 版本字符串不能证明是同一份制品。
本次必须使用随审核候选制品提供的文档及配置总表，核对实际目标客户端；其他版本的历史资料只能参考配置结构，不作为执行旧版安装和行情查询的授权。仅使用获准的本地已校验依赖包；缺失时说明缺少什么文件，不能编造下载或校验结果。

三、隔离安装并保护已有环境
默认安装位置为当前最终用户的 %LOCALAPPDATA%\cn-stock-mcp\runtime\venv；所有命令最终替换为本机绝对路径。执行前检查已有安装及配置是否存在，只检查 Token 配置文件的路径和存在性，不读取内容。已有可用安装时先确认版本与处理方案，不覆盖旧 venv、不删除旧目录、不重置 Token 配置。

使用受支持的 Python 创建独立 venv；如果路径已存在，停在安装前。使用本次审核制品自带的离线安装命令及固定哈希依赖包，不再从网络解析旧版本依赖。检查每条命令的退出码，失败时停止并报告原因。不要把其他项目的 .env 或配置带入部署进程；部署操作和 MCP 启动使用本项目独立工作目录。

四、准备空配置，不等待 Token
默认配置路径为 %LOCALAPPDATA%\cn-stock-mcp\config.json。文件不存在时，在最终使用人的 Windows 账号下运行已安装程序的 --init-config 创建空模板（以命令实际输出路径为准）；如果你与我不是同一执行账号，让我本人执行该命令，避免生成我无法编辑的文件。已有文件保留原样。不要读取、索取、代填、复制、回显、截图或上传 Token，也不要把它放入 Host 配置、命令行、环境变量、日志或报告。首次接入直接继续第五节，不因没有 Token 而暂停；即便初始化输出提示手动填写 Token，也只适用于以后获准的真实查询。

如果本次目标是证明无行情凭据接入，使用获准的一次性标准用户或测试环境，指定新配置文件和不含 .env 的独立工作目录。确认本地检查进程及目标 Host 不继承 ZHITU_TOKEN_CONFIG_PATH 或 ZHITU_TOKEN，只判断这些设置是否存在，不读值；发现旧设置就停止这次隔离验收，不去修改全局环境或日常配置。前者可能覆盖 CN_STOCK_MCP_CONFIG，后者可在空配置下用作后备。

五、检查安装并配置目标客户端
运行安装环境的 pip check，以及已安装程序的 --version、--doctor --json、--list-tools --json。--doctor 可以提示未运行网络检查，但退出码应为 0。用 --docs-path 定位包内 docs 及同级 tools，运行打包的 verify_runtime_constraints.py（指定随包约束并加 --installed）和 verify_license_bundle.py（--root 指向 docs 的父目录）。约束文件中的每个版本限定不等于必装依赖，以实际安装依赖闭包检查为准。

无凭据验收还要确认 --doctor --json 的 zhitu_token 检查确实显示未解析到 Token。应为 WARN 且明细为 no Zhitu token resolved from the user config or environment；SKIP 表示未检查，不能证明凭据不存在。若出现 zhitu_token_config 警告、检查缺失或解析到 Token，不继续以无凭据名义验收；无法确认 Host 是否同样隔离时，分别记录本机检查结果和 Host 环境未验证，不当成断网证据。

需要验证 stdio 时，使用包内 verify_mcp_stdio.py，指定实际 --command、--expected-version <已批准候选的版本>、--expected-tools 10 和独立 --cwd；保留默认离线握手、目录及无效参数检查，不增加有效行情调用。若使用本候选构建，还可分别运行包内 verify_retail_acceptance.py --offline-registry（指定实际命令和版本）与 --offline-replay，核对精确十项工具名单及合成案例；历史公开 0.2.3 不含这些选项。

在已经获准的目标 Host 配置路径旁创建带时间戳的本地备份，备份不上传。使用本地解析/编辑工具合并本服务器条目，保留其他 MCP server、模型设置和未知字段，避免重复键或重复服务器；不要将整份现有配置输出到聊天。客户端格式不同，不能套用别的软件模板；遇到实际版本与指南不符时核对该客户端官方文档。

例如 Codex 按实际作用域合并 TOML 的 mcp_servers；OpenClaw 按实际 Gateway 配置合并 mcp.servers，并检查工具过滤及会话绑定。不要把所有客户端都写成通用 mcpServers JSON；也不要仅安装 OpenClaw Skill 就宣称完成 MCP 接入，或把 openclaw mcp serve 当作添加第三方 MCP 的命令。

Host 启动命令使用已安装 cn-stock-mcp.exe 的绝对路径，参数包含 --stdio；支持工作目录字段时指向本项目 runtime，否则遵循该客户端的启动机制，不凭空添加配置字段。环境设置仅包含路径和运行选项，例如 CN_STOCK_MCP_CONFIG、TOOL_PROFILE=retail_v1_preview、PYTHONUTF8=1；其中 CN_STOCK_MCP_CONFIG 是文件路径，绝不是 Token。按所选客户端指南设置并重载。若要重启正在执行部署的客户端，先交付当前进度与恢复步骤，由我执行重启，不能丢失尚未完成的工作。

核对本服务器的以下 10 个工具；客户端可能添加服务器前缀，不把其他服务器工具计入：
stock_search、market_brief、stock_snapshot、stock_quote、stock_history、stock_review、watchlist_review、trading_calendar、sector_review、hot_theme_tracker。

六、真实查询由我另行决定
默认不运行 --doctor-network、--run-live 或任何有效行情查询。先分别报告安装检查、stdio 检查和实际 Host 连接/工具发现结果；无法操作 Host 界面时给我检查步骤，并保留“Host 尚待客户确认”。配置保存成功和脚本检查通过都不能代替实际 Host 结果。目标客户端只显示连接、无法逐名核对工具时，记录“连接已确认，工具目录未核验”。

本候选内部验收阶段不允许真实查询；只有安全版正式发布且我另行明确要求真实查询，才核对数据使用权限，展示随包 retail 验收工具的计划、请求范围及可能消耗的额度。需要 Token 时由我在自己的配置中手动填写，不向你提供；获得这次请求的单独确认后执行；非 PASS 即停止。未执行的项目写“未执行”，不写“通过”，也不循环重试凑结果。实际问答注明代码、来源、数据时间或 unknown、交易时段、fallback、partial failure 和 data_quality，仅做数据查询整理，不给投资建议、买卖指令或收益承诺。

七、交付结果
最后给我一份简短脱敏报告：软件/Python/目标 Host 的实际版本；安装及可执行文件路径；Token 配置文件路径（不含内容）；Host 配置与备份路径；候选提交与全部批准制品的校验结果；依赖、许可证、本地自检、stdio、实际 Host 连接及工具目录的分别结果；真实行情是否执行；仍需我操作的具体步骤及本次修改的回退办法。

遇到失败，保留已有文件和证据，准确说明阻塞位置和拟处理方案，取得同意后才修复或回退。本次只回退自己改动的服务器条目，不整文件覆盖后续改动，不擅自删除配置或降低访问权限。不能完成的部分明确列出，不能用“配置已保存”冒充全部验收完成。
```

这段提示词需要客户自己的本机 Agent 和实际授权才能执行。客户确认权限或重载客户端时，Agent 可能需要暂停等待；首次接入不等待 Token；普通网页聊天工具不能凭提示词取得本机执行能力。

## 历史发行记录（不能用于候选安装）

历史 `v0.2.3` [GitHub Release](https://github.com/CodeGlimpse/cn-stock-mcp/releases/tag/v0.2.3) 的制品摘要为：

```text
正式文件的 SHA256：
cn_stock_mcp-0.2.3-py3-none-any.whl
5f36f17eab33d4ea1635083e1ffb34174959efc76d97e9e4ee5b664e766a9186
constraints-windows-py313.txt
99bdb1f0ae4c89b36569147e62aaaa72ef35ba9dcee71160e7356fdabce40cf7
sha256sums.txt
784b49bdd91c75793c3bcd2a42a293cc2a24ed176304cb5bd0bddcb3f60b262f
```

这些哈希仅用于识别原始公开发行文件；候选 wheel 的源码与字节不同，不得混用。[客户逐单验收说明](RETAIL_ACCEPTANCE.md)和[服务交付约定](COMMERCIAL_DELIVERY_TEMPLATE.md)另行记录实际交付结果。
