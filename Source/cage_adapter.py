"""Cage 官方 Agent CLI 适配；未验证能力时拒绝写操作。"""
from mac_paths import ask_path, publish_project_file
import json
import os
import platform
import re
import pathlib
import plistlib
import subprocess
import hashlib
import webbrowser

OFFICIAL_INSTALL = 'https://claude-cage.com/docs/installation/'
MAX_CONFIG = 8 * 1024 * 1024


def windows_install_candidates():
    paths = []
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Microsoft\Windows\CurrentVersion\Uninstall\ClaudeCage') as key:
            value, kind = winreg.QueryValueEx(key, 'InstallLocation')
        if kind in (winreg.REG_SZ, winreg.REG_EXPAND_SZ):
            paths.append(pathlib.Path(os.path.expandvars(value)))
    except (ImportError, OSError, ValueError):
        pass
    local = os.environ.get('LOCALAPPDATA')
    if local:
        paths.append(pathlib.Path(local)/'Programs'/'Cage')
    paths.append(pathlib.Path('D:/Cage'))
    return paths


def locate_app(home=None):
    if platform.system() == 'Windows':
        for directory in windows_install_candidates():
            app = directory/'Cage.exe'
            if app.is_file(): return app
        return None
    home = pathlib.Path(home or pathlib.Path.home())
    for app in (pathlib.Path('/Applications/Cage.app'), home/'Applications/Cage.app'):
        if app.is_dir(): return app
    return None


def locate_cli(home=None):
    if platform.system() == 'Windows':
        for directory in windows_install_candidates():
            cli = directory/'resources'/'cage.exe'
            if cli.is_file() and (directory/'Cage.exe').is_file(): return cli
        return None
    app = locate_app(home)
    if not app: return None
    cli = app/'Contents/Resources/cage'
    return cli if cli.is_file() and os.access(str(cli), os.X_OK) else None


def run_json(cli, args, body=None, timeout=15):
    data = None if body is None else json.dumps(body, ensure_ascii=False)
    stdin_args = {'stdin': subprocess.DEVNULL} if data is None else {'input': data}
    proc = subprocess.run([str(cli), 'agent'] + list(args), text=True, encoding='utf-8',
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, **stdin_args)
    try:
        result = json.loads(proc.stdout)
    except (ValueError, TypeError):
        raise RuntimeError('Cage 未返回有效的 JSON；版本可能不支持 Agent 接口。')
    if not isinstance(result, dict):
        raise RuntimeError('Cage 返回格式不受支持。')
    if proc.returncode != 0 or result.get('status') == 'error':
        code = result.get('error', {})
        code = code.get('code', 'unknown') if isinstance(code, dict) else 'unknown'
        raise RuntimeError('Cage 请求未完成（%s，退出码 %s）。请在 Cage 查看状态。' % (code, proc.returncode))
    return result


def _contains_capability(value, name):
    # Fail closed for unrecognized schemas; do not match strings in descriptions.
    if not isinstance(value, dict): return False
    ops = value.get('operations')
    if isinstance(ops, dict): return name in ops and isinstance(ops[name], dict)
    if isinstance(ops, list):
        return any(isinstance(op, dict) and op.get('name') == name and isinstance(op.get('input_schema'), dict) for op in ops)
    return False


def call(cli, action, body=None, timeout=15):
    capabilities = run_json(cli, ['capabilities'])
    if not _contains_capability(capabilities.get('data', {}), action):
        raise RuntimeError('当前 Cage 版本未声明 %s；请使用 Cage 原生界面。' % action)
    args = ['call', action]
    if body is not None:
        args += ['--input', '-']
    return run_json(cli, args, body, timeout)


def open_app(cli=None):
    if platform.system() == 'Windows':
        app = cli.parent.parent/'Cage.exe' if cli else locate_app()
        if not app or app.name.lower() != 'cage.exe' or not app.is_file():
            raise RuntimeError('未找到 Cage 工作台程序。')
        subprocess.Popen([str(app)], shell=False, close_fds=True)
        return
    app = cli.parent.parent.parent if cli else locate_app()
    if not app or app.name != 'Cage.app' or not app.is_dir():
        raise RuntimeError('未确认 Cage 应用路径。')
    subprocess.run(['/usr/bin/open', str(app)], check=True)


