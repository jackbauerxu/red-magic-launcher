#!/bin/bash
# Source metadata: https://api.github.com/repos/astral-sh/python-build-standalone/releases/assets/733710615
set -eu
umask 077

RELEASE='cpython-3.11.18+20261110-aarch64-apple-darwin'
ARCHIVE_URL='https://github.com/astral-sh/python-build-standalone/releases/download/20261110/cpython-3.11.18%2B20261110-aarch64-apple-darwin-install_only.tar.gz'
ARCHIVE_SHA='73f1ed14486aa278d331e95f7d6d452f5cfb69d90b418e26e62fd4846d53557d'
ARCHIVE_BYTES=27111938
APP_DIR="$HOME/Library/Application Support/Red Magic Launcher"
RUNTIME_DIR="$APP_DIR/runtime"
DEST="$RUNTIME_DIR/$RELEASE"

fail() { printf '%s\n' "$*" >&2; return 1; }

check_archive() {
    local archive="$1" size sum
    size=$(/usr/bin/stat -f '%z' "$archive") || return 1
    [[ "$size" = "$ARCHIVE_BYTES" ]] || { fail "Python 下载大小不符。"; return 1; }
    sum=$(/usr/bin/shasum -a 256 < "$archive") || return 1
    [[ "${sum%% *}" = "$ARCHIVE_SHA" ]] || { fail "Python 下载摘要不符。"; return 1; }
}

probe() {
    local prefix="$1" exe="$1/bin/python3.11"
    [[ -d "$prefix" && ! -L "$prefix" && -x "$exe" && -f "$prefix/lib/python3.11/LICENSE.txt" ]] || return 1
    "$exe" -IBS -c 'import hashlib, http.client, json, os, platform, shutil, ssl, subprocess, sys, urllib.request, zipfile
if not (platform.system() == "Darwin" and platform.machine() == "arm64" and sys.version_info[:3] == (3, 11, 18) and os.path.realpath(sys.prefix) == os.path.realpath(sys.argv[1])): raise SystemExit(1)' "$prefix" >/dev/null
}

installed() {
    [[ ! -L "$APP_DIR" && ! -L "$RUNTIME_DIR" && -f "$DEST/.red-magic-release" ]] || return 1
    [[ "$(<"$DEST/.red-magic-release")" = "$ARCHIVE_SHA" ]] || return 1
    probe "$DEST" || return 1
    printf '%s/bin/python3.11\n' "$DEST"
}

fetch_archive() {
    # The fixed SHA256 binds the bytes delivered after GitHub's HTTPS asset redirect.
    /usr/bin/curl -q --proto '=https' --proto-redir '=https' --location --fail --show-error \
        --connect-timeout 20 --max-time 300 --retry 2 --max-filesize "$ARCHIVE_BYTES" \
        --output "$1" "$ARCHIVE_URL" >&2
}

install_locked() (
    if installed; then exit 0; fi
    if [[ -e "$DEST" || -L "$DEST" ]]; then fail "私有运行时目录已存在且校验失败。请将此目录移出后重试：$DEST"; exit 1; fi
    local stage
    stage=$(/usr/bin/mktemp -d "$RUNTIME_DIR/.install-XXXXXXXX") || exit 1
    trap '/bin/rm -rf "$stage"' EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM
    fetch_archive "$stage/python.tar.gz" || exit 1
    check_archive "$stage/python.tar.gz" || exit 1
    # Extract the authenticated upstream install_only tree intact, including its notices.
    /usr/bin/tar -xzf "$stage/python.tar.gz" -C "$stage" || exit 1
    probe "$stage/python" || { fail "Python 启动或标准库检查失败。"; exit 1; }
    printf '%s\n' "$ARCHIVE_SHA" > "$stage/python/.red-magic-release" || exit 1
    /bin/mv "$stage/python" "$DEST" || exit 1
    if ! installed; then
        /bin/mv "$DEST" "$stage/unusable" || { fail "安装位置复检与回退均失败，请检查：$DEST"; exit 1; }
        fail "Python 在最终位置复检失败，本次安装已撤回。"
        exit 1
    fi
)

setup_main() {
    case "${1:-}" in
        --path) installed ;;
        --install)
            if installed; then return 0; fi
            [[ "$(/usr/bin/uname -sm)" = 'Darwin arm64' ]] || { fail "私有 Python 仅支持 Apple 芯片 Mac。"; return 1; }
            [[ ! -L "$APP_DIR" && ! -L "$RUNTIME_DIR" ]] || { fail "私有运行时目录包含符号链接，请检查。"; return 1; }
            /bin/mkdir -p "$RUNTIME_DIR" || return 1
            [[ -O "$RUNTIME_DIR" && ! -L "$RUNTIME_DIR/.install.lock" ]] || { fail "私有运行时目录或安装锁所有者异常。"; return 1; }
            /bin/chmod 700 "$RUNTIME_DIR" || return 1
            /usr/bin/lockf -k -t 360 "$RUNTIME_DIR/.install.lock" /bin/bash "$0" --locked
            ;;
        --locked) install_locked ;;
        *) fail '用法：runtime_setup.sh --path | --install'; return 2 ;;
    esac
}

if [[ "${BASH_SOURCE[0]}" = "$0" ]]; then setup_main "$@"; fi
