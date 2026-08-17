import tempfile
import unittest
from pathlib import Path

from store import TraceStore


class TraceStoreTest(unittest.TestCase):
    def test_records_attempts_and_last_error(self):
        with TraceStore() as store:
            store.record_attempt('trace-1', 'http://localhost/a', 'GET', None, 'refused')
            store.record_attempt('trace-1', 'http://localhost/a', 'GET', 200, None)
            self.assertEqual(store.attempts_for('trace-1'), 2)
            row = store.get('trace-1')
        self.assertEqual(row['last_status'], 200)
        self.assertIsNone(row['last_error'])

    def test_missing_trace_has_zero_attempts(self):
        with TraceStore() as store:
            self.assertEqual(store.attempts_for('missing'), 0)

    def test_database_survives_reopen(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'attempts.sqlite3'
            with TraceStore(path) as store:
                store.record_attempt('trace-1', 'http://localhost/a', 'POST', 502, None)
            with TraceStore(path) as store:
                self.assertEqual(store.attempts_for('trace-1'), 1)
                self.assertEqual(store.get('trace-1')['method'], 'POST')


if __name__ == '__main__':
    unittest.main()
