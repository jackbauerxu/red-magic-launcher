import io
from pathlib import Path
import tempfile
import unittest
import zipfile
from legacy_entry import extract_kit,read_verified

class LegacyTests(unittest.TestCase):
    def test_wrong_package_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'Red-Magic.zip'
            p.write_bytes(b'wrong package')
            with self.assertRaises(ValueError): read_verified(p)

    def test_top_level_starter_selected(self):
        archive=io.BytesIO()
        with zipfile.ZipFile(archive,'w') as z:
            for path in ('red-magic/Start.command','red-magic/other/Start.command'):
                z.writestr(path,'exit 0')
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(extract_kit(archive.getvalue(),Path(d)),Path(d)/'red-magic/Start.command')
