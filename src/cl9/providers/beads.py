"""Tasks in beads, inside the project (ADR 0002). git hooks are kept out: `bd init --skip-hooks`."""

from __future__ import annotations

import contextlib
import json
import re
import threading
from collections.abc import Callable, Sequence
from pathlib import Path

from .. import env
from ..parts import Comment, Difference, Environment, PartError, Task
from .items import signed
from .listed import Listed
from .process import CompletedProcess, Timeout, capture

INIT_ARGS = ["init", "--skip-agents", "--skip-hooks", "--non-interactive", "--quiet"]
# Files `bd init` commits when they have changes, besides anything staged.
TOUCHED = (".gitignore", "AGENTS.md", "CLAUDE.md", ".claude", ".codex", ".cursor", ".agents")
_lock = threading.Lock()  # embedded Dolt: one bd at a time


def bootstrap_cmd() -> list[str]:
    """Loads the tasks a repository already has. sandbox: nothing is sent to a remote."""
    return [env.bd(), "--sandbox", "bootstrap", "--yes"]


def init_cmd() -> list[str]:
    return [env.bd(), *INIT_ARGS]


def available(environment: Environment) -> bool:
    return environment.has(env.bd())


def init(root: Path, call: Callable[[list[str]], CompletedProcess[str]]) -> None:
    r = call(init_cmd())
    if r.returncode != 0:
        raise PartError(f"bd init failed in {root}: {(r.stderr or r.stdout).strip()}")


