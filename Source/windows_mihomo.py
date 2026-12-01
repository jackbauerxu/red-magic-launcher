"""Windows Mihomo route import. Uses syntax nodes so user YAML is never executed."""
import json
import os
from pathlib import Path
import stat
import tempfile

import yaml
from yaml.nodes import MappingNode, ScalarNode, SequenceNode
from yaml.tokens import (AliasToken, AnchorToken, BlockEndToken, BlockMappingStartToken,
                         BlockSequenceStartToken, FlowMappingEndToken, FlowMappingStartToken,
                         FlowSequenceEndToken, FlowSequenceStartToken, KeyToken, TagToken)

MAX_BYTES = 8 * 1024 * 1024
MAX_TOKENS = 300_000
MAX_DEPTH = 80
PRESET = Path(__file__).with_name("netcoffee-claude.yaml")
STARTS = (BlockMappingStartToken, BlockSequenceStartToken, FlowMappingStartToken, FlowSequenceStartToken)
ENDS = (BlockEndToken, FlowMappingEndToken, FlowSequenceEndToken)
IP_TYPES = {"IP-CIDR", "IP-CIDR6", "IP-ASN"}
DOMAIN_TYPES = {"DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD"}


def read_source(path):
    # Windows follows file symlinks on open; reject reparse-point inputs up front.
    before = os.lstat(path)
    if not stat.S_ISREG(before.st_mode) or getattr(before, "st_file_attributes", 0) & 0x400:
        raise ValueError("请选择常规配置文件。")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as handle:
        opened = os.fstat(handle.fileno())
        if not stat.S_ISREG(opened.st_mode) or opened.st_size > MAX_BYTES:
            raise ValueError("请选择 8 MiB 以内的常规配置文件。")
        if before.st_ino and opened.st_ino and not os.path.samestat(before, opened):
            raise ValueError("读取期间源文件发生变化。")
        data = handle.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("配置文件超过 8 MiB。")
    try:
        return data.decode("utf-8-sig")
    except UnicodeError:
        raise ValueError("请选择 UTF-8 编码的配置文件。") from None


def fields(node):
    if not isinstance(node, MappingNode):
        raise ValueError("配置需要映射结构。")
    result = {}
    for key, value in node.value:
        if not isinstance(key, ScalarNode) or key.value in result:
            raise ValueError("配置包含复杂键或重复键。")
        result[key.value] = value
    return result


def parse(text):
    depth = 0
    previous_key = False
    references = []
    try:
        for count, token in enumerate(yaml.scan(text, Loader=yaml.SafeLoader), 1):
            if isinstance(token, STARTS):
                depth += 1
            elif isinstance(token, ENDS):
                depth -= 1
            if depth > MAX_DEPTH or count > MAX_TOKENS:
                raise ValueError("配置嵌套过深或项目过多。")
            if isinstance(token, TagToken) or (previous_key and isinstance(token, AliasToken)):
                raise ValueError("配置包含显式标签或用别名作为键。")
            if isinstance(token, (AnchorToken, AliasToken)):
                references.append(token.start_mark.index)
            previous_key = isinstance(token, KeyToken)
        # compose accepts exactly one document; it constructs syntax nodes only.
        root = yaml.compose(text, Loader=yaml.SafeLoader)
    except (yaml.YAMLError, RecursionError):
        # Parser exception strings contain source lines, including passwords.
        raise ValueError("配置无法解析，请选择有效的单文档 YAML。") from None
    visited = set()
    active = set()

    def validate(node, ancestors=0):
        identity = id(node)
        if ancestors > MAX_DEPTH or identity in active:
            raise ValueError("配置存在循环别名或过深的嵌套。")
        if identity in visited:
            return
        active.add(identity)
        if isinstance(node, MappingNode):
            for value in fields(node).values():
                validate(value, ancestors + 1)
        elif isinstance(node, SequenceNode):
            for value in node.value:
                validate(value, ancestors + 1)
        active.remove(identity)
        visited.add(identity)

    validate(root)
    return root, references


def strings(seq):
    if not isinstance(seq, SequenceNode) or not all(isinstance(n, ScalarNode) for n in seq.value):
        raise ValueError("规则列表需由字符串组成。")
    return [n.value for n in seq.value]


