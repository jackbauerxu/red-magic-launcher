import unittest
from unittest.mock import patch
import cage_adapter as cage

class JobTests(unittest.TestCase):
    def test_accepted_reads_original_job(self):
        with patch.object(cage,'run_json',return_value={'status':'completed'}) as run:
            cage.finish_job('cli',{'status':'accepted','data':{'id':'a123'}})
            run.assert_called_once_with('cli',['job','a123','--wait','5m'],timeout=315)
    def test_paused_and_unknown_preserved(self):
        for state in ({'network_paused':True},{}):
            with patch.object(cage,'call',return_value={'data':state}) as call:
                cage.network_check('cli')
                call.assert_called_once_with('cli','status')
