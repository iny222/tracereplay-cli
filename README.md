# tracereplay-cli

Replays failed HTTP traces captured in JSONL logs, such as nginx upstream errors. Entries with an error field or a 4xx/5xx status are retried up to the configured cap, and each attempt is written to a SQLite store for later inspection.

```
python tracereplay.py failures.jsonl --max-retries 2 --store tracereplay.sqlite3
```

The command prints a JSON summary with totals, per-trace outcomes, and the final status or transport error.
