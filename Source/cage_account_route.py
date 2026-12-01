"""Bind a Cage-managed account to a known node and verify the saved selection."""
from dataclasses import dataclass
from pathlib import Path
import re
import subprocess
from xml.parsers.expat import ExpatError

from cage_adapter import app_baseline, call, locate_cli, run_json

ROSTER = "claude-accounts.get"
UPDATE = "claude-accounts.change"
NODES = "proxy.status"
EXIT_UNVERIFIED = "此步骤只核对配置，实际公网出口待验证。"
ERRORS = (OSError, RuntimeError, ValueError, subprocess.SubprocessError)


@dataclass(frozen=True)
class Route:
    account_id: str
    number: int
    node_id: str
    legacy: bool


def completed_data(reply):
    if not isinstance(reply, dict) or reply.get("status") != "completed" or not isinstance(reply.get("data"), dict):
        raise ValueError("Cage 响应格式不兼容")
    return reply["data"]


def _version_label(version):
    if isinstance(version, str) and re.fullmatch(r"[0-9]+(?:[.][0-9]+){1,3}(?:[-+][a-zA-Z0-9.+-]+)?", version):
        return f"Cage {version}"
    return "Cage"


def _binding_status(cli):
    if not cli:
        return "missing", "常见安装位置未找到 Cage CLI，逐账号出口未检测。"
    executable = Path(cli)
    app = executable.parent.parent.parent
    label = "Cage"
    if app.suffix == ".app":
        try:
            label = _version_label(app_baseline([app]).get(str(app)))
        except (AttributeError, ExpatError):
            # Malformed optional bundle metadata is not the CLI capability result.
            pass
    try:
        reply = run_json(cli, ["capabilities"])
        data = completed_data(reply)
        cli_label = _version_label(reply.get("version"))
        if cli_label != "Cage":
            label = cli_label
        operations = data.get("operations")
        if not isinstance(operations, list) or not all(
            isinstance(entry, dict) and isinstance(entry.get("name"), str) for entry in operations
        ):
            raise ValueError("未知能力列表格式")
        ops = {entry["name"]: entry for entry in operations}
        supported = all(name in ops for name in (ROSTER, NODES, UPDATE))
        if supported:
            schema = ops[UPDATE].get("input_schema")
            fields = schema.get("properties") if isinstance(schema, dict) else None
            if not isinstance(fields, dict):
                raise ValueError("未知能力字段格式")
            supported = all(isinstance(fields.get(key), dict) and fields[key].get("type") == "string"
                            for key in ("id", "action", "proxy_node_id"))
    except ERRORS:
        return "unknown", f"{label} 能力查询失败，逐账号出口支持情况未知。"
    if supported:
        return "supported", f"{label} 已声明逐账号出口能力，实际公网出口待验证。"
    if label == "Cage 0.1.8":
        return "unsupported", "Cage 0.1.8 支持环境级出口，当前构建缺少逐账号出口设置。"
    return "unsupported", f"{label} 能力清单未声明所需的逐账号出口操作或写入字段。"


def inspect_binding(cli):
    """Read only the offline CLI schema; do not access accounts, nodes or a guest."""
    return _binding_status(cli)[1]


def require_binding_support(cli):
    state, summary = _binding_status(cli)
    if state != "supported":
        raise ValueError(summary)


def read_routes(cli):
    rows = completed_data(call(cli, ROSTER)).get("accounts")
    if not isinstance(rows, list):
        raise ValueError("未知账号列表格式")
    routes = {}
    numbers = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("未知账号格式")
        number, ident = row.get("number"), row.get("id")
        node_id = row.get("proxy_node_id", "")
        legacy = row.get("desktop_dedicated_network", False)
        if (not isinstance(ident, str) or not ident or ident in routes
                or type(number) is not int or number <= 0 or number in numbers
                or not isinstance(node_id, str) or type(legacy) is not bool):
            raise ValueError("账号编号或出口格式异常")
        numbers.add(number)
        routes[ident] = Route(ident, number, node_id, legacy)
    return routes


