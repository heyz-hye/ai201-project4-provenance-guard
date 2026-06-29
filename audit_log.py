import json
import os
from datetime import datetime, timezone

_LOG_PATH = os.environ.get("AUDIT_LOG_PATH", "audit_log.jsonl")


def append_entry(entry: dict) -> None:
    record = {"timestamp": datetime.now(timezone.utc).isoformat(), **entry}
    with open(_LOG_PATH, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record) + "\n")


def read_recent(n: int = 50) -> list[dict]:
    if not os.path.exists(_LOG_PATH):
        return []
    entries: list[dict] = []
    with open(_LOG_PATH, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                try:
                    entries.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    return entries[-n:]
