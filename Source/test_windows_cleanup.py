import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import windows_cleanup as wc

class WindowsCleanupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name).resolve()
        self.claude = self.home / '.claude'
        (self.claude / 'debug').mkdir(parents=True)
        (self.claude / 'projects').mkdir()
        (self.claude / 'stats-cache.json').write_text('cache')
        (self.claude / 'debug' / 'one.log').write_text('log')
        (self.claude / 'projects' / 'chat.jsonl').write_text('private chat')
        (self.home / '.claude.json').write_text('credential')
    def tearDown(self): self.tmp.cleanup()
    def test_allowlist_skips_transcripts_credentials_and_links(self):
        (self.claude / 'debug' / 'linked.txt').symlink_to(self.home / '.claude.json')
        found = wc.audit(self.home)
        self.assertEqual(set(found), {self.claude/'stats-cache.json', self.claude/'debug'/'one.log'})
    def test_prepare_then_cancel_does_not_quarantine(self):
        session = wc.prepare(self.home)
        self.assertEqual((self.claude/'stats-cache.json').read_text(), 'cache')
        self.assertFalse((session/'quarantine'/'0').exists())
        self.assertFalse(any(p.name in {'chat.jsonl', '.claude.json'} for p in session.rglob('*')))
    def test_cleanup_and_idempotent_recovery(self):
        session = wc.prepare(self.home)
        wc.quarantine(session, self.home)
        self.assertFalse((self.claude/'stats-cache.json').exists())
        wc.restore(session, self.home)
        wc.restore(session, self.home)
        self.assertEqual((self.claude/'stats-cache.json').read_text(), 'cache')
        self.assertEqual((self.claude/'projects'/'chat.jsonl').read_text(), 'private chat')
    def test_restore_never_overwrites(self):
        session = wc.prepare(self.home)
        wc.quarantine(session, self.home)
        (self.claude/'stats-cache.json').write_text('new')
        with self.assertRaises(RuntimeError): wc.restore(session, self.home)
        self.assertEqual((self.claude/'stats-cache.json').read_text(), 'new')
        (self.claude/'stats-cache.json').unlink()
        wc.restore(session, self.home)
        self.assertEqual((self.claude/'stats-cache.json').read_text(), 'cache')
    def test_tampered_manifest_refuses_outside_paths(self):
        session = wc.prepare(self.home)
        wc.quarantine(session, self.home)
        m = session/'manifest.json'
        data = json.loads(m.read_text())
        data['items'][0]['relative'] = '../.claude.json'
        m.write_text(json.dumps(data))
        with self.assertRaises(RuntimeError): wc.restore(session, self.home)
    def test_partial_quarantine_can_restore_finished_files(self):
        session = wc.prepare(self.home)
        (self.claude/'stats-cache.json').write_text('changed')
        with self.assertRaises(RuntimeError): wc.quarantine(session, self.home)
        wc.restore(session, self.home)
        self.assertEqual((self.claude/'debug'/'one.log').read_text(), 'log')
        self.assertEqual((self.claude/'stats-cache.json').read_text(), 'changed')
    def test_reparse_ancestor_rejected(self):
        (self.claude/'debug'/'one.log').unlink()
        (self.claude/'debug').rmdir()
        outside = self.home/'other'
        outside.mkdir()
        (self.claude/'debug').symlink_to(outside, target_is_directory=True)
        with self.assertRaises(RuntimeError): wc.audit(self.home)
    def test_change_after_backup_stops_removal(self):
        session = wc.prepare(self.home)
        (self.claude/'stats-cache.json').write_text('changed')
        with self.assertRaises(RuntimeError): wc.quarantine(session, self.home)
        self.assertEqual((self.claude/'stats-cache.json').read_text(), 'changed')

if __name__ == '__main__': unittest.main()
