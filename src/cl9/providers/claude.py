"""The agent in Claude Code. Its status comes from a hook (ADR 0006): a packaged script, registered in
.claude/settings.local.json, that writes `.cl9/master.pid`."""

from __future__ import annotations

import json
import os
import re
import shutil
import time
import uuid
from collections.abc import Mapping
from importlib import resources
from pathlib import Path

from .. import env, skills
from ..migration import hindrance
from ..parts import (
    Agent,
    Difference,
    Home,
    Missing,
    PartError,
    Running,
    ScreenError,
)
from . import account
from .process import Timeout, capture

SCRIPT = Path(".cl9/hooks/status.sh")
SETTINGS = Path(".claude/settings.local.json")
SESSIONS = Path(".cl9/sessions")  # retired
MASTER_PID = Path(".cl9/master.pid")
EVENTS = ("SessionStart", "UserPromptSubmit", "Stop", "StopFailure", "Interrupt", "Notification", "SessionEnd")
YOLO, YOLO_KNOWN = "--dangerously-skip-permissions", "skipDangerousModePermissionPrompt"
SKILL = ".agents/skills/cl9/SKILL.md"
HARNESS = "harness.json"  # in a snapshot: the harness and its version
SESSION = re.compile(r"[A-Za-z0-9_-]+")
SUFFIX = '.cl9/hooks/status.sh"'  # recognises cl9's entries whatever root they point at
# $1 what a snapshot kept, which is removed once all is copied; then pairs: the name's source, its place. No link is copied over as
# the file it points to
PLACE = '''umask 077
root=$1; shift
while [ $# -gt 0 ]; do
  if [ -L "$1" ]; then :
  elif [ -d "$1" ]; then mkdir -p "$2" && chmod -R u+w "$2" && cp -Rpf "$1/." "$2/" || exit 1
  elif [ -e "$1" ]; then mkdir -p "$(dirname "$2")" && cp -pf "$1" "$2" || exit 1
  fi
  shift 2
done
chmod -R u+w "$root" && rm -rf "$root"'''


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
        return Running(kv["session"], int(kv["pid"]), kv.get("terminal", "-"), "idle" if kv.get("state") == "started" else kv.get("state", ""),  # it came up and has nothing to do
                       kv.get("since", "")), kv.get("started", "")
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


def args_of(pid: int) -> str:
    try:
        return capture(["ps", "-ww", "-o", "args=", "-p", str(pid)], timeout=10).stdout.strip()
    except (OSError, Timeout):
        return ""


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
    """Where Claude Code keeps an agent's notes about a folder, in a home."""
    return f".claude/projects/{re.sub(r'[^A-Za-z0-9]', '-', str(project))}/memory"


