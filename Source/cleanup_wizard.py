"""Conservative local Claude cache cleanup. No network or credential changes."""
import datetime
import ctypes
import fnmatch
import glob
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys

EXACT = ('.claude/cache', '.claude/stats-cache.json', '.claude/telemetry',
         '.claude/usage.jsonl', '.claude/usage.with-fix.jsonl',
         'Library/Caches/claude-cli-nodejs', 'Library/Logs/Claude')
PATTERNS = ('Library/Caches/com.anthropic.claudefordesktop*',
            'Library/Logs/DiagnosticReports/Claude*',
            'Library/Application Support/CrashReporter/Claude*')
UPSTREAM_BLOB_SHA1 = '9cedfc11907e496cdb7b67e9da3c8c53429a7e09'


def no_symlink_parents(path, home):
    for p in (path, *path.parents):
        if p == home:
            return True
        if p.is_symlink():
            return False
    return False


def audit(home=None):
    home = (home or Path.home()).resolve()
    paths = [home / item for item in EXACT]
    for pattern in PATTERNS:
        paths.extend(Path(p) for p in glob.glob(str(home / pattern)))
    return sorted({p for p in paths if p.exists() and no_symlink_parents(p, home)})


def is_claude_process(executable, args=''):
    executable = executable.strip().lower()
    name = Path(executable).name
    if name in {'claude', 'claude-code'}:
        return True
    if re.search(r'/(?:\.claude|claude)/versions/[^/]+$', executable):
        return True
    if name not in {'node', 'nodejs'}:
        return False
    match = re.search(r'(?:^|/)@anthropic-ai/claude-code/cli\.js(?:\s|$)', args.lower())
    if not match:
        return False
    prefix = args[:match.start()].lower()
    return not re.search(r'\.m?js(?:\s|$)|(?:^|\s)(?:-e|--eval)(?:\s|$)', prefix)


def claude_running():
    # Keep the command column intact: macOS app paths can contain spaces.
    result = subprocess.run(['ps', '-u', str(os.getuid()), '-o', 'pid=', '-o', 'comm='], capture_output=True, text=True, check=True)
    for line in result.stdout.splitlines():
        fields = line.strip().split(maxsplit=1)
        if len(fields) != 2 or not fields[0].isdigit():
            raise RuntimeError('无法可靠解析进程列表，停止清理。')
        pid, executable = fields
        if is_claude_process(executable):
            return True
        if Path(executable.strip()).name.lower() in {'node', 'nodejs'}:
            details = subprocess.run(['ps', '-p', pid, '-o', 'args='], capture_output=True, text=True, check=False)
            if details.returncode != 0:
                if details.stderr.strip():
                    raise RuntimeError('无法检查进程，停止清理：' + details.stderr.strip())
                continue  # process exited since the snapshot
            if is_claude_process(executable, details.stdout.strip()):
                return True
    return False


def manifest(root):
    items = {}
    for path in root.rglob('*'):
        rel = str(path.relative_to(root))
        if path.is_symlink():
            items[rel] = ('link', os.readlink(path))
        elif path.is_file():
            h = hashlib.sha256()
            with path.open('rb') as f:
                for data in iter(lambda: f.read(1024 * 1024), b''):
                    h.update(data)
            items[rel] = ('file', h.hexdigest())
        elif path.is_dir():
            items[rel] = ('dir',)
        else:
            raise RuntimeError('备份包含不支持的特殊文件：' + str(path))
    return items


