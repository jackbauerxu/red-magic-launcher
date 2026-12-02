"""Exercise the packaged Mac network action with a staged, pinned CCMonitor."""
import json
import os
from pathlib import Path
import platform
import plistlib
import subprocess
import sys


def check(cmd, *, user_input=None, timeout=90):
    result = subprocess.run(cmd, input=user_input or "", text=True, capture_output=True,
                            timeout=timeout, check=True)
    return result.stdout


def verify(folder, upstream):
    app = folder / "Red Magic Launcher.app"
    desk = app / "Contents" / "MacOS" / "RedMagicDesk"
    info = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
    if info["CFBundleShortVersionString"] != "1.0.4" or platform.machine() != "arm64":
        raise RuntimeError("Expected the 1.0.4 application on an Apple Silicon Mac")
    for bundle in (app, upstream):
        check(["/usr/bin/codesign", "--verify", "--deep", "--strict", str(bundle)])
    if "Seven executable bundle actions verified" not in check([desk, "--check-bundle"]):
        raise RuntimeError("Missing desktop action")
    if "seven controls selected and resolved" not in check([desk, "--smoke-window"], timeout=30):
        raise RuntimeError("Native window navigation failed")
    result = check([app / "Contents/Resources/actions/network.command"],
                   user_input=f"5\n4\n{upstream}\n1\n1\n0\n")
    if ("已选用校验通过的 CCMonitor 1.0.4" not in result
            or result.count("TUN 地址信号") != 2
            or result.count("Clash Verge 已保存的代理选择") != 2):
        raise RuntimeError("Packaged CCMonitor network route did not finish two samples")
    report = {
        "product": "Red Magic Launcher", "version": "1.0.4",
        "macos": platform.mac_ver()[0], "architecture": platform.machine(),
        "source_commit": os.environ.get("GITHUB_SHA"), "workflow_run": os.environ.get("GITHUB_RUN_ID"),
        "upstream_tested": "CCMonitor 1.0.4 Universal ZIP",
        "bundle_signature": "ad hoc; codesign --verify --deep --strict passed",
        "native_window": "seven controls selected and resolved",
        "network_menu": "validated upstream app and ran two Mac host samples",
        "outside_this_test": ["Apple notarization", "native CCMonitor menu bar alerts",
                              "Cage guest disconnection and per-account egress", "T3 live thread"],
    }
    (folder / "Verification.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                              encoding="utf-8")


if __name__ == "__main__":
    verify(Path(sys.argv[1]).resolve(strict=True), Path(sys.argv[2]).resolve(strict=True))
