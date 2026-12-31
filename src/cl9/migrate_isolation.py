"""`cl9 migrate isolation` (ADR 0027 §3): a user of the project's own, and the way back. What is done as root is the isolation's
`pending`, `leave` and `apply`; here is what the project says about itself before and after.

The manifest never asks for less than there is: `unix-user` is written before the first command, and while the project is not set up
nothing of it starts; `none` only when the folder is the operator's again."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from . import index
from .migration import Migration
from .parts import AGREED, PartError
from .project import Project


class _Isolation(Migration):
    new_conversation = True

    def _as_user(self) -> Project:
        """The project as with a user of its own, whatever the manifest says now."""
        return Project(self.project.path, replace(self.project.spec, isolation="unix-user"))

    def _register(self, path: Path) -> None:
        """With the switch itself: the index never names a folder that is gone once this is done. A project that is not registered
        stays so."""
        idx = index.load()
        if entry := idx.by_uuid(self.project.spec.uuid):
            entry.path, entry.found, entry.observed = str(path), True, index.now()
            idx.save()

    def _finding(self, step: Callable[[], Project]) -> Project:
        """A failure after the move leaves the shell in a folder that is gone: say where to go on."""
        try:
            return step()
        except (OSError, RuntimeError) as e:
            if self.project.path.exists():
                raise
            raise PartError(f"{e}\n{self.project.path} has been moved, the `mv` above says where to: run the command there") from None


def set_up(there: Project, shown: list[str]) -> Project:
    """Do what the owner agreed to, `shown`, to give this project a user of its own; the project where it is then. PartError."""
    # asked again: the agent may have written to its memory until it was stopped
    if new := [ln for ln in there.isolation.pending() if ln not in shown]:
        raise PartError("more to do than you agreed to, run the command again:\n" + "\n".join(f"  {ln}" for ln in new))
    path = there.isolation.apply()
    project = Project.load(path)
    if left := [ln for ln in project.isolation.pending() if ln not in shown]:
        raise PartError("not all is set up yet, run the command again:\n" + "\n".join(f"  {ln}" for ln in left))
    (path / AGREED).unlink(missing_ok=True)
    return project


class ToUser(_Isolation):
    _there: Project
    _shown: list[str]

    def plan(self) -> list[str]:
        self._there = there = self._as_user()
        self._shown = []
        # `done`: a run that stopped after the move may still have the home to fill
        if not (self.record.done or there.isolation.moves() or there.spec != self.project.spec):
            return []
        self._shown = there.isolation.pending()
        return ["comes along: the folder with all that is in it, and what the agent noted for itself about the project",
                "does not: the conversation, your logins and keys, the variables of your environment; tools come from mise",
                "the manifest says `unix-user`; rules for nono no longer apply",
                *self._shown]

    def carry(self) -> None:
        self.note("begun", "yes")
        if self._there.spec != self.project.spec:
            self._there.save()

    def switch(self) -> Project:
        return self._finding(self._set_up)

    def _set_up(self) -> Project:
        project = set_up(self._there, self._shown)
        # before anything asks: the index still says where the agent's memory was until now
        self._register(project.path)
        project.secrets.fix()  # the rights given for the move opened them, as far as the file's mode says
        return project


class ToOperator(_Isolation):
    _there: Project

    def plan(self) -> list[str]:
        to = self._folder()
        self._there = self._as_user()
        lines = self._there.isolation.leave(to)
        if not lines and not self.record.done:
            return []
        return [f"comes along: the folder with all that is in it, to {to}, as yours; the manifest says `none`",
                "from then on nothing is isolated: what the agent wrote there, such as git hooks, a git config or .envrc, runs as you",
                "does not: the conversation",
                *lines]

    def carry(self) -> None:
        self.note("to", str(self._folder()))

    def switch(self) -> Project:
        return self._finding(self._move_back)

    def _move_back(self) -> Project:
        path = self._there.isolation.apply()
        project = Project.load(path)
        project.spec.isolation = "none"
        project.save()
        (path / AGREED).unlink(missing_ok=True)
        self._register(path)
        project.secrets.fix()
        return Project.load(path)

    def _folder(self) -> Path:
        noted = self.record.done.get("to")
        to = self.options.to or (Path(noted) if noted else None)
        if to is None:
            raise PartError("say where to: cl9 migrate isolation none --to PATH")
        if noted and str(to) != noted:
            raise PartError(f"this migration goes to {noted}, not {to}")
        return to
