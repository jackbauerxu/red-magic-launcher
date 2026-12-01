"""Mac 统一启动器的终端入口。无需开放端口。"""
import argparse
import importlib
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys

ROUTES = {
    'inspect': '环境检查', 'clean': '清理与备份', 'install': '安装与共享项目',
    'network': '网络设置与验收', 'accounts': '账号与规则', 'work': '进入工作',
    'backup': '导出与恢复',
}

def environment():
    home = Path.home()
    default = home / '.claude'
    from cage_adapter import locate_app, locate_cli
    from t3_gate import locate_desktop
    from cage_account_route import inspect_binding
    cli = locate_cli()
    result = {
        'macOS': platform.mac_ver()[0] or platform.system(),
        '芯片': platform.machine(),
        'Python': platform.python_version(),
        'Claude Code': shutil.which('claude') or ('已安装于 ~/.local/bin' if os.access(home/'.local/bin/claude', os.X_OK) else '常见位置未找到'),
        'Mac 默认配置': '已找到' if default.is_dir() else '未找到',
        '其他 Mac 配置目录': str(sum(p.is_dir() and not p.is_symlink() for p in home.glob('.claude_*'))),
        'Cage 程序': str(locate_app() or '常见安装目录未找到'),
        'Cage CLI': str(cli or '常见安装目录未找到'),
        'Cage 账号出口': inspect_binding(cli),
        'Cage 数据': '已找到' if (home/'.claude-cage').is_dir() else '未找到',
        'T3 Code 程序': str(locate_desktop() or '常见安装目录未找到'),
        '磁盘可用': '%.1f GiB' % (shutil.disk_usage(home).free / 1024**3),
    }
    for k, v in result.items():
        print(f'{k:<18}  {v}')
    print('\nCage 客机与 T3 的实际连接在「进入工作」中验证。')

def work():
    from cage_adapter import cage_menu
    from t3_gate import t3_menu
    choice = input('1  Cage 工作台或项目\n2  T3 连接验收与启动\n3  已有 Red Magic 工具包\n回车进入 Cage，0 返回\n选择 > ').strip()
    if choice in ('', '1'):
        cage_menu('work')
    elif choice == '2':
        t3_menu()
    elif choice == '3':
        from legacy_entry import legacy_menu
        legacy_menu()

def run(section):
    if section == 'inspect':
        environment()
    elif section == 'work':
        work()
    elif section in ('install','network'):
        from cage_adapter import cage_menu
        if section == 'install' and int(platform.mac_ver()[0].split('.')[0] or 0) < 14:
            print('Claude-Cage 需要 macOS 14 或更高版本。')
            return
        cage_menu(section)
    else:
        modules = {'clean': ('cleanup_wizard','cleanup_menu'), 'accounts': ('accounts','accounts_menu'),
                   'backup': ('backup_wizard','backup_menu')}
        name, func = modules[section]
        getattr(importlib.import_module(name), func)()

def main():
    parser = argparse.ArgumentParser(description='Red Magic 统一启动器')
    parser.add_argument('section', nargs='?', choices=tuple(ROUTES))
    args = parser.parse_args()
    if sys.platform != 'darwin':
        parser.exit(2, '此启动器需要 macOS。Cage 客机可单独运行 guest_accounts.py。\n')
    try:
        if args.section:
            run(args.section)
            return 0
        while True:
            print('\nRed Magic · Mac 统一启动器\n')
            for index, label in enumerate(ROUTES.values(), 1):
                print(f'  {index}   {label}')
            value = input('\n  0   退出\n\n选择 > ').strip()
            if value == '0':
                return 0
            if value in [str(i) for i in range(1,len(ROUTES)+1)]:
                run(tuple(ROUTES)[int(value)-1])
    except (KeyboardInterrupt, EOFError):
        print('\n已结束当前向导。')
        return 130
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        print(f'当前操作已停止。{exc}', file=sys.stderr)
        return 1

if __name__ == '__main__':
    sys.exit(main())
