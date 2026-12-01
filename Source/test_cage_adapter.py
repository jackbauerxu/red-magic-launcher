import json
import pathlib
import tempfile
import unittest
from unittest.mock import patch
import cage_adapter as cage

class NetworkToolExportTest(unittest.TestCase):
    def test_upgrade_uses_new_name_and_preserves_previous_copy(self):
        with tempfile.TemporaryDirectory() as temp:
            project = pathlib.Path(temp)
            previous = project / 'red-magic-guest-network-check.py'
            previous.write_text('older version')
            active = cage.export_network_tool(project)
            self.assertNotEqual(active, previous)
            self.assertEqual(active, cage.export_network_tool(project))
            self.assertEqual(previous.read_text(), 'older version')
            self.assertEqual(active.read_bytes(), pathlib.Path(cage.__file__).with_name('guest_network.py').read_bytes())
            active.write_text('edited local copy')
            with self.assertRaises(ValueError):
                cage.export_network_tool(project)
            self.assertEqual(active.read_text(), 'edited local copy')

class FakeProcess:
    def __init__(self, body, code=0):
        self.stdout = json.dumps(body)
        self.stderr = ''
        self.returncode = code

class CageAdapterTest(unittest.TestCase):
    def test_unknown_capability_refuses_mutation(self):
        with patch.object(cage, 'run_json', return_value={'data': {'operations': ['status']}}) as run:
            with self.assertRaises(RuntimeError): cage.call('/tmp/cage', 'project.open', {'workspace': '/tmp'})
            self.assertEqual(run.call_count, 1)

    def test_project_passes_authorized_absolute_path(self):
        with tempfile.TemporaryDirectory() as d, patch.object(cage, 'call') as call:
            cage.open_project('/tmp/cage', d)
            self.assertEqual(call.call_args.args[1], 'project.open')
            self.assertEqual(call.call_args.args[2]['workspace'], str(pathlib.Path(d).resolve()))

    def test_proxy_content_goes_only_to_stdin(self):
        with patch.object(cage.subprocess, 'run', return_value=FakeProcess({'status':'completed'})) as run:
            cage.run_json('/path/cage', ['call', 'proxy.import', '--input', '-'], {'content':'SECRET'})
            self.assertNotIn('SECRET', str(run.call_args.args))
            self.assertIn('SECRET', run.call_args.kwargs['input'])

    def test_error_does_not_expose_raw_output(self):
        with patch.object(cage.subprocess, 'run', return_value=FakeProcess({'error': {'code':'denied'}, 'content':'SECRET'}, 1)):
            with self.assertRaises(RuntimeError) as error: cage.run_json('/tmp/cage', ['doctor'])
            self.assertNotIn('SECRET', str(error.exception))

    def test_reject_relative_project(self):
        with self.assertRaises(ValueError): cage.open_project('/tmp/cage', '.')

    def test_invalid_response_fails_closed(self):
        p = FakeProcess({}); p.stdout='invalid'
        with patch.object(cage.subprocess, 'run', return_value=p):
            with self.assertRaises(RuntimeError): cage.run_json('/tmp/cage', ['capabilities'])

if __name__ == '__main__': unittest.main()

class CapabilityShapeTest(unittest.TestCase):
    def test_description_does_not_authorize(self):
        self.assertFalse(cage._contains_capability({'description': 'project.open'}, 'project.open'))
        self.assertFalse(cage._contains_capability({'operations': [{'description': 'project.open'}]}, 'project.open'))
    def test_operation_map(self):
        self.assertTrue(cage._contains_capability({'operations': {'project.open': {'input_schema': {}}}}, 'project.open'))

class GuestNetworkTest(unittest.TestCase):
    def test_pause_http_response_is_leak(self):
        from guest_network import classify
        self.assertIn('未阻断', classify('ok', 'http_response', 'ok'))
    def test_dns_failure_is_unknown(self):
        from guest_network import classify
        self.assertIn('原因不明', classify('ok', 'dns_error', 'ok'))
    def test_failed_baseline_is_unknown(self):
        from guest_network import classify
        self.assertIn('无法判断', classify('timeout', 'timeout', 'ok'))
    def test_timeout_is_not_complete_block(self):
        from guest_network import classify
        self.assertIn('不证明', classify('ok', 'timeout', 'ok'))

