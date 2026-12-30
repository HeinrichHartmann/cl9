"""Standard 3 -> 4: `[master]` becomes `[agent]` with `provider` and `args`, and the session goes to `.cl9/state.json` (ADR 0024). What was a profile, or flags in a
`resume` line edited by hand, becomes `args`, so every agent starts as it did."""

from __future__ import annotations

import json
import os
import re
import tomllib
from pathlib import Path

MANIFEST = Path(".cl9") / "project.toml"
STATE = Path(".cl9") / "state.json"
WHAT = "standard 3 -> 4: [master] and profiles become [agent] with provider and args, the session goes to .cl9/state.json"
SHIPPED = {"claude": {"harness": "claude"}, "claude-yolo": {"harness": "claude", "args": ["--dangerously-skip-permissions"]}, "opencode": {"harness": "opencode"}}


def _host() -> dict:
    f = Path(os.environ.get("CL9_HOME") or Path.home() / ".cl9") / "harness.toml"
    return tomllib.loads(f.read_text()).get("profiles", {}) if f.exists() else {}


def _agent(data: dict) -> tuple[str, list[str], str]:
    old = data.get("master", {})
    session, resume = old.get("session", ""), old.get("resume", [])
    if name := old.get("profile", ""):
        profile = {**_host(), **data.get("profiles", {}), **SHIPPED}.get(name)
        if profile is None:
            raise RuntimeError(f"unknown harness profile {name!r}: set `profile` under [master] in {MANIFEST} to one that exists, then again")
        if profile.get("wrap"):
            raise RuntimeError(f"the harness profile {name!r} has `wrap`, which is gone: use [isolation], or `wrap` under [screen], then again")
        return profile["harness"], list(profile.get("args", [])), session
    return old.get("harness", "claude"), list(resume[resume.index(session) + 1:]) if session and session in resume else [], session


def run(root: Path) -> None:
    path = root / MANIFEST
    text = path.read_text()
    data = tomllib.loads(text)
    provider, args, session = _agent(data)
    text = re.sub(r"^standard\s*=\s*\d+", "standard = 4", text, count=1, flags=re.MULTILINE)
    if "agent" in data and "master" not in data:  # converted already
        path.write_text(text)
        return
    table = lambda name: re.compile(rf"^\[{name}\][^\n]*\n(?:(?!\[)[^\n]*\n?)*", re.MULTILINE)
    new = f"[agent]\nprovider = {json.dumps(provider)}\nargs = {json.dumps(args)}\n\n"
    text = table(r"profiles\.[^\]]+").sub("", text)
    text = table("master").sub(lambda _: new, text, count=1) if table("master").search(text) else text.rstrip("\n") + "\n\n" + new
    (root / STATE).write_text(json.dumps({"agent": {"session": session}}, indent=2) + "\n")
    path.write_text(text.rstrip("\n") + "\n")
