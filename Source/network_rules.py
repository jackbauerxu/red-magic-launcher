"""Net.Coffee preset for a local Mihomo rule-mode configuration."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from mac_paths import ask_path

HERE = Path(__file__).resolve().parent
PRESET = HERE / "netcoffee-claude.yaml"
SOURCE_URL = "https://ip.net.coffee/claude/site.html"
LABEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,40}")


def importer(*args):
    if sys.platform == "win32":
        try:
            from windows_mihomo import import_rules
        except ModuleNotFoundError as error:
            if error.name != "yaml":
                raise
            raise ValueError("此 Windows 安装缺少 PyYAML。请重新解压完整安装包，源码环境请安装 PyYAML 6+。") from None
        return import_rules(*args)
    ruby = "/usr/bin/ruby"
    if not os.access(ruby, os.X_OK):
        raise ValueError("此 Mac 缺少系统 Ruby。解压目录中的 netcoffee-claude.yaml 可作为 Mihomo classical 规则集载入。")
    env = {"PATH": "/usr/bin:/bin", "LANG": "en_US.UTF-8", "LC_ALL": "en_US.UTF-8"}
    proc = subprocess.run([ruby, "--disable-gems", str(HERE / "mihomo_import.rb"), *map(str, args)],
                          env=env, cwd=HERE, stdin=subprocess.DEVNULL, capture_output=True,
                          text=True, encoding="utf-8", timeout=30)
    if proc.returncode:
        raise ValueError(proc.stderr.strip() or "配置解析失败。")
    return json.loads(proc.stdout)


def merge_menu():
    print("选择该账号所用的 Mihomo 规则模式配置。副本会保留原配置中的节点凭据，请保存在本人控制的目录。")
    if sys.platform == "win32":
        print("Windows 副本继承所在文件夹的访问权限。")
    raw = ask_path("已有 Mihomo YAML 配置")
    if not raw:
        return
    source = Path(raw).expanduser().absolute()
    policies = importer("list", source)["policies"]
    if not policies:
        raise ValueError("配置内没有可供选择的策略组或节点。")
    for i, name in enumerate(policies, 1):
        print(f"  {i}. {name}")
    choice = input("分流目标序号（回车取消） > ").strip()
    if not choice:
        return
    if not choice.isascii() or not choice.isdigit() or len(choice) > 8 or not 1 <= int(choice) <= len(policies):
        raise ValueError("无效的策略序号。")
    policy = policies[int(choice) - 1]
    label = input("为副本起一个账号代号，如 work（回车取消） > ").strip()
    if not label:
        return
    if not LABEL.fullmatch(label):
        raise ValueError("代号需为 1–41 位英文字母、数字、下划线或连字符，由字母或数字开头。")
    # A sibling copy preserves the base directory for local file references.
    target = source.with_name(f"{source.stem}.red-magic-{label}.yaml")
    print("新配置：", target)
    print("22 条规则将排在其他路由规则之前。命中规则的流量将使用", policy)
    print("IP-ASN 规则需要 Mihomo 的 ASN.mmdb。首次加载时请允许客户端获取数据库，或预先提供本地数据库。")
    if input("输入 YES 生成，回车取消 > ").strip() != "YES":
        return
    result = importer("merge", source, policy, target)
    print(f"已生成 {target}。写入 {result['imported']} 条规则，替换 {result['replaced']} 条已有匹配记录。")
    print("在该账号使用的 Mihomo 客户端或实例中加载新配置，切到规则模式，在连接日志中核对命中的规则和策略。")
    print("同一实例内访问相同域名的应用共用这些规则。需要不同出口的账号须使用各自的代理实例或 Cage 原生账号出口。")


def rules_menu():
    print("\nNet.Coffee 账号分流规则 · 22 条\n" + SOURCE_URL)
    print("1 将规则导入已有 Mihomo 配置的新副本\n2 查看规则\n3 设置 Cage 编号账号出口\n0 返回")
    choice = input("选择 > ").strip()
    if choice == "1":
        merge_menu()
    elif choice == "2":
        print(PRESET.read_text(encoding="utf-8"))
    elif choice == "3":
        from cage_account_route import route_menu
        route_menu()