def read_nodes(cli):
    sources = completed_data(call(cli, NODES)).get("sources")
    if not isinstance(sources, list):
        raise ValueError("未知节点列表格式")
    nodes = {}
    for source in sources:
        if not isinstance(source, dict) or not isinstance(source.get("nodes"), list):
            raise ValueError("未知节点来源格式")
        for node in source["nodes"]:
            if not isinstance(node, dict):
                raise ValueError("未知节点格式")
            if node.get("blocked_reason"):
                continue
            ident, name = node.get("id"), node.get("name")
            if not isinstance(ident, str) or not ident or ident in nodes or not isinstance(name, str):
                raise ValueError("节点编号或名称异常")
            display = "".join(char for char in name if char.isprintable())[:64]
            nodes[ident] = display or "未命名节点"
    return nodes


def pick(entries, prompt):
    for i, (_, title) in enumerate(entries, 1):
        print(f"  {i}. {title}")
    value = input(prompt).strip()
    if value in ("", "0"):
        return None
    if not value.isascii() or not value.isdecimal() or len(value) > 8 or not 1 <= int(value) <= len(entries):
        print("序号无效，已返回。")
        return None
    return entries[int(value)-1][0]


def route_menu():
    print("Cage 账号出口  ·  下次打开该账号的客户端时使用")
    cli = locate_cli()
    state, summary = _binding_status(cli)
    print(summary)
    if state != "supported":
        if state == "unknown":
            print("请检查 Cage 安装是否完整，再重新运行环境检查。")
        else:
            print("可从「安装与共享项目」安装支持逐账号出口的 Cage 版本，再重新检测。")
        return
    try:
        routes = read_routes(cli)
        if not routes:
            print("Cage 尚未返回账号，请先在工作台添加账号。")
            return
        nodes = read_nodes(cli)

        def current(route):
            if route.node_id:
                return nodes.get(route.node_id, "已绑定的节点当前不可选")
            return "已有专用网络" if route.legacy else "跟随环境出口"

        selected = pick([(r, f"账号 #{r.number}  ·  {current(r)}") for r in routes.values()],
                        "选择账号序号，回车返回 > ")
        if selected is None:
            return
        choices = {"": "跟随环境出口", **nodes}
        node_id = pick(list(choices.items()), "选择目标出口序号，回车返回 > ")
        if node_id is None:
            return
        if selected.node_id == node_id and not selected.legacy:
            print("该账号当前已使用这个设置。", EXIT_UNVERIFIED)
            return
        print(f"账号 #{selected.number}：{current(selected)} → {choices[node_id]}")
        print("请先关闭该账号的终端、Desktop，并等待其手机任务结束。")
        if input("输入 YES 保存，其他输入返回 > ").strip() != "YES":
            print("已取消。")
            return
        if read_routes(cli).get(selected.account_id) != selected:
            print("账号设置已经变化，请重新选择。")
            return
        sent_ok = False
        try:
            completed_data(call(cli, UPDATE, {"action": "update", "id": selected.account_id,
                                               "proxy_node_id": node_id}, timeout=60))
            sent_ok = True
        except ERRORS:
            pass  # The request may have reached the backend; only check, never resend.
        try:
            actual = read_routes(cli).get(selected.account_id)
        except ERRORS:
            print("已提交一次设置请求，随后读取账号设置失败，保存状态未知。请在 Cage 中核对后再操作。")
            return
        if actual and actual.node_id == node_id and not actual.legacy:
            print("已保存并读回核对。" if sent_ok else "未收到成功响应；重新读取时，Cage 当前设置已与所选出口一致。")
            print(EXIT_UNVERIFIED)
        else:
            print("未能确认保存。请在 Cage 中复查该账号的出口。")
    except ERRORS:
        print("查询 Cage 账号或节点设置失败。请确认工作台已解锁，再重新读取。")
