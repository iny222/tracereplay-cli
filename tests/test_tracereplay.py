import json
import tempfile
import unittest
from pathlib import Path

from store import TraceStore
from tracereplay import Reply, Trace, is_failure, load_traces, replay, replay_file


class FakeTransport:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = []

    def __call__(self, trace):
        self.calls.append(trace.trace_id)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def sample_trace(**overrides):
    values = {
        'trace_id': 'trace-1',
        'method': 'GET',
        'url': 'http://localhost/health',
        'headers': {'accept': 'application/json'},
        'status': 502,
    }
    values.update(overrides)
    return Trace(**values)


class LoadTracesTest(unittest.TestCase):
    def test_reads_jsonl_and_skips_blank_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'traces.jsonl'
            path.write_text(
                chr(10).join([
                    json.dumps({'trace_id': 'a', 'url': 'http://localhost/a', 'method': 'GET', 'status': 500}),
                    '',
                    json.dumps({'id': 'b', 'url': 'http://localhost/b', 'error': 'timeout'}),
                ]),
                encoding='utf-8',
            )
            traces = load_traces(path)
        self.assertEqual([trace.trace_id for trace in traces], ['a', 'b'])
        self.assertEqual(traces[0].method, 'GET')
        self.assertEqual(traces[1].error, 'timeout')

    def test_rejects_missing_url(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'bad.jsonl'
            path.write_text(json.dumps({'trace_id': 'a'}), encoding='utf-8')
            with self.assertRaises(ValueError):
                load_traces(path)


class FailureTest(unittest.TestCase):
    def test_status_and_error_mark_failures(self):
        self.assertTrue(is_failure(sample_trace(status=500)))
        self.assertTrue(is_failure(sample_trace(status=None, error='reset')))
        self.assertFalse(is_failure(sample_trace(status=204)))


class ReplayTest(unittest.TestCase):
    def test_retries_until_success_and_records_attempts(self):
        transport = FakeTransport([Reply(502), Reply(200)])
        with TraceStore() as store:
            ok, reply, error_message = replay(sample_trace(), store, transport, max_retries=2)
            attempts = store.attempts_for('trace-1')
        self.assertTrue(ok)
        self.assertEqual(reply.status, 200)
        self.assertIsNone(error_message)
        self.assertEqual(transport.calls, ['trace-1', 'trace-1'])
        self.assertEqual(attempts, 2)

    def test_stops_at_retry_ceiling(self):
        transport = FakeTransport([Reply(500), Reply(500), Reply(500)])
        with TraceStore() as store:
            ok, reply, error_message = replay(sample_trace(), store, transport, max_retries=2)
            attempts = store.attempts_for('trace-1')
        self.assertFalse(ok)
        self.assertEqual(reply.status, 500)
        self.assertIsNone(error_message)
        self.assertEqual(len(transport.calls), 3)
        self.assertEqual(attempts, 3)

    def test_transport_error_is_recorded(self):
        transport = FakeTransport([ConnectionError('refused')])
        with TraceStore() as store:
            ok, reply, error_message = replay(sample_trace(), store, transport, max_retries=0)
            attempts = store.attempts_for('trace-1')
        self.assertFalse(ok)
        self.assertIsNone(reply)
        self.assertEqual(error_message, 'refused')
        self.assertEqual(attempts, 1)


class ReplayFileTest(unittest.TestCase):
    def test_only_failures_are_replayed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'traces.jsonl'
            path.write_text(
                chr(10).join([
                    json.dumps({'trace_id': 'ok', 'url': 'http://localhost/ok', 'status': 200}),
                    json.dumps({'trace_id': 'bad', 'url': 'http://localhost/bad', 'status': 503}),
                ]),
                encoding='utf-8',
            )
            transport = FakeTransport([Reply(200)])
            with TraceStore() as store:
                summary = replay_file(path, store, transport, max_retries=1)
        self.assertEqual(summary['total'], 2)
        self.assertEqual(summary['failures'], 1)
        self.assertEqual(summary['succeeded'], 1)
        self.assertEqual(transport.calls, ['bad'])


if __name__ == '__main__':
    unittest.main()