class GuestPlatformTest(unittest.TestCase):
    def test_refuse_macos_before_probing(self):
        import guest_network
        with patch.object(guest_network.platform, 'system', return_value='Darwin'), patch.object(guest_network, 'sample') as sample:
            self.assertEqual(guest_network.main(), 1)
            sample.assert_not_called()

class OfficialCapabilityTest(unittest.TestCase):
    def test_real_go_operation_list_shape(self):
        capabilities = {'operations': [{'name':'proxy.import','description':'proxy operation','mutates':True,'input_schema':{'type':'object','properties':{'name':{'type':'string'},'content':{'type':'string'}}}}]}
        self.assertTrue(cage._contains_capability(capabilities, 'proxy.import'))
        self.assertFalse(cage._contains_capability(capabilities, 'project.open'))

class DMGVerificationTest(unittest.TestCase):
    def test_changed_dmg_not_opened(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/'Cage.dmg';p.write_bytes(b'changed')
            with patch.object(cage.subprocess, 'run') as run:
                with self.assertRaises(ValueError): cage.open_dmg(p, verified_digest='0'*64)
                run.assert_not_called()
    def test_matching_dmg_opens_and_checks(self):
        import hashlib
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/'Cage.dmg'; p.write_bytes(b'original')
            app=pathlib.Path(d)/'Cage.app';app.mkdir()
            with patch.object(cage, 'locate_app',return_value=app), patch.object(cage,'locate_cli',return_value=None), patch.object(cage.subprocess,'run',return_value=FakeProcess({})), patch('builtins.input',return_value=''):
                cage.open_dmg(p, verified_digest=hashlib.sha256(b'original').hexdigest())

class NonInteractiveCLITest(unittest.TestCase):
    def test_empty_input_closes_stdin(self):
        with patch.object(cage.subprocess, 'run', return_value=FakeProcess({'status':'completed'})) as run:
            cage.run_json('/path/cage', ['capabilities'])
            self.assertEqual(run.call_args.kwargs['stdin'], cage.subprocess.DEVNULL)

class InstalledVersionTest(unittest.TestCase):
    def bundle(self, root, name, version):
        import plistlib
        app = pathlib.Path(root) / name / 'Cage.app'
        (app/'Contents').mkdir(parents=True)
        with (app/'Contents/Info.plist').open('wb') as f: plistlib.dump({'CFBundleShortVersionString':version},f)
        return app
    def test_existing_version_is_accepted(self):
        with tempfile.TemporaryDirectory() as d:
            app = self.bundle(d,'A','0.2.0')
            with patch.object(cage.subprocess,'run',return_value=FakeProcess({})), patch.object(cage,'locate_app',return_value=app):
                self.assertEqual(cage.verify_installed_apps('0.2.0',{str(app):'0.2.0'},[app]),'matched')
    def test_wrong_version_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            app=self.bundle(d,'A','0.1.8')
            with patch.object(cage.subprocess,'run',return_value=FakeProcess({})), patch.object(cage,'locate_app',return_value=app):
                self.assertEqual(cage.verify_installed_apps('0.2.0',{},[app]),'unknown')
    def test_second_app_matches(self):
        with tempfile.TemporaryDirectory() as d:
            a=self.bundle(d,'A','0.1.8');b=self.bundle(d,'B','0.2.0')
            with patch.object(cage.subprocess,'run',return_value=FakeProcess({})), patch.object(cage,'locate_app',return_value=a):
                self.assertEqual(cage.verify_installed_apps('0.2.0',{},[a,b]),'matched')
    def test_signature_failure_cannot_confirm(self):
        with tempfile.TemporaryDirectory() as d:
            app=self.bundle(d,'A','0.2.0')
            with patch.object(cage.subprocess,'run',return_value=FakeProcess({},1)), patch.object(cage,'locate_app',return_value=app):
                self.assertEqual(cage.verify_installed_apps('0.2.0',{},[app]),'unknown')
    def test_expected_filename_is_hint_only(self):
        self.assertEqual(cage.official_filename_version('Cage-0.1.8-macos-arm64.dmg'), '0.1.8')
        self.assertIsNone(cage.official_filename_version('Cage-0.1.8-macos-arm64-evil.dmg'))
