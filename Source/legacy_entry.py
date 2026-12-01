"""Launch an exact 4.26.2 source kit supplied by its owner."""
import hashlib
import io
from pathlib import Path, PurePosixPath
import stat
import subprocess
import tempfile
import zipfile
from mac_paths import ask_path

ZIP_SHA = '15ab5791fecae0e36eedd1833de1c51ca12013edc5afd2e94687ecd04e2af76d'
RUN_SHA = '4e73516161dadb2bf789750dde4ccada0d21f41dfa45133c286a5bc33e291d8b'

def read_verified(path):
    path = Path(path).expanduser()
    if not path.is_file() or path.stat().st_size > 64 * 1024**2:
        raise ValueError('请选择 4.26.2 的原始 ZIP 或 .run 包。')
    data=path.read_bytes()
    digest=hashlib.sha256(data).hexdigest()
    if digest not in (ZIP_SHA, RUN_SHA):
        raise ValueError('所选文件与 4.26.2 发布清单不符。')
    return data,digest

def extract_kit(data,root):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for entry in z.infolist():
            rel=PurePosixPath(entry.filename); mode=entry.external_attr>>16
            if rel.is_absolute() or '..' in rel.parts or stat.S_ISLNK(mode):
                raise ValueError('存档路径或链接不在支持范围内。')
            dst=root.joinpath(*rel.parts)
            if entry.is_dir():
                dst.mkdir(parents=True,exist_ok=True)
                continue
            dst.parent.mkdir(parents=True,exist_ok=True)
            with dst.open('xb') as out:
                out.write(z.read(entry))
            dst.chmod(0o700 if mode & 0o111 else 0o600)
    matches=[p for p in root.rglob('Start.command') if p.is_file()]
    if not matches:
        raise ValueError('原包没有 Start.command 入口。')
    depth=min(len(p.parts) for p in matches)
    top=[p for p in matches if len(p.parts)==depth]
    if len(top)!=1:
        raise ValueError('无法唯一识别原包启动入口。')
    return top[0]

def legacy_menu():
    value=ask_path('选择 Red Magic 4.26.2 的原始 ZIP 或 .run（留空返回）')
    if not value:
        return
    data,digest=read_verified(value)
    print('4.26.2 摘要核验通过。将在所选目录下创建专用子目录，保留原版启动器运行所需的文件。')
    base=ask_path('存放 4.26.2 工具包的已有目录（留空取消）','folder')
    if not base:
        return
    base=Path(base).expanduser()
    if not base.is_absolute() or not base.is_dir():
        raise ValueError('请选择现有目录。')
    if input('准备并启动此工具包？[y/N] ').strip().lower()!='y':
        return
    root=Path(tempfile.mkdtemp(dir=base,prefix='Red-Magic-4.26.2-'))
    print('已建立专用目录：',root)
    if digest==ZIP_SHA:
        exe=extract_kit(data,root)
    else:
        exe=root/'Red-Magic-Setup.run'
        exe.write_bytes(data)
        exe.chmod(0o700)
    subprocess.run(['/bin/bash',str(exe)],cwd=exe.parent,check=True)
