"""Read a path or open the system picker. No shell evaluation."""
from pathlib import Path
import os
import stat
import tempfile
import shlex
import subprocess
import sys

def ask_path(prompt, kind='file'):
    raw = input(prompt + '（输入 ? 可用 Finder 选择） > ').strip()
    if raw == '?' and sys.platform == 'darwin':
        statement = {'file':'choose file','folder':'choose folder','new':'choose file name default name "Red-Magic-Backup.zip"'}[kind]
        reply = subprocess.run(['/usr/bin/osascript','-e', 'POSIX path of (' + statement + ')'],
                               capture_output=True, text=True)
        return reply.stdout.strip() if reply.returncode == 0 else ''
    if raw and not Path(raw).expanduser().exists():
        try:
            parts = shlex.split(raw)
        except ValueError:
            parts = []
        if len(parts) == 1 and Path(parts[0]).expanduser().exists():
            return parts[0]
    return raw

def publish_project_file(folder, filename, content):
    """Publish a complete guest tool, or reuse its existing identical copy."""
    dest = folder / filename
    with tempfile.NamedTemporaryFile(dir=folder, prefix=".red-magic-", delete=False) as staged:
        tmp = Path(staged.name)
        try:
            staged.write(content)
            staged.flush()
            os.fchmod(staged.fileno(), 0o644)
            try:
                os.link(tmp, dest)
            except FileExistsError:
                # Open the existing object without following links or waiting on FIFOs.
                flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
                try:
                    fd = os.open(dest, flags)
                    with os.fdopen(fd, "rb") as existing:
                        info = os.fstat(fd)
                        identical = (stat.S_ISREG(info.st_mode) and info.st_size == len(content)
                                     and existing.read(len(content) + 1) == content)
                except OSError:
                    identical = False
                if not identical:
                    raise ValueError("同名文件已存在且与包内脚本不同。请选择另一个目录或先移走同名文件。")
        finally:
            tmp.unlink(missing_ok=True)
    return dest
