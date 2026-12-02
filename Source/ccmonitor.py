"""Read-only Mac host diagnostics using the pinned CCMonitor 1.0.4 network probes."""

import hashlib
import json
import os
from pathlib import Path
import platform
import plistlib
import re
import stat
import subprocess
import sys

from mac_paths import ask_path


VERSION = "1.0.4"
RELEASE_URL = "https://github.com/cjakey188-sketch/CCMonitor/releases/tag/v1.0.4"
GUARD = "Resources/scripts/cli-guard.sh"
# Contents of the upstream Universal ZIP whose SHA-256 is
# 43045e5f4d574da123b65d3859afae740ee20d2e18d12862f3180d6d4603eaf3.
FILES = {
    GUARD: "f88b006935ee256dc404e20ec44e34a97fea198a135b3cd7a666a7c9cf4dca2b",
    "Resources/scripts/clash-standard.py": "29fa03f915a2f7e7b5ad1db4b7c04c6e05cfb2608f4569aeabe73dbc42bedc5a",
    "Resources/scripts/cli-netblock.py": "0126fd3516c028b083805d859b55434ab9b8dc384331787a8134063f49807ce6",
    "Resources/scripts/china-domains.json": "e875f458bb050df2d0b656db5c982b1c784fabb3c5de4acc32ed81148c77c93b",
    "MacOS/CCMonitor": "faadd5116fb651b8c64b10825fc6b9ad7414fafd06ecef8e9b7a5e5c12010d2e",
    "Info.plist": "685c7372e3df62c4c0a9941df17623877fcf446c998cf153d4afec628f5b2d8c",
    "_CodeSignature/CodeResources": "8c95ae90890bd0982004ccbae575230ab7cdaf39a2b017785f07e7a1065753d9",
    "Resources/AppIcon.icns": "7c18f355921df7a3599e26183d5f77a4cc2f6dce93a2dc45b271f4c542d08a06",
    "Resources/AppIcon.png": "a2c1bc020b4b1256c5ee985514203451901dd382a2ec44b842373e838d286eec",
}
BUNDLE_ERROR = "应用未通过 CCMonitor 1.0.4 官方发行包完整性校验。请重新选择官方版本。"


def supported():
    major = platform.mac_ver()[0].split(".")[0]
    return sys.platform == "darwin" and major.isdecimal() and int(major) >= 14


def locate_app():
    for folder in (Path("/Applications"), Path.home() / "Applications"):
        app = folder / "CCMonitor.app"
        if app.is_dir():
            return app
    return None


def _read_component(app, name):
    contents = app / "Contents"
    path = contents / name
    directory = path.parent
    while directory != app:
        if directory.is_symlink():
            raise ValueError(BUNDLE_ERROR)
        directory = directory.parent
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as source:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > 8 * 1024 * 1024:
            raise ValueError(BUNDLE_ERROR)
        return source.read(8 * 1024 * 1024 + 1)


def validate_app(app):
    """Authenticate every published component and return the verified probe source."""
    if not supported():
        raise ValueError("CCMonitor 本机网络哨兵需要 macOS 14 或更高版本。")
    app = Path(app).absolute()
    if app.is_symlink() or not app.is_dir():
        raise ValueError(BUNDLE_ERROR)
    try:
        for name, digest in FILES.items():
            data = _read_component(app, name)
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError(BUNDLE_ERROR)
            if name == "Info.plist":
                info = plistlib.loads(data)
                if (info.get("CFBundleIdentifier"), info.get("CFBundleShortVersionString"),
                        info.get("CFBundleExecutable")) != ("local.ccmonitor", VERSION, "CCMonitor"):
                    raise ValueError(BUNDLE_ERROR)
            if name == GUARD:
                guard = data
    except (OSError, plistlib.InvalidFileException):
        raise ValueError(BUNDLE_ERROR) from None
    return guard


def _network_probe(guard):
    # The full upstream audit invokes a local claude binary and reads the user's
    # settings, browser preferences and credentials. Extract only the two reviewed
    # sections from the hash-pinned script. We never execute the upstream shell.
    script = guard.decode("utf-8")
    prelude = "    CLI_SCRIPT_DIR="
    body = script.index("\n", script.index(prelude)) + 1
    network_end = script.index("# 2. Clash ", body)
    profile_start = script.index('prof_yaml = clash_dir / "profiles.yaml"')
    profile_end = script.index("if std_mod is not None", profile_start)
    # The saved profile selection is a signal from the recognised Clash Verge
    # process, not a measurement of its live node or Internet egress address.
    return (script[body:network_end] +
            '\nimport hashlib\ndigest_src = []\nif proxy_alive and proxy_mode == "clash-verge":\n' +
            ''.join('    ' + line for line in script[profile_start:profile_end].splitlines(keepends=True)) +
            '\nfingerprint = hashlib.sha256("|".join(digest_src).encode()).hexdigest()[:12] if digest_src else ""\n'
            'print(json.dumps({"proxyAlive": proxy_alive, "tunUp": tun_up, "activeProxyDigest": fingerprint}))\n')


