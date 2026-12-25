"""Append-only JSON Lines files, which make every stage resumable."""

import json
import threading
from pathlib import Path

_lock = threading.Lock()


def read(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with _lock:
        lines = path.read_text().splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def append(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with _lock, path.open("a") as handle:
        handle.write(json.dumps(record, sort_keys=True) + "\n")
