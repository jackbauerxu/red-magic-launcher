#!/usr/bin/env python3
"""Claude Code personal/work sign-ins. Run in the Linux guest terminal."""
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

NAME = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,40}")
SHARED = ("CLAUDE.md", "skills")
AUTH_OVERRIDES = (
    "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL",
    "ANTHROPIC_PROFILE", "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_SECURESTORAGE_CONFIG_DIR",
    "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY",
)

def profile(home, name, create=False):
    if not NAME.fullmatch(name):
        raise ValueError("名称需为 1–41 位英文字母、数字、下划线或连字符，开头需为字母或数字。")
    path = home / (".claude" if name == "default" else ".claude_" + name)
    if path.is_symlink():
        raise ValueError("此账号目录为符号链接，请检查账号实际存放位置。")
    if create:
        path.mkdir(mode=0o700, exist_ok=True)
    if not path.is_dir():
        raise ValueError("账号目录不存在，请先选择登录。")
    return path

def auth_env(home, name, create=False):
    path = profile(home, name, create=create)
    env = os.environ.copy()
    env.pop("CLAUDE_CONFIG_DIR", None)
    for key in AUTH_OVERRIDES:
        if env.get(key) and env[key] != "0":
            raise ValueError("当前终端设置了 " + key + "。请在用于 Claude 订阅登录的干净终端重试。")
    if name != "default":
        env["CLAUDE_CONFIG_DIR"] = str(path)
    return env

def identity(binary, env, cwd):
    proc = subprocess.run([binary, "auth", "status"], cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                          capture_output=True, timeout=30)
    try:
        data = json.loads(proc.stdout)
    except (ValueError, UnicodeError):
        return "状态未知（CLI 未返回可识别的 JSON，退出码 %s）" % proc.returncode
    if not isinstance(data, dict) or type(data.get("loggedIn")) is not bool:
        return "状态未知（无法识别 CLI 响应）"
    if not data["loggedIn"]:
        return "未登录"
    if proc.returncode != 0:
        return "状态未知（CLI 报错）"
    # Only the user's email is needed here. Never render arbitrary CLI output.
    email = data.get("email")
    return ("已登录 · " + email) if isinstance(email, str) and re.fullmatch(
        r"[\w.+%-]{1,100}@[\w.-]{1,150}", email) else "已登录"

def share_item(home, name, item, enable):
    if item not in SHARED or name == "default":
        raise ValueError("请选择命名账号及列出的共享项。")
    source = profile(home, "default") / item
    target = profile(home, name) / item
    same_link = target.is_symlink() and Path(os.readlink(target)) == source
    if not enable:
        if same_link:
            target.unlink()
            return "已解除共享"
        return "没有本工具创建形式的链接，已保留现有内容"
    if source.is_symlink() or not (source.is_dir() if item == "skills" else source.is_file()):
        raise ValueError("默认账号缺少相应文件或目录，或来源为外部链接。")
    if same_link:
        return "已共享"
    if target.exists() or target.is_symlink():
        return "已有独立配置，已保留"
    target.symlink_to(source, target_is_directory=item == "skills")
    return "已共享"

def share_skill(home, name, skill, enable):
    if name == "default" or not skill or Path(skill).name != skill or skill in (".", "..") or not skill.isprintable():
        raise ValueError("请选择独立账号和一个有效的 Skill。")
    source_root = profile(home, "default") / "skills"
    target_root = profile(home, name) / "skills"
    if source_root.is_symlink() or target_root.is_symlink():
        raise ValueError("当前账号使用了整个 skills 目录链接。请先检查现有共享方式。")
    source, target = source_root / skill, target_root / skill
    same_link = target.is_symlink() and Path(os.readlink(target)) == source
    if not enable:
        if same_link:
            target.unlink()
            return "已解除该 Skill 共享"
        return "保留现有内容"
    if source.is_symlink() or not source.is_dir() or not (source / "SKILL.md").is_file():
        raise ValueError("默认账号中没有这个独立的 Skill 目录。")
    target_root.mkdir(mode=0o700, exist_ok=True)
    if same_link:
        return "已共享"
    if target.exists() or target.is_symlink():
        return "已有独立配置，已保留"
    target.symlink_to(source, target_is_directory=True)
    return "已共享该 Skill"

def accounts_home_menu(home):
    print("Cage 客机 · Claude 订阅账号\n使用默认账号名 default，其他名称对应客机内的独立目录。")
    while True:
        print("\n1 登录账号    2 查询状态    3 选择共享项    4 启动 Claude    0 返回")
        action = input("选择 > ").strip()
        if action == "0":
            return
        if action not in ("1", "2", "3", "4"):
            continue
        names = sorted(p.name[8:] for p in home.glob(".claude_*") if
                       NAME.fullmatch(p.name[8:]) and p.is_dir() and not p.is_symlink())
        print("可选目录：" + "、".join(["default"] + names))
        name = input("账号名 > ").strip()
        try:
            if action == "3":
                choice = input("1 共享规则 / 2 共享 Skills / 3 解除规则共享 / 4 解除 Skills 共享 / 5 共享单项 Skill / 6 解除单项 Skill > ").strip()
                if choice in ("1", "2", "3", "4"):
                    item = SHARED[0 if choice in ("1", "3") else 1]
                    print(share_item(home, name, item, enable=choice in ("1", "2")))
                elif choice in ("5", "6"):
                    folder = profile(home, "default" if choice == "5" else name) / "skills"
                    if folder.is_symlink():
                        raise ValueError("当前使用整个 skills 目录链接。请先检查共享方式。")
                    candidates = sorted(p.name for p in folder.glob("*") if
                                        p.name.isprintable() and (p / "SKILL.md").is_file())
                    print("可选 Skill：" + "、".join(candidates))
                    skill = input("输入 Skill 名称，留空取消 > ").strip()
                    if skill:
                        print(share_skill(home, name, skill, choice == "5"))
                continue
            binary = shutil.which("claude")
            if not binary:
                raise ValueError("客机的 PATH 中没有 Claude Code。")
            env = auth_env(home, name, create=action=="1")
            if action == "1":
                print("请在官方登录页选择本人使用的 claude.ai 订阅账号。")
                code = subprocess.run([binary, "auth", "login"], cwd=home, env=env).returncode
                if code:
                    print("登录命令未完成，退出码", code)
                    continue
            if action == "4":
                result = subprocess.run([binary], env=env)
                if result.returncode:
                    print("Claude 退出码", result.returncode)
            else:
                print(name, identity(binary, env, home))
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            print("账号操作停止：", error)

if __name__ == "__main__":
    if platform.system() != "Linux":
        sys.exit("请在 Cage 客机的 Linux 终端运行此文件。")
    print("当前系统为 Linux。请核对所在终端属于预期的 Cage 环境。")
    try:
        accounts_home_menu(Path.home())
    except (EOFError, KeyboardInterrupt):
        print()
