"""Public menu entry points for the packaged routing workflow."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import accounts
import cage_adapter
import network_rules


class RoutingMenuTests(unittest.TestCase):
    def test_preset_visible_without_cage_or_authentication(self):
        for menu, choices in (
            (accounts.accounts_menu, ["4", "2", "0"]),
            (lambda: cage_adapter.cage_menu("network"), ["4", "2"]),
        ):
            with self.subTest(menu=menu), patch("cage_adapter.locate_cli", return_value=None), \
                 patch("builtins.input", side_effect=choices), redirect_stdout(StringIO()) as output:
                menu()
                self.assertIn("IP-ASN,399358,no-resolve", output.getvalue())

    def test_target_alias_scopes_filename_and_requires_confirmation(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "profile.yaml"
            source.write_text("mode: rule\nproxies: []\nproxy-groups:\n  - name: Team\n    type: select\n    proxies: [DIRECT]\nrules:\n  - MATCH,DIRECT\n")
            original = source.read_bytes()
            dest = Path(folder) / "profile.red-magic-work.yaml"
            for accept in ("", "YES"):
                with patch("network_rules.ask_path", return_value=str(source)), \
                     patch("builtins.input", side_effect=["1", "work", accept]), redirect_stdout(StringIO()):
                    network_rules.merge_menu()
                self.assertEqual(dest.exists(), accept == "YES")
                self.assertEqual(source.read_bytes(), original)
            self.assertIn("DOMAIN-SUFFIX,anthropic.com,Team", dest.read_text())
            self.assertIn("IP-ASN,399358,Team,no-resolve", dest.read_text())
            self.assertEqual(dest.stat().st_mode & 0o777, 0o600)
