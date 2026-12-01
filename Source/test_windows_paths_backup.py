import pathlib, tempfile, unittest, zipfile
from unittest.mock import patch
import mac_paths as m
import backup_wizard as b

class WindowsPortableTests(unittest.TestCase):
    def test_user_quoted_path_preserved_and_unquoted_for_new_files(self):
        self.assertEqual(m.parse_path_input('"C:\\Users\\User Name\\new.zip"', 'win32'), 'C:\\Users\\User Name\\new.zip')
        self.assertEqual(m.parse_path_input('C:\\Users\\User Name\\new.zip', 'win32'), 'C:\\Users\\User Name\\new.zip')
    def test_forbidden_windows_path_names(self):
        for item in ('skills/a/con.txt','skills/a/x:evil','skills/a/NUL','skills/a/name.','skills/a/x?y','skills/a/AUX.txt','skills/a/name '):
            self.assertFalse(b.safe_path(item),item)
        self.assertTrue(b.safe_path('skills/a/附件 Folder/read me.md'))
    def test_casefold_collisions_in_legacy_zip_rejected(self):
        with tempfile.TemporaryDirectory() as t:
            z=pathlib.Path(t)/'old.zip'
            with zipfile.ZipFile(z,'w') as f:
                f.writestr('skills/A/SKILL.md','A'); f.writestr('skills/a/SKILL.md','B')
            with self.assertRaises(ValueError): b.inspect_backup(z)
    def test_publish_existing_identical_file_and_conflict(self):
        with tempfile.TemporaryDirectory() as t:
            folder=pathlib.Path(t)
            m.publish_project_file(folder,'agent.py',b'hello\r\n')
            m.publish_project_file(folder,'agent.py',b'hello\r\n')
            with self.assertRaises(ValueError): m.publish_project_file(folder,'agent.py',b'other')
            self.assertEqual((folder/'agent.py').read_bytes(),b'hello\r\n')

    def test_case_alias_directory_names_rejected(self):
        self.assertFalse(b.portable_names_valid(['skills/Foo/a','skills/foo/b']))
        self.assertTrue(b.portable_names_valid(['skills/Foo/a','skills/Foo/b']))
    def test_reparse_attribute_is_rejected(self):
        from types import SimpleNamespace
        import stat
        with patch.object(m.os,'lstat',return_value=SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=0x400)):
            self.assertTrue(m.is_link_or_reparse('junction'))
    def test_backup_restores_binary_bytes(self):
        with tempfile.TemporaryDirectory() as t:
            root=pathlib.Path(t); src=root/'src'; (src/'skills'/'a').mkdir(parents=True)
            (src/'skills'/'a'/'file.bin').write_bytes(b'\x00\x1a\r\n\xff')
            b.create_backup(src,root/'x.zip',False,['a']); b.restore_backup(root/'x.zip',root/'out')
            self.assertEqual((root/'out'/'skills'/'a'/'file.bin').read_bytes(),b'\x00\x1a\r\n\xff')
