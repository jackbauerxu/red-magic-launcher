import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import guest_accounts as guest


class GuestAccountTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.home = Path(self.directory.name)
        self.personal = guest.profile(self.home, "default", create=True)
        self.work = guest.profile(self.home, "work", create=True)

    def test_profiles_and_environment(self):
        with patch.dict(os.environ, {"HOME": str(self.home), "CLAUDE_CONFIG_DIR": "outer"}, clear=True):
            normal = guest.auth_env(self.home, "default")
            local = guest.auth_env(self.home, "work")
            self.assertNotIn("CLAUDE_CONFIG_DIR", normal)
            self.assertEqual(local["CLAUDE_CONFIG_DIR"], str(self.work))
            self.assertEqual(normal["HOME"], local["HOME"])
            self.assertEqual(os.environ["CLAUDE_CONFIG_DIR"], "outer")
            os.environ["ANTHROPIC_API_KEY"] = "sensitive-value"
            with self.assertRaisesRegex(ValueError, "ANTHROPIC_API_KEY") as err:
                guest.auth_env(self.home, "work")
            self.assertNotIn("sensitive-value", str(err.exception))
        (self.home / ".claude_alias").symlink_to(self.personal)
        for bad in ("../outside", "../work", "alias"):
            with self.assertRaises(ValueError):
                guest.profile(self.home, bad, True)

    def test_selective_sharing_preserves_owners_files(self):
        (self.personal / "skills").mkdir()
        (self.personal / "CLAUDE.md").write_text("rules")
        other = self.work / "CLAUDE.md"
        other.write_text("mine")
        self.assertIn("保留", guest.share_item(self.home, "work", "CLAUDE.md", True))
        guest.share_item(self.home, "work", "skills", True)
        self.assertTrue((self.work / "skills").samefile(self.personal / "skills"))
        guest.share_item(self.home, "work", "skills", False)
        self.assertFalse((self.work / "skills").exists())
        self.assertEqual(other.read_text(), "mine")
        self.assertTrue((self.personal / "skills").is_dir())
        with self.assertRaises(ValueError):
            guest.share_item(self.home, "work", ".credentials.json", True)

    def test_selected_skill_only(self):
        root = self.personal / "skills"
        for key in ("first","second"):
            src = root / key
            src.mkdir(parents=True)
            (src / "SKILL.md").write_text("test")
        guest.share_skill(self.home, "work", "first", True)
        self.assertTrue((self.work / "skills" / "first").samefile(root / "first"))
        self.assertFalse((self.work / "skills" / "second").exists())
        guest.share_skill(self.home, "work", "first", False)
        self.assertFalse((self.work / "skills" / "first").exists())
        with self.assertRaises(ValueError):
            guest.share_skill(self.home, "work", "../outside", True)

    def test_status_output_only_shows_verified_fields(self):
        result = subprocess.CompletedProcess([], 0,
             b'{"loggedIn":true,"email":"user@example.org","accessToken":"secret"}')
        with patch("guest_accounts.subprocess.run", return_value=result):
            self.assertEqual(guest.identity("claude", {}, self.home), "已登录 · user@example.org")
        result.stdout = b'secret'
        with patch("guest_accounts.subprocess.run", return_value=result):
            self.assertNotIn("secret", guest.identity("claude", {}, self.home))


class MacAccountTests(unittest.TestCase):
    def test_export_does_not_overwrite(self):
        import accounts
        with tempfile.TemporaryDirectory() as base:
            path = accounts.export_helper(base)
            self.assertEqual(path.read_bytes(), accounts.HELPER.read_bytes())
            self.assertEqual(path, accounts.export_helper(base))
            path.write_text("mine")
            with self.assertRaises(ValueError):
                accounts.export_helper(base)
            self.assertEqual(path.read_text(), "mine")
            path.unlink()
            path.symlink_to(accounts.HELPER)
            with self.assertRaises(ValueError):
                accounts.export_helper(base)

    def test_missing_native_capability_stops_before_account_request(self):
        import accounts
        with patch("accounts.subprocess.run",return_value=subprocess.CompletedProcess([],0,b'{"operations":[]}')) as run:
            with self.assertRaises(RuntimeError):
                accounts.native_metadata("fake")
            self.assertEqual(run.call_count, 1)
