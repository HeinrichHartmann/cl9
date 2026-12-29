"""The agent in Claude Code. Its status comes from a hook (ADR 0006): a packaged script, registered in
.claude/settings.local.json, that writes `.cl9/master.pid`."""

from __future__ import annotations

import json
import os
import re
import shutil
import uuid
from importlib import resources
from pathlib import Path

from .. import env, profiles, skills
from ..manifest import MANIFEST
from ..parts import Agent, Difference, Home, Missing, PartError, Running
from .process import Timeout, capture

SCRIPT = Path(".cl9/hooks/status.sh")
SETTINGS = Path(".claude/settings.local.json")
SESSIONS = Path(".cl9/sessions")  # retired
MASTER_PID = Path(".cl9/master.pid")
EVENTS = ("SessionStart", "UserPromptSubmit", "Stop", "StopFailure", "Interrupt", "Notification", "SessionEnd")
YOLO, YOLO_KNOWN = "--dangerously-skip-permissions", "skipDangerousModePermissionPrompt"
SKILL = ".agents/skills/cl9/SKILL.md"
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
    return f'exec sh "{root / SCRIPT}"'  # exec: the script's parent is then Claude itself, not the shell it runs hooks in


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


def read_master_pid(root: Path) -> tuple[Running, str] | None:
    """The hook's record, and the start time of its process."""
    try:
        kv = dict(ln.split("=", 1) for ln in (root / MASTER_PID).read_text().splitlines() if "=" in ln)
        return Running(kv["session"], int(kv["pid"]), kv.get("terminal", "-"), kv.get("state", ""), kv.get("since", "")), kv.get("started", "")
    except (OSError, KeyError, ValueError):
        return None


def started_of(pid: int) -> str:
    """The process start time as `ps` prints it (same command as the hook); empty when ps cannot say."""
    try:
        r = capture(["ps", "-o", "lstart=", "-p", str(pid)], env={**os.environ, "LC_ALL": "C", "TZ": "UTC"},
                    timeout=10)
    except (OSError, Timeout):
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


def _memory(project: Path) -> str:
    """Where Claude Code keeps an agent's notes about a folder."""
    return f".claude/projects/{re.sub(r'[^A-Za-z0-9]', '-', str(project))}/memory"


class ClaudeCode(Agent):
    def diff(self) -> list[Difference]:
        root = self.project.path
        out = [Difference("warn", p)] if (p := script_problem(root)) else []
        try:
            if p := settings_problem(root):
                out.append(Difference("warn", p))
        except SettingsError as e:
            out.append(Difference("warn", str(e)))
        if (root / SESSIONS).exists():
            out.append(Difference("info", f"{SESSIONS}/ is retired: only {MASTER_PID} is kept"))
        return out

    def fix(self) -> None:
        """Install and register the hook. A settings file it cannot merge into is a SettingsError and stays as it is."""
        root = self.project.path
        if script_problem(root):
            print(f"  write {SCRIPT}: the status hook")
            (root / SCRIPT).parent.mkdir(parents=True, exist_ok=True)
            (root / SCRIPT).write_text(packaged())
        if settings_problem(root):
            text = settings_text(root)
            print(f"  write {SETTINGS}: register the status hook")
            (root / SETTINGS).parent.mkdir(parents=True, exist_ok=True)
            (root / SETTINGS).write_text(text)
        if (root / SESSIONS).exists():
            print(f"  delete {SESSIONS}/")
            shutil.rmtree(root / SESSIONS)

    def help(self) -> str:
        return ""

    def needs(self) -> list[str]:
        return [profiles.of(self.project.spec).harness, "cl9"]

    def home(self, home: Home) -> list[Missing]:
        """Claude's questions for a new user, cl9's skill, and what the agent wrote down for itself about the project."""
        out, state = [], json.loads(home.read(".claude.json") or "{}")
        folder = state.setdefault("projects", {}).setdefault(str(home.project), {})
        if not (state.get("hasCompletedOnboarding") and folder.get("hasTrustDialogAccepted")):
            state["hasCompletedOnboarding"] = folder["hasTrustDialogAccepted"] = True
            out.append(home.write(".claude.json", json.dumps(state, indent=2) + "\n", f"no first-run questions, and trust in {home.project}"))
        settings = json.loads(home.read(".claude/settings.json") or "{}")
        if YOLO in profiles.of(self.project.spec).args and not settings.get(YOLO_KNOWN):
            settings[YOLO_KNOWN] = True
            out.append(home.write(".claude/settings.json", json.dumps(settings, indent=2) + "\n", f"no question about {YOLO}, which the profile has"))
        if home.read(SKILL) != skills.rendered():
            out.append(home.write(SKILL, skills.rendered(), "cl9's skill"))
            out.append(Missing("link ~/.claude/skills/cl9 to it", ("sh", "-c", 'mkdir -p ~/.claude/skills && ln -sfn ../../.agents/skills/cl9 ~/.claude/skills/cl9')))
        for f in sorted((Path.home() / _memory(home.before)).glob("*.md")) if home.before != home.project else []:
            if f.is_file() and not home.read(name := f"{_memory(home.project)}/{f.name}"):
                out.append(home.write(name, f.read_text(), "the agent's memory of this project"))
        return out

    def status(self) -> Running | None:
        """The hook's record, when its session is the spec's, its state is not `ended` and its pid is still the recorded process."""
        rec, started = read_master_pid(self.project.path) or (None, "")
        session = self.project.spec.main.session
        if rec and session and rec.session == session and rec.state != "ended" and same_process(rec.pid, started):
            return rec
        return None

    def command(self) -> list[str]:
        main = self.project.spec.main
        if main.session and main.resume and not main.profile:  # from before there were profiles: as it was edited by hand
            return self._line(env.claude_cmd(main.resume))
        return self._line(self._harness(self._resume(main.session) if main.session else []))

    def _resume(self, session: str) -> list[str]:
        return ["--resume", session]

    def _harness(self, conversation: list[str]) -> list[str]:
        """The profile's command line for this conversation (CL9_CLAUDE applied); ProfileError without a usable profile."""
        profile = profiles.of(self.project.spec)
        return [*profile.wrap, *env.claude_cmd([profile.harness, *conversation, *profile.args])]

    def _line(self, harness: list[str]) -> list[str]:
        """As the project's user, if it has one: the screen's wrap, then the project environment, then the harness."""
        return self.project.isolation.argv([*self.project.spec.screen_wrap, *self.project.environment.argv(self.project.secrets.argv(harness))])

    def start(self) -> None:
        """A fresh conversation gets its id here, recorded before the launch: the hook knows the agent by it."""
        p, main = self.project, self.project.spec.main
        self.command()  # refuses without the isolation asked for: before anything is installed
        p.environment.ready()
        p.secrets.ready()
        if main.session:
            return self._launch(self.command())
        mf, sid = p.path / MANIFEST, str(uuid.uuid4())
        command, original = self._line(self._harness(["--session-id", sid])), mf.read_bytes()
        main.session, main.resume = sid, []
        p.save()
        try:
            self._launch(command)
        except Exception:  # the launch failed: forget the id, the next start is a fresh start again
            mf.write_bytes(original)
            raise

    def _launch(self, command: list[str]) -> None:
        (self.project.path / MASTER_PID).unlink(missing_ok=True)  # nobody runs: a leftover record must not outlive this launch
        self.project.screen.run(command)
