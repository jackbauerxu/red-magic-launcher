"""Exercise the rule importer with the system Ruby used by the Mac launcher."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
CMD = ["/usr/bin/ruby", "--disable-gems", str(HERE / "mihomo_import.rb")]
BASE = """# private profile
mode: rule
proxies:
  - {name: node1, type: socks5, server: example.invalid, port: 1080, password: never-print-me}
proxy-groups:
  - name: 甲账号
    type: select
    proxies: [node1]
"""
RULES = """rules:
  - "DOMAIN-SUFFIX,CLAUDE.AI,node1"
  - "IP-CIDR,160.79.104.0/21,node1,src"
  - MATCH,node1
# following settings stay intact
log-level: info
"""


class MihomoMergeTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.base = Path(self.directory.name)
        self.src = self.base / "src.yaml"
        self.out = self.base / "new.yaml"
        self.src.write_text(BASE + RULES)

    def run_cli(self, action, *args):
        return subprocess.run([*CMD, action, str(self.src), *map(str, args)], text=True,
                              encoding="utf-8", capture_output=True, timeout=8,
                              env={"PATH": "/usr/bin:/bin", "LANG": "en_US.UTF-8"})

    def test_merge_precedence_flags_and_preservation(self):
        listing = self.run_cli("list")
        self.assertEqual(json.loads(listing.stdout), {"policies": ["node1", "甲账号"]})
        result = self.run_cli("merge", "甲账号", self.out)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {"imported": 22, "replaced": 1})
        text = self.out.read_text()
        self.assertTrue(text.startswith(BASE))
        self.assertTrue(text.endswith("# following settings stay intact\nlog-level: info\n"))
        self.assertNotIn("CLAUDE.AI,node1", text)
        self.assertIn('"IP-CIDR,160.79.104.0/21,甲账号,no-resolve"', text)
        self.assertIn('"IP-CIDR,160.79.104.0/21,node1,src"', text)
        self.assertGreater(text.index("MATCH,node1"), text.index("IP-ASN,399358,甲账号,no-resolve"))
        self.assertEqual(self.src.read_text(), BASE + RULES)
        self.assertEqual(self.out.stat().st_mode & 0o777, 0o600)
        self.assertNotIn("never-print-me", listing.stdout + listing.stderr + result.stdout + result.stderr)
        self.src, self.out = self.out, self.base / "second.yaml"
        again = self.run_cli("merge", "甲账号", self.out)
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertEqual(self.src.read_bytes(), self.out.read_bytes())

    def test_flow_empty_and_source_line_endings(self):
        self.src.write_bytes((BASE + "rules: [] # end\nlog-level: debug\n").replace("\n", "\r\n").encode("utf-8"))
        result = self.run_cli("merge", "node1", self.out)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b"\r\nlog-level: debug\r\n", self.out.read_bytes())

    def test_ambiguous_or_inapplicable_yaml_fails(self):
        for content in (BASE + RULES + "rules: []\n", BASE + RULES + "---\n{}",
                        BASE + "rules: !ruby/object:Kernel {}\n", BASE + "rules: &rr [anything]\n",
                        BASE.replace("mode: rule", "mode: global") + RULES,
                        "payload: [DOMAIN,xxx]\n", "never-print-me: 'foo\n"):
            with self.subTest():
                self.src.write_text(content)
                res = self.run_cli("merge", "node1", self.out)
                self.assertNotEqual(res.returncode, 0)
                self.assertNotIn("never-print-me", res.stdout + res.stderr)
                self.assertFalse(self.out.exists())

    def test_no_overwrite_or_unlisted_policy(self):
        result = self.run_cli("merge", "unknown", self.out)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.out.exists())
        self.out.symlink_to(self.src)
        result = self.run_cli("merge", "node1", self.out)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.src.read_text(), BASE + RULES)
        self.assertFalse(list(self.base.glob(".red-magic-rules-*")))


if __name__ == "__main__":
    unittest.main()
