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

    def _call(self, argv: list[str], **more) -> CompletedProcess[str]:
        """bd in the project's environment: loaded into it, or, when cl9 may not load it, started by it."""
        e = self.project.environment
        return capture(argv if self.project.isolation.trusts_env() else e.argv(argv), cwd=self.project.path, env={**e.vars(), "NO_COLOR": "1"}, **more)

    def diff(self) -> list[Difference]:
        out = []
        if not self._exists():
            out.append(Difference("error", f"beads not initialized (.beads/ missing){self._blocked()}"))
        if not available(self.project.environment):
            out.append(Difference("error", "`bd` not on PATH: install beads"))
        for name in ("AGENTS.md", "CLAUDE.md"):
            p = self.project.path / name
            if p.is_file() and not p.is_symlink() and (blocks := re.findall(r"<!-- BEGIN (BEADS[^>]*?) -->", p.read_text())):
                out.append(Difference("info", f"beads blocks in {name}: {'; '.join(blocks)}: bd setup <recipe> --remove (the cl9 section covers tasks)"))
        return out

    def fix(self) -> None:
        if self._exists() or self._blocked() or not available(self.project.environment):
            return
        new_repo = "" if self.project.storage.changes() is not None else "; it creates a git repo"
        print(f"  run {' '.join(init_cmd())}; bd commits its config{new_repo}")
        init(self.project.path, self._call)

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
