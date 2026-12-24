"""Session status hook (ADR 0006): the packaged script, its registration in
.claude/settings.local.json, and reading the master record it writes."""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

from .manifest import Manifest

SCRIPT = Path(".cl9/hooks/status.sh")
SETTINGS = Path(".claude/settings.local.json")
SESSIONS = Path(".cl9/sessions")
EVENTS = ("SessionStart", "UserPromptSubmit", "Stop", "Notification", "SessionEnd")
SUFFIX = '.cl9/hooks/status.sh"'  # recognises cl9's entries whatever root they point at


class SettingsError(Exception):
    """settings.local.json is not what cl9 can merge into; it is never overwritten."""


def packaged() -> str:
    return resources.files("cl9").joinpath("hooks/status.sh").read_text()


def script_problem(root: Path) -> str:
    p = root / SCRIPT
    if not p.is_file():
        return f"{SCRIPT} missing"
    return "" if p.read_text() == packaged() else f"{SCRIPT} differs from the packaged copy"


def command(root: Path) -> str:
    root = root.resolve()
    if bad := [c for c in '"$`\\' if c in str(root)]:
        raise SettingsError(f"project path {root} contains {bad[0]!r}, which cannot be quoted safely in a hook "
                            "command; move the project to a path without \" $ ` \\")
    return f'sh "{root / SCRIPT}"'


def _load(root: Path) -> dict:
    p = root / SETTINGS
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text())
    except ValueError as e:
        raise SettingsError(f"{SETTINGS} is not valid JSON ({e}); fix it by hand") from None
    hooks = data.get("hooks", {}) if isinstance(data, dict) else None
    if not isinstance(hooks, dict) or not all(
            isinstance(v, list) and all(isinstance(e, dict) for e in v) for v in hooks.values()):
        raise SettingsError(f"{SETTINGS} has an unexpected shape (hooks must map events to lists of objects)")
    return data


def _is_ours(h: object) -> bool:
    return isinstance(h, dict) and str(h.get("command", "")).endswith(SUFFIX)


def merged(root: Path) -> dict:
    """The settings with exactly one cl9 entry per event; everything else kept."""
    data = _load(root)
    hooks = data.setdefault("hooks", {})
    ours = {"hooks": [{"type": "command", "command": command(root)}]}
    for ev in EVENTS:
        keep = []
        for e in hooks.get(ev, []):
            rest = [h for h in e.get("hooks", []) if not _is_ours(h)] if isinstance(e.get("hooks"), list) else None
            if rest is None:
                keep.append(e)
            elif rest:
                keep.append({**e, "hooks": rest})
        hooks[ev] = [*keep, ours]
    return data


def settings_problem(root: Path) -> str:
    """Empty when registered correctly; raises SettingsError on a file cl9 cannot merge into."""
    command(root)  # refuses an unsafe path before anything else
    p = root / SETTINGS
    if not p.exists():
        return f"{SETTINGS} missing: hooks not registered"
    return "" if merged(root) == _load(root) else f"{SETTINGS}: cl9 hook entries missing or pointing elsewhere"


def settings_text(root: Path) -> str:
    return json.dumps(merged(root), indent=2) + "\n"


MASTER_PID = Path(".cl9/master.pid")


@dataclass
class Master:
    """The master as `.cl9/master.pid` records it (written by the hook)."""
    session: str
    pid: int
    terminal: str  # herdr:<id> | tmux:<pane> | -
    state: str
    since: str
    started: str = ""  # start time of the pid


def read_master_pid(root: Path) -> Master | None:
    try:
        kv = dict(ln.split("=", 1) for ln in (root / MASTER_PID).read_text().splitlines() if "=" in ln)
        return Master(kv["session"], int(kv["pid"]), kv.get("terminal", "-"), kv.get("state", ""), kv.get("since", ""), kv.get("started", ""))
    except (OSError, KeyError, ValueError):
        return None


def started_of(pid: int) -> str:
    """The process start time as `ps` prints it (same command as the hook); empty when ps cannot say."""
    try:
        r = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True, check=False,
                           env={**os.environ, "LC_ALL": "C", "TZ": "UTC"})
    except OSError:
        return ""
    return r.stdout.strip()


def same_process(pid: int, started: str) -> bool:
    """The pid is alive and is the process started at `started`. Without evidence (ps prints nothing,
    or nothing was recorded) a live pid counts as the same process."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass  # alive, not ours
    cur = started_of(pid)
    return not cur or not started or cur == started


def master_pid(root: Path, m: Manifest) -> Master | None:
    """The one running check: the master record when its session is the manifest's, its state is not
    `ended` and its pid is still the recorded process."""
    rec = read_master_pid(root)
    if rec and m.main.session and rec.session == m.main.session \
            and rec.state != "ended" and same_process(rec.pid, rec.started):
        return rec
    return None
