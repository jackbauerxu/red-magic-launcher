#!/usr/bin/env python3
"""本地规则和指定 Skills 备份。文本可能含秘密；不保证自动脱敏。"""
from mac_paths import ask_path, is_link_or_reparse, has_reparse_ancestor
import sys
import hashlib
import json
import os
import pathlib
import re
import secrets
import stat
import zipfile
import unicodedata

MAX_FILE=10*1024*1024
MAX_TOTAL=100*1024*1024
MAX_FILES=2000
BLOCKED=re.compile(r'(?i)(credential|secret|token|password|api[_-]?key|auth\.json|\.env(?:\.|$)|\.pem$|\.key$|\.p12$|\.pfx$|\.keystore$|keychain)')
SECRET_CONTENT=re.compile(rb'(?i)(?:sk-ant-|sk-proj-|sk-[A-Za-z0-9]{20,}|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|(?:password|api[_-]?key|access[_-]?token|secret)\s*[=:]\s*["\x27]?[A-Za-z0-9_./+\-=]{16,})')
NAME=re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$')

def safe_path(path):
    if not isinstance(path,str) or '\\' in path or '\x00' in path: return False
    parts=path.split('/')
    if any(not x or x in ('.','..') or x.startswith('.') or BLOCKED.search(x) or x[-1] in ' . ' or any(ord(c)<32 or c in '<>:"|?*' for c in x) or re.fullmatch(r'(?i)(con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³])(?:\..*)?', x) for x in parts): return False
    return path == 'CLAUDE.md' or (len(parts)>=3 and parts[0]=='skills' and NAME.fullmatch(parts[1]) is not None)

def read_regular(path):
    if is_link_or_reparse(path) or (sys.platform == 'win32' and has_reparse_ancestor(path)): raise ValueError('不允许符号链接或重解析点')
    fd=os.open(str(path),os.O_RDONLY|getattr(os,'O_NOFOLLOW',0)|getattr(os,'O_NONBLOCK',0)|getattr(os,'O_BINARY',0))
    try:
        st=os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size>MAX_FILE: raise ValueError('不是普通文件或文件过大：'+str(path))
        data=b''
        with os.fdopen(fd,'rb',closefd=False) as f: data=f.read(MAX_FILE+1)
        if len(data)>MAX_FILE: raise ValueError('文件过大：'+str(path))
        return data, bool(st.st_mode & 0o111)
    finally: os.close(fd)

def create_backup(source, dest, include_rules, skill_names):
    source=pathlib.Path(source); dest=pathlib.Path(dest)
    if is_link_or_reparse(source) or (sys.platform == 'win32' and has_reparse_ancestor(source)) or not source.is_dir(): raise ValueError('源目录不存在或为符号链接')
    if len(set(skill_names))!=len(skill_names): raise ValueError('重复的技能名称')
    items=[]; skipped=[]
    if include_rules and (source/'CLAUDE.md').exists(): items.append((source/'CLAUDE.md','CLAUDE.md'))
    for name in skill_names:
        if not NAME.fullmatch(name) or name in ('.','..'): raise ValueError('技能名称无效')
        skills=source/'skills'; folder=skills/name
        if is_link_or_reparse(skills) or is_link_or_reparse(folder) or not folder.is_dir(): raise ValueError('技能目录不存在或为符号链接：'+name)
        for root,dirs,files in os.walk(str(folder),followlinks=False):
            for dn in list(dirs):
                p=pathlib.Path(root)/dn; rel=p.relative_to(source).as_posix()
                if is_link_or_reparse(p) or dn.startswith('.') or BLOCKED.search(dn): dirs.remove(dn); skipped.append(rel)
            for fn in files:
                p=pathlib.Path(root)/fn; rel=p.relative_to(source).as_posix()
                if is_link_or_reparse(p) or not safe_path(rel): skipped.append(rel); continue
                items.append((p,rel))
    payload=[]; total=0
    for p,rel in items:
        if is_link_or_reparse(p): skipped.append(rel); continue
        data, executable=read_regular(p)
        if SECRET_CONTENT.search(data): raise ValueError('检测到疑似敏感内容，已停止导出，请检查：'+rel)
        total+=len(data)
        if len(payload)>=MAX_FILES or total>MAX_TOTAL: raise ValueError('文件数量或总大小超限')
        payload.append((rel,data,executable))
    if not payload: raise ValueError('没有可导出的文件')
    if not portable_names_valid([p for p,_,_ in payload]): raise ValueError('文件或目录大小写冲突，无法创建跨平台备份')
    manifest={'version':1,'files':[{'path':p,'size':len(b),'sha256':hashlib.sha256(b).hexdigest(),'executable':x} for p,b,x in payload]}
    fd=os.open(str(dest),os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,'O_BINARY',0),0o600)
    try:
        with os.fdopen(fd,'wb') as f, zipfile.ZipFile(f,'w',zipfile.ZIP_DEFLATED) as z:
            z.writestr('manifest.json',json.dumps(manifest,ensure_ascii=False,indent=2))
            for path,data,executable in payload: z.writestr(path,data)
    except BaseException:
        try: dest.unlink()
        except OSError: pass
        raise
    return {'path':str(dest),'files':len(payload),'skipped':skipped}

