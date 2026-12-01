import subprocess
import tempfile
import unittest
from pathlib import Path


SETUP = Path(__file__).resolve().with_name("runtime_setup.sh")


class BootstrapTests(unittest.TestCase):
    def shell(self, home, body):
        return subprocess.run(["/bin/bash", "-c", 'source "$1"\n' + body, "test", str(SETUP)],
                              env={"HOME": home, "PATH": "/usr/bin:/bin"}, capture_output=True, text=True)

    def test_probe_absence_is_readonly(self):
        with tempfile.TemporaryDirectory() as home:
            result = self.shell(home, "setup_main --path")
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(list(Path(home).iterdir()), [])

    def test_wrong_archive_bytes_or_digest_rejected(self):
        with tempfile.TemporaryDirectory() as home:
            result = self.shell(home, '''cd "$HOME"
printf foo > fixture
ARCHIVE_BYTES=3
ARCHIVE_SHA=2c26b46b68ffc68ff99b453c1d30413413422d706483bfa0f98a5e886266e7ae
check_archive fixture
printf bar > fixture
if check_archive fixture; then exit 7; fi
ARCHIVE_BYTES=20
! check_archive fixture''')
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_pinned_release_metadata(self):
        with tempfile.TemporaryDirectory() as home:
            result = self.shell(home, '''[[ "$ARCHIVE_SHA" = "73f1ed14486aa278d331e95f7d6d452f5cfb69d90b418e26e62fd4846d53557d" && "$ARCHIVE_BYTES" = "27111938" && "$ARCHIVE_URL" == "https://github.com/astral-sh/python-build-standalone/releases/download/20261110/cpython-3.11.18%2B20261110-aarch64-apple-darwin-install_only.tar.gz" ]]''')
            self.assertEqual(result.returncode, 0)

    def test_incomplete_install_preserves_existing_tree_and_no_partial_release(self):
        with tempfile.TemporaryDirectory() as home:
            r = self.shell(home, '''/bin/mkdir -p "$RUNTIME_DIR"
fetch_archive() { printf bad > "$1"; }
if install_locked; then exit 5; fi
[[ ! -e "$DEST" ]]
[[ -z "$(/usr/bin/find "$RUNTIME_DIR" -mindepth 1 -maxdepth 1)" ]]
/bin/mkdir "$DEST"
printf original > "$DEST/user-file"
if install_locked; then exit 6; fi
[[ "$(<"$DEST/user-file")" == "original" ]]''')
            self.assertEqual(r.returncode, 0, r.stderr)

    def test_complete_fixture_published_and_reused(self):
        with tempfile.TemporaryDirectory() as home:
            r = self.shell(home, '''/bin/mkdir -p "$RUNTIME_DIR" "$HOME/fixture/python"
printf license > "$HOME/fixture/python/LICENSE"
fetch_archive() { /usr/bin/tar -czf "$1" -C "$HOME/fixture" python; }
check_archive() { return 0; }
probe() { [[ "$(<"$1/LICENSE")" = license ]]; }
install_locked
fetch_archive() { return 5; }
install_locked
[[ "$(<"$DEST/LICENSE")" = license ]]''')
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(len(r.stdout.splitlines()), 2)
