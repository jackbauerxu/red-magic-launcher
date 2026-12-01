"""Interactive, single-session T3 → Claude → Cage filesystem check."""
import hashlib
import hmac
import pathlib
import re
import secrets
import shlex
import subprocess
import sys
import time

DOC = "https://github.com/pingdotgg/t3code/blob/main/docs/user/remote-access.md"
TTL = 600
HEX64 = re.compile(r"[0-9a-f]{64}")
THREAD = re.compile(r"[a-zA-Z0-9_-]{1,128}")


def _command(body):
    return "python3 -c " + shlex.quote(body)


def guest_command(ticket):
    # Keep the probe out of all project mounts. The terminal owns its lifetime.
    return _command(f"""import hashlib, os, pathlib, platform, secrets, select, sys
if platform.system() != 'Linux':
    sys.exit('请在 Cage 内的 Linux 终端运行')
if not sys.stdin.isatty():
    sys.exit('需要交互终端')
directory = pathlib.Path('/tmp/red-magic-t3-{ticket}')
directory.mkdir(mode=0o700)
proof = directory / 'probe'
try:
    with proof.open('x') as stream:
        os.fchmod(stream.fileno(), 0o600)
        value = secrets.token_hex(32)
        stream.write(value)
    commit = hashlib.sha256(('{ticket}:' + value).encode()).hexdigest()
    print('校验摘要 ' + commit, flush=True)
    print('请保持此终端打开。完成后按回车清除测试文件，十分钟后会自动清除。', flush=True)
    select.select([sys.stdin], [], [], {TTL})
finally:
    proof.unlink(missing_ok=True)
    directory.rmdir()
""")


def thread_command(ticket):
    return _command(f"""import os, pathlib, platform, re, stat, sys
thread = os.getenv('T3CODE_THREAD_ID', '')
if platform.system() != 'Linux' or not re.fullmatch(r'[A-Za-z0-9_-]{{1,128}}', thread):
    sys.exit('未检测到 Linux 上的 T3 线程，当前接入未验证')
if not (os.getenv('CLAUDE_CODE_CHILD_SESSION') == '1' or
        (os.getenv('CLAUDECODE') == '1' and os.getenv('CLAUDE_CODE_SESSION_ID'))):
    sys.exit('缺少 Claude 工具会话标记。请在 T3 的 Claude 对话中调用 Bash；在普通终端运行无法验收。')
directory = pathlib.Path('/tmp/red-magic-t3-{ticket}')
st = directory.lstat()
if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or stat.S_IMODE(st.st_mode) != 0o700:
    sys.exit('测试目录的所有者或权限不匹配')
fd = os.open(directory / 'probe', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
with os.fdopen(fd) as stream:
    st = os.fstat(stream.fileno())
    if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or stat.S_IMODE(st.st_mode) != 0o600:
        sys.exit('测试文件的所有者或权限不匹配')
    value = stream.read(65)
if not re.fullmatch(r'[0-9a-f]{{64}}', value):
    sys.exit('测试文件内容无效')
print('RM3:{ticket}:' + thread + ':' + value)
""")


def verify(ticket, commitment, response, elapsed):
    if elapsed < 0 or elapsed >= TTL or not HEX64.fullmatch(commitment):
        return None
    fields = response.strip().split(":")
    if len(fields) != 4:
        return None
    prefix, returned_ticket, thread_id, value = fields
    if prefix != "RM3" or returned_ticket != ticket or not THREAD.fullmatch(thread_id) or not HEX64.fullmatch(value):
        return None
    expected = hashlib.sha256((ticket + ":" + value).encode("ascii")).hexdigest()
    return thread_id if hmac.compare_digest(expected, commitment) else None


def locate_desktop():
    roots = [pathlib.Path("/Applications"), pathlib.Path.home() / "Applications"]
    for root in roots:
        for name in ("T3 Code.app", "T3Code.app", "T3 Code (Beta).app", "T3 Code Beta.app"):
            app = root / name
            if (app / "Contents" / "Info.plist").is_file():
                return app
    return None


def t3_menu():
    """The menu only activates the client after a fresh verified thread response."""
    print("\nT3 Code 接入验证")
    print("打开 T3 的测试线程并选择 Claude。已有 Cage 环境可直接测试。")
    print("桌面版支持 Settings → Environments → Add environment → SSH。使用已经配置且可达的 Cage 私有 SSH 地址。")
    print("也可在已装 T3 的 Cage 内使用本地环境。请确认该环境已登录 Claude，Claude 的 Bash 工具与 Cage 终端使用同一 Linux 用户并可读取同一 /tmp。")
    print("连接说明 " + DOC)
    print("验证需要在 Cage 终端和 T3 的 Claude 测试线程各运行一条命令，会使用一次模型请求。请使用应用自动设置的线程与会话变量。")
    if input("回车开始，输入 q 返回 > ").strip().lower() in {"q", "quit", "0"}:
        return False
    ticket = secrets.token_hex(16)
    started = time.monotonic()
    print("\n在 Cage 工作台的终端执行以下命令，再复制它输出的 64 位校验摘要。\n")
    print(guest_command(ticket))
    commitment = input("\nCage 校验摘要（回车取消） > ").strip()
    if not HEX64.fullmatch(commitment):
        print("缺少有效摘要。T3 工作入口保持关闭。")
        return False
    print("\n在目标 T3 环境新建 Claude 线程，发送以下请求。\n")
    print("请用 Bash 原样运行下面的 Python 命令，把输出的 RM3 一行完整返回给我。\n")
    print(thread_command(ticket))
    proof = input("\n粘贴 T3 返回的整行 RM3 结果（回车取消） > ").strip()
    thread_id = verify(ticket, commitment, proof, time.monotonic() - started)
    if not thread_id:
        print("验证失败或已超时。请核对所选环境和账号，并在 Cage 终端按回车结束检查。")
        return False
    print("该线程的 Claude 工具可以读取刚才在客机终端创建的测试文件。线程编号 " + thread_id)
    print("在 Cage 终端按回车清理测试文件。切换环境后需要重新验证。")
    if sys.platform == "darwin":
        app = locate_desktop()
        if app and input("输入 1 回到 T3 桌面，继续使用刚验证的线程；回车返回 > ").strip() == "1":
            subprocess.run(["/usr/bin/open", str(app)], check=True)
    return True


if __name__ == "__main__":
    t3_menu()
