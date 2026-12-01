"""Download a pinned, checksummed official Cage macOS release (no installation)."""
import hashlib
import json
import os
import pathlib
import platform
import re
import tempfile
import urllib.parse
import urllib.request

API = 'https://api.github.com/repos/Lee-xeo/Claude-Cage/releases/latest'
MAX_ASSET = 2 * 1024 * 1024 * 1024
HOSTS = {'github.com', 'api.github.com', 'release-assets.githubusercontent.com', 'objects.githubusercontent.com'}

class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_https(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)

def check_https(url):
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != 'https' or parsed.hostname not in HOSTS or parsed.username or parsed.password or parsed.port not in (None, 443):
        raise ValueError('下载地址或跳转不在允许的 HTTPS 官方域名中。')

def parse_release(release, target="macos-arm64"):
    tag = release.get('tag_name', '')
    if release.get('draft') is not False or release.get('prerelease') is not False or not re.fullmatch(r'v[0-9]+\.[0-9]+\.[0-9]+', tag):
        raise ValueError('没有可确认的稳定版。')
    extensions = {'macos-arm64':'macos-arm64.dmg', 'windows-amd64':'windows-amd64-setup.exe'}
    if target not in extensions: raise ValueError('不支持的平台。')
    name = 'Cage-%s-%s' % (tag[1:], extensions[target])
    matches = [a for a in release.get('assets', []) if a.get('name') == name]
    if len(matches) != 1: raise ValueError('稳定版缺少对应平台的唯一安装包。')
    asset = matches[0]
    url = asset.get('browser_download_url', '')
    expected = 'https://github.com/Lee-xeo/Claude-Cage/releases/download/%s/%s' % (tag, name)
    if url != expected: raise ValueError('资产地址与官方仓库版本不匹配。')
    check_https(url)
    digest = asset.get('digest') or ''
    if not re.fullmatch(r'sha256:[0-9a-f]{64}', digest):
        raise ValueError('发布信息缺少可信 SHA256；请使用本地 DMG 手动核对。')
    size = asset.get('size')
    if not isinstance(size, int) or isinstance(size, bool) or not 0 < size <= MAX_ASSET:
        raise ValueError('安装包大小无效或超过 2 GiB。')
    return {'name': name, 'url': url, 'size': size, 'sha256': digest[7:], 'tag': tag}

def get_latest(opener=None):
    system, arch = platform.system(), platform.machine().lower()
    if system == 'Darwin' and arch in ('arm64', 'aarch64'):
        target = 'macos-arm64'
    elif system == 'Windows' and arch in ('amd64', 'x86_64'):
        target = 'windows-amd64'
    else:
        raise RuntimeError('自动下载仅支持 Apple Silicon macOS 或 Windows x64。')
    opener = opener or urllib.request.build_opener(SafeRedirect())
    with opener.open(urllib.request.Request(API, headers={'Accept':'application/vnd.github+json','User-Agent':'Red-Magic-Launcher'}), timeout=30) as response:
        data = response.read(1024 * 1024 + 1)
    if len(data) > 1024 * 1024: raise ValueError('发行信息过大。')
    return parse_release(json.loads(data), target)

def download(asset, opener=None, root=None):
    # Re-check identity even when called directly.
    target = 'windows-amd64' if asset['name'].endswith('-windows-amd64-setup.exe') else 'macos-arm64'
    parse_release({'tag_name':asset['tag'], 'draft':False, 'prerelease':False,
                   'assets':[{'name':asset['name'], 'browser_download_url':asset['url'],
                              'size':asset['size'], 'digest':'sha256:'+asset['sha256']}]}, target)
    opener = opener or urllib.request.build_opener(SafeRedirect())
    folder = pathlib.Path(tempfile.mkdtemp(prefix='red-magic-cage-', dir=root))
    dest = folder / asset['name']
    h = hashlib.sha256()
    total = 0
    try:
        req = urllib.request.Request(asset['url'], headers={'User-Agent':'Red-Magic-Launcher'})
        with opener.open(req, timeout=60) as response, dest.open('xb') as f:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk: break
                total += len(chunk)
                if total > asset['size']: raise ValueError('下载大小超出发行信息。')
                h.update(chunk); f.write(chunk)
        if total != asset['size'] or h.hexdigest() != asset['sha256']:
            raise ValueError('下载大小或 SHA256 不匹配。')
    except BaseException:
        if dest.exists(): dest.unlink()
        try: folder.rmdir()
        except OSError: pass
        raise
    return dest
