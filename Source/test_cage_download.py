import hashlib
import io
import pathlib
import tempfile
import unittest
from unittest.mock import patch
import cage_download as cd

DATA=b'test sample'
DIGEST=hashlib.sha256(DATA).hexdigest()
def release():
    name='Cage-0.2.0-macos-arm64.dmg'
    return {'tag_name':'v0.2.0','draft':False,'prerelease':False,'assets':[{'name':name,'size':len(DATA),'digest':'sha256:'+DIGEST,'browser_download_url':'https://github.com/Lee-xeo/Claude-Cage/releases/download/v0.2.0/'+name}]}
class Reader(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self,*a): self.close()
class Opener:
    def __init__(self,data): self.data=data
    def open(self,*a,**kw): return Reader(self.data)
class TestDownload(unittest.TestCase):
    def test_official(self):
        asset=cd.parse_release(release())
        with tempfile.TemporaryDirectory() as d:
            path=cd.download(asset,Opener(DATA),d)
            self.assertEqual(path.read_bytes(),DATA)
    def test_mismatch_removes_partial(self):
        asset=cd.parse_release(release())
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError): cd.download(asset,Opener(b'bad'),d)
            self.assertEqual(list(pathlib.Path(d).iterdir()),[])
    def test_missing_digest_rejected(self):
        r=release(); r['assets'][0]['digest']=None
        with self.assertRaises(ValueError): cd.parse_release(r)
    def test_wrong_host_rejected(self):
        r=release();r['assets'][0]['browser_download_url']='https://evil.com/a.dmg'
        with self.assertRaises(ValueError): cd.parse_release(r)
    def test_redirect_rejected(self):
        with self.assertRaises(ValueError): cd.check_https('https://evil.com/file')
    def test_nonstable_rejected(self):
        r=release();r['prerelease']=True
        with self.assertRaises(ValueError): cd.parse_release(r)
    def test_version_mismatch_rejected(self):
        r=release();r['tag_name']='v0.3.0'
        with self.assertRaises(ValueError): cd.parse_release(r)
if __name__=='__main__':unittest.main()
