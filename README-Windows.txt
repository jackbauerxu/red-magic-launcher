Red Magic 统一启动器 1.0.3 · Windows x64 便携版

首次使用
1. 从项目的 GitHub Releases 下载 Windows x64 ZIP，使用资源管理器“全部解压”。
2. 双击 Red-Magic-Launcher.exe，选择“环境检查”→“查看本机状态”。启动器已内置 Python、图形界面及 YAML 解析器。
3. 需要隔离工作区时，选择“安装与共享项目”，安装或识别 Cage，再选择允许客机访问的项目文件夹。向导会在独立终端中打开。

系统和安装
Cage Windows 版需要 Windows 10 22H2 或 Windows 11、x64 处理器、固件虚拟化支持和 Windows Hypervisor Platform。根据 Cage 安装程序的提示启用组件并重启。Red Magic 是便携应用，当前 EXE 未用 Authenticode 证书签名。可在 PowerShell 里执行以下命令，对照 GitHub 发布页的校验文件核对 ZIP。
Get-FileHash .\Red-Magic-Launcher-Windows-x64-1.0.3.zip -Algorithm SHA256

常用操作
清理与撤销：先退出 Claude。向导列出默认配置目录中的 stats-cache.json 和 debug 顶层的 .log、.txt 文件，备份并校验后才提示是否隔离。恢复时会保留现有同名文件。备份可能含调试日志，请保存在个人磁盘。
网络设置与验收：使用已有的代理配置。Net.Coffee 预设含 22 条目的地规则。选择现有 Mihomo 配置和策略组后，启动器在原目录生成新副本。副本可能含节点凭据，并继承所在目录的访问权限。到相应客户端加载副本，再核对连接日志。网络验收工具须在目标 Cage 客机中运行，在连接、暂停及恢复三个阶段实际采样。
账号与规则：在 Cage 中逐个登录。需要共享 CLAUDE.md 或 Skills 时，通过已授权项目导出客机工具，按向导在客机上运行。每个账号实际使用的网络出口，请在该账号新开的终端中验证。
进入工作：默认打开 Cage，可以选择项目。T3 Code 需手动安装并打开，验证时需使用真实 Claude 线程读取目标客机中的一次性校验文件。
导出与恢复：可选择 CLAUDE.md 与 Skills 导出或恢复。ZIP 未加密，请先检查自定义规则与脚本中是否含密钥。账号凭据和网络认证请单独保管。

验证记录
本包的 Verification-Windows.json 记录构建平台、测试结果与 EXE 的 SHA-256。Windows 家用电脑上的 Cage 虚拟机初始化、真实账号登录、代理断网行为和 T3 工作线程仍需在用户环境验证。

项目和上游
https://github.com/jackbauerxu/red-magic-launcher
https://github.com/Lee-xeo/Claude-Cage
https://ip.net.coffee/claude/site.html
