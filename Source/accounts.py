"""Mac account menu for Cage's native account manager and Linux guest helper."""
from pathlib import Path
import subprocess

from mac_paths import ask_path, publish_project_file
from cage_adapter import call, locate_cli, open_app

HELPER = Path(__file__).with_name("guest_accounts.py")

def export_helper(project):
    project = Path(project).expanduser().resolve(strict=True)
    if not project.is_dir():
        raise ValueError("请选择已经授权给 Cage 的项目目录。")
    return publish_project_file(project, "red_magic_guest_accounts.py", HELPER.read_bytes())

def native_metadata(cli):
    reply = call(cli, "claude-accounts.get")
    data = reply.get("data", reply)
    rows = data.get("accounts") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return "Cage 已响应，当前版本的账号列表格式需在原生工作台查看。"
    return "Cage 账号列表共有 %d 个条目。各账号身份、登录及订阅状态请在工作台的 Claude 账号页核对。" % len(rows)

def accounts_menu():
    while True:
        print("\nClaude 账号\n1 打开 Cage 账号管理所在的工作台\n2 查询 Cage 账号列表\n3 把订阅登录与规则共享工具放进已共享项目\n4 账号网络分流（Net.Coffee / Cage 账号出口）\n0 返回")
        choice = input("选择 > ").strip()
        if choice == "0":
            return
        try:
            if choice == "1":
                open_app(locate_cli())
                print("在工作台打开 Claude 账号页，添加账号后按提示逐个登录。")
            elif choice == "2":
                cli = locate_cli()
                if not cli:
                    print("未找到 Cage CLI，请从隔离环境菜单安装或打开 Cage。")
                    continue
                print(native_metadata(cli))
            elif choice == "4":
                from network_rules import rules_menu
                rules_menu()
            elif choice == "3":
                print("选择已在 Cage 授权的项目。在该项目的客机终端使用此工具可管理独立 CLI 登录及共享项。")
                raw = ask_path('已共享的项目目录','folder')
                if raw:
                    target = export_helper(raw)
                    print("已放入", target)
                    print("在 Cage 中打开此项目的终端，运行 python3 ./red_magic_guest_accounts.py")
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
            print("账号管理未完成：", error)
