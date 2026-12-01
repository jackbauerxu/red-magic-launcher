#!/bin/bash
set -u
cd "$(/usr/bin/dirname "$0")" || exit 1
toolsdir="$PWD"
if [[ -d "$PWD/Red Magic Launcher.app" ]]; then
    toolsdir="$PWD/Red Magic Launcher.app/Contents/Resources/tools"
elif [[ ! -f "$toolsdir/red_magic.py" && -d "/Applications/Red Magic Launcher.app" ]]; then
    toolsdir="/Applications/Red Magic Launcher.app/Contents/Resources/tools"
fi
if [[ ! -f "$toolsdir/red_magic.py" ]]; then
    echo '缺少启动器文件。请从完整 ZIP 重新解压，或直接打开移入应用程序的 Red Magic Launcher.app。' >&2
    exit 66
fi

find_runtime() {
    local p
    local bundled=""
    if [[ -f "$toolsdir/runtime_setup.sh" ]]; then
        bundled=$(/bin/bash "$toolsdir/runtime_setup.sh" --path) || bundled=""
    fi
    for p in "$bundled" "$(command -v python3.12)" "$(command -v python3.11)" "$(command -v python3)" "$HOME/.local/bin/python3.12" /opt/homebrew/bin/python3 /usr/local/bin/python3 /Library/Frameworks/Python.framework/Versions/Current/bin/python3 /usr/bin/python3; do
        [[ -x "$p" && -f "$p" ]] || continue
        if [[ "$p" == /usr/bin/python3 ]] && ! /usr/bin/xcode-select -p >/dev/null 2>&1; then continue; fi
        if "$p" -IBS -c 'import sys, ssl, ctypes, plistlib, zipfile; sys.exit(sys.version_info < (3,9))' </dev/null >/dev/null 2>&1; then
            printf '%s\n' "$p"; return 0
        fi
    done
    return 1
}

if ! interpreter=$(find_runtime); then
    echo '此向导需要可用的 Python 3.9 或更高版本。' >&2
    if [[ -t 0 && -f "$toolsdir/runtime_setup.sh" ]]; then
        read -r -p '下载约 26 MiB 并为当前用户安装 Red Magic 专用 Python？[y/N] ' answer || exit 69
        if [[ "$answer" == y || "$answer" == Y ]]; then
            /bin/bash "$toolsdir/runtime_setup.sh" --install >/dev/null || exit 69
            interpreter=$(find_runtime) || exit 69
        else
            exit 69
        fi
    else
        exit 69
    fi
fi
# Isolated mode ignores user site packages and Python startup configuration.
"$interpreter" -IBS -c 'import os,runpy,sys; entry=os.path.abspath(sys.argv.pop(1)); sys.argv[0]=entry; sys.path.insert(0,os.path.dirname(entry)); runpy.run_path(entry,run_name="__main__")' "$toolsdir/red_magic.py" "$@"
status=$?
if [[ -t 0 && $# -gt 0 ]]; then read -r -p '按回车关闭此向导。' unused; fi
exit "$status"