def windows_signature_status(path):
    system_root = os.environ.get('SystemRoot')
    if not system_root: raise RuntimeError('无法定位 Windows PowerShell 验签工具。')
    powershell = pathlib.Path(system_root)/'System32'/'WindowsPowerShell'/'v1.0'/'powershell.exe'
    if not powershell.is_file(): raise RuntimeError('无法定位 Windows PowerShell 验签工具。')
    env = os.environ.copy()
    env['RED_MAGIC_INSTALLER_TO_VERIFY'] = str(path)
    command = "$s=Get-AuthenticodeSignature -LiteralPath $env:RED_MAGIC_INSTALLER_TO_VERIFY; if ($s.Status -eq 'Valid') {exit 0} elseif ($s.Status -eq 'NotSigned') {exit 2} else {exit 1}"
    result = subprocess.run([str(powershell), '-NoProfile', '-NonInteractive', '-Command', command], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
    return {0: 'Valid', 2: 'NotSigned'}.get(result.returncode, 'InvalidOrUnknown')


def open_windows_setup(path, verified_digest=None, official_verified=False):
    p = pathlib.Path(path).expanduser()
    if not p.is_absolute() or not p.is_file() or not re.fullmatch(r'Cage-[0-9]+\.[0-9]+\.[0-9]+-windows-amd64-setup\.exe', p.name):
        raise ValueError('请选择官方 Windows x64 Cage 安装程序。')
    h = hashlib.sha256()
    with p.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''): h.update(block)
    actual = h.hexdigest()
    print('SHA256:', actual)
    if verified_digest is not None and actual != verified_digest:
        raise ValueError('安装程序自下载校验后发生变化；未执行。')
    if verified_digest is None and input('已与官方 Release 完整核对 SHA256？[y/N] ').strip().lower() != 'y': return
    status = windows_signature_status(p)
    if status == 'NotSigned':
        if not (official_verified and verified_digest is not None):
            raise RuntimeError('安装包未签名；手动选择的文件请改用菜单 1 下载并核对官方摘要。')
        print('此官方摘要匹配的安装包未签名，发布者身份无法通过 Authenticode 验证。')
        if input('仍要使用 Windows 正常打开未签名安装包？[y/N] ').strip().lower() != 'y':
            print('已取消打开安装包。')
            return
    elif status != 'Valid':
        raise RuntimeError('安装程序签名无效或状态未知；未运行。')
    else:
        print('安装程序 Authenticode 签名状态为 Valid。')
    print('Windows 可能要求系统授权，请在系统界面完成安装。')
    os.startfile(str(p))
    print('安装向导已打开。完成后重新运行环境检查；这不表示安装已完成。')


def cage_app_candidates(home=None):
    home = pathlib.Path(home or pathlib.Path.home())
    return [pathlib.Path('/Applications/Cage.app'), home/'Applications/Cage.app']


def app_baseline(candidates=None):
    results = {}
    for app in candidates or cage_app_candidates():
        if not app.is_dir(): continue
        try:
            with (app/'Contents/Info.plist').open('rb') as f:
                version = plistlib.load(f).get('CFBundleShortVersionString')
            results[str(app)] = version if isinstance(version, str) else None
        except (OSError, ValueError, plistlib.InvalidFileException):
            results[str(app)] = None
    return results


def official_filename_version(path):
    match = re.fullmatch(r'Cage-([0-9]+\.[0-9]+\.[0-9]+)-macos-arm64\.dmg', pathlib.Path(path).name)
    return match.group(1) if match else None


def verify_installed_apps(expected_version=None, baseline=None, candidates=None):
    before = baseline if baseline is not None else {}
    current = app_baseline(candidates)
    if not current:
        print('标准目录未找到 Cage.app；安装结果未知。')
        return 'unknown'
    matched = False
    for app, version in current.items():
        checks = (['/usr/bin/codesign', '--verify', '--deep', '--strict', app],
                  ['/usr/sbin/spctl', '--assess', '--type', 'execute', app])
        valid = all(subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE).returncode == 0 for cmd in checks)
        if not valid:
            print('Cage 应用未通过签名或 Gatekeeper 检查：', app)
            continue
        if not version:
            print('已签名 Cage 应用版本不可读取：', app)
        elif expected_version is None:
            print('已签名 Cage 应用版本 %s，预期版本未知：%s' % (version, app))
        elif version == expected_version:
            matched = True
            prior = before.get(app)
            print('已验证 Cage 版本 %s：%s%s' % (version, app, '（此前已是该版本）' if prior == version else ''))
        else:
            print('发现其他版本 %s，期望 %s：%s' % (version, expected_version, app))
    if matched:
        first = locate_app()
        if first and str(first) in current and current[str(first)] != expected_version:
            print('注意：默认启动位置不是匹配版本；请打开上面列出的正确路径。')
        return 'matched'
    print('未找到通过签名检查且版本匹配的 Cage；安装结果未知。')
    return 'unknown'


