"""Windows host cleanup of selected transient files; never moves account state."""
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import uuid

SESSION_RE = re.compile(r'\.red-magic-cleanup-[0-9a-f]{32}\Z')
STATS = Path('.claude/stats-cache.json')


def _safe(path):
    """Reject symlinks and Windows junctions/reparse points at every existing component."""
    path = Path(path).absolute()
    for p in (path, *path.parents):
        try:
            info = p.lstat()
        except FileNotFoundError:
            continue
        attrs = getattr(info, 'st_file_attributes', 0)
        if stat.S_ISLNK(info.st_mode) or attrs & getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0x400):
            return False
    return True


def _allowed(rel):
    if rel == STATS:
        return True
    return rel.parent == Path('.claude/debug') and rel.suffix.lower() in ('.txt', '.log') and rel.name not in ('', '.', '..')


def _regular(path):
    info = path.lstat()
    return stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and _safe(path)


def audit(home=None):
    home = Path(home or Path.home()).absolute()
    if not _safe(home):
        raise RuntimeError('用户目录包含符号链接或重解析点。')
    found = []
    exact = home / STATS
    if exact.exists() and _regular(exact):
        found.append(exact)
    debug = home / '.claude' / 'debug'
    if debug.exists():
        if not _safe(debug) or not debug.is_dir():
            raise RuntimeError('debug 目录不安全。')
        for path in debug.iterdir():
            if _allowed(path.relative_to(home)) and path.exists() and _regular(path):
                found.append(path)
    return sorted(found, key=str)


def _create_private(path):
    if os.name != 'nt':
        path.mkdir(mode=0o700)
        return
    # A protected DACL restricts access to the owner and Local System, with inheritance.
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    advapi = ctypes.WinDLL('advapi32', use_last_error=True)
    advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p]
    advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW.restype = ctypes.c_int
    sd = ctypes.c_void_p()
    if not advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW('D:P(A;OICI;FA;;;OW)(A;OICI;FA;;;SY)', 1, ctypes.byref(sd), None):
        raise ctypes.WinError(ctypes.get_last_error())
    class SecurityAttributes(ctypes.Structure):
        _fields_ = [('length', ctypes.c_ulong), ('descriptor', ctypes.c_void_p), ('inherit', ctypes.c_int)]
    attrs = SecurityAttributes(ctypes.sizeof(SecurityAttributes), sd, 0)
    kernel.CreateDirectoryW.argtypes = [ctypes.c_wchar_p, ctypes.POINTER(SecurityAttributes)]
    kernel.CreateDirectoryW.restype = ctypes.c_int
    try:
        if not kernel.CreateDirectoryW(str(path), ctypes.byref(attrs)):
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        kernel.LocalFree.argtypes = [ctypes.c_void_p]
        kernel.LocalFree(sd)
    _verify_private(path)


def _verify_private(path):
    if os.name != 'nt':
        st = path.stat()
        if st.st_uid != os.getuid() or st.st_mode & 0o077:
            raise RuntimeError('清理批次不是当前用户私有。')
        return
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    advapi = ctypes.WinDLL('advapi32', use_last_error=True)
    advapi.GetFileSecurityW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint, ctypes.POINTER(ctypes.c_uint)]
    advapi.GetFileSecurityW.restype = ctypes.c_int
    advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p]
    advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW.restype = ctypes.c_int
    advapi.ConvertSecurityDescriptorToStringSecurityDescriptorW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p]
    advapi.ConvertSecurityDescriptorToStringSecurityDescriptorW.restype = ctypes.c_int
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    size = ctypes.c_uint()
    advapi.GetFileSecurityW(str(path), 4, None, 0, ctypes.byref(size))
    if not size.value:
        raise ctypes.WinError(ctypes.get_last_error())
    actual = ctypes.create_string_buffer(size.value)
    if not advapi.GetFileSecurityW(str(path), 4, actual, size, ctypes.byref(size)):
        raise ctypes.WinError(ctypes.get_last_error())
    expected = ctypes.c_void_p()
    if not advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW('D:P(A;OICI;FA;;;OW)(A;OICI;FA;;;SY)', 1, ctypes.byref(expected), None):
        raise ctypes.WinError(ctypes.get_last_error())
    def as_text(descriptor):
        text = ctypes.c_void_p()
        if not advapi.ConvertSecurityDescriptorToStringSecurityDescriptorW(descriptor, 1, 4, ctypes.byref(text), None):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            return ctypes.wstring_at(text.value)
        finally:
            kernel.LocalFree(text)
    try:
        if as_text(actual) != as_text(expected):
            raise RuntimeError('清理备份目录权限不符合私有要求。')
    finally:
        kernel.LocalFree(expected)