def limited_read(z, info):
    if info.file_size>MAX_FILE: raise ValueError('备份文件过大')
    with z.open(info) as stream: data=stream.read(MAX_FILE+1)
    if len(data)!=info.file_size or len(data)>MAX_FILE: raise ValueError('文件大小不匹配')
    return data

def portable_names_valid(names):
    # Windows/macOS can merge paths which are distinct on a case-sensitive host.
    seen={}
    for name in names:
        parts=name.split('/')
        for i in range(1,len(parts)+1):
            prefix='/'.join(parts[:i])
            key=unicodedata.normalize('NFC',prefix).casefold()
            previous=seen.get(key)
            if previous is not None and previous!=prefix: return False
            seen[key]=prefix
    return len(names)==len(set(names))

def inspect_backup(archive):
    with zipfile.ZipFile(str(archive)) as z:
        entries=z.infolist(); names=[e.filename for e in entries]
        if not names or len(entries)>MAX_FILES+1 or not portable_names_valid(names): raise ValueError('备份格式不正确')
        if 'manifest.json' not in names:
            files=[]; total=0
            for info in entries:
                p=info.filename; parts=p.split('/')
                if not safe_path(p) or not (p=='CLAUDE.md' or len(parts)==3 and parts[0]=='skills' and parts[2]=='SKILL.md') or stat.S_ISLNK(info.external_attr>>16):
                    raise ValueError('旧版备份含有白名单以外的文件')
                data=limited_read(z,info); total+=len(data)
                if total>MAX_TOTAL: raise ValueError('备份过大')
                files.append({'path':p,'size':len(data),'sha256':hashlib.sha256(data).hexdigest(),'executable':False})
            return {'version':1,'legacy':True,'files':files}
        if z.getinfo('manifest.json').file_size>1024*1024: raise ValueError('清单过大')
        manifest=json.loads(limited_read(z,z.getinfo('manifest.json')))
        if not isinstance(manifest,dict) or manifest.get('version')!=1 or not isinstance(manifest.get('files'),list): raise ValueError('不支持的备份格式')
        files=manifest['files']; seen=set(); total=0
        for entry in files:
            if not isinstance(entry,dict): raise ValueError('备份清单格式错误')
            path=entry.get('path'); size=entry.get('size'); digest=entry.get('sha256'); executable=entry.get('executable',False)
            if not safe_path(path) or path in seen or path not in names or not isinstance(size,int) or isinstance(size,bool) or size<0 or size>MAX_FILE or not isinstance(executable,bool): raise ValueError('非法备份路径或大小')
            info=z.getinfo(path)
            if stat.S_ISLNK(info.external_attr>>16) or info.file_size!=size: raise ValueError('不允许链接或文件大小不匹配')
            data=limited_read(z,info); total+=size
            if total>MAX_TOTAL or hashlib.sha256(data).hexdigest()!=digest: raise ValueError('备份校验失败')
            seen.add(path)
        if set(names)!=seen|{'manifest.json'}: raise ValueError('备份包含清单以外文件')
        manifest['legacy']=False
        return manifest

def conflicts_for(target, paths):
    target=pathlib.Path(target)
    if is_link_or_reparse(target) or (sys.platform == 'win32' and has_reparse_ancestor(target)): return list(paths)
    target=target.parent.resolve()/target.name
    conflicts=[]
    for rel in paths:
        if not safe_path(rel): raise ValueError('恢复路径无效')
        p=target.joinpath(*rel.split('/'))
        for entry in [p]+list(p.parents):
            if entry==target.parent: break
            if is_link_or_reparse(entry) or entry.exists() and (entry==p or not entry.is_dir()):
                conflicts.append(rel); break
    return conflicts

def restore_backup(archive, target, selected=None):
    manifest=inspect_backup(archive)
    allpaths=[i['path'] for i in manifest['files']]
    selected=allpaths if selected is None else list(selected)
    if not selected or len(selected)!=len(set(selected)) or any(x not in allpaths for x in selected): raise ValueError('恢复选择无效')
    target=pathlib.Path(target)
    if is_link_or_reparse(target) or (sys.platform == 'win32' and has_reparse_ancestor(target)): raise ValueError('目标目录含符号链接或重解析点')
    # Resolve system ancestors (for example macOS /var) before checking children.
    target=target.parent.resolve()/target.name
    for rel in selected:
        p=target.joinpath(*rel.split('/'))
        for parent in [p]+list(p.parents):
            if parent==target.parent: break
            if is_link_or_reparse(parent) or parent.exists() and (parent==p or not parent.is_dir()): raise FileExistsError('目标已存在或含链接：'+str(parent))
    created=[]; dirs=[]
    try:
        if not target.exists():
            target.mkdir(parents=True,exist_ok=False); dirs.append(target)
        with zipfile.ZipFile(str(archive)) as z:
            # Check again after opening and before any write to guard accidental archive replacement.
            before={e['path']:e for e in manifest['files']}
            for rel in selected:
                p=target.joinpath(*rel.split('/'))
                missing=[]; parent=p.parent
                while parent!=target and not parent.exists(): missing.append(parent); parent=parent.parent
                if is_link_or_reparse(parent): raise ValueError('目录变为链接')
                for directory in reversed(missing): directory.mkdir(); dirs.append(directory)
                for ancestor in [p.parent]+list(p.parent.parents):
                    if is_link_or_reparse(ancestor): raise ValueError('目录变为链接')
                    if ancestor==target: break
                data=limited_read(z,z.getinfo(rel))
                if len(data)!=before[rel]['size'] or hashlib.sha256(data).hexdigest()!=before[rel]['sha256']: raise ValueError('备份发生变化')
                fd=os.open(str(p),os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,'O_NOFOLLOW',0)|getattr(os,'O_BINARY',0),0o600)
                created.append(p)
                with os.fdopen(fd,'wb') as f: f.write(data)
                if before[rel].get('executable',False) and sys.platform != 'win32': os.chmod(str(p),0o700)
        return {'restored':len(created),'path':str(target)}
    except BaseException:
        for p in reversed(created):
            try: p.unlink()
            except OSError: pass
        for p in reversed(dirs):
            try: p.rmdir()
            except OSError: pass
        raise

