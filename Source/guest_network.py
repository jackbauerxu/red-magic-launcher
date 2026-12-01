#!/usr/bin/env python3
"""Run inside the Cage guest. Tests a small HTTPS sample in three phases."""
import json
import platform
import sys
import socket
import ssl
import urllib.error
import urllib.request

TARGETS = ('https://www.cloudflare.com/', 'https://www.example.com/', 'https://www.anthropic.com/')


def probe(url, opener=urllib.request.urlopen):
    try:
        with opener(url, timeout=8) as response:
            status = response.status
            return 'ok' if 200 <= status < 400 else 'http_response'
    except urllib.error.HTTPError:
        return 'http_response'  # A server responded; never call this a network block.
    except urllib.error.URLError as err:
        reason = err.reason
        if isinstance(reason, socket.gaierror): return 'dns_error'
        if isinstance(reason, (socket.timeout, TimeoutError)): return 'timeout'
        if isinstance(reason, ssl.SSLError): return 'tls_error'
        if isinstance(reason, ConnectionRefusedError): return 'refused'
        return 'connection_error'
    except (socket.timeout, TimeoutError): return 'timeout'
    except (ssl.SSLError, ValueError, OSError): return 'error'


def classify(before, paused, after):
    if paused in ('ok', 'http_response'): return '暂停时仍收到 HTTPS 响应：未阻断'
    if before not in ('ok', 'http_response') or after not in ('ok', 'http_response'): return '基线或恢复失败：无法判断'
    if paused == 'timeout': return '暂停时未收到响应：仅样本观察，不证明完全阻断'
    return '暂停时出现 %s：原因不明，不能判定完全断网' % paused


def sample():
    return {url: probe(url) for url in TARGETS}


def result_code(before, paused, after, expected=None):
    """0: sample expected; 2: observed response; 3: inconclusive."""
    if any(value in ('ok', 'http_response') for value in paused.values()): return 2
    targets = (set(before) | set(paused) | set(after)) if expected is None else set(expected)
    if not targets: return 3
    if any(before.get(url) not in ('ok', 'http_response') or
           after.get(url) not in ('ok', 'http_response') or
           paused.get(url) != 'timeout' for url in targets): return 3
    return 0


def main():
    # Exit codes: 0 sampled behaviour, 1 environment error, 2 response while
    # paused, 3 inconclusive, 4 cancelled. Nothing proves a global network block.
    if platform.system() != 'Linux':
        print('本工具仅可在 Cage 的 Linux 客机内运行；已停止。退出码 1。')
        return 1
    print('请确认本程序运行在 Cage 环境内部。仅测试少量 HTTPS 目标，不测全部应用或所有协议。')
    print('基线及恢复阶段，HTTP 403 等响应也仅表示 HTTPS 可达，不证明服务可正常使用。')
    paused = {}
    try:
        input('Cage 网络正常连接后按回车，开始基线检查：')
        before = sample()
        input('请手动在 Cage 暂停网络，再返回按回车：')
        paused = sample()
        input('请手动恢复 Cage 网络，等待就绪后按回车：')
        after = sample()
        for url in TARGETS:
            print('%s: 连接=%s 暂停=%s 恢复=%s；%s' % (url, before.get(url, '未知'), paused.get(url, '未知'), after.get(url, '未知'), classify(before.get(url), paused.get(url), after.get(url))))
        code = result_code(before, paused, after, TARGETS)
        messages = {0: '仅本次 HTTPS 样本符合预期，不证明全网阻断', 2: '明确失败：暂停时至少一个 HTTPS 目标仍收到响应', 3: '未判定：基线、恢复或暂停期间的结果不足以确认'}
        print('汇总：%s。退出码 %s。' % (messages[code], code))
        print('DNS、IPv6、UDP、浏览器和其他程序需要独立测试。')
        return code
    except (EOFError, KeyboardInterrupt):
        if result_code({}, paused, {}) == 2:
            print('\n恢复检查已取消，但暂停时已收到 HTTPS 响应：明确失败。请手动恢复网络。退出码 2。')
            return 2
        print('\n已取消；如已暂停网络，请手动恢复。退出码 4。')
        return 4
    except Exception as err:
        if result_code({}, paused, {}) == 2:
            print('恢复检查发生异常，但暂停时已收到 HTTPS 响应：明确失败。请手动恢复网络。退出码 2。')
            return 2
        print('运行环境异常（%s）；如已暂停网络，请手动恢复。退出码 1。' % type(err).__name__)
        return 1

if __name__ == '__main__': sys.exit(main())
