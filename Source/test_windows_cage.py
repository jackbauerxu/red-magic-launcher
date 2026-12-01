import hashlib
import io
import pathlib
import tempfile
import unittest
from unittest.mock import patch
import cage_adapter as cage
import cage_download as cd

DATA = b'example installer'
DIGEST = hashlib.sha256(DATA).hexdigest()

def release():
    n = 'Cage-0.2.1-windows-amd64-setup.exe'
    return {'tag_name':'v0.2.1','draft':False,'prerelease':False, 'assets':[{'name':n,'size':len(DATA),'digest':'sha256:'+DIGEST,'browser_download_url':'https://github.com/Lee-xeo/Claude-Cage/releases/download/v0.2.1/'+n}]}

class WindowsCageTests(unittest.TestCase):
    def test_windows_release_identity(self):
        asset=cd.parse_release(release(),'windows-amd64')
        self.assertEqual(asset['sha256'], DIGEST)
        with self.assertRaises(ValueError): cd.parse_release(release(),'macos-arm64')
    def test_invalid_release_url_rejected(self):
        obj=release(); obj['assets'][0]['browser_download_url']='https://evil.example/setup.exe'
        with self.assertRaises(ValueError): cd.parse_release(obj,'windows-amd64')
    def test_locate_windows_install_with_spaces(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d)/'My Cage'
            (root/'resources').mkdir(parents=True)
            (root/'Cage.exe').write_bytes(b'gui')
            (root/'resources'/'cage.exe').write_bytes(b'cli')
            with patch.object(cage.platform,'system',return_value='Windows'), patch.object(cage,'windows_install_candidates',return_value=[root]):
                self.assertEqual(cage.locate_app(),root/'Cage.exe')
                self.assertEqual(cage.locate_cli(),root/'resources'/'cage.exe')
                with patch.object(cage.subprocess,'Popen') as popen:
                    cage.open_app(cage.locate_cli())
                    self.assertEqual(popen.call_args.args[0],[str(root/'Cage.exe')])
                    self.assertFalse(popen.call_args.kwargs['shell'])
    def test_cli_needs_gui_app(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d);(root/'resources').mkdir();(root/'resources'/'cage.exe').touch()
            with patch.object(cage.platform,'system',return_value='Windows'), patch.object(cage,'windows_install_candidates',return_value=[root]):
                self.assertIsNone(cage.locate_cli())
    def test_verified_windows_installer(self):
        with tempfile.TemporaryDirectory() as d:
            path=pathlib.Path(d)/'Cage-0.2.1-windows-amd64-setup.exe';path.write_bytes(DATA)
            with patch.object(cage,'windows_signature_status',return_value='Valid'), patch.object(cage.os,'startfile',create=True) as start:
                cage.open_windows_setup(path, DIGEST)
                start.assert_called_once_with(str(path))
    def test_bad_digest_or_signature_never_start(self):
        with tempfile.TemporaryDirectory() as d:
            path=pathlib.Path(d)/'Cage-0.2.1-windows-amd64-setup.exe';path.write_bytes(DATA)
            with patch.object(cage,'windows_signature_status',return_value='InvalidOrUnknown'), patch.object(cage.os,'startfile',create=True) as start:
                with self.assertRaises(ValueError): cage.open_windows_setup(path,'0'*64)
                with self.assertRaises(RuntimeError): cage.open_windows_setup(path,DIGEST)
                start.assert_not_called()
    def test_latest_windows_asset_downloads_to_temporary_directory(self):
        import json
        class Opener:
            def __init__(self): self.calls = 0
            def open(self, *args, **kwargs):
                self.calls += 1
                return io.BytesIO(json.dumps(release()).encode() if self.calls == 1 else DATA)
        opener = Opener()
        with patch.object(cd.platform,'system',return_value='Windows'), patch.object(cd.platform,'machine',return_value='AMD64'):
            asset = cd.get_latest(opener)
        with tempfile.TemporaryDirectory() as d:
            path = cd.download(asset,opener,d)
            self.assertEqual(path.read_bytes(), DATA)
            self.assertTrue(path.name.endswith('-windows-amd64-setup.exe'))

    def test_official_unsigned_needs_explicit_consent(self):
        with tempfile.TemporaryDirectory() as d:
            path=pathlib.Path(d)/'Cage-0.2.1-windows-amd64-setup.exe';path.write_bytes(DATA)
            with patch.object(cage,'windows_signature_status',return_value='NotSigned'), patch.object(cage.os,'startfile',create=True) as start:
                with patch('builtins.input',return_value='n'):
                    cage.open_windows_setup(path,DIGEST,official_verified=True)
                start.assert_not_called()
                with patch('builtins.input',return_value='y'):
                    cage.open_windows_setup(path,DIGEST,official_verified=True)
                start.assert_called_once_with(str(path))

    def test_manual_unsigned_cannot_execute(self):
        with tempfile.TemporaryDirectory() as d:
            path=pathlib.Path(d)/'Cage-0.2.1-windows-amd64-setup.exe';path.write_bytes(DATA)
            with patch.object(cage,'windows_signature_status',return_value='NotSigned'), patch('builtins.input',return_value='y'), patch.object(cage.os,'startfile',create=True) as start:
                with self.assertRaises(RuntimeError): cage.open_windows_setup(path)
                start.assert_not_called()

    def test_cli_uses_utf8(self):
        import types
        result=types.SimpleNamespace(stdout='{"status":"completed","data":{"name":"中文节点"}}',returncode=0)
        with patch.object(cage.subprocess,'run',return_value=result) as run:
            self.assertEqual(cage.run_json('cage.exe',['call','status'])['data']['name'],'中文节点')
            self.assertEqual(run.call_args.kwargs['encoding'],'utf-8')

    def test_no_windows_asset_other_arch(self):
        with patch.object(cd.platform,'system',return_value='Windows'), patch.object(cd.platform,'machine',return_value='ARM64'):
            with self.assertRaises(RuntimeError): cd.get_latest()
    def test_windows_menu_never_dmg(self):
        with patch.object(cage.platform,'system',return_value='Windows'), patch.object(cage,'locate_cli',return_value=None), patch('builtins.input',return_value='4'), patch.object(cage.webbrowser,'open') as opened, patch.object(cage,'open_dmg') as dmg:
            cage.cage_menu('install')
            opened.assert_called_once();dmg.assert_not_called()
if __name__=='__main__':unittest.main()
