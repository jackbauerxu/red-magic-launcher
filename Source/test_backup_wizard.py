import json, pathlib, tempfile, unittest, zipfile
from backup_wizard import create_backup, inspect_backup, restore_backup

class BackupTests(unittest.TestCase):
    def test_backup_with_attachments_excludes_credentials_and_symlink(self):
        with tempfile.TemporaryDirectory() as t:
            d=pathlib.Path(t); src=d/'source'; (src/'skills'/'foo').mkdir(parents=True)
            (src/'CLAUDE.md').write_text('rule')
            (src/'skills'/'foo'/'SKILL.md').write_text('skill')
            (src/'skills'/'foo'/'helper.py').write_text('code')
            (src/'skills'/'foo'/'.env').write_text('secret')
            (src/'skills'/'foo'/'escape').symlink_to('/etc/passwd')
            result=create_backup(src,d/'backup.zip',True,['foo'])
            with zipfile.ZipFile(d/'backup.zip') as z:
                self.assertEqual(set(z.namelist()), {'manifest.json','CLAUDE.md','skills/foo/SKILL.md','skills/foo/helper.py'})
            self.assertGreaterEqual(len(result['skipped']),2)
            self.assertEqual(len(inspect_backup(d/'backup.zip')['files']),3)
            out=d/'out'; result=restore_backup(d/'backup.zip',out)
            self.assertEqual((out/'skills'/'foo'/'helper.py').read_text(),'code')
    def test_existing_files_are_never_overwritten(self):
        with tempfile.TemporaryDirectory() as t:
            d=pathlib.Path(t); src=d/'source'; src.mkdir(); (src/'CLAUDE.md').write_text('new')
            create_backup(src,d/'backup.zip',True,[])
            out=d/'out'; out.mkdir(); (out/'CLAUDE.md').write_text('old')
            with self.assertRaises(FileExistsError): restore_backup(d/'backup.zip',out)
            self.assertEqual((out/'CLAUDE.md').read_text(),'old')
    def test_tampering_rejected_before_writes(self):
        with tempfile.TemporaryDirectory() as t:
            d=pathlib.Path(t); z=d/'bad.zip'
            with zipfile.ZipFile(z,'w') as f:
                f.writestr('manifest.json',json.dumps({'version':1,'files':[{'path':'../escape','size':1,'sha256':'0'*64}]}))
                f.writestr('../escape','x')
            with self.assertRaises(ValueError): restore_backup(z,d/'out')
            self.assertFalse((d/'out').exists())

if __name__=='__main__': unittest.main()

class CompatibilityTests(unittest.TestCase):
    def test_legacy_preview_zip_and_execute_bit(self):
        import os
        with tempfile.TemporaryDirectory() as t:
            d=pathlib.Path(t); legacy=d/'old.zip'
            with zipfile.ZipFile(legacy,'w') as f:
                f.writestr('CLAUDE.md','rules'); f.writestr('skills/a/SKILL.md','skill')
            report=inspect_backup(legacy)
            self.assertTrue(report['legacy'])
            restore_backup(legacy,d/'restored')
            src=d/'src'; (src/'skills'/'a').mkdir(parents=True)
            script=src/'skills'/'a'/'helper.sh'; script.write_text('#!/bin/sh\n'); script.chmod(0o755)
            create_backup(src,d/'new.zip',False,['a'])
            restore_backup(d/'new.zip',d/'out')
            self.assertEqual((d/'out'/'skills'/'a'/'helper.sh').stat().st_mode & 0o777,0o700)
    def test_legacy_rejects_attachments_and_malformed_manifest(self):
        with tempfile.TemporaryDirectory() as t:
            d=pathlib.Path(t); legacy=d/'old.zip'
            with zipfile.ZipFile(legacy,'w') as f: f.writestr('skills/a/other.py','x')
            with self.assertRaises(ValueError): inspect_backup(legacy)
            with zipfile.ZipFile(legacy,'w') as f: f.writestr('manifest.json','[]')
            with self.assertRaises(ValueError): inspect_backup(legacy)

class SelectionTests(unittest.TestCase):
    def test_restore_one_file_even_if_other_file_conflicts(self):
        with tempfile.TemporaryDirectory() as t:
            root=pathlib.Path(t); src=root/'src'; (src/'skills'/'a').mkdir(parents=True)
            (src/'skills'/'a'/'SKILL.md').write_text('new')
            (src/'skills'/'a'/'helper.py').write_text('helper')
            create_backup(src,root/'b.zip',False,['a'])
            target=root/'dest'; (target/'skills'/'a').mkdir(parents=True)
            (target/'skills'/'a'/'SKILL.md').write_text('original')
            from backup_wizard import conflicts_for
            conflicts=conflicts_for(target,['skills/a/SKILL.md','skills/a/helper.py'])
            self.assertEqual(conflicts,['skills/a/SKILL.md'])
            restore_backup(root/'b.zip',target,['skills/a/helper.py'])
            self.assertEqual((target/'skills'/'a'/'SKILL.md').read_text(),'original')
            self.assertEqual((target/'skills'/'a'/'helper.py').read_text(),'helper')

    def test_failure_rolls_back_new_file(self):
        from unittest.mock import patch
        import os
        with tempfile.TemporaryDirectory() as t:
            root=pathlib.Path(t); src=root/'src'; (src/'skills'/'a').mkdir(parents=True)
            (src/'skills'/'a'/'SKILL.md').write_text('one'); (src/'skills'/'a'/'helper.py').write_text('two')
            create_backup(src,root/'b.zip',False,['a'])
            target=root/'out'; target.mkdir()
            original=os.open
            def fail_second(path, flags, *args, **kwargs):
                if str(path).endswith('helper.py') and flags & os.O_CREAT: raise OSError('simulated failure')
                return original(path, flags, *args, **kwargs)
            with patch('backup_wizard.os.open',side_effect=fail_second):
                with self.assertRaises(OSError): restore_backup(root/'b.zip',target)
            self.assertEqual(list(target.rglob('*')),[])