def open_dmg(path, verified_digest=None, expected_version=None):
    p = pathlib.Path(path).expanduser()
    if not p.is_absolute() or not p.is_file() or p.suffix.lower() != '.dmg':
        raise ValueError('请输入已下载的官方 DMG 绝对路径。')
    inferred = official_filename_version(p)
    if expected_version is None and inferred:
        expected_version = inferred
        print('从文件名推测预期版本 %s；文件名不能证明来源。' % inferred)
    before = app_baseline()
    print('校验 SHA256：请与该版本 GitHub Release 的 SHA256SUMS 对照。')
    h = hashlib.sha256()
    with p.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''): h.update(block)
    actual_digest = h.hexdigest()
    print('SHA256:', actual_digest)
    if verified_digest is not None and actual_digest != verified_digest:
        raise ValueError('安装包自下载校验后发生变化；未打开。')
    if verified_digest is None and input('已核对官方 SHA256 完全一致？[y/N] ').strip().lower() != 'y': return
    subprocess.run(['/usr/bin/open', str(p)], check=True)
    print('请将 Cage 拖入应用程序；安装后本向导将检查应用签名、Gatekeeper 和版本。')
    input('安装完成后按回车：')
    return verify_installed_apps(expected_version, before)


def export_network_tool(project):
    destdir = pathlib.Path(project).expanduser()
    if not destdir.is_absolute() or not destdir.is_dir():
        raise ValueError('请输入已共享项目的绝对路径。')
    src = pathlib.Path(__file__).with_name('guest_network.py')
    content = src.read_bytes()
    suffix = hashlib.sha256(content).hexdigest()[:12]
    dest = publish_project_file(destdir, f'red-magic-guest-network-check-{suffix}.py', content)
    print('本次验收脚本：', dest)
    print('在 Cage 内打开此项目的终端，运行：python3 ./' + dest.name)
    return dest


def open_project(cli, project):
    project = pathlib.Path(project).expanduser()
    if not project.is_absolute() or not project.is_dir():
        raise ValueError('请提供存在的项目目录绝对路径。')
    return call(cli, 'project.open', {'workspace': str(project.resolve()), 'add': True, 'activate': True})


def import_proxy(cli, name, filename):
    p = pathlib.Path(filename).expanduser()
    if not p.is_absolute() or not p.is_file() or p.stat().st_size > MAX_CONFIG:
        raise ValueError('请输入不超过 8 MiB 的代理配置文件绝对路径。')
    if not name or len(name.encode('utf-8')) > 100:
        raise ValueError('来源名称须为 1 至 100 字节。')
    content = p.read_text(encoding='utf-8')
    return call(cli, 'proxy.import', {'name': name, 'content': content}, timeout=30)


