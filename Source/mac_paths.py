"""Read a path or open the system picker. No shell evaluation."""
from pathlib import Path
import os
import stat
import tempfile
import shlex
import subprocess
import sys


def parse_path_input(raw, platform=None):
    raw = raw.strip()
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in ('"', "'"):
        return raw[1:-1]
    if (platform or sys.platform) != 'win32' and raw and not Path(raw).expanduser().exists():
        try:
            parts = shlex.split(raw)
        except ValueError:
            parts = []
        if len(parts) == 1 and Path(parts[0]).expanduser().exists(): return parts[0]
    return raw


def is_link_or_reparse(path):
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, 'st_file_attributes', 0) & getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0x400))


def has_reparse_ancestor(path):
    path = Path(path).absolute()
    return any(is_link_or_reparse(p) for p in [path] + list(path.parents))


def ask_path(prompt, kind='file'):
    raw = input(prompt + '（输入 ? 可使用系统选择窗口） > ').strip()
    if raw == '?' and sys.platform == 'darwin':
        statement = {'file':'choose file','folder':'choose folder','new':'choose file name default name "Red-Magic-Backup.zip"'}[kind]
        reply = subprocess.run(['/usr/bin/osascript','-e', 'POSIX path of (' + statement + ')'], capture_output=True, text=True)
        return reply.stdout.strip() if reply.returncode == 0 else ''
    if raw == '?' and sys.platform == 'win32':
        try:
            import tkinter as tk
            from tkinter import filedialog
            root = tk.Tk(); root.withdraw(); root.attributes('-topmost', True)
            try:
                if kind == 'folder': return filedialog.askdirectory(parent=root)
                if kind == 'new': return filedialog.asksaveasfilename(parent=root, initialfile='Red-Magic-Backup.zip', defaultextension='.zip')
                return filedialog.askopenfilename(parent=root)
            finally: root.destroy()
        except Exception:
            print('无法打开选择窗口，请手动输入路径。')
            return ''
    return parse_path_input(raw)


def publish_project_file(folder, filename, content):
    """Publish a complete guest tool, or reuse its existing identical copy."""
    folder=Path(folder)
    if is_link_or_reparse(folder) or (sys.platform == 'win32' and has_reparse_ancestor(folder)):
        raise ValueError('目标目录含符号链接或重解析点')
    dest = folder / filename
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=folder, prefix='.red-magic-', delete=False) as staged:
            tmp = Path(staged.name)
            staged.write(content); staged.flush()
            if hasattr(os, 'fchmod'): os.fchmod(staged.fileno(), 0o644)
        try:
            os.link(tmp, dest)
        except FileExistsError:
            flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0) | getattr(os, 'O_BINARY', 0)
            try:
                if is_link_or_reparse(dest) or not stat.S_ISREG(os.lstat(dest).st_mode): raise OSError('not a regular file')
                fd = os.open(dest, flags)
                with os.fdopen(fd, 'rb') as existing:
                    info = os.fstat(fd)
                    identical = (stat.S_ISREG(info.st_mode) and info.st_size == len(content)
                                 and existing.read(len(content) + 1) == content)
            except OSError:
                identical = False
            if not identical:
                raise ValueError('同名文件已存在且与包内脚本不同。请选择另一个目录或先移走同名文件。')
    finally:
        if tmp is not None: tmp.unlink(missing_ok=True)
    return dest
