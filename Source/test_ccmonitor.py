"""CCMonitor is optional. Its host diagnostics must keep credentials out of Red Magic."""
import hashlib
import io
import json
import os
from contextlib import redirect_stdout
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import ccmonitor


class CCMonitorTests(unittest.TestCase):
    def test_report_contains_only_network_fields(self):
        payload = {
            "proxyAlive": True,
            "tunUp": False,
            "activeProxyDigest": "012345abcdef",
            "cliAccountEmail": "person@example.invalid",
            "userID": "private-user-id",
            "machineID": "private-machine-id",
            "settingsEnv": {"CUSTOM_VAR": "private value"},
        }
        self.assertEqual(ccmonitor.parse_audit(json.dumps(payload)), {
            "proxyAlive": True, "tunUp": False, "activeProxyDigest": "012345abcdef",
        })

    def test_reports_reject_unknown_status_without_echoing_raw_values(self):
        payload = {"proxyAlive": False, "tunUp": False, "activeProxyDigest": ""}
        for key, value in (("proxyAlive", "private value"), ("tunUp", 1), ("tunUp", None)):
            with self.subTest(key=key, value=value):
                with self.assertRaises(ValueError) as error:
                    ccmonitor.parse_audit(json.dumps(dict(payload, **{key: value})))
                self.assertNotIn("private value", str(error.exception))
        with self.assertRaises(ValueError):
            ccmonitor.parse_audit('{"cliAccountEmail":"person@example.invalid"}')

    def test_malformed_stdout_never_becomes_a_diagnostic_error_message(self):
        for output in ("person@example.invalid", "[]", ""):
            with self.subTest(output=output), self.assertRaises(ValueError) as error:
                ccmonitor.parse_audit(output)
            self.assertNotIn("person@example.invalid", str(error.exception))

    def test_node_digest_never_becomes_a_node_name_or_address(self):
        payload = {"proxyAlive": True, "tunUp": True, "activeProxyDigest": "node.private.example"}
        try:
            result = ccmonitor.parse_audit(json.dumps(payload))
        except ValueError as exc:
            self.assertNotIn(payload["activeProxyDigest"], str(exc))
        else:
            self.assertEqual(result["activeProxyDigest"], "")

    def make_bundle(self, root):
        bundle = Path(root) / "CCMonitor.app"
        digests = {}
        for name in ccmonitor.FILES:
            path = bundle / "Contents" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            data = name.encode()
            if name == "Info.plist":
                data = plistlib.dumps({
                    "CFBundleIdentifier": "local.ccmonitor",
                    "CFBundleExecutable": "CCMonitor",
                    "CFBundleShortVersionString": "1.0.4",
                    "CFBundleVersion": "1.0.4",
                    "LSMinimumSystemVersion": "14.0",
                })
            path.write_bytes(data)
            path.chmod(0o755)
            digests[name] = hashlib.sha256(data).hexdigest()
        return bundle, digests

    def test_tampered_companion_fails_validation_before_launch(self):
        with tempfile.TemporaryDirectory() as tmp:
            app, digests = self.make_bundle(tmp)
            with patch.object(ccmonitor, "FILES", digests), patch.object(ccmonitor, "supported", return_value=True):
                ccmonitor.validate_app(app)
                for filename in ("Resources/scripts/clash-standard.py", "Resources/scripts/cli-guard.sh",
                                 "MacOS/CCMonitor"):
                    path = app / "Contents" / filename
                    original = path.read_bytes()
                    path.write_bytes(b"replaced")
                    with self.subTest(filename=filename), patch("subprocess.run") as run:
                        with self.assertRaises((RuntimeError, ValueError)):
                            ccmonitor.open_panel(app)
                        run.assert_not_called()
                    path.write_bytes(original)

    def test_audit_executes_only_network_sections_and_omits_private_output(self):
        # Exercise an actual child Python with the structure of the pinned helper.
        # The excluded sections deliberately fail if the full helper ever runs.
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "profiles.yaml").write_text("chosen: private-node", encoding="utf-8")
            guard = (
                "    CLI_SCRIPT_DIR=placeholder\n"
                "import json\nfrom pathlib import Path\n"
                f"clash_dir = Path({str(root)!r})\n"
                'proxy_alive, tun_up, proxy_mode = True, False, "clash-verge"\n'
                "# 2. Clash other probes\n"
                "raise RuntimeError('private-keychain-probe')\n"
                'prof_yaml = clash_dir / "profiles.yaml"\n'
                'if prof_yaml.is_file():\n    digest_src.append(prof_yaml.read_text())\n'
                "if std_mod is not None:\n    raise RuntimeError('private-controller')\n"
            ).encode()
            with patch.object(ccmonitor, "validate_app", return_value=guard):
                result = ccmonitor.audit(root / "CCMonitor.app")
            self.assertEqual(result, {
                "proxyAlive": True,
                "tunUp": False,
                "activeProxyDigest": hashlib.sha256(b"chosen: private-node").hexdigest()[:12],
            })

    def test_launch_isolates_environment_and_hides_failed_probe_output(self):
        failed_result = subprocess.CompletedProcess([], 1, stdout=b"private.stdout", stderr=b"private.stderr")
        with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "fixture-token", "PYTHONPATH": "/bad"}), \
             patch.object(ccmonitor, "validate_app", return_value=b""), \
             patch.object(ccmonitor, "_network_probe", return_value="print(0)"), \
             patch.object(ccmonitor.subprocess, "run", return_value=failed_result) as run, \
             self.assertRaises(RuntimeError) as error:
            ccmonitor.audit(Path("CCMonitor.app"))
        args, kwargs = run.call_args
        self.assertEqual(args[0], [sys.executable, "-I", "-S", "-B", "-"])
        self.assertEqual(kwargs["env"]["CLI_MONITOR_SKIP_KEYCHAIN"], "1")
        self.assertNotIn("ANTHROPIC_API_KEY", kwargs["env"])
        self.assertNotIn("PYTHONPATH", kwargs["env"])
        self.assertEqual(kwargs["stderr"], subprocess.DEVNULL)
        self.assertNotIn("private.", str(error.exception))

    def test_menu_compares_saved_choice_only_within_current_session(self):
        baseline = {"proxyAlive": True, "tunUp": False, "activeProxyDigest": "aaaaaaaaaaaa"}
        changed = dict(baseline, activeProxyDigest="bbbbbbbbbbbb")
        unknown = dict(baseline, activeProxyDigest="")
        with patch.object(ccmonitor, "supported", return_value=True), \
             patch.object(ccmonitor, "locate_app", return_value=Path("CCMonitor.app")), \
             patch.object(ccmonitor, "audit", side_effect=[baseline, baseline, changed, unknown]), \
             patch("builtins.input", side_effect=["1", "1", "1", "1", "0"]), \
             redirect_stdout(io.StringIO()) as output:
            ccmonitor.monitor_menu()
        summary = output.getvalue()
        for note in ("基线", "与上次采样一致", "已变化", "未知"):
            self.assertIn(note, summary)
        self.assertNotIn("aaaaaaaaaaaa", summary)
        self.assertNotIn("bbbbbbbbbbbb", summary)

    def test_unsupported_host_never_runs_the_audit_or_panel(self):
        with patch.object(ccmonitor, "supported", return_value=False), \
             patch.object(ccmonitor, "audit") as audit, \
             patch.object(ccmonitor, "open_panel") as open_panel, \
             patch("builtins.input", return_value="0"), redirect_stdout(io.StringIO()):
            ccmonitor.monitor_menu()
        audit.assert_not_called()
        open_panel.assert_not_called()

    def test_back_from_menu_never_runs_the_audit_or_panel(self):
        with patch.object(ccmonitor, "supported", return_value=True), \
             patch.object(ccmonitor, "locate_app", return_value=Path("/Applications/CCMonitor.app")), \
             patch.object(ccmonitor, "audit") as audit, \
             patch.object(ccmonitor, "open_panel") as open_panel, \
             patch("builtins.input", return_value="0"), redirect_stdout(io.StringIO()):
            ccmonitor.monitor_menu()
        audit.assert_not_called()
        open_panel.assert_not_called()

    def test_no_installation_leaves_audit_unavailable(self):
        with patch.object(ccmonitor, "supported", return_value=True), \
             patch.object(ccmonitor, "locate_app", return_value=None), \
             patch.object(ccmonitor, "audit") as audit, \
             patch.object(ccmonitor, "open_panel") as open_panel, \
             patch("builtins.input", side_effect=["1", "0"]), redirect_stdout(io.StringIO()):
            ccmonitor.monitor_menu()
        audit.assert_not_called()
        open_panel.assert_not_called()
