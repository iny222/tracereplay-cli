import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Sequence
from urllib import error, request

from store import TraceStore


@dataclass(frozen=True)
class Trace:
    trace_id: str
    method: str
    url: str
    headers: dict[str, str] = field(default_factory=dict)
    body: str | None = None
    status: int | None = None
    error: str | None = None


@dataclass(frozen=True)
class Reply:
    status: int
    body: str = ''


Transport = Callable[[Trace], Reply]


def load_traces(path: Path) -> list[Trace]:
    traces: list[Trace] = []
    for line_number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), start=1):
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f'invalid JSON on line {line_number}: {exc.msg}') from exc
        if not isinstance(payload, dict):
            raise ValueError(f'line {line_number} must contain a JSON object')
        trace_id = str(payload.get('trace_id') or payload.get('id') or '').strip()
        url = str(payload.get('url') or '').strip()
        if not trace_id or not url:
            raise ValueError(f'line {line_number} needs trace_id and url')
        method = str(payload.get('method') or 'GET').upper()
        headers = payload.get('headers') or {}
        if not isinstance(headers, dict):
            raise ValueError(f'line {line_number} headers must be an object')
        status = payload.get('status')
        if status is not None:
            status = int(status)
        traces.append(
            Trace(
                trace_id=trace_id,
                method=method,
                url=url,
                headers={str(key): str(value) for key, value in headers.items()},
                body=str(payload['body']) if payload.get('body') is not None else None,
                status=status,
                error=str(payload['error']) if payload.get('error') is not None else None,
            )
        )
    return traces


def is_failure(trace: Trace) -> bool:
    return trace.error is not None or (trace.status is not None and trace.status >= 400)


def http_transport(trace: Trace) -> Reply:
    data = trace.body.encode('utf-8') if trace.body is not None else None
    outgoing = request.Request(
        trace.url,
        data=data,
        headers=trace.headers,
        method=trace.method,
    )
    try:
        with request.urlopen(outgoing, timeout=10) as response:
            return Reply(status=response.status, body=response.read().decode('utf-8', 'replace'))
    except error.HTTPError as exc:
        return Reply(status=exc.code, body=exc.read().decode('utf-8', 'replace'))
    except error.URLError as exc:
        raise ConnectionError(str(exc.reason)) from exc


def replay(trace: Trace, store: TraceStore, transport: Transport, max_retries: int) -> tuple[bool, Reply | None, str | None]:
    if max_retries < 0:
        raise ValueError('max_retries must be zero or greater')
    last_reply: Reply | None = None
    last_error: str | None = None
    for attempt in range(max_retries + 1):
        try:
            last_reply = transport(trace)
            last_error = None
            store.record_attempt(trace.trace_id, trace.url, trace.method, last_reply.status, None)
            if last_reply.status < 400:
                return True, last_reply, None
        except Exception as exc:
            last_error = str(exc)
            store.record_attempt(trace.trace_id, trace.url, trace.method, None, last_error)
        if attempt == max_retries:
            break
    return False, last_reply, last_error


def replay_file(path: Path, store: TraceStore, transport: Transport, max_retries: int) -> dict[str, object]:
    traces = load_traces(path)
    failures = [trace for trace in traces if is_failure(trace)]
    results: list[dict[str, object]] = []
    for trace in failures:
        ok, reply, error_message = replay(trace, store, transport, max_retries)
        results.append({
            'trace_id': trace.trace_id,
            'ok': ok,
            'status': reply.status if reply is not None else None,
            'error': error_message,
        })
    succeeded = sum(1 for result in results if result['ok'])
    return {
        'total': len(traces),
        'failures': len(failures),
        'replayed': len(results),
        'succeeded': succeeded,
        'results': results,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog='tracereplay', description='Replay failed HTTP traces from JSONL logs.')
    parser.add_argument('log', type=Path, help='JSONL trace log')
    parser.add_argument('--max-retries', type=int, default=2, help='additional attempts after the first try')
    parser.add_argument('--store', type=Path, default=Path('tracereplay.sqlite3'), help='SQLite attempt store')
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        with TraceStore(args.store) as store:
            summary = replay_file(args.log, store, http_transport, args.max_retries)
    except (OSError, ValueError, ConnectionError) as exc:
        print(f'tracereplay: {exc}', file=sys.stderr)
        return 2
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0 if summary['succeeded'] == summary['replayed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