def backup(home):
    source = home / '.claude'
    if source.is_symlink() or not source.is_dir():
        raise RuntimeError('~/.claude 不存在或是软链接，无法安全备份。')
    parent = home / 'ClaudeBackups'
    if parent.is_symlink():
        raise RuntimeError('备份目录不能是软链接。')
    identity = home / '.claude.json'
    if identity.is_symlink():
        raise RuntimeError('~/.claude.json 是软链接，停止清理。')
    if identity.exists() and not identity.is_file():
        raise RuntimeError('~/.claude.json 不是普通文件。')
    # Symlinks are stored as links rather than followed, including linked directories.
    required = identity.stat().st_size if identity.exists() else 0
    for current, dirs, files in os.walk(source, followlinks=False):
        for name in files:
            path = Path(current) / name
            if not path.is_symlink():
                if not path.is_file():
                    raise RuntimeError('备份包含不支持的特殊文件：' + str(path))
                required += path.stat().st_size
    available = shutil.disk_usage(parent if parent.exists() else home).free
    cushion = max(1024 * 1024, required // 20)
    if available < required + cushion:
        raise RuntimeError(f'备份空间不足：需要至少 {required + cushion} 字节（含预留），可用 {available} 字节。')
    parent.mkdir(mode=0o700, exist_ok=True)
    root = parent / ('red-magic-' + datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
    root.mkdir(mode=0o700)
    try:
        before = manifest(source)
        shutil.copytree(source, root / 'dot-claude', symlinks=True)
        if before != manifest(root / 'dot-claude') or before != manifest(source):
            raise RuntimeError('备份校验失败或源文件发生变化。')
        if identity.exists():
            shutil.copy2(identity, root / 'claude.json')
            if hashlib.sha256(identity.read_bytes()).digest() != hashlib.sha256((root / 'claude.json').read_bytes()).digest():
                raise RuntimeError('配置备份校验失败。')
    except (OSError, RuntimeError) as error:
        raise RuntimeError(f'未完成备份保留于 {root}，可能含敏感信息；没有开始清理。原因：{error}') from error
    return root


def cleanup(home=None):
    home = (home or Path.home()).resolve()
    if not sys.stdin.isatty():
        raise RuntimeError('清理需要真实终端，无法在非交互模式执行。')
    if claude_running():
        raise RuntimeError('检测到 Claude 正在运行，请先正常退出再重试。')
    print('将先备份 ~/.claude 和 ~/.claude.json（不含钥匙串）；软链接仅保存链接，备份可能含敏感数据。')
    saved = backup(home)
    print('已完成备份和文件哈希校验：', saved)
    targets = audit(home)
    if not targets:
        print('未发现可清理目标，已保留备份。')
        return
    print('以下缓存和日志将移入废纸篓，不会永久删除：')
    for target in targets:
        print(' -', target)
    if input('输入 CONFIRM 开始，其他输入取消：').strip() != 'CONFIRM':
        print('已取消移动，已校验备份保留在：', saved)
        return
    if claude_running():
        raise RuntimeError('Claude 已启动，备份保留，未开始清理。')
    trash = home / '.Trash'
    if trash.is_symlink() or not trash.is_dir():
        raise RuntimeError('废纸篓不存在或是软链接，已停止。')
    batch = trash / ('red-magic-' + datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
    batch.mkdir(mode=0o700)
    print('废纸篓批次（中断时部分文件可能已移动）：', batch)
    record = {'status': 'in_progress', 'items': [{'source': str(target), 'destination': str(batch / (str(i) + '-' + target.name)), 'state': 'pending'} for i, target in enumerate(targets)]}
    record_path = saved / 'cleanup-manifest.json'

    def save_record():
        tmp = saved / 'cleanup-manifest.tmp'
        tmp.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding='utf-8')
        tmp.chmod(0o600)
        os.replace(tmp, record_path)

    save_record()
    try:
        for i, target in enumerate(targets):
            if target not in audit(home):
                raise RuntimeError('目标已改变')
            shutil.move(str(target), record['items'][i]['destination'])
            record['items'][i]['state'] = 'moved'
            save_record()
    except (OSError, RuntimeError) as error:
        record['status'] = 'partial'
        save_record()
        raise RuntimeError('清理部分完成，请核对清单和废纸篓：' + str(record_path) + '；原因：' + str(error)) from error
    record['status'] = 'complete'
    save_record()
    print('已移入废纸篓：', batch)
    print('恢复对应清单：', record_path)


def _allowed_target(path, home):
    try:
        rel = path.relative_to(home)
    except ValueError:
        return False
    if '..' in rel.parts:
        return False
    if str(rel) in EXACT:
        return True
    return any(str(rel.parent) == str(Path(p).parent) and fnmatch.fnmatchcase(rel.name, Path(p).name) for p in PATTERNS)


def _open_directory(home, directory):
    relative = directory.relative_to(home)
    fd = os.open(str(home), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for component in relative.parts:
            if component in ('..', '.'):
                raise RuntimeError('目录路径不安全。')
            next_fd = os.open(component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = next_fd
        return fd
    except BaseException:
        os.close(fd)
        raise


def _rename_without_overwrite(home, source, destination):
    # Relative to directory file descriptors opened without following symlinks.
    src_fd = _open_directory(home, source.parent)
    try:
        dst_fd = _open_directory(home, destination.parent)
        try:
            libc = ctypes.CDLL(None, use_errno=True)
            if sys.platform == 'darwin':
                call, flag = libc.renameatx_np, 4  # RENAME_EXCL
            elif sys.platform.startswith('linux'):
                call, flag = libc.renameat2, 1  # RENAME_NOREPLACE
            else:
                raise RuntimeError('系统不支持安全的无覆盖恢复。')
            call.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
            call.restype = ctypes.c_int
            if call(src_fd, os.fsencode(source.name), dst_fd, os.fsencode(destination.name), flag) != 0:
                error = ctypes.get_errno()
                raise OSError(error, os.strerror(error))
        finally:
            os.close(dst_fd)
    finally:
        os.close(src_fd)


def restore(saved, home=None):
    home = (home or Path.home()).resolve()
    saved = Path(saved)
    backup_parent = home / 'ClaudeBackups'
    if saved.parent != backup_parent or not re.fullmatch(r'red-magic-\d{8}-\d{6}-\d{6}', saved.name):
        raise RuntimeError('备份位置不属于 Red Magic。')
    if not no_symlink_parents(saved, home) or not saved.is_dir():
        raise RuntimeError('备份位置不安全。')
    st = saved.stat()
    if st.st_uid != os.getuid() or st.st_mode & 0o077:
        raise RuntimeError('备份目录并非当前用户私有。')
    record_path = saved / 'cleanup-manifest.json'
    if record_path.is_symlink() or not record_path.is_file() or record_path.stat().st_uid != os.getuid() or record_path.stat().st_mode & 0o077:
        raise RuntimeError('恢复清单不存在或不安全。')
    record = json.loads(record_path.read_text(encoding='utf-8'))
    if not isinstance(record, dict) or not isinstance(record.get('items'), list):
        raise RuntimeError('恢复清单格式错误。')
    items = record['items']
    batch = None
    for i, item in enumerate(items):
        if not isinstance(item, dict) or item.get('state') not in {'pending', 'moved', 'restored', 'not_moved'}:
            raise RuntimeError('恢复清单状态不合法。')
        source, destination = Path(item.get('source', '')), Path(item.get('destination', ''))
        if not source.is_absolute() or not destination.is_absolute() or not _allowed_target(source, home):
            raise RuntimeError('恢复目标不在缓存及日志白名单中。')
        if destination.name != str(i) + '-' + source.name or destination.parent.parent != home / '.Trash' or not re.fullmatch(r'red-magic-\d{8}-\d{6}-\d{6}', destination.parent.name):
            raise RuntimeError('废纸篓路径不属于该清理批次。')
        if batch is not None and batch != destination.parent:
            raise RuntimeError('恢复清单包含多个批次。')
        batch = destination.parent
    if claude_running():
        raise RuntimeError('Claude 正在运行，请退出后恢复。')
    errors = []
    for item in items:
        if item['state'] in {'restored', 'not_moved'}:
            continue
        source, destination = Path(item['source']), Path(item['destination'])
        if item['state'] == 'pending' and not destination.exists() and not destination.is_symlink():
            if source.exists() and no_symlink_parents(source, home):
                item['state'] = 'not_moved'
            else:
                errors.append(str(source) + ': 原位置和废纸篓均无项目，需人工核对。')
            continue
        try:
            if not no_symlink_parents(destination, home) or destination.is_symlink():
                raise RuntimeError('废纸篓项目不存在或包含软链接路径。')
            _rename_without_overwrite(home, destination, source)
            item['state'] = 'restored'
        except (OSError, RuntimeError) as error:
            errors.append(str(source) + ': ' + str(error))
        tmp = saved / 'cleanup-manifest.tmp'
        tmp.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding='utf-8')
        tmp.chmod(0o600)
        os.replace(tmp, record_path)
    record['restore_status'] = 'partial' if errors else 'complete'
    tmp = saved / 'cleanup-manifest.tmp'
    tmp.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding='utf-8')
    tmp.chmod(0o600)
    os.replace(tmp, record_path)
    if errors:
        raise RuntimeError('部分项目未恢复，未覆盖现有文件：' + '; '.join(errors))
    print('恢复已处理，清单：', record_path)


def cleanup_menu():
    if sys.platform != 'darwin':
        print('此清理功能仅支持 macOS。')
        return
    print('\nClaude 主机清理（不处理 Cage 或其他账号目录）')
    targets = audit()
    print('可清理项目：')
    for target in targets:
        print(' -', target)
    if not targets:
        print('无。')
    print('1. 备份后进入 Red Magic 保守清理（只处理缓存和日志）')
    print('2. 启动已固定版本的上游原版工具（含登录、钥匙串、时区等风险选项）')
    print('3. 撤销本工具此前的清理（不会覆盖已有文件）')
    choice = input('输入选项；回车返回：').strip()
    if choice == '1':
        try:
            cleanup()
        except (OSError, RuntimeError, subprocess.SubprocessError) as error:
            print('停止：', error)
    elif choice == '2':
        if not sys.stdin.isatty():
            print('原版工具需要在真实终端执行。')
            return
        original = Path(__file__).with_name('claude_cleanup_upstream.py')
        try:
            data = original.read_bytes()
            blob = b'blob ' + str(len(data)).encode() + b'\0' + data
            if hashlib.sha1(blob).hexdigest() != UPSTREAM_BLOB_SHA1:
                raise RuntimeError('原版脚本完整性校验失败。')
            print('原版工具由你在终端交互；风险选项请自行选择。')
            result = subprocess.run([sys.executable, str(original)], check=False)
            print('原版工具退出码：', result.returncode)
        except (OSError, RuntimeError) as error:
            print('无法启动原版工具：', error)
    elif choice == '3':
        if not sys.stdin.isatty():
            print('恢复需要真实终端。')
            return
        parent = Path.home().resolve() / 'ClaudeBackups'
        if parent.is_symlink() or not parent.is_dir():
            print('未发现可用备份。')
            return
        backups = [p for p in sorted(parent.iterdir(), reverse=True) if re.fullmatch(r'red-magic-\d{8}-\d{6}-\d{6}', p.name) and not p.is_symlink() and (p / 'cleanup-manifest.json').is_file()]
        if not backups:
            print('未发现本工具的清理记录。')
            return
        for i, path in enumerate(backups, 1):
            print(str(i) + '.', path.name)
        selection = input('输入批次序号；回车取消：').strip()
        if not selection.isdigit() or not 1 <= int(selection) <= len(backups):
            print('已取消。')
            return
        print('只恢复记录中的缓存和日志，遇到现有文件会跳过并报告。')
        if input('输入 RESTORE 确认；其他输入取消：').strip() != 'RESTORE':
            print('已取消。')
            return
        try:
            restore(backups[int(selection) - 1])
        except (OSError, RuntimeError, ValueError, json.JSONDecodeError) as error:
            print('恢复停止：', error)

if __name__ == '__main__':
    cleanup_menu()
