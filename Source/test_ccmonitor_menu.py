"""Reachability and scope of the Mac host diagnostic from the regular launcher."""
from contextlib import redirect_stdout
from io import StringIO
import sys
from types import ModuleType
import unittest
from unittest.mock import Mock, patch

import cage_adapter
import red_magic


class MonitorMenuTests(unittest.TestCase):
    def test_mac_menu_reaches_host_monitor_with_or_without_cage(self):
        monitor = ModuleType("ccmonitor")
        monitor.monitor_menu = Mock()
        for cli in (None, "/Applications/Cage.app/Contents/Resources/cage"):
            with self.subTest(cli=cli), patch.dict(sys.modules, ccmonitor=monitor), \
                 patch.object(cage_adapter.platform, "system", return_value="Darwin"), \
                 patch.object(cage_adapter, "locate_cli", return_value=cli), \
                 patch.object(cage_adapter, "call") as cage_call, \
                 patch("builtins.input", return_value="5"), redirect_stdout(StringIO()) as output:
                red_magic.run("network")
                monitor.monitor_menu.assert_called_once_with()
                monitor.monitor_menu.reset_mock()
                cage_call.assert_not_called()
                self.assertIn("Mac 本机网络哨兵", output.getvalue())
                self.assertIn("Cage 客机", output.getvalue())

    def test_windows_ignores_mac_option_even_when_chosen(self):
        for cli in (None, "cage.exe"):
            with self.subTest(cli=cli), patch.dict(sys.modules, ccmonitor=None), \
                 patch.object(cage_adapter.platform, "system", return_value="Windows"), \
                 patch.object(cage_adapter, "locate_cli", return_value=cli), \
                 patch("builtins.input", return_value="5"), redirect_stdout(StringIO()) as output:
                cage_adapter.cage_menu("network")
                self.assertNotIn("CCMonitor", output.getvalue())
                self.assertIn("Net.Coffee", output.getvalue())

    def test_existing_guest_export_choices_still_route_to_guest(self):
        for cli, choice in ((None, "1"), (None, "y"), ("cage", "3")):
            with self.subTest(cli=cli, choice=choice), patch.dict(sys.modules, ccmonitor=None), \
                 patch.object(cage_adapter, "locate_cli", return_value=cli), \
                 patch.object(cage_adapter, "ask_path", return_value="/project"), \
                 patch.object(cage_adapter, "export_network_tool") as export, \
                 patch("builtins.input", side_effect=[choice, "y"]), redirect_stdout(StringIO()):
                cage_adapter.cage_menu("network")
                export.assert_called_once_with("/project")
