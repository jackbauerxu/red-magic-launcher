# Red Magic 统一启动器

在 Windows 和 Apple 芯片 Mac 上管理 Claude Code 与 Cage。启动器提供环境检查、清理与恢复、共享项目、账号和网络设置，以及 Cage 工作台入口。

## 下载

| 平台 | 便携包 | 解压后打开 |
| --- | --- | --- |
| Windows x64 | [下载 Windows 1.0.3](https://github.com/jackbauerxu/red-magic-launcher/releases/download/v1.0.3-windows.1/Red-Magic-Launcher-Windows-x64-1.0.3.zip) | `Red-Magic-Launcher.exe` |
| Mac · Apple 芯片 | [下载 Mac 1.0.4](https://github.com/jackbauerxu/red-magic-launcher/releases/download/v1.0.4/Red-Magic-Launcher-Mac-arm64-1.0.4.zip) | `Red Magic Launcher.app` |

**Windows** 启动器内置运行环境。使用 Cage 需 Windows 10 22H2 或 Windows 11 x64，并启用虚拟化和 Windows Hypervisor Platform。Windows EXE 尚未使用 Authenticode 证书签名。首次启动可先点“环境检查”。[Windows 中文说明](README-Windows.txt)

**Mac** 启动器适用 macOS 13 或更高版本，Cage 需要 macOS 14 或更高版本。此版本使用本地 ad-hoc 签名，Developer ID 签名与 Apple 公证仍待完成。[Mac 中文说明](Source/README-zh.txt) · [Mac 1.0.4 验收记录](https://github.com/jackbauerxu/red-magic-launcher/releases/download/v1.0.4/Verification-Mac-1.0.4.json)

### Mac 本机网络哨兵

在 macOS 14 或更高版本上，打开「网络设置与验收」，选 **5 · Mac 本机网络哨兵**。可以使用已安装或已解压的 CCMonitor 1.0.4。只读检查显示代理进程、TUN 探测结果，并可对比同一次向导中两次检查的代理配置摘要。需要菜单栏持续提醒时，可以在向导中主动打开 CCMonitor 原生面板。[CCMonitor 1.0.4 下载](https://github.com/cjakey188-sketch/CCMonitor/releases/tag/v1.0.4)

本机探测和 Cage 客机使用各自的网络环境。查看某个账号的实际出口，或验收暂停与恢复，请在对应的 Cage 客机中运行网络检查。

## 测试与重建

在 Windows x64 上，使用已安装 Python 3.12 x64（含 Tk）的 PowerShell 7.4+。构建脚本会创建临时虚拟环境，安装指定版本的 PyInstaller 和 PyYAML，运行测试后生成 ZIP。验收结果随包附在 `Verification-Windows.json` 中。

```powershell
./scripts/build-windows.ps1
```

在 Mac 上，完整测试需要 Python 3 和 PyYAML 6，重建需要 Apple Command Line Tools 以及尚未存在的输出目录。

```sh
python3 -B -m unittest discover -s Source -v
python3 -B Source/build_macos.py build/Red-Magic-Mac-1.0.4
```