def _own_memory(project: Path) -> Path:
    """The same for whoever runs cl9, who may keep Claude's folder elsewhere."""
    return env.claude_home() / _memory(project).removeprefix(".claude/")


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
        return [self.project.spec.agent.provider, "cl9"]

    def home(self, home: Home) -> list[Missing]:
        """Claude's questions for a new user, cl9's skill, and what the agent wrote down for itself about the project."""
        out, state = [], json.loads(home.read(".claude.json") or "{}")
        folder = state.setdefault("projects", {}).setdefault(str(home.project), {})
        if not (state.get("hasCompletedOnboarding") and folder.get("hasTrustDialogAccepted")):
            state["hasCompletedOnboarding"] = folder["hasTrustDialogAccepted"] = True
            out.append(home.write(".claude.json", json.dumps(state, indent=2) + "\n", f"no first-run questions, and trust in {home.project}"))
        settings = json.loads(home.read(".claude/settings.json") or "{}")
        if YOLO in self.project.spec.agent.args and not settings.get(YOLO_KNOWN):
            settings[YOLO_KNOWN] = True
            out.append(home.write(".claude/settings.json", json.dumps(settings, indent=2) + "\n", f"no question about {YOLO}, which is among its flags"))
        if home.read(SKILL) != skills.rendered():
            out.append(home.write(SKILL, skills.rendered(), "cl9's skill"))
            out.append(Missing("link ~/.claude/skills/cl9 to it", ("sh", "-c", 'mkdir -p ~/.claude/skills && ln -sfn ../../.agents/skills/cl9 ~/.claude/skills/cl9')))
        for f in sorted(_own_memory(home.before).glob("*.md")) if home.before != home.project else []:
            if f.is_file() and not home.read(name := f"{_memory(home.project)}/{f.name}"):
                out.append(home.write(name, f.read_text(), "the agent's memory of this project"))
        return out

    def status(self) -> Running | None:
        """The hook's record, when its session is the spec's, its state is not `ended` and its pid is still the recorded process."""
        rec, started = read_master_pid(self.project.path) or (None, "")
        session = self.project.state.session
        if rec and session and rec.session == session and rec.state != "ended" and same_process(rec.pid, started):
            return rec
        return None

    def memory(self) -> Mapping[str, Path] | None:
        who = account.owner(self.project.path)
        if who and who.pw_uid != os.geteuid():  # the project has a user of its own: it is all in that home
            home = Path(who.pw_dir) / ".claude"
        else:
            home = env.claude_home()
        notes = home / _memory(self.project.path).removeprefix(".claude/")
        files = {"memory": notes}
        session = self.project.state.session
        if SESSION.fullmatch(session):  # the file is the agent's to write: never a path
            files |= {f"{session}.jsonl": notes.parent / f"{session}.jsonl", session: notes.parent / session,
                      f"file-history/{session}": home / "file-history" / session}
        return files

    def place(self, source: Path) -> None:
        files = self.memory()
        if files is None:
            raise PartError(f"cl9 cannot carry the conversation of {self.project.spec.agent.provider}")
        pairs = [str(x) for name, there in files.items() for x in (source / name, there)]
        r = capture(["sh", "-c", PLACE, "sh", str(source), *pairs], cwd=self.project.path)
        if r.returncode != 0:
            raise PartError(f"the conversation is not in its place, it stays in {source}: {r.stderr.strip()[-300:]}")

    def export(self) -> dict[str, str]:
        """Which harness, in which version, and whether its conversation is there to be taken."""
        name, session, files, missing = self.project.spec.agent.provider, self.project.state.session, self.memory(), ""
        if files is None:
            missing = f"cl9 cannot take the conversation of {name}"
        elif session:
            transcript = files.get(f"{session}.jsonl")
            # asked as the user the project runs as: the home may be closed to whoever runs cl9
            if not transcript or capture(["test", "-f", str(transcript)], cwd=self.project.path).returncode:
                missing = f"there is no file {transcript}" if transcript else "the recorded session is no name of a conversation"
        said = {"name": name, "version": self._version(), "session": session, "missing": missing}
        return {HARNESS: json.dumps(said) + "\n"}

    def _version(self) -> str:
        """As the harness says it in the project's environment; empty when it does not."""
        e = self.project.environment
        line = env.claude_cmd([self.project.spec.agent.provider, "--version"])
        try:
            r = capture(line if self.project.isolation.trusts_env() else e.argv(line), cwd=self.project.path, env=e.vars(),
                        input="", timeout=30)
        except (OSError, Timeout, PartError):
            return ""
        found = re.search(r"\d+(\.\d+)+\S*", r.stdout) if r.returncode == 0 else None
        return found[0] if found else ""

    def command(self) -> list[str]:
        session = self.project.state.session
        return self._line(self._resume(session) if session else [])

    def _resume(self, session: str) -> list[str]:
        return ["--resume", session]

    def _line(self, conversation: list[str]) -> list[str]:
        """Isolated, then the screen's wrap, then the project's environment, then the agent with its flags (CL9_CLAUDE applied)."""
        spec = self.project.spec
        agent = env.claude_cmd([spec.agent.provider, *conversation, *spec.agent.args])
        return self.project.isolation.argv([*spec.screen_wrap, *self.project.environment.supply(agent)])

    def start(self) -> None:
        """A new conversation gets its id here, and it is written down before the launch: the hook knows the agent by it."""
        p = self.project
        self.command()  # refuses without the isolation asked for: before anything is installed
        p.environment.ready()
        self._heard()
        old = p.state.session
        if old and not self._unsaid(old):
            return self._launch(self.command())
        sid = str(uuid.uuid4())
        command = self._line(["--session-id", sid])
        if old:
            print(f"session {old} has no conversation yet: starting a new one")
        p.state.session = sid
        p.state.save(p.path)
        try:
            self._launch(command)
        except ScreenError:  # nothing was launched, so there is no such conversation
            p.state.session = old
            p.state.save(p.path)
            raise

    def _unsaid(self, session: str) -> bool:
        """Claude writes a conversation's file at the first turn, and ends at once when asked to resume one without. Only a clear
        no counts: where the file cannot be looked for, the session stays."""
        there = (self.memory() or {}).get(f"{session}.jsonl")
        if not there:
            return False
        # asked as the user the project runs as: the home may be closed to whoever runs cl9
        r = capture(["sh", "-c", '[ -f "$1" ] || echo none', "sh", str(there)], cwd=self.project.path)
        return r.returncode == 0 and r.stdout.strip() == "none"

    def _heard(self) -> None:
        """An agent whose hook is not there never reports, and would be taken for stopped while it runs. An outdated script is no reason."""
        try:
            missing = "" if (self.project.path / SCRIPT).is_file() else f"{SCRIPT} missing"
            missing = missing or settings_problem(self.project.path)
        except SettingsError as e:
            missing = str(e)
        if missing:
            raise PartError(f"nothing started, cl9 would not hear from the agent: {missing}: `cl9 doctor --fix`")

    def here(self) -> str:
        return os.environ.get("CLAUDE_CODE_SESSION_ID", "")

    def _launch(self, command: list[str]) -> None:
        self._may_run()  # asked again here: a move may have begun while the environment was made ready
        (self.project.path / MASTER_PID).unlink(missing_ok=True)  # nobody runs: a leftover record must not outlive this launch
        self.project.screen.run(command)
        try:
            self._came_up()
        finally:  # or while it came up, also when it did not report
            if hindrance(self.project.path):
                self._withdraw()
                self._may_run()

    def _withdraw(self) -> None:
        if self.status():
            return self.stop()
        for name in self.project.screen.terminals():  # one that has not reported yet, or never will
            self.project.screen.close(name)

    def _may_run(self) -> None:
        if why := hindrance(self.project.path):
            raise ScreenError(why)

    def _came_up(self) -> None:
        """Its first event says so. A question it asks before that, such as whether to trust the folder, only its owner can answer."""
        end = time.monotonic() + env.agent_wait()
        while (rec := self.status()) is None:
            if time.monotonic() > end:
                raise PartError(f"the agent was launched, but did not report within {env.agent_wait():g} s: look at its terminal; it may have ended, or ask something")
            time.sleep(0.2)
        if rec.state == "blocked":
            raise PartError(f"the agent came up and asks something: look at its terminal, {rec.terminal}")

    def stop(self) -> None:
        rec = self.status()
        if rec is None:
            return
        where = self.project.screen_at(rec.terminal)
        if where is None:
            raise PartError(f"it runs outside of a screen manager (process {rec.pid}): end it there")
        screen, terminal = where
        screen.close(terminal)
        end = time.monotonic() + env.agent_wait()
        while self.status() is not None:
            if time.monotonic() > end:
                raise PartError(f"still running after {env.agent_wait():g} s (process {rec.pid})")
            time.sleep(0.2)

    def outdated(self) -> bool:
        """Seen on its command line: the flags after the conversation. A pinned one was started for another, so nothing is known."""
        rec = self.status()
        if rec is None:
            return False
        _, there, flags = args_of(rec.pid).partition(rec.session)
        return bool(there) and flags.strip() != " ".join(self.project.spec.agent.args)
