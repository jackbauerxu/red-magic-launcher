# Merge the bundled classical payload into a new complete Mihomo profile.
# Only Psych syntax nodes are inspected. Never construct Ruby objects from user YAML.
require 'json'
require 'psych'
require 'tempfile'

class ImportError < StandardError; end

MAX_BYTES = 8 * 1024 * 1024
BUNDLED = File.join(__dir__, 'netcoffee-claude.yaml')
SCALAR = Psych::Nodes::Scalar
SEQUENCE = Psych::Nodes::Sequence
MAPPING = Psych::Nodes::Mapping

def fail_import(text)
  raise ImportError, text
end

def read_source(path)
  File.open(path, File::RDONLY | File::NOFOLLOW | File::NONBLOCK) do |file|
    fail_import('请选择小于 8 MiB 的常规配置文件。') unless file.stat.file? && file.stat.size <= MAX_BYTES
    text = file.read(MAX_BYTES + 1).to_s.force_encoding('UTF-8')
    fail_import('配置需使用 UTF-8，且大小须在 8 MiB 以内。') unless text.valid_encoding? && text.bytesize <= MAX_BYTES
    # Psych ignores the BOM when it computes node columns.
    text.sub(/\A\uFEFF/, '')
  end
end

def mapping(node)
  fail_import('此配置包含不支持的映射结构。') unless node.is_a?(MAPPING)
  result = {}
  node.children.each_slice(2) do |key, value|
    fail_import('配置包含重复或复杂键，无法无歧义地导入。') unless key.is_a?(SCALAR) && !result.key?(key.value)
    result[key.value] = value
  end
  result
end

def parse(text)
  docs = Psych.parse_stream(text).children
  fail_import('请选择单文档 YAML 配置。') unless docs.size == 1 && docs.first.root
  root = docs.first.root
  pending = [root]
  until pending.empty?
    n = pending.pop
    fail_import('配置包含显式 YAML 标签，暂不支持。') if n.respond_to?(:tag) && n.tag
    mapping(n) if n.is_a?(MAPPING)
    pending.concat(n.children) if n.children
  end
  root
end

def texts(seq)
  unless seq.is_a?(SEQUENCE) && !seq.anchor && seq.children.all? { |n| n.is_a?(SCALAR) && !n.anchor }
    fail_import('规则列表需要由字符串条目组成。')
  end
  seq.children.map(&:value)
end

def profile(text)
  root = parse(text)
  map = mapping(root)
  unless root.style == MAPPING::BLOCK && !map.key?('<<') && map.key?('rules')
    fail_import('请选择含顶层 rules 列表的完整块式 YAML 配置。')
  end
  mode = map['mode']
  fail_import('配置需使用 rule 模式。') if mode && (!mode.is_a?(SCALAR) || mode.value.downcase != 'rule')
  names = []
  %w[proxies proxy-groups].each do |key|
    entries = map[key]
    next unless entries
    fail_import('节点或策略组列表格式不受支持。') unless entries.is_a?(SEQUENCE)
    entries.children.each do |item|
      row = mapping(item)
      name = row['name']
      fail_import('节点和策略组需显式声明名称。') unless name.is_a?(SCALAR)
      names << name.value
    end
  end
  fail_import('节点或策略组名称重复。') unless names.uniq == names
  names.reject! { |s| s.empty? || s.strip != s || s.match?(/[[:cntrl:],]/) }
  fail_import('此配置缺少可选用的节点或策略组。') if names.empty?
  [root, map['rules'], texts(map['rules']), names]
end

def payload
  entries = texts(mapping(parse(read_source(BUNDLED))).fetch('payload'))
  entries.map do |entry|
    type, value, *options = entry.split(',', -1)
    valid = case type
            when 'DOMAIN', 'DOMAIN-SUFFIX', 'DOMAIN-KEYWORD'
              options.empty?
            when 'IP-CIDR', 'IP-CIDR6', 'IP-ASN'
              options == ['no-resolve']
            end
    fail_import('包内规则数据无效。') unless valid && value && !value.empty?
    [type, value, options]
  end
end

def merge(old, policy)
  items = payload
  keys = items.map { |type, value, _| [type, value.downcase] }.to_h { |key| [key, true] }
  added = items.map { |type, value, options| ([type, value, policy] + options).join(',') }
  kept = old.reject do |r|
    type, value, target, *flags = r.split(',').map(&:strip)
    target && (flags.empty? || flags == ['no-resolve']) && keys.key?([type.upcase, value.downcase])
  end
  [added + kept, items.length, old.size - kept.size]
end

def rewrite(original, root, seq, items)
  key = root.children.each_slice(2).find { |k, _| k.value == 'rules' }.first
  lines = original.lines
  offset = lambda { |line, col| lines.first(line).sum(&:length) + col }
  from = offset.call(key.start_line, key.start_column)
  tail = seq.style == SEQUENCE::FLOW ? seq : seq.children.last
  fail_import('无法定位原规则列表。') unless tail
  last = offset.call(tail.end_line, tail.end_column)
  eol = original.include?("\r\n") ? "\r\n" : "\n"
  indent = ' ' * (key.start_column + 2)
  block = "rules:" + eol + items.map { |r| indent + '- ' + JSON.generate(r) }.join(eol)
  block += eol if tail.end_column.zero? && tail.end_line > tail.start_line
  result = original[0...from] + block + original[last..-1]
  _, _, checked, = profile(result)
  fail_import('输出规则复核失败，未写文件。') unless items == checked
  result
end

def publish(path, text)
  dir = File.dirname(File.expand_path(path))
  Tempfile.create(['.red-magic-rules-', '.tmp'], dir) do |tmp|
    tmp.binmode
    tmp.chmod(0600)
    tmp.write(text)
    tmp.flush
    tmp.fsync
    File.link(tmp.path, path)
  end
end

begin
  input = ARGV[1]
  action = ARGV[0]
  fail_import('参数不完整。') unless (action == 'list' && ARGV.size == 2) || (action == 'merge' && ARGV.size == 4)
  original = read_source(input)
  root, seq, rules, policies = profile(original)
  if action == 'list'
    puts JSON.generate(policies: policies)
  else
    policy, destination = ARGV[2, 2]
    fail_import('选择的策略当前不可用。') unless policies.include?(policy)
    items, count, replaced = merge(rules, policy)
    publish(destination, rewrite(original, root, seq, items))
    puts JSON.generate(imported: count, replaced: replaced)
  end
rescue ImportError => e
  warn e.message
  exit 1
rescue Errno::EEXIST
  warn '目标已存在，请选用一个新的文件名。'
  exit 1
rescue StandardError, SystemStackError
  # Parser exceptions can contain the entire source line, including credentials.
  warn '配置无法解析或文件读写失败。请检查 YAML、路径和权限。'
  exit 1
end
