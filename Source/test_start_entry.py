"""Exercise the distributed shell entry with a temporary extracted bundle."""
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest


HERE = Path(__file__).resolve().parent
ENTRY = HERE / "Start.command"


class StartEntryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.root = self.directory / "Extracted Red Magic"
        self.tools = self.root / "Red Magic Launcher.app/Contents/Resources/tools"
        self.tools.mkdir(parents=True)
        self.start = self.root / "Start.command"
        self.start.write_bytes(ENTRY.read_bytes())
        # A stale loose copy or a Python startup hook must never run.
        self.marker = self.directory / "wrong-entry"
        self.poison = self.directory / "python-startup"
        self.poison.mkdir()
        (self.root / "red_magic.py").write_text(f"open({str(self.marker)!r},'w').close()\n")
        (self.poison / "sitecustomize.py").write_text(f"open({str(self.marker)!r},'w').close()\n")
        (self.tools / "red_magic.py").write_text(
            "import sys\n"
            "assert sys.flags.isolated and sys.flags.no_site\n"
            "print('BUNDLE', repr(sys.argv[1:]))\n"
        )
        self.flags = self.directory / "bootstrap-flags"
        self.ready = self.directory / "installed"
        self.helper = self.tools / "runtime_setup.sh"
        self.helper.write_text(
            'set -eu\n[[ "$#" = 1 ]] || exit 3\n'
            + "printf '%s\\n' \"$1\" >> " + shlex.quote(str(self.flags)) + "\n"
            + 'case "$1" in\n--path) test -f ' + shlex.quote(str(self.ready)) +
            " || exit 1; printf '%s\\n' " + shlex.quote(sys.executable) + ";;\n"
            + "--install) touch " + shlex.quote(str(self.ready)) + ";;\n*) exit 4;;\nesac\n"
        )
        self.home = self.directory / "test-home"
        self.home.mkdir()
        self.env = {"HOME": str(self.home), "PATH": "/bin:/usr/bin",
                    "PYTHONPATH": str(self.poison),
                    "PYTHONUSERBASE": str(self.poison),
                    "PYTHONSTARTUP": str(self.poison / "sitecustomize.py")}

    def test_zip_root_prefers_app_resources_and_isolates_startup(self):
        self.ready.touch()
        proc = subprocess.run(["/bin/bash", str(self.start), "inspect"],
                              cwd=self.poison, env=self.env, capture_output=True, text=True, timeout=8)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("BUNDLE ['inspect']", proc.stdout)
        self.assertEqual(self.flags.read_text().splitlines(), ["--path"])
        self.assertFalse(self.marker.exists())

    def test_first_run_installs_then_rechecks_the_exact_helper(self):
        # The build Mac already has system Python. Hide *only* the system candidates in
        # this fixture so the unchanged first-run prompt can run on every developer Mac.
        source = self.start.read_text()
        lines = [line for line in source.splitlines()
                 if line.lstrip().startswith('for p in "$bundled" ')]
        self.assertEqual(len(lines), 1, "Update the OS availability fixture for the changed runtime search.")
        self.start.write_text(source.replace(lines[0], '    for p in "$bundled"; do'))
        master, slave = os.openpty()
        try:
            with subprocess.Popen(["/bin/bash", str(self.start)], cwd=self.poison,
                                  env=self.env, stdin=slave, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, text=True) as proc:
                os.write(master, b"y\n")
                try:
                    stdout, stderr = proc.communicate(timeout=8)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.communicate()
                    raise
            self.assertEqual(proc.returncode, 0, stderr)
            self.assertIn("BUNDLE []", stdout)
            self.assertEqual(self.flags.read_text().splitlines(), ["--path", "--install", "--path"])
            self.assertFalse(self.marker.exists())
        finally:
            os.close(slave)
            os.close(master)
