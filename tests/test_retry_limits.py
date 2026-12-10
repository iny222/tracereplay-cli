import unittest

from store import TraceStore
from tracereplay import Reply, Trace, replay


class RetryLimitTest(unittest.TestCase):
    def test_zero_retries_allows_single_attempt(self):
        calls = []

        def transport(trace):
            calls.append(trace.trace_id)
            return Reply(503)

        trace = Trace(trace_id='cap', method='GET', url='http://localhost/cap', status=503)
        with TraceStore() as store:
            ok, reply, error_message = replay(trace, store, transport, max_retries=0)
            attempts = store.attempts_for('cap')
        self.assertFalse(ok)
        self.assertEqual(reply.status, 503)
        self.assertIsNone(error_message)
        self.assertEqual(calls, ['cap'])
        self.assertEqual(attempts, 1)


if __name__ == '__main__':
    unittest.main()