def _open_read(path):
    if os.name != 'nt':
        return os.open(str(path), os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
    import msvcrt
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_void_p]
    kernel.CreateFileW.restype = ctypes.c_void_p
    handle = kernel.CreateFileW(str(path), 0x80000000, 7, None, 3, 0x00200000, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    class AttributeTag(ctypes.Structure):
        _fields_ = [('attributes', ctypes.c_ulong), ('tag', ctypes.c_ulong)]
    tag = AttributeTag()
    kernel.GetFileInformationByHandleEx.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_ulong]
    kernel.GetFileInformationByHandleEx.restype = ctypes.c_int
    try:
        if not kernel.GetFileInformationByHandleEx(handle, 9, ctypes.byref(tag), ctypes.sizeof(tag)):
            raise ctypes.WinError(ctypes.get_last_error())
        if tag.attributes & 0x400:
            raise RuntimeError('拒绝读取重解析点。')
        return msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except BaseException:
        kernel.CloseHandle.argtypes = [ctypes.c_void_p]
        kernel.CloseHandle(handle)
        raise


def _digest(path):
    if not _regular(path):
        raise RuntimeError('文件不安全或含重解析点：' + str(path))
    before = path.lstat()
    fd = _open_read(path)
    try:
        info = os.fstat(fd)
        if (before.st_dev, before.st_ino) != (info.st_dev, info.st_ino):
            raise RuntimeError('文件在检查时发生变化。')
        h = hashlib.sha256()
        with os.fdopen(fd, 'rb', closefd=False) as f:
            for block in iter(lambda: f.read(1024 * 1024), b''):
                h.update(block)
        after = path.lstat()
        if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns) or not _safe(path):
            raise RuntimeError('文件在读取期间发生变化。')
        return h.hexdigest()
    finally:
        os.close(fd)


def _save(session, doc):
    tmp = session/'manifest.tmp'
    if tmp.exists() or tmp.is_symlink():
        raise RuntimeError('记录临时文件已存在。')
    with tmp.open('x', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, session/'manifest.json')


def _load(session, home):
    session = Path(session).absolute()
    home = Path(home).absolute()
    if session.parent != home or not SESSION_RE.fullmatch(session.name) or not _safe(session) or not session.is_dir():
        raise RuntimeError('清理批次位置不安全。')
    _verify_private(session)
    record = session/'manifest.json'
    if not _regular(record):
        raise RuntimeError('清理记录不安全。')
    doc = json.loads(record.read_text(encoding='utf-8'))
    if not isinstance(doc, dict) or not isinstance(doc.get('items'), list):
        raise RuntimeError('清理记录格式错误。')
    seen = set()
    for item in doc['items']:
        if not isinstance(item, dict) or not isinstance(item.get('relative'), str):
            raise RuntimeError('清理记录格式错误。')
        rel = Path(item['relative'])
        if rel.is_absolute() or '..' in rel.parts or not _allowed(rel) or str(rel) in seen or not re.fullmatch('[0-9a-f]{64}', item.get('sha256', '')) or item.get('state') not in ('prepared', 'quarantined', 'restored'):
            raise RuntimeError('清理记录包含不允许的路径或状态。')
        seen.add(str(rel))
    return doc


