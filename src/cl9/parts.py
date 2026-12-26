"""The parts of a project as interfaces (ADR 0016). `Project` creates one provider for each; callers use the parts and
never ask which provider they have.

For whoever adds a provider (it lives in `providers/` and is chosen in `project.py`):
- `status` is what is there now, `check` says in words where it differs from the spec, `plan` returns the steps from one to
  the other and changes nothing. Only `Action.apply` changes something.
- "None" is a provider too: it has nothing, plans nothing and says so.
- Unknown is not missing: a provider that cannot read its status (offline, not logged in) says so and plans no repair.
- What belongs to a tool stays in its provider. Something a caller needs from one becomes a verb here that every provider
  answers, in words that name no tool.

`tests/unit/test_architecture.py` checks who may know what.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from . import env
from .actions import Action

if TYPE_CHECKING:
    from .project import Project

ERROR, WARN, INFO, OK = "error", "warn", "info", "ok"


@dataclass
class Finding:
    severity: str
    check: str
    message: str
    fix: str = ""


Findings = list[Finding]
Plan = list[Action]
Rows = list[dict]
Snapshot = dict[str, float]  # what is there -> its modification time


class PartError(RuntimeError):
    """A provider cannot do or read something; the message says what, for the user."""


class TasksError(PartError):
    def __init__(self, msg: str, state: str = "no-db"):
        super().__init__(msg)
        self.state = state  # as the web UI knows it: none | no-bd | no-db


class ScreenError(PartError):
    def __init__(self, msg: str, reached: bool = False):
        super().__init__(msg)
        self.reached = reached  # the text may already have reached the pane


class Part(ABC):
    def __init__(self, project: Project):
        self.project = project  # and through it the other parts

    @abstractmethod
    def status(self) -> object:
        """What is there now."""

    @abstractmethod
    def check(self) -> Findings:
        """Where that differs from the spec, for `cl9 doctor`."""

    @abstractmethod
    def plan(self) -> Plan:
        """The steps from status to spec."""

    @abstractmethod
    def brief(self) -> str:
        """What the agent is told about it in .cl9/AGENTS.md; empty when there is nothing to say."""


class Storage(Part):
    """Where the project is kept, and its history if there is one.

    Every provider guarantees that `project.path` is a real local folder: a plain `pathlib.Path` that other programs can
    open. A remote store would mount or sync it.

    The questions below are about the folder as it is: it can have a history that somebody else looks after."""

    @abstractmethod
    def publish(self) -> Plan:
        """The last steps of a plan: send out what the other parts added."""

    @abstractmethod
    def changes(self, *paths: str, folders: bool = False) -> list[str] | None:
        """New and changed files that are not in the history yet, below these paths or all; `folders`: a new folder counts
        as one. None: there is no history, so there is no answer, which is not the same as no changes."""

    @abstractmethod
    def prepared(self) -> bool:
        """Is something set aside for the next commit already? Whoever makes that takes it along."""

    @abstractmethod
    def hooks_path(self) -> str:
        """Where git takes this project's hooks from when that was changed, else empty."""

    @abstractmethod
    def hooks_dir(self) -> Path | None:
        """The hooks folder git uses unless that was changed; None without a repository."""

    @abstractmethod
    def reset_hooks_path(self) -> None: ...

    def declare(self) -> None:
        """Write into the spec of a new project what cl9 declares unasked."""


class Wiki(Part):
    @abstractmethod
    def list(self) -> Rows:
        """Every page with its Markdown (links between pages resolved for the web UI) and the pages that link to it."""

    @abstractmethod
    def snapshot(self) -> Snapshot:
        """The pages and when they changed: cheap, for the UI's live updates."""

    @abstractmethod
    def folder(self) -> Path:
        """Where its files are. Only the project's own path is resolved: a link out of the project stays one."""


class Tasks(Part):
    @abstractmethod
    def list(self) -> Rows:
        """All tasks that are open or were closed lately; raises TasksError."""

    @abstractmethod
    def comments(self, task: str, listed: Callable[[], Rows]) -> Rows:
        """The comments on a task; KeyError when it is not one. `listed` gives the tasks as last listed, for a tool that
        would answer for tasks of others too."""

    @abstractmethod
    def signature(self) -> bytes | None:
        """Changes whenever a task does, and is cheap to ask. None: only listing them again can tell."""


class Presentations(Part):
    @abstractmethod
    def list(self) -> Rows:
        """Every presentation with its slides as Markdown, newest first."""

    @abstractmethod
    def snapshot(self) -> Snapshot:
        """The decks and when they changed."""

    @abstractmethod
    def folder(self, deck: str) -> Path:
        """As for the wiki; KeyError when that cannot be the name of one."""


class Screen(Part):
    """Where the project's agent and editor are shown."""

    def require(self) -> None:
        """Raises ScreenError when nothing can run here at all; asked before anything is prepared."""

    @abstractmethod
    def run(self, argv: list[str]) -> None:
        """Start the agent's command line in a terminal of this project. Types nothing."""

    @abstractmethod
    def send(self, terminal: str, text: str) -> None:
        """Type into the terminal with this id."""

    def editor_argv(self) -> list[str]:
        """The editor pane's command line, in the project environment; empty when there is no editor pane.

        Used by `start` (not yet built).
        """
        editor = self.project.spec.screen_editor
        return env.project_argv(self.project.path, ["sh", "-c", editor]) if editor else []


@dataclass
class Running:
    """The running agent."""
    session: str
    pid: int
    terminal: str  # herdr:<id> | tmux:<pane> | -
    state: str
    since: str
    started: str = ""  # start time of the pid


class Agent(Part):
    """The project's master agent."""

    local_files: tuple[str, ...] = ()  # what cl9 writes for the harness that is only for this machine, so not for git

    @abstractmethod
    def status(self) -> Running | None:
        """The agent when it runs: the one check of that."""

    @abstractmethod
    def start(self) -> None:
        """Start it on the project's screen; raises ScreenError. The caller has asked whether it runs."""

    @abstractmethod
    def launch_argv(self) -> list[str]:
        """The whole command line that brings the agent back, in the project's environment."""

    @abstractmethod
    def resume_argv(self, session: str, extra: str = "") -> list[str]:
        """The harness's own command line for resuming `session`, as recorded in the spec."""
