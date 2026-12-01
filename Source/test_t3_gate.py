import hashlib
import os
import pathlib
import secrets
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import t3_gate


class T3GateTests(unittest.TestCase):
    def test_challenge_binds_nonce_and_expires(self):
        ticket = secrets.token_hex(16)
        secret = secrets.token_hex(32)
        digest = hashlib.sha256((ticket + ":" + secret).encode()).hexdigest()
        result = "RM3:" + ticket + ":thread-9:" + secret
        self.assertEqual(t3_gate.verify(ticket, digest, result, 0), "thread-9")
        self.assertIsNone(t3_gate.verify(ticket, digest, result, 600))
        self.assertIsNone(t3_gate.verify(ticket, digest, "已验证", 0))
        self.assertIsNone(t3_gate.verify("aa", digest, result, 0))
        self.assertIsNone(t3_gate.verify(ticket, "0" * 64, result, 0))

    def test_command_reads_only_private_token_and_requires_thread(self):
        ticket = secrets.token_hex(16)
        value = secrets.token_hex(32)
        with tempfile.TemporaryDirectory() as temp:
            d = pathlib.Path(temp)
            probe = d / "probe"
            probe.write_text(value)
            probe.chmod(0o600)
            source = shlex.split(t3_gate.thread_command(ticket))[2]
            source = source.replace("/tmp/red-magic-t3-" + ticket, str(d))
            # Simulate the guest OS only. File access, ownership and child env are real.
            source = "import platform; platform.system=lambda:'Linux'\n" + source
            env = {**os.environ, "T3CODE_THREAD_ID": "test-thread", "CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": "test-session"}
            run = lambda: subprocess.run([sys.executable, "-c", source], env=env, capture_output=True, text=True)
            out = run()
            self.assertEqual(out.returncode, 0, out.stderr)
            commitment = hashlib.sha256((ticket + ":" + value).encode()).hexdigest()
            self.assertEqual(t3_gate.verify(ticket, commitment, out.stdout, 1), "test-thread")
            env.pop("T3CODE_THREAD_ID")
            self.assertNotEqual(run().returncode, 0)
            env["T3CODE_THREAD_ID"] = "ok"
            env.pop("CLAUDE_CODE_CHILD_SESSION", None)
            env.pop("CLAUDE_CODE_SESSION_ID")
            self.assertNotEqual(run().returncode, 0)
            env["CLAUDE_CODE_CHILD_SESSION"] = "1"
            self.assertEqual(run().returncode, 0)
            env["CLAUDE_CODE_SESSION_ID"] = "test-session"
            probe.chmod(0o644)
            self.assertNotEqual(run().returncode, 0)

    def test_menu_rejects_self_report(self):
        with mock.patch("builtins.input", side_effect=["", "通过"]), mock.patch("builtins.print"):
            self.assertFalse(t3_gate.t3_menu())


if __name__ == "__main__":
    unittest.main()
