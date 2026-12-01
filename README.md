# Red Magic 统一启动器

面向 Apple 芯片 Mac 的 Claude Code 和 Cage 启动器，提供环境检查、配置备份与恢复、账号管理、网络验收和工作台入口。

## 下载 1.0.3

[下载 Mac 安装包](https://github.com/jackbauerxu/red-magic-launcher/releases/download/v1.0.3/Red-Magic-Launcher-Mac-arm64-1.0.3.zip)。解压后打开 Red Magic Launcher.app。

适用 macOS 13 及以上版本。Cage 需要 macOS 14 及以上版本。此版本使用本地 ad-hoc 签名，Developer ID 签名与 Apple 公证仍待完成。

[中文使用说明](Source/README-zh.txt) · [本版验收记录](Verification.json)

## 运行测试与重建

在 Mac 上执行以下命令。重建需要 Apple Command Line Tools，输出目录须尚未存在。

```sh
python3 -B -m unittest discover -s Source -v
python3 -B Source/build_macos.py build/Red-Magic-Mac-1.0.3
```