def backup_menu():
    print('\n备份为未加密 ZIP；文件名过滤和疑似密钥检测不能保证脱敏。')
    print('凭据及疑似凭据文件、隐藏文件和符号链接会跳过。规则与 Skills 内容可能仍含秘密，请自行检查。')
    print('1. 导出  2. 校验和恢复预览  0. 返回')
    choice=input('选择：').strip()
    try:
        if choice=='1':
            source=pathlib.Path(ask_path('Claude 配置目录（回车使用 ~/.claude）','folder') or '~/.claude').expanduser()
            skills=source/'skills'
            names=sorted(p.name for p in skills.iterdir() if p.is_dir() and not is_link_or_reparse(p)) if skills.is_dir() and not is_link_or_reparse(skills) else []
            print('可选 Skills：'+(', '.join(names) or '无'))
            chosen=input('输入技能名称，逗号分隔；回车不选择：').strip()
            selected=[s.strip() for s in chosen.split(',') if s.strip()]
            if any(s not in names for s in selected): raise ValueError('存在未列出的技能')
            rules=input('包含 CLAUDE.md？(y/N)：').strip().lower()=='y'
            dest=pathlib.Path(ask_path('保存新的备份文件','new')).expanduser()
            if not dest.is_absolute(): raise ValueError('必须输入绝对路径')
            print('将导出规则：',rules,'Skills：',', '.join(selected) or '无')
            if input('确认已检查内容并导出？输入 YES：').strip()!='YES': print('已取消'); return
            result=create_backup(source,dest,rules,selected)
            print('已导出：',result['path'],'文件数：',result['files'])
            if result['skipped']: print('跳过的路径：',', '.join(result['skipped']))
        elif choice=='2':
            path=pathlib.Path(ask_path('选择备份 ZIP')).expanduser()
            data=inspect_backup(path)
            print('格式检查通过；旧版无历史哈希，无法证明内容未被修改。' if data.get('legacy') else '哈希校验通过。')
            print('文件：')
            for e in data['files']: print(' -',e['path'],e['size'],'字节')
            if input('是否恢复到目标目录？输入 YES 继续：').strip()!='YES': return
            entries=[e['path'] for e in data['files']]
            for index, entry in enumerate(entries, 1): print(' ',index, entry)
            raw=input('输入要恢复的文件序号（逗号分隔；回车表示全部）：').strip()
            if raw:
                try: indexes=[int(i.strip()) for i in raw.split(',')]
                except ValueError: raise ValueError('文件序号格式无效')
                if not indexes or len(indexes)!=len(set(indexes)) or any(i<1 or i>len(entries) for i in indexes): raise ValueError('文件序号无效')
                selected=[entries[i-1] for i in indexes]
            else: selected=entries
            target=pathlib.Path(ask_path('目标配置目录绝对路径','folder')).expanduser()
            if not target.is_absolute(): raise ValueError('必须输入绝对路径')
            conflicts=conflicts_for(target,selected)
            if conflicts:
                print('以下目标已存在或其父路径不可写入，绝不会覆盖：')
                for c in conflicts: print(' -',c)
                if input('跳过这些冲突文件，继续其余文件？输入 SKIP：').strip()!='SKIP': print('已取消'); return
                selected=[p for p in selected if p not in conflicts]
                if not selected: print('没有剩余文件需要恢复'); return
            print('将恢复以下文件到',target,'：')
            for entry in selected: print(' -',entry)
            if input('确认应用？输入 APPLY：').strip()!='APPLY': print('已取消'); return
            result=restore_backup(path,target,selected)
            print('恢复完成：',result['restored'],'个文件。')
        elif choice!='0': print('无效选择')
    except (OSError,ValueError,KeyError,zipfile.BadZipFile,json.JSONDecodeError) as exc:
        print('未完成：',exc,'；如写入中途失败，已尝试移除本次新建文件；请检查目标。')

if __name__=='__main__': backup_menu()
