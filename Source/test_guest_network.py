import unittest
from unittest.mock import patch
import guest_network as g

class GuestNetworkTests(unittest.TestCase):
    def test_observed_paused_response_takes_precedence_over_failed_baseline(self):
        self.assertIn('未阻断',g.classify('timeout','http_response','dns_error'))
        self.assertEqual(g.result_code({'a':'timeout'},{'a':'http_response'},{'a':'dns_error'}),2)
    def test_ambiguous_errors_do_not_pass(self):
        for before, paused, after in [('ok','dns_error','ok'),('timeout','timeout','ok'),('ok','timeout','refused')]:
            self.assertEqual(g.result_code({'a':before},{'a':paused},{'a':after}),3)
    def test_all_timeouts_during_pause_are_only_sample_observation(self):
        self.assertEqual(g.result_code({'a':'ok','b':'http_response'},{'a':'timeout','b':'timeout'},{'a':'ok','b':'ok'}),0)
    def test_empty_or_incomplete_data_is_inconclusive(self):
        self.assertEqual(g.result_code({}, {}, {}),3)
        self.assertEqual(g.result_code({'a':'ok'},{},{'a':'ok'}),3)
        self.assertEqual(g.result_code({'a':'ok'},{'a':'timeout'},{'a':'ok'},('a','missing')),3)
    def test_main_leak_exit_even_when_other_targets_unknown(self):
        before={x:'timeout' for x in g.TARGETS}; paused={x:'timeout' for x in g.TARGETS}; after=before.copy(); paused[g.TARGETS[0]]='ok'
        with patch.object(g.platform,'system',return_value='Linux'),patch('builtins.input',return_value=''),patch.object(g,'sample',side_effect=[before,paused,after]):
            self.assertEqual(g.main(),2)
    def test_cancel_and_unexpected_error_return_different_codes(self):
        with patch.object(g.platform,'system',return_value='Linux'),patch('builtins.input',side_effect=KeyboardInterrupt): self.assertEqual(g.main(),4)
        with patch.object(g.platform,'system',return_value='Linux'),patch('builtins.input',return_value=''),patch.object(g,'sample',side_effect=OSError('fail')): self.assertEqual(g.main(),1)
    def test_leak_is_retained_when_recovery_step_cancelled_or_errors(self):
        before={x:'ok' for x in g.TARGETS}; paused={x:'timeout' for x in g.TARGETS}; paused[g.TARGETS[1]]='http_response'
        with patch.object(g.platform,'system',return_value='Linux'),patch('builtins.input',side_effect=['','',KeyboardInterrupt]),patch.object(g,'sample',side_effect=[before,paused]):
            self.assertEqual(g.main(),2)
        with patch.object(g.platform,'system',return_value='Linux'),patch('builtins.input',return_value=''),patch.object(g,'sample',side_effect=[before,paused,OSError('fail')]):
            self.assertEqual(g.main(),2)