def finish_job(cli, result):
    if result.get('status') == 'accepted':
        job = result.get('data', {}).get('id')
        if not isinstance(job, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', job):
            raise RuntimeError('Cage 已受理请求，未返回可查询的任务编号。请在 Cage 确认结果。')
        print('正在等待 Cage 任务', job, flush=True)
        try:
            result = run_json(cli, ['job', job, '--wait', '5m'], timeout=315)
        except (RuntimeError, subprocess.TimeoutExpired) as error:
            raise RuntimeError('等待已结束。请在 Cage 核对任务 ' + job + '，避免重复提交。') from error
    if result.get('status') != 'completed':
        raise RuntimeError('Cage 尚未确认任务完成，请在工作台核对。')
    print('Cage 已确认此操作完成。')
    return result

def network_check(cli):
    state = call(cli, 'status').get('data', {})
    if state.get('network_paused') is not False:
        print('网络已暂停或此版本无法确认暂停状态。请在 Cage 原生网络面板核对后再运行。')
        return
    finish_job(cli, call(cli, 'network.check', timeout=30))
    state = call(cli, 'status').get('data', {})
    for key,label in [('ready','环境就绪'),('vm_running','客机运行'),('network_open','客机外网放行'),('network_paused','手动暂停')]:
        print(label, {True:'是',False:'否'}.get(state.get(key),'未知') if isinstance(state.get(key),bool) else '未知')

def cage_menu(section):
    cli = locate_cli()
    if section == 'install':
        print('Cage CLI：', str(cli) if cli else '未在常见路径找到，可能安装在其他位置。')
        is_windows = platform.system() == 'Windows'
        if is_windows: print('Windows x64 需要硬件虚拟化、Windows 虚拟机监控程序平台与 WebView2；按 Cage 安装向导处理。')
        installer_name = 'Windows 安装程序' if is_windows else 'DMG'
        print('1 自动下载官方稳定版并校验\n2 打开已下载的官方 %s\n3 授权共享项目\n4 官方安装说明\n其他 返回' % installer_name)
        choice = input('请选择：').strip()
        if choice == '1':
            try:
                import cage_download
                asset = cage_download.get_latest()
                print('官方版本：%s，大小：%.1f MiB' % (asset['tag'], asset['size']/1024/1024))
                if input('下载并核验此安装包？[y/N] ').strip().lower() == 'y':
                    dmg = cage_download.download(asset)
                    print('SHA256 校验通过，打开系统安装界面。')
                    try:
                        if is_windows: open_windows_setup(dmg, verified_digest=asset['sha256'], official_verified=True)
                        else: open_dmg(dmg, verified_digest=asset['sha256'], expected_version=asset['tag'][1:])
                    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
                        print('安装或验证未完成：%s；已校验的安装包保留于 %s。' % (exc, dmg))
            except Exception:
                print('自动下载未完成；可检查网络或选择已有官方安装包手动核对。')
        elif choice == '2':
            try:
                selected = ask_path('官方 ' + installer_name + ' 路径')
                if is_windows: open_windows_setup(selected)
                else: open_dmg(selected)
            except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc: print('安装未完成：', exc)
        elif choice == '3': cage_menu('work')
        elif choice == '4': webbrowser.open(OFFICIAL_INSTALL)
        return
    if not cli:
        print('未找到可执行的 Cage CLI；相关操作需使用原生界面。')
        if section == 'work' and locate_app() and input('打开已有 Cage？[y/N] ').strip().lower() == 'y': open_app()
        elif section == 'network':
            print('1 导出 Cage 内网络验收脚本\n4 Net.Coffee 账号分流规则\n0 返回')
            choice = input('请选择：').strip().lower()
            if choice == '4':
                from network_rules import rules_menu
                rules_menu()
                return
            if choice not in ('1', 'y'):
                return
            try:
                path = ask_path('存放检查工具的共享项目','folder')
                if input('确认向此项目新增验收脚本？[y/N] ').strip().lower() == 'y': export_network_tool(path)
            except (ValueError, OSError) as exc: print('导出未完成：', exc)
        return
    try:
        if section == 'work':
            print('1 打开 Cage 工作台\n2 授权并打开指定项目\n其他 返回')
            choice = input('请选择：').strip()
            if choice == '1': open_app(cli)
            elif choice == '2':
                path = ask_path('授权 Cage 读写的项目目录','folder')
                if input('确认共享此项目？[y/N] ').strip().lower() == 'y': finish_job(cli, open_project(cli, path))
        elif section == 'network':
            print('1 导入指定本地代理配置\n2 Cage 网络检查\n3 断连验收说明\n4 Net.Coffee 账号分流规则\n其他 返回')
            choice = input('请选择：').strip()
            if choice == '4':
                from network_rules import rules_menu
                rules_menu()
            elif choice == '1':
                name = input('导入来源名称：').strip()
                path = ask_path('网络配置文件')
                if input('确认导入此文件到 Cage？[y/N] ').strip().lower() == 'y': finish_job(cli, import_proxy(cli, name, path))
            elif choice == '2':
                print('此操作会触发 Cage 网络检查。若网络已被手动暂停，请保持暂停，改用 Cage 查看状态。')
                if input('确认当前没有手动暂停并运行检查？[y/N] ').strip().lower() == 'y':
                    network_check(cli)
            elif choice == '3':
                path = ask_path('存放检查工具的共享项目','folder')
                if input('确认向此项目新增验收脚本？[y/N] ').strip().lower() == 'y': export_network_tool(path)
    except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired) as exc:
        print('操作未完成：%s' % exc)
        print('可改用 Cage 原生界面查看错误，不要删除已有环境数据。')
