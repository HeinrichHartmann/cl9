"""Tasks in beads, inside the project (ADR 0002)."""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .. import env
from ..actions import Action
from ..parts import (
    ERROR,
    INFO,
    OK,
    WARN,
    Finding,
    Findings,
    Plan,
    Rows,
    Tasks,
    TasksError,
)
from .process import Timeout, capture

INIT_ARGS = ["init", "--skip-agents", "--skip-hooks", "--non-interactive", "--quiet"]
HOOK_SUFFIXES = (".backup", ".old")
ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
# Files `bd init` commits when they have changes, besides anything staged.
TOUCHED = (".gitignore", "AGENTS.md", "CLAUDE.md", ".claude", ".codex", ".cursor", ".agents")
_lock = threading.Lock()  # embedded Dolt: one bd at a time


@dataclass
class State:
    store: bool
    hooks_path: str = ""  # core.hooksPath if it points into .beads
    displaced: list[Path] = field(default_factory=list)  # hooks beads moved aside
    agents_blocks: list[str] = field(default_factory=list)  # BEGIN BEADS ... markers in briefs


def available() -> bool:
    return shutil.which(env.bd()) is not None


def init_cmd() -> list[str]:
    return [env.bd(), *INIT_ARGS]


def init(root: Path) -> None:
    r = capture(init_cmd(), cwd=root)
    if r.returncode != 0:
        raise RuntimeError(f"bd init failed: {(r.stderr or r.stdout).strip()}")


def _bd(root: Path, *args: str) -> object:
    with _lock:
        try:
            r = capture([env.bd(), *args, "--json"], cwd=root, timeout=20, env={**os.environ, "NO_COLOR": "1"})
        except FileNotFoundError:
            raise TasksError("bd is not installed", "no-bd") from None
        except Timeout:
            raise TasksError("bd did not answer within 20 s") from None
    if r.returncode != 0:
        raise TasksError((r.stderr or r.stdout).strip().split("\n")[0] or "bd failed")
    try:
        return json.loads(r.stdout) if r.stdout.strip() else None
    except ValueError:
        raise TasksError("bd printed something that is not JSON") from None


class Beads(Tasks):
    def status(self) -> State:
        root, storage = self.project.path, self.project.storage
        st = State(store=(root / ".beads").is_dir())
        hp = storage.hooks_path()
        if ".beads" in Path(hp).parts:
            st.hooks_path = hp
            hdir = root / hp  # an absolute one stays as it is
            if hdir.is_dir():
                st.displaced = sorted(p for p in hdir.iterdir() if p.suffix in HOOK_SUFFIXES)
        for name in ("AGENTS.md", "CLAUDE.md"):
            p = root / name
            if p.is_file() and not p.is_symlink():
                st.agents_blocks += [f"{name}: {m}" for m in re.findall(r"<!-- BEGIN (BEADS[^>]*?) -->", p.read_text())]
        return st

    def check(self) -> Findings:
        out, st = [], self.status()
        if not st.store:
            out.append(Finding(ERROR, "tasks", "beads not initialized (.beads/ missing)", "cl9 doctor --fix"))
        if not available():
            out.append(Finding(ERROR, "tasks", "`bd` not on PATH", "install beads"))
        if st.hooks_path:
            out.append(Finding(WARN, "tasks", f"beads took over git hooks (core.hooksPath={st.hooks_path}); cl9 uses none",
                               "cl9 doctor --fix"))
        if st.agents_blocks:
            out.append(Finding(INFO, "tasks", f"beads blocks in brief: {'; '.join(st.agents_blocks)}",
                               "bd setup <recipe> --remove (the cl9 section covers tasks)"))
        return out or [Finding(OK, "tasks", "beads")]

    def plan(self) -> Plan:
        st = self.status()
        return [*([] if st.store else self._create()), *(self._undo_hooks(st) if st.hooks_path else [])]

    def _create(self) -> Plan:
        root, storage = self.project.path, self.project.storage
        if not available():
            return [Action("skip", ".beads/", "`bd` not on PATH: install beads")]
        note = " ".join(init_cmd()) + "; bd commits its config"
        # bd init commits everything staged, plus changes in its own integration files; never sweep the owner's work into it
        dirty = storage.changes(*TOUCHED, folders=True)
        if dirty is None:
            if not storage.plan():
                note += "; creates a git repo"
        elif dirty or storage.prepared():
            return [Action("skip", ".beads/", f"uncommitted changes ({', '.join(dirty or ['staged files'])}): bd init would commit them; commit first")]
        return [Action("run", ".beads/", note, lambda: init(root))]

    def _undo_hooks(self, st: State) -> Plan:
        """Undo beads' git-hook take-over (design §4.3). Never deletes .beads/hooks."""
        root, storage = self.project.path, self.project.storage
        hooks = storage.hooks_dir()
        out = [Action("git-config", "core.hooksPath", f"unset (was {st.hooks_path})", storage.reset_hooks_path, repair=True)]
        for src in st.displaced if hooks else []:
            assert hooks is not None
            dest = hooks / src.stem
            if dest.exists():
                out.append(Action("skip", f".git/hooks/{src.stem}", f"exists; displaced copy left at {src.relative_to(root)}", repair=True))
                continue

            def apply(src: Path = src, dest: Path = dest) -> None:
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dest)
                os.chmod(dest, 0o755)

            out.append(Action("create", f".git/hooks/{src.stem}", f"restored from {src.relative_to(root)}", apply, repair=True))
        return out

    def brief(self) -> str:
        return "- Tasks: beads (`bd ready`; `bd prime` for full context). No TODO files."

    def list(self) -> Rows:
        """All issues, newest first, each flagged `ready`."""
        root = self.project.path
        all_ = _bd(root, "list", "--all", "-n", "0", "--sort", "updated") or []
        ready = _bd(root, "ready", "-n", "0") or []
        ready_ids = {i["id"] for i in ready if isinstance(i, dict)}  # type: ignore[union-attr]
        return [{**i, "ready": i["id"] in ready_ids} for i in all_ if isinstance(i, dict)]  # type: ignore[union-attr]

    def comments(self, task: str, listed: Callable[[], Rows]) -> Rows:
        """The one thing the task list lacks. (`bd show` is not used: it writes bd's last-touched issue.)"""
        if not ID.match(task):
            raise KeyError(task)
        out = _bd(self.project.path, "comments", task)
        return out if isinstance(out, list) else []

    def signature(self) -> bytes:
        """The root hash of the task database, in the Dolt manifest under `.beads/embeddeddolt/`: it changes on every bd
        write, never on a read (`last-touched` does neither). Empty when there is no database."""
        out = b""
        for p in sorted((self.project.path / ".beads" / "embeddeddolt").glob("*/.dolt/noms/manifest")):
            with contextlib.suppress(OSError):  # replaced this moment: seen on the next poll
                out += p.read_bytes()
        return out
