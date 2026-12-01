import tempfile
import json
import unittest
from pathlib import Path
from unittest.mock import patch
import cleanup_wizard as wizard

class CleanupTests(unittest.TestCase):
    def test_audit_lists_only_whitelist_and_rejects_symlinks(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d).resolve()
            (home/'.claude').mkdir()
            (home/'.claude/cache').mkdir()
            (home/'.claude/projects').mkdir()
            (home/'.claude/telemetry').symlink_to(home/'.claude/projects')
            targets = wizard.audit(home)
            self.assertEqual(targets, [home/'.claude/cache'])

    def test_cleanup_backs_up_then_moves_only_cache(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d).resolve()
            (home/'.claude/cache').mkdir(parents=True)
            (home/'.claude/cache/temp').write_text('cache')
            (home/'.claude/skills').mkdir()
            (home/'.claude/skills/rule').write_text('keep')
            (home/'.claude.json').write_text('account state')
            (home/'.Trash').mkdir()
            with patch('cleanup_wizard.sys.stdin.isatty', return_value=True), patch('cleanup_wizard.claude_running', return_value=False), patch('builtins.input', return_value='CONFIRM'):
                wizard.cleanup(home)
            self.assertFalse((home/'.claude/cache').exists())
            self.assertEqual((home/'.claude/skills/rule').read_text(), 'keep')
            backup = next((home/'ClaudeBackups').iterdir())
            self.assertEqual((backup/'dot-claude/cache/temp').read_text(), 'cache')
            self.assertEqual((backup/'claude.json').read_text(), 'account state')
            mapping = json.loads((backup/'cleanup-manifest.json').read_text())
            self.assertEqual(mapping['items'][0]['source'], str(home/'.claude/cache'))
            self.assertEqual(mapping['items'][0]['state'], 'moved')
            self.assertEqual(next((home/'.Trash').iterdir()).joinpath('0-cache/temp').read_text(), 'cache')

    def test_cancel_preserves_verified_backup_without_moving(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d).resolve()
            (home/'.claude/cache').mkdir(parents=True)
            (home/'.claude/cache/temp').write_text('cache')
            (home/'.Trash').mkdir()
            with patch('cleanup_wizard.sys.stdin.isatty', return_value=True), patch('cleanup_wizard.claude_running', return_value=False), patch('builtins.input', return_value='no'):
                wizard.cleanup(home)
            backup = next((home/'ClaudeBackups').iterdir())
            self.assertEqual((backup/'dot-claude/cache/temp').read_text(), 'cache')
            self.assertTrue((home/'.claude/cache/temp').exists())
            self.assertEqual(list((home/'.Trash').iterdir()), [])

    def test_failure_reports_partial_and_keeps_restore_manifest(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d).resolve()
            (home/'.claude/cache').mkdir(parents=True)
            (home/'.claude/usage.jsonl').write_text('usage')
            (home/'.Trash').mkdir()
            real_move = wizard.shutil.move
            def fail_second(src, dst):
                if src.endswith('usage.jsonl'):
                    raise OSError('simulated failure')
                return real_move(src, dst)
            with patch('cleanup_wizard.sys.stdin.isatty', return_value=True), patch('cleanup_wizard.claude_running', return_value=False), patch('builtins.input', return_value='CONFIRM'), patch('cleanup_wizard.shutil.move', side_effect=fail_second):
                with self.assertRaisesRegex(RuntimeError, '部分完成'):
                    wizard.cleanup(home)
            backup = next((home/'ClaudeBackups').iterdir())
            mapping = json.loads((backup/'cleanup-manifest.json').read_text())
            self.assertEqual(mapping['status'], 'partial')
            self.assertEqual([x['state'] for x in mapping['items']], ['moved', 'pending'])
            self.assertTrue((home/'.claude/usage.jsonl').exists())

    def test_identifies_common_claude_executables(self):
        samples = [
            ('/Users/me/.local/share/claude/versions/2.1.10', ''),
            ('/Applications/Claude.app/Contents/MacOS/Claude', ''),
            ('/usr/local/bin/claude', ''),
            ('/usr/local/bin/node', 'node /usr/local/lib/node_modules/@anthropic-ai/claude-code/cli.js --help'),
            ('/usr/local/bin/node', 'node /Users/me/Some Folder/node_modules/@anthropic-ai/claude-code/cli.js'),
        ]
        for executable, args in samples:
            with self.subTest(executable=executable, args=args):
                self.assertTrue(wizard.is_claude_process(executable, args))

    def test_does_not_mark_unrelated_processes(self):
        for executable, args in [('/usr/bin/python3', 'python3 app.py claude'), ('/usr/local/bin/node', 'node /code/myapp.js claude'), ('/Applications/Slack.app/Contents/MacOS/Slack', '')]:
            with self.subTest(executable=executable, args=args):
                self.assertFalse(wizard.is_claude_process(executable, args))

    def test_process_listing_scoped_to_current_uid_and_handles_spaced_paths(self):
        from types import SimpleNamespace
        listing = SimpleNamespace(stdout='123 /Applications/Some Folder/Claude.app/Contents/MacOS/Claude\n', stderr='', returncode=0)
        with patch('cleanup_wizard.subprocess.run', return_value=listing) as run:
            self.assertTrue(wizard.claude_running())
        self.assertEqual(run.call_args.args[0][:3], ['ps', '-u', str(wizard.os.getuid())])

    def test_restore_recovers_moved_files_and_is_repeatable(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d).resolve()
            (home/'.claude/cache').mkdir(parents=True)
            (home/'.claude/cache/file').write_text('old')
            (home/'.Trash').mkdir()
            with patch('cleanup_wizard.sys.stdin.isatty', return_value=True), patch('cleanup_wizard.claude_running', return_value=False), patch('builtins.input', return_value='CONFIRM'):
                wizard.cleanup(home)
                backup = next((home/'ClaudeBackups').iterdir())
                wizard.restore(backup, home)
                wizard.restore(backup, home)
            self.assertEqual((home/'.claude/cache/file').read_text(), 'old')

    def test_restore_never_overwrites_existing_target(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d).resolve()
            (home/'.claude/cache').mkdir(parents=True)
            (home/'.Trash').mkdir()
            with patch('cleanup_wizard.sys.stdin.isatty', return_value=True), patch('cleanup_wizard.claude_running', return_value=False), patch('builtins.input', return_value='CONFIRM'):
                wizard.cleanup(home)
                backup = next((home/'ClaudeBackups').iterdir())
                (home/'.claude/cache').mkdir()
                (home/'.claude/cache/new').write_text('keep')
                with self.assertRaises(RuntimeError): wizard.restore(backup, home)
                self.assertEqual((home/'.claude/cache/new').read_text(), 'keep')

    def test_restore_rejects_untrusted_manifest_path(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d).resolve()
            (home/'.claude/cache').mkdir(parents=True)
            (home/'.Trash').mkdir()
            with patch('cleanup_wizard.sys.stdin.isatty', return_value=True), patch('cleanup_wizard.claude_running', return_value=False), patch('builtins.input', return_value='CONFIRM'):
                wizard.cleanup(home)
                backup = next((home/'ClaudeBackups').iterdir())
                manifest = backup/'cleanup-manifest.json'
                data = json.loads(manifest.read_text())
                data['items'][0]['source'] = str(home/'some-important-file')
                manifest.write_text(json.dumps(data))
                with self.assertRaises(RuntimeError): wizard.restore(backup, home)

    def test_backup_refuses_insufficient_disk_before_creating_any_copy(self):
        from collections import namedtuple
        with tempfile.TemporaryDirectory() as d:
            home = Path(d).resolve()
            (home/'.claude').mkdir()
            (home/'.claude.json').write_bytes(b'large')
            Usage = namedtuple('Usage', 'total used free')
            with patch('cleanup_wizard.shutil.disk_usage', return_value=Usage(100, 100, 0)):
                with self.assertRaisesRegex(RuntimeError, '空间'):
                    wizard.backup(home)
            self.assertFalse((home/'ClaudeBackups').exists())

    def test_backup_failure_reports_partial_path(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d).resolve()
            (home/'.claude').mkdir()
            with patch('cleanup_wizard.shutil.copytree', side_effect=OSError('simulated')):
                with self.assertRaisesRegex(RuntimeError, '未完成备份'):
                    wizard.backup(home)
            self.assertEqual(len(list((home/'ClaudeBackups').iterdir())), 1)

    def test_restore_refuses_symlinked_original_parent(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d).resolve()
            (home/'.claude/cache').mkdir(parents=True)
            (home/'.Trash').mkdir()
            with patch('cleanup_wizard.sys.stdin.isatty', return_value=True), patch('cleanup_wizard.claude_running', return_value=False), patch('builtins.input', return_value='CONFIRM'):
                wizard.cleanup(home)
                backup = next((home/'ClaudeBackups').iterdir())
                (home/'.claude').rename(home/'.claude-old')
                (home/'other').mkdir()
                (home/'.claude').symlink_to(home/'other', target_is_directory=True)
                with self.assertRaises(RuntimeError): wizard.restore(backup, home)
                self.assertFalse((home/'other/cache').exists())

    def test_partial_restore_can_resume_after_conflict_is_removed(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d).resolve()
            (home/'.claude/cache').mkdir(parents=True)
            (home/'.claude/usage.jsonl').write_text('old')
            (home/'.Trash').mkdir()
            with patch('cleanup_wizard.sys.stdin.isatty', return_value=True), patch('cleanup_wizard.claude_running', return_value=False), patch('builtins.input', return_value='CONFIRM'):
                wizard.cleanup(home)
                backup = next((home/'ClaudeBackups').iterdir())
                (home/'.claude/usage.jsonl').write_text('new')
                with self.assertRaises(RuntimeError): wizard.restore(backup, home)
                self.assertTrue((home/'.claude/cache').exists())
                self.assertEqual((home/'.claude/usage.jsonl').read_text(), 'new')
                (home/'.claude/usage.jsonl').unlink()
                wizard.restore(backup, home)
                self.assertEqual((home/'.claude/usage.jsonl').read_text(), 'old')

    def test_cleanup_blocks_non_tty(self):
        with tempfile.TemporaryDirectory() as d:
            with patch('cleanup_wizard.sys.stdin.isatty', return_value=False):
                with self.assertRaises(RuntimeError):
                    wizard.cleanup(Path(d))

    def test_cleanup_blocks_running_claude(self):
        with tempfile.TemporaryDirectory() as d:
            with patch('cleanup_wizard.sys.stdin.isatty', return_value=True), patch('cleanup_wizard.claude_running', return_value=True):
                with self.assertRaises(RuntimeError):
                    wizard.cleanup(Path(d))

if __name__ == '__main__':
    unittest.main()
