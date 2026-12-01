"""Offline tests for the portable Windows route merge and dispatch."""
from concurrent.futures import ThreadPoolExecutor
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import network_rules

ROOT = """# 账号及策略
mode: rule
group-template: &master {type: select}
proxies:
  - {name: node1, type: socks5, server: localhost, port: 1081, password: never-print-me}
proxy-groups:
  - <<: *master
    name: 香港节点
    proxies: [node1]
"""
RULES = """rules:
  - DOMAIN-SUFFIX,CLAUDE.AI,node1
  - IP-CIDR,160.79.104.0/21,node1,src
  - MATCH,node1
# 后续配置
log-level: info
"""


@unittest.skipUnless(sys.platform == "win32" or importlib.util.find_spec("yaml"),
                     "Windows tests require PyYAML 6+")
class PortableImporterTests(unittest.TestCase):
    def setUp(self):
        import windows_mihomo
        self.impl = windows_mihomo
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.src = self.base / "甲账号.yaml"
        self.target = self.base / "乙账号.yaml"
        self.src.write_bytes((ROOT + RULES).replace("\n", "\r\n").encode("utf-8-sig"))

    def test_public_dispatch_unicode_crlf_order_and_idempotence(self):
        initial = self.src.read_bytes()
        with patch.object(network_rules.sys, "platform", "win32"), patch.object(network_rules.subprocess, "run") as sub:
            self.assertEqual(network_rules.importer("list", self.src), {"policies": ["node1", "香港节点"]})
            result = network_rules.importer("merge", self.src, "香港节点", self.target)
            self.assertEqual(result, {"imported": 22, "replaced": 1})
            sub.assert_not_called()
        self.assertEqual(self.src.read_bytes(), initial)
        dest = self.target.read_bytes().decode("utf-8")
        self.assertTrue(dest.startswith(ROOT.replace("\n", "\r\n")))
        self.assertTrue(dest.endswith('# 后续配置\r\nlog-level: info\r\n'))
        self.assertIn('"IP-CIDR6,2607:6bc0::/32,香港节点,no-resolve"', dest)
        self.assertIn('"IP-CIDR,160.79.104.0/21,node1,src"', dest)
        self.assertNotIn("CLAUDE.AI,node1", dest)
        self.assertLess(dest.index("IP-ASN,399358,香港节点,no-resolve"), dest.index("MATCH,node1"))
        second = self.base / "second.yaml"
        self.assertEqual(self.impl.import_rules("merge", self.target, "香港节点", second),
                         {"imported": 22, "replaced": 22})
        self.assertEqual(self.target.read_bytes(), second.read_bytes())

    def test_failure_leaves_input_and_output_untouched(self):
        invalid = [
            ROOT + RULES + "---\n{}",
            ROOT + RULES + "rules: []\n",
            ROOT + RULES + "other: {setting: 1, setting: 2}\n",
            ROOT + RULES + "bad: !!python/object/apply:os.system ['echo never-print-me']\n",
            ROOT.replace("mode: rule", "mode: global") + RULES,
            ROOT + "old: &routes [MATCH,node1]\nrules: *routes\n",
            ROOT + "c: &c [*c]\nrules: []\n",
            ROOT + "rules: [ &r MATCH, *r ]\n",
            ROOT + RULES + "deep: " + "[" * 100 + "]" * 100 + "\n",
            "never-print-me: 'unterminated\n",
            ROOT + RULES + "? [complex, key]\n: value\n",
        ]
        for index, fixture in enumerate(invalid):
            with self.subTest(index=index):
                self.src.write_text(fixture, encoding="utf-8")
                before = self.src.read_bytes()
                with self.assertRaises(ValueError) as err:
                    self.impl.import_rules("merge", self.src, "node1", self.target)
                self.assertNotIn("never-print-me", str(err.exception))
                self.assertEqual(self.src.read_bytes(), before)
                self.assertFalse(self.target.exists())
        self.src.write_bytes(b"\xff")
        with self.assertRaises(ValueError):
            self.impl.import_rules("list", self.src)
        self.src.write_text(ROOT + RULES, encoding="utf-8")
        with patch.object(self.impl, "MAX_BYTES", 10), self.assertRaises(ValueError):
            self.impl.import_rules("list", self.src)

    def test_concurrent_merge_and_existing_target(self):
        self.src.write_text(ROOT + "rules: [] # 空列表\n", encoding="utf-8")
        def merge():
            try:
                return self.impl.import_rules("merge", self.src, "node1", self.target)["imported"]
            except ValueError:
                return None
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: merge(), range(2)))
        self.assertCountEqual(results, [22, None])
        self.assertTrue(self.target.read_text(encoding="utf-8").endswith("# 空列表\n"))
        before = self.target.read_bytes()
        with self.assertRaises(ValueError):
            self.impl.import_rules("merge", self.src, "node1", self.target)
        self.assertEqual(self.target.read_bytes(), before)
        with self.assertRaises(ValueError):
            self.impl.import_rules("merge", self.src, "missing", self.base / "unused")
        self.assertFalse(list(self.base.glob(".red-magic-rules-*")))

    def test_write_error_cleans_stage(self):
        with patch.object(self.impl.os, "fsync", side_effect=OSError("disk full")), self.assertRaises(OSError):
            self.impl.import_rules("merge", self.src, "node1", self.target)
        self.assertFalse(self.target.exists())
        self.assertFalse(list(self.base.glob(".red-magic-rules-*")))


if __name__ == "__main__":
    unittest.main()
