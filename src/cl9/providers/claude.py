"""The agent in Claude Code. Its status comes from a hook (ADR 0006): a packaged script, registered in
.claude/settings.local.json, that writes `.cl9/master.pid`."""

from __future__ import annotations

import json
import os
import shlex
import shutil
import uuid
from importlib import resources
from pathlib import Path

from .. import env
from ..actions import Action
from ..manifest import MANIFEST
from ..parts import OK, WARN, Agent, Finding, Findings, PartError, Plan, Running
from .process import capture

SCRIPT = Path(".cl9/hooks/status.sh")
SETTINGS = Path(".claude/settings.local.json")
SESSIONS = Path(".cl9/sessions")  # retired
MASTER_PID = Path(".cl9/master.pid")
EVENTS = ("SessionStart", "UserPromptSubmit", "Stop", "Notification", "SessionEnd")
SUFFIX = '.cl9/hooks/status.sh"'  # recognises cl9's entries whatever root they point at


class SettingsError(PartError):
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


def read_master_pid(root: Path) -> Running | None:
    try:
        kv = dict(ln.split("=", 1) for ln in (root / MASTER_PID).read_text().splitlines() if "=" in ln)
        return Running(kv["session"], int(kv["pid"]), kv.get("terminal", "-"), kv.get("state", ""), kv.get("since", ""), kv.get("started", ""))
    except (OSError, KeyError, ValueError):
        return None


def started_of(pid: int) -> str:
    """The process start time as `ps` prints it (same command as the hook); empty when ps cannot say."""
    try:
        r = capture(["ps", "-o", "lstart=", "-p", str(pid)], env={**os.environ, "LC_ALL": "C", "TZ": "UTC"})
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


class ClaudeCode(Agent):
    local_files = (str(SETTINGS),)

    def status(self) -> Running | None:
        """The hook's record, when its session is the spec's, its state is not `ended` and its pid is still the recorded process."""
        rec, session = read_master_pid(self.project.path), self.project.spec.main.session
        if rec and session and rec.session == session and rec.state != "ended" and same_process(rec.pid, rec.started):
            return rec
        return None

    def check(self) -> Findings:
        root, out = self.project.path, []
        if p := script_problem(root):
            out.append(Finding(WARN, "status", p, "cl9 doctor --fix"))
        try:
            if p := settings_problem(root):
                out.append(Finding(WARN, "status", p, "cl9 doctor --fix"))
        except SettingsError as e:
            out.append(Finding(WARN, "status", str(e)))
        gi = root / ".gitignore"
        if str(SETTINGS) not in (gi.read_text().splitlines() if gi.exists() else []):
            out.append(Finding(WARN, "status", f"{SETTINGS} is not in .gitignore", "cl9 doctor --fix"))
        return out or [Finding(OK, "status", "status hook installed and registered")]

    def plan(self) -> Plan:
        """Install and register the hook. Raises SettingsError before anything is written when the settings file cannot be
        merged into."""
        root, out = self.project.path, []
        script, settings, sessions = root / SCRIPT, root / SETTINGS, root / SESSIONS
        if script_problem(root):
            def install() -> None:
                script.parent.mkdir(parents=True, exist_ok=True)
                script.write_text(packaged())

            out.append(Action("rewrite" if script.exists() else "create", str(SCRIPT), "packaged status hook", install))
        if settings_problem(root):
            def register() -> None:
                settings.parent.mkdir(parents=True, exist_ok=True)
                settings.write_text(settings_text(root))

            out.append(Action("rewrite" if settings.exists() else "create", str(SETTINGS), "register the status hook", register))
        if sessions.exists():
            out.append(Action("delete", str(SESSIONS), "retired: only .cl9/master.pid is kept", lambda: shutil.rmtree(sessions), repair=True))
        return out

    def brief(self) -> str:
        return ""

    def resume_argv(self, session: str, extra: str = "") -> list[str]:
        return ["claude", "--resume", session, *shlex.split(extra)]

    def launch_argv(self) -> list[str]:
        main = self.project.spec.main
        return self._in_project(main.resume if main.session else [main.harness])

    def _in_project(self, argv: list[str]) -> list[str]:
        """The wrap, then the project environment, then the harness (CL9_CLAUDE applied; the manifest keeps `claude`)."""
        return [*self.project.spec.screen_wrap, *env.project_argv(self.project.path, env.claude_cmd(argv))]

    def start(self) -> None:
        """Resume the recorded session, or start a fresh one under an id recorded before the launch: the hook knows the
        agent by it."""
        p = self.project
        p.screen.require()
        if p.spec.main.session:
            return self._launch(self.launch_argv())
        mf, sid = p.path / MANIFEST, str(uuid.uuid4())
        original = mf.read_bytes()
        p.spec.main.session, p.spec.main.resume = sid, self.resume_argv(sid)
        p.apply([Action("rewrite", str(MANIFEST), f"[master] session {sid}", p.save, [mf])])
        try:
            self._launch(self._in_project(["claude", "--session-id", sid]))
        except Exception:  # the launch failed: forget the id, the next start is a fresh start again
            mf.write_bytes(original)
            raise

    def _launch(self, argv: list[str]) -> None:
        (self.project.path / MASTER_PID).unlink(missing_ok=True)  # nobody runs: a leftover record must not outlive this launch
        self.project.screen.run(argv)