def profile(text):
    root, references = parse(text)
    data = fields(root)
    if root.flow_style or "<<" in data or "rules" not in data:
        raise ValueError("请选择含顶层 rules 列表的完整块式 YAML 配置。")
    mode = data.get("mode")
    if mode is not None and (not isinstance(mode, ScalarNode) or mode.value.lower() != "rule"):
        raise ValueError("配置需使用 rule 模式。")
    policies = []
    for key in ("proxies", "proxy-groups"):
        if key not in data:
            continue
        nodes = data[key]
        if not isinstance(nodes, SequenceNode):
            raise ValueError("节点或策略组列表格式不受支持。")
        for row in nodes.value:
            name = fields(row).get("name")
            if not isinstance(name, ScalarNode):
                raise ValueError("节点和策略组需显式声明名称。")
            policies.append(name.value)
    if len(policies) != len(set(policies)):
        raise ValueError("节点或策略组名称重复。")
    policies = [p for p in policies if p and p.strip() == p and p.isprintable() and "," not in p]
    if not policies:
        raise ValueError("配置缺少可选的节点或策略组。")
    key = next(k for k, _ in root.value if k.value == "rules")
    seq = data["rules"]
    rules = strings(seq)
    if seq.start_mark.index < key.end_mark.index or any(
            key.start_mark.index <= i < seq.end_mark.index for i in references):
        raise ValueError("规则列表包含锚点或别名，无法准确改写。")
    return key, seq, rules, policies


def routed_rules(existing, policy):
    root, _ = parse(read_source(PRESET))
    added = []
    keys = set()
    for entry in strings(fields(root).get("payload")):
        parts = entry.split(",")
        if len(parts) < 2:
            raise ValueError("包内规则数据无效。")
        kind, value, *opts = parts
        if not value or not ((kind in DOMAIN_TYPES and not opts) or (kind in IP_TYPES and opts == ["no-resolve"])):
            raise ValueError("包内规则数据无效。")
        keys.add((kind, value.lower()))
        added.append(",".join([kind, value, policy] + opts))
    keep = []
    for entry in existing:
        parts = [p.strip() for p in entry.split(",")]
        if len(parts) >= 3 and parts[3:] in ([], ["no-resolve"]) and (parts[0].upper(), parts[1].lower()) in keys:
            continue
        keep.append(entry)
    return added + keep, {"imported": len(added), "replaced": len(existing) - len(keep)}


def rewrite(text, key, seq, items):
    tail = seq.end_mark if seq.flow_style else seq.value[-1].end_mark
    eol = "\r\n" if "\r\n" in text else "\n"
    prefix = " " * (key.start_mark.column + 2) + "- "
    block = "rules:" + eol + eol.join(prefix + json.dumps(s, ensure_ascii=False) for s in items)
    if tail.column == 0 and tail.line > seq.start_mark.line:
        block += eol
    new_text = text[:key.start_mark.index] + block + text[tail.index:]
    if profile(new_text)[2] != items:
        raise ValueError("输出规则复核失败。")
    return new_text


def publish(path, text):
    target = Path(path).absolute()
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(dir=target.parent, prefix=".red-magic-rules-", delete=False) as stage:
            temp_path = stage.name
            stage.write(text.encode("utf-8"))
            stage.flush()
            os.fsync(stage.fileno())
        # Windows rename is no-replace; POSIX rename would overwrite the target.
        if os.name == "nt":
            os.rename(temp_path, target)
            temp_path = None
        else:
            os.link(temp_path, target)
    except FileExistsError:
        raise ValueError("目标已存在，请选择新文件名。") from None
    finally:
        if temp_path is not None:
            os.unlink(temp_path)


def import_rules(action, source, *args):
    if int(yaml.__version__.split(".")[0]) < 6:
        raise ValueError("Windows 导入器需要 PyYAML 6 或更高版本。")
    if (action, len(args)) not in {("list", 0), ("merge", 2)}:
        raise ValueError("导入参数不完整。")
    text = read_source(source)
    key, seq, existing, policies = profile(text)
    if action == "list":
        return {"policies": policies}
    policy, output = args
    if policy not in policies:
        raise ValueError("选择的策略当前不可用。")
    new_rules, stats = routed_rules(existing, policy)
    publish(output, rewrite(text, key, seq, new_rules))
    return stats
