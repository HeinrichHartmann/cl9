"""The audit log of the scheduled prompts, `audit.jsonl` in the cache folder (ADR 0018): one line for every event, none left
out. Bounded in number, age and length, so that it can be forgotten about."""

from __future__ import annotations

import json
import os
from collections.abc import Sequence
from dataclasses import asdict
from datetime import datetime, timedelta
from pathlib import Path

from . import env
from .schedule import Event, stamp

MAX_EVENTS = 10_000
MAX_AGE = timedelta(days=30)
MAX_DETAIL = 500  # characters


def file() -> Path:
    return env.cache() / "audit.jsonl"


def _young(line: str, now: datetime) -> bool:
    try:
        return now - datetime.fromisoformat(json.loads(line)["time"]) <= MAX_AGE
    except (ValueError, KeyError, TypeError):  # half a line after a crash
        return False


def record(events: Sequence[Event], now: datetime) -> None:
    """Add the events and drop what is beyond the limits. OSError when it cannot be written."""
    try:
        with file().open(encoding="utf-8", errors="replace") as f:
            oldest = f.readline()
            if not events and (not oldest or _young(oldest, now)):
                return  # nothing to do, in most rounds
            old = [ln.rstrip("\n") for ln in (oldest, *f)]
    except FileNotFoundError:
        old = []
    new = [json.dumps({"time": stamp(now), **asdict(e), "detail": e.detail[:MAX_DETAIL]}) for e in events]
    kept = [*(ln for ln in old if _young(ln, now)), *new][-MAX_EVENTS:]
    if not kept and not old:
        return
    file().parent.mkdir(parents=True, exist_ok=True)
    if len(kept) == len(old) + len(new):
        with file().open("a", encoding="utf-8") as f:
            f.write("".join(f"{ln}\n" for ln in new))
        return
    tmp = file().with_suffix(".tmp")
    tmp.write_text("".join(f"{ln}\n" for ln in kept), encoding="utf-8")
    os.replace(tmp, file())