def prepare(home=None):
    home = Path(home or Path.home()).absolute()
    paths = audit(home)
    if not paths:
        raise RuntimeError('没有发现可处理文件。')
    estimated = sum(path.stat().st_size for path in paths)
    if shutil.disk_usage(home).free < estimated + max(1048576, estimated//20):
        raise RuntimeError('备份空间不足。')
    session = home / ('.red-magic-cleanup-' + uuid.uuid4().hex)
    _create_private(session)
    try:
        (session/'backup').mkdir()
        (session/'quarantine').mkdir()
        items = []
        for i, path in enumerate(paths):
            before = _digest(path)
            target = session/'backup'/str(i)
            # Copy through an already-open regular file and reject any post-copy change.
            fd = _open_read(path)
            with os.fdopen(fd, 'rb') as src, target.open('xb') as dst:
                shutil.copyfileobj(src, dst)
            if before != _digest(path) or before != _digest(target):
                raise RuntimeError('备份校验失败或源文件变化。')
            items.append({'relative': str(path.relative_to(home)), 'sha256': before, 'state': 'prepared'})
        _save(session, {'version': 1, 'items': items})
        return session
    except (OSError, RuntimeError) as error:
        raise RuntimeError('备份未完成，副本保留于 ' + str(session) + '，未开始清理：' + str(error)) from error


def _move_noreplace(src, dst):
    if not _safe(src) or not _safe(dst.parent) or dst.exists() or dst.is_symlink():
        raise RuntimeError('路径不安全或目标已经存在。')
    if os.name == 'nt':
        # Windows os.rename fails atomically if the target already exists.
        os.rename(src, dst)
    else:
        # Tests use same-volume regular files only; link is exclusive and never overwrites.
        os.link(src, dst, follow_symlinks=False)
        os.unlink(src)


def quarantine(session, home=None):
    home = Path(home or Path.home()).absolute()
    session = Path(session).absolute()
    doc = _load(session, home)
    for i, item in enumerate(doc['items']):
        if item['state'] != 'prepared':
            continue
        src = home/Path(item['relative'])
        dst = session/'quarantine'/str(i)
        try:
            if _digest(src) != item['sha256'] or _digest(session/'backup'/str(i)) != item['sha256']:
                raise RuntimeError('文件在备份后发生变化。')
            _move_noreplace(src, dst)
            item['state'] = 'quarantined'
            _save(session, doc)
        except (OSError, RuntimeError) as error:
            raise RuntimeError('清理可能部分完成，记录保留于 ' + str(session) + '：' + str(error)) from error


def restore(session, home=None):
    home = Path(home or Path.home()).absolute()
    session = Path(session).absolute()
    doc = _load(session, home)
    failures = []
    for i, item in enumerate(doc['items']):
        if item['state'] == 'restored':
            continue
        dst, src = home/Path(item['relative']), session/'quarantine'/str(i)
        if item['state'] == 'prepared' and not src.exists():
            continue
        try:
            if not src.exists() and dst.exists() and _digest(dst) == item['sha256']:
                # A prior rename may have succeeded before recording the state.
                item['state'] = 'restored'
                _save(session, doc)
                continue
            if _digest(src) != item['sha256']:
                raise RuntimeError('隔离文件校验失败。')
            _move_noreplace(src, dst)
            item['state'] = 'restored'
            _save(session, doc)
        except (OSError, RuntimeError) as error:
            failures.append(str(dst) + ': ' + str(error))
    if failures:
        raise RuntimeError('部分恢复未完成，未覆盖已有文件：' + '; '.join(failures))


def cleanup_menu():
    if os.name != 'nt':
        print('此清理向导只支持 Windows。')
        return
    if not sys.stdin.isatty():
        print('需要交互式终端。')
        return
    home = Path.home()
    print('1. 审计、备份和隔离临时文件   2. 撤销一次清理   回车返回')
    choice = input('选择：').strip()
    try:
        if choice == '1':
            paths = audit(home)
            if not paths:
                print('没有可处理的文件。')
                return
            print('候选文件：')
            for p in paths: print(' -', p)
            print('请先关闭 Claude。调试日志可能包含敏感内容，备份会保存这些日志的原始内容。')
            if input('输入 BACKUP 先创建私有备份；回车返回：').strip() != 'BACKUP': return
            session = prepare(home)
            print('已完成备份校验：', session)
            doc = _load(session, home)
            print('将隔离：')
            for item in doc['items']: print(' -', home/Path(item['relative']))
            if input('输入 CONFIRM 执行隔离；其他输入取消：').strip() != 'CONFIRM':
                print('已取消，备份保留。')
                return
            quarantine(session, home)
            print('已隔离，可以用本菜单撤销。')
        elif choice == '2':
            sessions = [p for p in home.iterdir() if SESSION_RE.fullmatch(p.name) and _safe(p) and p.is_dir()]
            for i,p in enumerate(sessions,1): print(i, p.name)
            raw = input('批次编号，回车取消：').strip()
            if not raw.isdigit() or not 1 <= int(raw) <= len(sessions): return
            if input('输入 RESTORE 恢复；其他输入取消：').strip() != 'RESTORE': return
            restore(sessions[int(raw)-1], home)
            print('已恢复，未覆盖任何现有文件。')
    except (OSError, ValueError, RuntimeError) as e:
        print('操作停止：', e)
