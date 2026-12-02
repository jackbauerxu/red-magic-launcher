Red Magic 统一启动器 1.0.4 · Mac 本机版

解压后双击 Red Magic Launcher.app。在左侧选择功能，再点右侧按钮。操作向导在终端中显示每一步。可将应用单独移入“应用程序”。也可以在解压目录运行 bash Start.command。

适用环境
Apple 芯片版，macOS 13 或更高版本。Claude-Cage 要求 macOS 14 或更高版本。启动器会检查可用的 Python 3.9+。如果缺少 Python，打开运行环境向导，输入 y 可从 Astral 的固定发行版下载约 26 MiB。程序校验大小和 SHA-256，在当前用户的 ~/Library/Application Support/Red Magic Launcher/runtime 下安装并试运行，无需管理员权限。也可安装兼容 Python 后重新打开。

首次使用
1. 在“环境检查”查看本机程序、配置目录与磁盘空间。这里会分别显示 Cage 程序、内置 CLI 和历史数据目录。程序还会向本机 CLI 查询是否声明了逐账号出口接口。
2. 在“清理与备份”先审计并查看清单，再按提示确认。程序会估算备份空间，将默认 Claude 配置备份至 ~/ClaudeBackups，并将所选缓存移至用户废纸篓。需要取回缓存时在同一向导中选择撤销，再选择对应清单。已重新生成的同名项目会保留。完整私有备份可能含账号数据，应保存在本人控制的存储中。
3. 在“安装与共享项目”下载或选择 Cage 镜像，按向导操作。授权共享项目前核对完整路径和目录内容。
4. 在“网络设置与验收”导入自己的配置并运行 Cage 检查。将检测工具写入已授权项目，在客机终端分别采样连接、人工暂停、恢复后的结果。每次导出后，按屏幕显示的脚本文件名运行。新版本脚本使用不同的文件名，旧脚本保留。退出码 0 仅表示本轮 HTTPS 样本符合预期，2 表示暂停期间收到回应，3 表示证据不足。取消和运行失败另有提示。完成后按屏幕提示恢复网络。
5. 在“账号与规则”使用 Cage 内置账号管理。需要独立 CLI 配置或共享 Skills 时，将账号工具导出至已共享项目，在客机终端内运行。两种方式各自管理账号，凭据由 Claude 保存。
6. 在“进入工作”打开 Cage 工作台或项目。接入 T3 时，在目标 Cage 客机中生成一次性校验文件，再通过实际 T3 Claude 对话的 Bash 工具读取。按向导核对结果，切换环境后重新验证。
7. 在“导出与恢复”选择规则或 Skills 导出到 ZIP。先检查自定义脚本和文本是否含秘密。ZIP 未加密。私有凭据、MCP 和网络认证请单独保管。恢复时可按序号选文件。如果已有同名文件，可选择跳过冲突，确认后恢复其余条目。

Mac 本机网络哨兵（macOS 14 或更高版本）
进入「网络设置与验收」，选 5。按向导打开官方发布页，下载 CCMonitor 1.0.4 的 Universal ZIP 并解压。把 CCMonitor.app 放入“应用程序”，或在向导中选择已解压的 .app。启动器会校验支持的上游版本。
选择只读诊断，可查看本机代理进程与 TUN 探测结果。对 Clash Verge，可在同一次向导中重复检查，比较已保存的代理配置摘要。无法获取的数据会标出。此检查只反映 Mac 主机；查看账号的公网出口或确认断网，请使用 Cage 客机工具。
持续告警由独立的 CCMonitor 菜单栏面板提供。打开后，它会自行运行上游原生检测。Red Magic 的只读诊断跳过钥匙串，只显示网络字段。向导内没有自动改写 Clash 规则或修改系统网络的步骤。
CCMonitor 下载与源码 https://github.com/cjakey188-sketch/CCMonitor/releases/tag/v1.0.4

Net.Coffee 账号网络分流
进入“网络设置与验收”或“账号与规则”，选 4。包内固定了 2026-11-24 页面 YAML payload 的 22 条目的地规则，可直接查看或使用解压目录中的 netcoffee-claude.yaml。
使用 Mihomo 时，选 1，再选已有的规则模式配置、要使用的策略和副本代号。副本在原配置旁生成，其中可能含节点认证信息。请在该账号使用的客户端加载副本，查看连接日志，核对命中域名、规则及实际策略。IP-ASN 匹配依赖该客户端的 ASN 数据。切回原配置即可撤回。
Mihomo 按流量目的地匹配。同一代理实例中的所有客户端都会受这些规则影响。给两个副本不同文件名不改变路由。要让不同账号使用不同出口，应将它们连到各自的实例或在 Cage 内选择相应账号的出口。
Cage 账号出口适用于该编号的会话。先关闭待切换账号的终端与 Desktop 并等待其任务结束，再在向导选择 3。环境检查会显示本机 CLI 是否支持逐账号绑定。Cage 0.1.8 提供环境级出口；官方 v0.2.3 已提供逐账号出口设置。保存后，向导会重新读取配置。还需在该账号新开的终端中核对实际公网出口。
规则来源 https://ip.net.coffee/claude/site.html
Cage 说明 https://claude-cage.com/docs/accounts/

开发构建采用本地 ad-hoc 签名。Developer ID 签名和 Apple 公证待完成。也可从解压目录运行 bash Start.command。Cage 安装、VM 初始化、网络及 OAuth 需要在本人的实际工作环境中完成。使用 Cage 前可先在“环境检查”查看本机能力。T3 的环境设置随版本变化。

源码在 Source。可运行 python3 -B -m unittest discover -s Source -v 执行临时目录测试。重建本包需要 Apple Command Line Tools。Verification.json 记录此构建实际完成的检查和待验收项。

项目资料
https://github.com/suyuan2022/suyuan-skill/tree/main/claude-cleanup
https://github.com/Lee-xeo/Claude-Cage
https://github.com/pingdotgg/t3code/blob/main/docs/user/providers-claude.md
https://github.com/astral-sh/python-build-standalone/releases/tag/20261110
