import sqlite3
from pathlib import Path
from typing import Optional

SCHEMA = '''
CREATE TABLE IF NOT EXISTS trace_attempts (
    trace_id TEXT PRIMARY KEY,
    url TEXT NOT NULL,
    method TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    last_status INTEGER,
    last_error TEXT,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
)
'''

class TraceStore:
    def __init__(self, path: str | Path = ':memory:') -> None:
        self.connection = sqlite3.connect(str(path))
        self.connection.row_factory = sqlite3.Row
        self.connection.execute(SCHEMA)
        self.connection.commit()

    def record_attempt(self, trace_id: str, url: str, method: str, status: Optional[int], error: Optional[str]) -> None:
        self.connection.execute(
            '''
            INSERT INTO trace_attempts (trace_id, url, method, attempts, last_status, last_error)
            VALUES (?, ?, ?, 1, ?, ?)
            ON CONFLICT(trace_id) DO UPDATE SET
                url = excluded.url,
                method = excluded.method,
                attempts = trace_attempts.attempts + 1,
                last_status = excluded.last_status,
                last_error = excluded.last_error,
                updated_at = CURRENT_TIMESTAMP
            ''',
            (trace_id, url, method, status, error),
        )
        self.connection.commit()

    def attempts_for(self, trace_id: str) -> int:
        row = self.connection.execute(
            'SELECT attempts FROM trace_attempts WHERE trace_id = ?',
            (trace_id,),
        ).fetchone()
        return int(row['attempts']) if row else 0

    def get(self, trace_id: str):
        return self.connection.execute(
            'SELECT * FROM trace_attempts WHERE trace_id = ?',
            (trace_id,),
        ).fetchone()

    def close(self) -> None:
        self.connection.close()

    def __enter__(self) -> 'TraceStore':
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()
