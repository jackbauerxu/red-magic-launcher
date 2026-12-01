"""Windows desktop and terminal entry points for Red Magic Launcher."""
import argparse
import json
import os
from pathlib import Path
import platform
from queue import Empty, Queue
import shutil
import subprocess
import sys
import threading

from accounts import accounts_menu
from backup_wizard import backup_menu
from cage_account_route import inspect_binding
from cage_adapter import cage_menu, locate_app, locate_cli
from t3_gate import t3_menu
from windows_cleanup import cleanup_menu

VERSION = "1.0.3"
SECTIONS = {
    "inspect": ("环境检查", "查看 Windows、Claude 和 Cage 的安装与账号出口状态。"),
    "clean": ("清理与撤销", "审计 Windows 上的 Claude 临时数据，按清单确认清理或恢复。"),
    "install": ("安装与共享项目", "下载并校验 Cage 安装器，选择客机可以访问的项目。"),
    "network": ("网络设置与验收", "配置代理，合并 Net.Coffee 分流规则，或导出客机网络检查工具。"),
    "accounts": ("账号与规则", "打开 Cage 账号管理，设置已支持的账号出口，或导出客机登录工具。"),
    "work": ("进入工作", "打开 Cage 工作台或项目，也可以验证 T3 的 Claude 测试线程。"),
    "backup": ("导出与恢复", "选择 CLAUDE.md 与 Skills，预览一个备份或恢复选定文件。"),
}


def environment():
    home = Path.home()
    cli = locate_cli()
    claude = shutil.which("claude") or home / ".local/bin/claude.exe"
    return {
        "version": VERSION,
        "windows": platform.platform(),
        "architecture": platform.machine(),
        "claude": str(claude) if Path(claude).is_file() else None,
        "default_config": (home / ".claude").is_dir(),
        "cage_app": str(app) if (app := locate_app()) else None,
        "cage_cli": str(cli) if cli else None,
        "account_routing": inspect_binding(cli),
        "free_gib": round(shutil.disk_usage(home).free / (1024 ** 3), 1),
    }


def format_report(report):
    return "\n".join((
        f"Windows　{report['windows']}",
        f"架构　{report['architecture']}",
        f"Claude Code　{report['claude'] or '未找到'}",
        "默认 Claude 配置　" + ("已找到" if report["default_config"] else "未找到"),
        f"Cage 程序　{report['cage_app'] or '未找到'}",
        f"Cage CLI　{report['cage_cli'] or '未找到'}",
        f"账号出口　{report['account_routing']}",
        f"主目录所在磁盘可用　{report['free_gib']} GiB",
    ))


def work():
    choice = input("1 进入 Cage 工作台或项目（默认）\n2 验证 T3 Claude 线程\n0 返回\n选择 > ").strip()
    if choice in ("", "1"):
        cage_menu("work")
    elif choice == "2":
        t3_menu()


def run_section(section):
    if section == "inspect":
        print(format_report(environment()))
    elif section in ("install", "network"):
        cage_menu(section)
    else:
        {"clean": cleanup_menu, "accounts": accounts_menu, "work": work, "backup": backup_menu}[section]()


def launch_console(section):
    if getattr(sys, "frozen", False):
        cmd = [sys.executable]
    else:
        cmd = [sys.executable, str(Path(__file__).resolve())]
    env = os.environ.copy()
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    subprocess.Popen(cmd + ["--section", section, "--pause"], env=env,
                     creationflags=subprocess.CREATE_NEW_CONSOLE)


def desktop(smoke=False):
    import tkinter as tk
    from tkinter import messagebox, ttk

    root = tk.Tk()
    root.title(f"Red Magic 统一启动器 {VERSION}")
    root.geometry("820x525")
    root.minsize(670, 420)
    frame = ttk.Frame(root, padding=18)
    frame.pack(fill="both", expand=True)
    frame.columnconfigure(1, weight=1)
    frame.rowconfigure(1, weight=1)
    ttk.Label(frame, text="Red Magic", font=("Segoe UI", 22, "bold")).grid(row=0, column=0, sticky="w", pady=(0, 16))
    nav = ttk.Frame(frame)
    nav.grid(row=1, column=0, sticky="nsw", padx=(0, 22))
    page = ttk.Frame(frame, padding=12)
    page.grid(row=1, column=1, sticky="nsew")
    title, body, status = tk.StringVar(), tk.StringVar(), tk.StringVar()
    state = {"section": "inspect", "generation": 0}
    ttk.Label(page, textvariable=title, font=("Microsoft YaHei UI", 17, "bold")).pack(anchor="w")
    ttk.Label(page, textvariable=body, wraplength=425).pack(anchor="w", pady=(12, 18))
    action = ttk.Button(page)
    action.pack(anchor="w")
    ttk.Label(page, textvariable=status, wraplength=430, justify="left").pack(anchor="w", pady=(16, 0))

    def select(section):
        state["section"] = section
        state["generation"] += 1
        title.set(SECTIONS[section][0])
        body.set(SECTIONS[section][1])
        status.set("")
        action.configure(text="查看本机状态" if section == "inspect" else "打开向导…", state="normal")

    def start():
        section = state["section"]
        if section != "inspect":
            try:
                launch_console(section)
                status.set("向导已在新终端打开。")
            except OSError as exc:
                messagebox.showerror("向导未启动", str(exc), parent=root)
            return
        generation = state["generation"]
        result = Queue()
        action.configure(state="disabled")
        status.set("正在检查…")
        def inspect():
            try:
                result.put(format_report(environment()))
            except Exception as exc:
                result.put(f"环境检查未完成：{exc}")
        def collect():
            if state["generation"] != generation:
                return
            try:
                status.set(result.get_nowait())
            except Empty:
                root.after(100, collect)
                return
            action.configure(state="normal")
        threading.Thread(target=inspect, daemon=True).start()
        root.after(100, collect)

    for section, (label, _) in SECTIONS.items():
        ttk.Button(nav, text=label, width=20, command=lambda s=section: select(s)).pack(fill="x", pady=2)
    action.configure(command=start)
    select("inspect")
    if smoke:
        for section in SECTIONS:
            select(section)
            root.update()
            if title.get() != SECTIONS[section][0]:
                raise RuntimeError("窗口导航未能切换")
        root.destroy()
        print("Red Magic GUI smoke OK")
        return
    root.mainloop()


def main():
    for stream in (sys.stdout, sys.stderr):
        if stream and not stream.isatty():
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Red Magic Windows 启动器")
    commands = parser.add_mutually_exclusive_group()
    commands.add_argument("--section", choices=tuple(SECTIONS))
    commands.add_argument("--inspect-json", action="store_true")
    commands.add_argument("--smoke-gui", action="store_true")
    parser.add_argument("--version", action="version", version=VERSION)
    parser.add_argument("--pause", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.exit(2, "此入口需要 Windows。\n")
    code = 0
    try:
        if args.inspect_json:
            print(json.dumps(environment(), ensure_ascii=True))
        elif args.section:
            run_section(args.section)
        else:
            desktop(smoke=args.smoke_gui)
    except (EOFError, KeyboardInterrupt):
        code = 130
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"操作未完成：{exc}", file=sys.stderr)
        code = 1
    if args.pause and sys.stdin.isatty():
        try:
            input("按回车关闭此向导。")
        except (EOFError, KeyboardInterrupt):
            pass
    return code


if __name__ == "__main__":
    sys.exit(main())
