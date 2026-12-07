"""Local history: one snapshot line per run, and the car's daily stats merged by date."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from .config import ensure_private_dir

SNAPSHOTS = "snapshots.jsonl"
DAILY = "daily.json"


def append_snapshot(history_dir: Path, snapshot: dict) -> None:
    ensure_private_dir(history_dir)
    line = {"logged_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"), **snapshot}
    with open(history_dir / SNAPSHOTS, "a") as f:
        f.write(json.dumps(line, default=str) + "\n")


def merge_daily(history_dir: Path, rows: dict[str, dict]) -> int:
    ensure_private_dir(history_dir)
    path = history_dir / DAILY
    daily = json.loads(path.read_text()) if path.exists() else {}
    daily.update(rows)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(dict(sorted(daily.items())), indent=1))
    tmp.replace(path)
    return len(daily)


def read_daily(history_dir: Path, days: int | None = None) -> dict[str, dict]:
    path = history_dir / DAILY
    if not path.exists():
        return {}
    daily = json.loads(path.read_text())
    if days:
        since = (dt.date.today() - dt.timedelta(days=days)).isoformat()
        daily = {k: v for k, v in daily.items() if k >= since}
    return daily


def read_snapshots(history_dir: Path, limit: int | None = None) -> list[dict]:
    path = history_dir / SNAPSHOTS
    if not path.exists():
        return []
    lines = path.read_text().splitlines()
    if limit:
        lines = lines[-limit:]
    return [json.loads(line) for line in lines if line.strip()]
