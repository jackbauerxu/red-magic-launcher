"""Build a relocatable native Mac bundle using the Apple command line tools."""
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
SECTIONS = ('inspect', 'clean', 'install', 'network', 'accounts', 'work', 'backup')
MODULES = ('red_magic.py','mac_paths.py','cleanup_wizard.py','claude_cleanup_upstream.py',
           'CLAUDE_CLEANUP_LICENSE','cage_download.py','cage_adapter.py','accounts.py','guest_accounts.py',
           'guest_network.py','t3_gate.py','backup_wizard.py','legacy_entry.py','runtime_setup.sh',
           'network_rules.py','cage_account_route.py','ccmonitor.py','mihomo_import.rb','netcoffee-claude.yaml')
def build(dest):
    dest.mkdir(parents=True, exist_ok=False)
    app = dest/'Red Magic Launcher.app'
    contents=app/'Contents'
    macos=contents/'MacOS'
    resources=contents/'Resources'
    tools=resources/'tools'
    actions=resources/'actions'
    for d in (macos, tools, actions):
        d.mkdir(parents=True)
    with (contents/'Info.plist').open('wb') as f:
        plistlib.dump(dict(CFBundlePackageType='APPL',CFBundleName='Red Magic Launcher',
            CFBundleDisplayName='Red Magic 统一启动器',CFBundleIdentifier='local.redmagic.maclauncher',
            CFBundleVersion='5',CFBundleShortVersionString='1.0.4',CFBundleExecutable='RedMagicDesk',
            NSHighResolutionCapable=True,LSMinimumSystemVersion='13.0',
            NSHumanReadableCopyright='Red Magic'), f)
    subprocess.run(['xcrun','clang','-fobjc-arc','-framework','AppKit','-framework','QuartzCore',
        '-mmacosx-version-min=13.0','-arch','arm64',str(ROOT/'Desktop.m'),'-o',str(macos/'RedMagicDesk')],check=True)
    for name in (*MODULES,'Start.command'):
        shutil.copy2(ROOT/name,tools/name)
    for section in SECTIONS:
        script=actions/(section+'.command')
        script.write_text('#!/bin/bash\nexec "$(dirname "$0")/../tools/Start.command" '+section+'\n')
        script.chmod(0o755)
    shutil.copy2(ROOT/'Start.command',dest/'Start.command')
    shutil.copy2(ROOT/'README-zh.txt',dest/'README-zh.txt')
    shutil.copy2(ROOT/'netcoffee-claude.yaml',dest/'netcoffee-claude.yaml')
    # Rebuildable sources and tests are outside the signed app.
    source=dest/'Source'
    source.mkdir()
    for name in (*MODULES,'Start.command','README-zh.txt','build_macos.py','Desktop.m'):
        shutil.copy2(ROOT/name,source/name)
    for test in sorted(ROOT.glob('test_*.py')):
        if test.name != 'test_launcher.py' and not test.name.startswith('test_windows'):
            shutil.copy2(test,source/test.name)
    subprocess.run(['/usr/bin/codesign','--force','--sign','-',str(app)],check=True)
    subprocess.run(['/usr/bin/codesign','--verify','--strict','--deep',str(app)],check=True)
    subprocess.run([str(macos/'RedMagicDesk'),'--check-bundle'],check=True)
    return dest

if __name__=='__main__':
    if len(sys.argv)!=2: sys.exit('用法: python3 build_macos.py <新的输出目录>')
    build(Path(sys.argv[1]).resolve())