def parse_audit(output):
    if not isinstance(output, (bytes, str)) or len(output) > 128 * 1024:
        raise ValueError("本机诊断返回了无法识别的数据。")
    try:
        item = json.loads(output)
    except (ValueError, UnicodeError, RecursionError):
        raise ValueError("本机诊断返回了无法识别的数据。") from None
    if not isinstance(item, dict) or any(type(item.get(k)) is not bool for k in ("proxyAlive", "tunUp")):
        raise ValueError("本机诊断缺少有效的代理或 TUN 指标。")
    digest = item.get("activeProxyDigest")
    if not isinstance(digest, str) or (digest and not re.fullmatch("[a-f0-9]{12}", digest)):
        raise ValueError("本机代理选择摘要无效。")
    return {"proxyAlive": item["proxyAlive"], "tunUp": item["tunUp"], "activeProxyDigest": digest}


def audit(app):
    source = _network_probe(validate_app(app))
    # No shell search, user site packages, inherited tokens or controller overrides.
    result = subprocess.run([sys.executable, "-I", "-S", "-B", "-"], input=source.encode("utf-8"),
                            env={"PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "LC_ALL": "C",
                                 "CLI_MONITOR_SKIP_KEYCHAIN": "1"},
                            cwd="/", stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=30)
    if result.returncode:
        raise RuntimeError("本机网络诊断未能完成。")
    return parse_audit(result.stdout)


def open_panel(app):
    validate_app(app)
    verified = subprocess.run(["/usr/bin/codesign", "--verify", "--deep", "--strict", str(app)],
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=20)
    if verified.returncode:
        raise ValueError(BUNDLE_ERROR)
    subprocess.run(["/usr/bin/open", str(Path(app).absolute())], check=True, timeout=15,
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def monitor_menu():
    print("\nCCMonitor · Mac 本机网络哨兵")
    if not supported():
        print("需要 macOS 14 或更高版本。Cage 客机的网络验收可从上一级菜单运行。")
        return
    app = locate_app()
    previous = ""
    while True:
        print("\n1 读取本机网络状态   2 打开 CCMonitor 原生面板   3 官方下载页")
        print("4 选择已解压的 CCMonitor.app   0 返回")
        print("本机诊断只读取代理状态。原生面板独立运行，会按上游设置执行完整检查和外网探测。")
        choice = input("选择 > ").strip()
        if choice in ("", "0"):
            return
        try:
            if choice == "3":
                subprocess.run(["/usr/bin/open", RELEASE_URL], check=True, timeout=15)
            elif choice == "4":
                path = ask_path("CCMonitor.app 的路径", "folder")
                if path:
                    selected = Path(path).expanduser().absolute()
                    validate_app(selected)
                    app, previous = selected, ""
                    print("已选用校验通过的 CCMonitor 1.0.4。")
            elif choice in ("1", "2"):
                if app is None:
                    print("尚未找到 CCMonitor.app。可用选项 3 下载 v1.0.4，解压后用选项 4 选择。")
                    continue
                if choice == "2":
                    open_panel(app)
                    continue
                values = audit(app)
                print("Mac 本机 · 已识别代理进程：" + ("运行中" if values["proxyAlive"] else "未检测到"))
                print("TUN 地址信号（198.18.*）：" + ("已检测到" if values["tunUp"] else "未检测到"))
                current = values["activeProxyDigest"]
                if not current:
                    status = "未知"
                elif not previous:
                    status = "已取得本次基线"
                elif previous != current:
                    status = "已变化"
                else:
                    status = "与上次采样一致"
                print("Clash Verge 已保存的代理选择：" + status)
                print("要核对 Cage 内账号的实际连通或断网，请在目标客机中运行网络验收。")
                previous = current
        except (OSError, subprocess.SubprocessError):
            print("本机操作未能完成，请检查应用状态后重试。")
        except (ValueError, RuntimeError) as error:
            print(error)