class Beads(Listed):
    def needs(self) -> list[str]:
        return [env.bd()]

    def tools(self) -> dict[str, str | None]:
        """bd has a database: an older one may not be able to read what a newer one wrote."""
        try:
            r = capture([env.bd(), "version"], timeout=20)
        except (OSError, Timeout):
            return {"bd": None}
        said = re.search(r"\d+(\.\d+)+", r.stdout)
        return {"bd": said[0] if said and r.returncode == 0 else ""}

    def _call(self, argv: list[str], **more) -> CompletedProcess[str]:
        """bd in the project's environment: loaded into it, or, when cl9 may not load it, started by it. It is told where the
        project's database is, so that it never searches upward and finds a parent's (principle 13), and its git is not to look
        for a repository above the folder, where `bd init` would commit. By `env`, inside all of that: the environment does not
        override it, and it reaches a project that runs as a user of its own."""
        e = self.project.environment
        argv = ["env", f"BEADS_DIR={self.project.path / '.beads'}", f"GIT_CEILING_DIRECTORIES={self.project.path.parent}", *argv]
        r = capture(argv if self.project.isolation.trusts_env() else e.argv(argv), cwd=self.project.path, env={**e.vars(), "NO_COLOR": "1"}, **more)
        if r.returncode == 127:  # what `env` says when there is no such program
            raise FileNotFoundError(env.bd())
        return r

    def export(self) -> dict[str, str]:
        """A copy of the database's files taken during a write may not open any more (ADR 0028)."""
        if not self._exists() or self._without_database():
            return {}
        with _lock:
            try:
                r = self._call([env.bd(), "export", "--all", "--include-memories"], timeout=600)
            except (FileNotFoundError, Timeout):
                raise PartError("cannot export the tickets: `bd export` did not run") from None
        if r.returncode != 0:
            raise PartError(f"cannot export the tickets: {(r.stderr or r.stdout).strip().split(chr(10))[0] or 'bd export failed'}")
        return {"tickets.jsonl": r.stdout}

    def diff(self) -> list[Difference]:
        out = []
        if not self._exists():
            out.append(Difference("error", f"beads not initialized (.beads/ missing){self._blocked()}"))
        elif there := self._other_database():
            out.append(Difference("error", f"the task database here is {there!r}, but .beads/metadata.json, which came with git, names {self._named()!r}: two task "
                                           "lists for one repository. Save the one here (`bd list --all --json`), move .beads/embeddeddolt aside, then "
                                           "`cl9 doctor --fix` loads the other"))
        elif self._without_database():
            out.append(Difference("error", "no task database here, only the settings from git: `cl9 doctor --fix` loads the tasks the repository has"))
        if not available(self.project.environment):
            out.append(Difference("error", "`bd` not on PATH: install beads"))
        for name in ("AGENTS.md", "CLAUDE.md"):
            p = self.project.path / name
            if p.is_file() and not p.is_symlink() and (blocks := re.findall(r"<!-- BEGIN (BEADS[^>]*?) -->", p.read_text())):
                out.append(Difference("info", f"beads blocks in {name}: {'; '.join(blocks)}: bd setup <recipe> --remove (the cl9 section covers tasks)"))
        return out

    def fix(self) -> None:
        if not available(self.project.environment):
            return
        if self._without_database():  # a clone: the repository has a task list already, so no second one
            print(f"  run {' '.join(bootstrap_cmd())}")
            r = self._call(bootstrap_cmd())
            if r.returncode != 0:
                raise PartError(f"bd bootstrap failed: {(r.stderr or r.stdout).strip()}")
        if self._exists() or self._blocked():
            return
        print(f"  run {' '.join(init_cmd())}; in a git repository bd commits its config")
        init(self.project.path, self._call)

    def _named(self) -> str:
        """The embedded database the settings name; empty when there are none, or it is kept elsewhere."""
        try:
            said = json.loads((self.project.path / ".beads/metadata.json").read_text())
            return str(said.get("dolt_database", "")) if said.get("dolt_mode") == "embedded" else ""
        except (OSError, ValueError, AttributeError):
            return ""

    def _databases(self) -> list[str]:
        try:
            return sorted(p.name for p in (self.project.path / ".beads/embeddeddolt").iterdir() if (p / ".dolt").is_dir())
        except FileNotFoundError:
            return []

    def _without_database(self) -> bool:
        return bool(self._named()) and not self._databases()

    def _other_database(self) -> str:
        """The name counts exactly: on macOS `Penny` and `penny` are one folder, and still two lists."""
        there = self._databases()
        return ", ".join(there) if self._named() and there and self._named() not in there else ""

    def help(self) -> str:
        return "- Tasks: beads (`bd ready`; `bd prime` for full context). No TODO files."

    def comments(self, id: str) -> Sequence[Comment]:
        """The one thing the list lacks. (`bd show` is not used: it writes bd's last-touched issue.)"""
        out = self._bd("comments", self.get(id).id)
        return [Comment(c.get("author") or "", c.get("created_at") or "", c.get("text") or "", str(c.get("id", ""))) for c in out]

    def create(self, title: str, text: str, sender: str = "", public: bool = False) -> str:
        """Never public: beads' data is not in the repository's files."""
        if not self._exists():
            raise PartError("beads not initialized: run `cl9 doctor --fix` there")
        out = self._ask("create", "--body-file", "-", "--allow-empty-description", "--", title, input=signed(text, sender))
        if not isinstance(out, dict) or not out.get("id"):
            raise PartError("bd did not say which task it created")
        return out["id"]

    def _exists(self) -> bool:
        return (self.project.path / ".beads").is_dir()

    def _blocked(self) -> str:
        """Why `bd init` must wait, else empty: it commits everything staged, plus changes in its own integration files, and
        that must never sweep the owner's work in."""
        storage = self.project.storage
        dirty = storage.changes(*TOUCHED) or (["staged files"] if storage.changes(prepared=True) else [])
        return f": uncommitted changes ({', '.join(dirty)}): bd init would commit them; commit first" if dirty else ""

    def _signature(self) -> bytes:
        """The root hash of the task database, in the Dolt manifest: it changes on every bd write, never on a read
        (`last-touched` does neither). Empty when there is no database."""
        out = b""
        for p in sorted((self.project.path / ".beads" / "embeddeddolt").glob("*/.dolt/noms/manifest")):
            with contextlib.suppress(OSError):  # replaced this moment: seen the next time
                out += p.read_bytes()
        return out

    def _bd(self, *args: str) -> list[dict]:
        out = self._ask(*args)
        return [x for x in out if isinstance(x, dict)] if isinstance(out, list) else []

    def _ask(self, command: str, *args: str, input: str | None = None) -> object:
        with _lock:
            try:
                r = self._call([env.bd(), command, "--json", *args], timeout=20, input=input)
            except FileNotFoundError:
                raise PartError("bd is not installed") from None
            except Timeout:
                raise PartError("bd did not answer within 20 s") from None
        if r.returncode != 0:
            raise PartError((r.stderr or r.stdout).strip().split("\n")[0] or "bd failed")
        try:
            return json.loads(r.stdout) if r.stdout.strip() else None
        except ValueError:
            raise PartError("bd printed something that is not JSON") from None

    def _all(self) -> list[Task]:
        return self._read()  # which is all of them: the database is here

    def _read(self) -> list[Task]:
        """All issues, newest first. `status` is the board's column: an open one that waits for another is blocked."""
        issues = self._bd("list", "--all", "-n", "0", "--sort", "updated")
        ready = {i["id"] for i in self._bd("ready", "-n", "0")}
        out = []
        for i in issues:
            status = i.get("status") or "open"
            waits = status == "open" and i["id"] not in ready and i.get("dependency_count")
            out.append(Task(i["id"], i.get("title") or "", "blocked" if waits else status, i.get("priority", 2), i.get("labels") or [],
                            i.get("updated_at") or "", i.get("description") or "", i.get("created_at") or "", i.get("closed_at") or "",
                            [d["depends_on_id"] for d in i.get("dependencies") or [] if "depends_on_id" in d],
                            {**i, "ready": i["id"] in ready}))
        return out
