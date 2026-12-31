"""The parts of a project as interfaces (ADR 0016). `Project` creates one provider for each; callers use the parts and
never ask which provider they have.

This file is the contract, and it is exact: a public method more is a decision, made in the ADR and in
`tests/unit/test_architecture.py` first. For whoever adds a provider (it lives in `providers/`, is chosen in `project.py`):

- Only the provider knows its tool, and only `providers/process.py` starts processes.
- `diff` tells, `fix` does. `diff` changes nothing: no file, no repository, nothing at GitHub, Todoist or Linear.
- "None" is a provider too: it has nothing, differs in nothing and fixes nothing.
- Unknown is not missing: a provider that cannot look (offline, not logged in) says so in `diff`, and `fix` leaves it alone.
- Other parts are reached through `self.project`, never through their provider.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .project import Project


@dataclass(frozen=True)
class Difference:
    """One thing that is not as the spec says. Only words: nothing in here can be carried out."""
    severity: str  # error | warn | info
    text: str


class PartError(RuntimeError):
    """A provider cannot read or do something; the message says what, for the user."""


@dataclass(frozen=True)
class Missing:
    """One thing the home of a project's own user lacks, and the command that user puts it there with. Shown and agreed to before."""
    text: str
    argv: tuple[str, ...]
    input: str = ""


@dataclass(frozen=True)
class Credential:
    """What a part needs to be let in somewhere. How it is made, kept and handed over is the environment's business."""
    kind: str  # github
    scope: str  # what for, and nothing beyond: owner/repository


@dataclass(frozen=True)
class Home:
    """The home of a project's own user, for parts that have to put something there. It may not exist yet."""
    before: Path  # where the project is now
    project: Path  # where it will be
    read: Callable[[str], str]  # a file below the home; empty when there is none

    def write(self, name: str, text: str, why: str) -> Missing:
        return Missing(f"write ~/{name}: {why}", ("sh", "-c", 'umask 077; mkdir -p "$(dirname "$HOME/$0")" && cat > "$HOME/$0"', name), text)


class Part(ABC):
    def __init__(self, project: Project):
        self.project = project

    @abstractmethod
    def diff(self) -> list[Difference]:
        """Look, compare with the spec, and tell what differs. Changes nothing."""

    @abstractmethod
    def fix(self) -> None:
        """Create the target state. Looks for itself, does only what is missing, prints what it does and raises
        PartError when it fails. What it cannot or must not do stays in the `diff`."""

    @abstractmethod
    def help(self) -> str:
        """How agents work with it, for the generated .cl9/AGENTS.md; empty when there is nothing to say."""

    # Five more that most parts have nothing to say to.

    def needs(self) -> list[str]:
        """Programs that have to be on the PATH of the project's environment. Where they come from is the environment's business."""
        return []

    def credentials(self) -> list[Credential]:
        """Credentials this part works with, declared like a program it needs."""
        return []

    def tools(self) -> dict[str, str | None]:
        """Programs of the host, outside of the project's folder, that another machine has to have too: each with its version
        here when that matters, "" when not, None when it is not installed."""
        return {}

    def home(self, home: Home) -> list[Missing]:
        """What is still missing in the home of the project's own user for this part to work there."""
        return []

    def export(self) -> dict[str, str]:
        """For a snapshot: what this part keeps in a form that a copy of its files, taken while they are written, may damage, written
        out whole: file name -> text. PartError when it cannot."""
        return {}


# ---- where the project is and runs --------------------------------------------------------------

class Storage(Part):
    """Keeps the project's files. Guarantees that `project.path` is a real local folder, a plain `Path` that other
    programs can open; a remote store would mount or sync it."""

    @abstractmethod
    def changes(self, *paths: str, prepared: bool = False) -> list[str] | None:
        """New and changed files that are not saved in the history, below these paths or all; `prepared`: only those set
        aside for the next save. None: there is no history, so there is no answer, which is not the same as clean."""

    @abstractmethod
    def check(self) -> None:
        """PartError when this storage cannot be set up here. Asked before anything of the project is written."""


# The rules the owner last agreed to, for an isolation that has some. While the file is there, leaving isolation is a change too.
AGREED = Path(".cl9/isolation.agreed.json")


class Isolation(Part):
    """What keeps the project's processes away from everything else on the host (ADR 0021)."""

    @abstractmethod
    def argv(self, command: Sequence[str]) -> list[str]:
        """A command line that runs `command` isolated, for somebody else to start. PartError when it cannot: nothing of the
        project ever runs with less isolation than asked for."""

    @abstractmethod
    def inside(self) -> bool:
        """Is cl9 itself running isolated, called by the project's agent? The index of the host is then out of reach."""

    @abstractmethod
    def pending(self) -> list[str]:
        """What needs the owner's yes before it is done, as lines to show; empty when nothing does. PartError when it cannot be
        done at all."""

    @abstractmethod
    def moves(self) -> bool:
        """Is what is pending a move of the project, or the making of its user? Then it is `cl9 migrate`'s to do, not `doctor`'s."""

    @abstractmethod
    def bound(self) -> str:
        """Why the folder cannot be taken to another path or machine as it is (`cl9 migrate location`); empty when it can."""

    @abstractmethod
    def leave(self, to: Path) -> list[str]:
        """Like `pending`, for the way back: the project is the operator's again, in `to`. Empty when there is nothing of this
        provider's to leave."""

    @abstractmethod
    def apply(self) -> Path:
        """The owner has agreed: do exactly what `pending` or `leave` last returned. Returns the project's folder, which may be
        another one now. PartError when it fails."""

    @abstractmethod
    def trusts_env(self) -> bool:
        """May cl9 load the project's environment for the programs it runs itself, outside of the isolation?"""


class Environment(Part):
    """The variables and tools the project's commands run with."""

    @abstractmethod
    def vars(self) -> Mapping[str, str]:
        """The project's environment; loaded once, when first asked."""

    @abstractmethod
    def argv(self, command: Sequence[str]) -> list[str]:
        """A command line that runs `command` in this environment, for somebody else to start (the screen)."""

    @abstractmethod
    def run(self, command: Sequence[str]) -> int:
        """Run the user's command in the project's folder and environment; its exit code."""

    @abstractmethod
    def has(self, program: str) -> bool:
        """Is this program there, or will it be once the environment is made ready?"""

    @abstractmethod
    def supply(self, command: Sequence[str]) -> list[str]:
        """Like `argv`, with the credentials the parts need: for the agent, and for what the user runs."""

    @abstractmethod
    def ready(self) -> None:
        """Make the environment real, before the agent is started in it: tools, and access to the credentials. PartError when it
        lacks what the parts need."""


NO_SECRETS = 'this project keeps no secrets: set [secrets] provider = "envdir" in cl9.toml, then `cl9 doctor --fix`'


class Secrets(Part):
    """Keeps the project's secrets, each under a name. It does not know what they are for."""

    @abstractmethod
    def names(self) -> list[str] | None:
        """The names there are; None: the project keeps no secrets. PartError when it cannot look."""

    @abstractmethod
    def argv(self, command: Sequence[str]) -> list[str]:
        """A command line that runs `command` with the secrets as variables, those whose name can be one. It reads them when it runs."""

    @abstractmethod
    def get(self, name: str) -> int:
        """Print one, byte for byte; the exit code."""

    @abstractmethod
    def set(self, name: str, value: str) -> None:
        """Store one. `value` may hold any bytes, as `os.fsdecode` gives them."""


@dataclass(frozen=True)
class SnapshotRow:
    """One snapshot."""
    id: str
    time: str
    size: int  # bytes of what it holds
    whole: bool = True  # False: not all could be read when it was made
    # what taking it did, known only right then: files that were new or changed, and bytes that had to be stored
    new: int = 0
    changed: int = 0
    added: int = 0
    exported: bool = False  # taken by `cl9 export`: the project had left


class Snapshot(Part):
    """Keeps copies of the whole project elsewhere (ADR 0028, 0031). cl9 decides what goes in, the provider how it is stored."""

    taken: bool = True  # are there snapshots at all

    @abstractmethod
    def create(self, paths: Mapping[str, Path | str], exclude: Sequence[str], agree: Callable[[int], None]) -> SnapshotRow:
        """Take a snapshot of the project's folder now, without what matches `exclude` (patterns relative to the folder).
        `paths`: what comes along in `.cl9/snapshot/`, by its name there: a folder or file outside of the project's, or the text
        of a file; what is not there is left out. Before the first snapshot `agree(size)` is called, which raises unless the
        owner wants it. PartError when it cannot, and names all that is missing."""

    @abstractmethod
    def list(self) -> Sequence[SnapshotRow]:
        """The oldest first; empty before the first snapshot."""

    @abstractmethod
    def tag_exported(self, id: str) -> SnapshotRow:
        """Mark the snapshot with this whole id as the one an export took. Returns it as it is listed now: the id may be another."""

    @abstractmethod
    def untag_exported(self, id: str) -> SnapshotRow:
        """Take that mark off: an import claims the export, and only one can. Returns the snapshot as it is listed now: the id may be
        another. PartError when the mark is not removed by this call."""

    @abstractmethod
    def restore(self, id: str, target: Path) -> None:
        """Unpack one, or `latest`, into a new or empty folder; its `.cl9/snapshot/` becomes `.cl9/restored/`, and its
        secrets are for their owner only."""

    @abstractmethod
    def drop(self, id: str) -> None:
        """Delete the snapshot with this whole id, and what only it needed."""


class ScreenError(PartError):
    def __init__(self, text: str, reached: bool = False):
        super().__init__(text)
        self.reached = reached  # what was sent may have arrived all the same


class Screen(Part):
    """Where the project's agent is shown."""

    @abstractmethod
    def run(self, command: Sequence[str]) -> None:
        """Start a command line in a terminal of this project. Types nothing."""

    @abstractmethod
    def send(self, terminal: str, text: str) -> None:
        """Type text into this terminal and submit it."""

    @abstractmethod
    def close(self, terminal: str) -> None:
        """End what runs in this terminal."""

    @abstractmethod
    def terminals(self) -> list[str]:
        """The names of the terminals that are open for this project, each good for `close`: also one with an agent cl9 does not see."""


@dataclass(frozen=True)
class Running:
    """An agent that runs."""
    session: str
    pid: int
    terminal: str  # herdr:<id> | tmux:<pane> | -
    state: str  # working | idle | blocked
    since: str


class Agent(Part):
    """The project's master agent."""

    @abstractmethod
    def status(self) -> Running | None:
        """What it is doing; None when it does not run."""

    @abstractmethod
    def start(self) -> None:
        """Start it on `project.screen` with its recorded conversation, or a fresh one, in the environment and isolation the project
        declares. PartError when any of it is not there, or the agent did not come up."""

    @abstractmethod
    def stop(self) -> None:
        """End it; the conversation is kept. PartError when it is still there afterwards."""

    @abstractmethod
    def outdated(self) -> bool:
        """It runs with other flags than the project declares."""

    @abstractmethod
    def here(self) -> str:
        """The conversation cl9 was called from; empty when it was not called by such an agent."""

    @abstractmethod
    def memory(self) -> Mapping[str, Path] | None:
        """What the harness keeps outside of the project's folder about it: the notes and the recorded conversation. The name of
        each in a snapshot -> where it is here, whether it is there or not; `memory` is the folder of the notes. None when cl9
        cannot take any of it."""

    @abstractmethod
    def place(self, source: Path) -> None:
        """For `import`: put what a snapshot kept, in `source` by the names of `memory()`, where the harness looks for this folder, as
        the user the project runs as, and remove `source`. PartError when it cannot."""

    @abstractmethod
    def command(self) -> list[str]:
        """The whole command line that brings it back, in the project's environment."""


# ---- what is in the project: `list` is lean, `get` is whole --------------------------------------
# `list` may be called every second: a provider returns its last answer until something has changed, and finds that out
# cheaply. `updated` changes with the item. `get` raises KeyError for an id this project does not have.

@dataclass(frozen=True)
class TaskRow:
    id: str
    title: str
    status: str  # open | in_progress | blocked | closed
    priority: int
    labels: list[str]
    updated: str


@dataclass(frozen=True)
class Task(TaskRow):
    description: str = ""
    created: str = ""
    closed: str = ""
    depends_on: list[str] = field(default_factory=list)
    more: dict = field(default_factory=dict)  # what else the tool says, under the names the web UI knows from beads


@dataclass(frozen=True)
class Comment:
    author: str
    created: str
    text: str
    id: str = ""


@dataclass(frozen=True)
class Takeover:
    """What it would mean to take tasks over from elsewhere."""
    place: str  # where they would be, for the user
    public: bool  # everybody could read them there
    there: dict[str, tuple[str, int]]  # old id -> the title and the number of comments it will have
    changed: Sequence[str]  # what will not be there as it was, as lines to show


class Tasks(Part):
    @abstractmethod
    def list(self, everything: bool = False) -> list[TaskRow]:
        """The open tasks and those closed lately. `everything`: all there ever were, asked now; PartError when the tool cannot promise that."""

    @abstractmethod
    def get(self, id: str) -> Task: ...

    @abstractmethod
    def comments(self, id: str) -> Sequence[Comment]:
        """KeyError as for `get`, also when the tool knows the task from another project."""

    @abstractmethod
    def create(self, title: str, text: str, sender: str = "", public: bool = False) -> str:
        """Add a task and return where it is: its URL or id. `sender`: the project that leaves it here, named in the task
        unless everybody could read that. PartError without `public` when everybody could read the task."""

    @abstractmethod
    def check_take(self, tasks: Sequence[tuple[Task, Sequence[Comment]]]) -> Takeover:
        """What `take` would do with these tasks and their comments. Changes nothing. PartError when they cannot be taken over."""

    @abstractmethod
    def take(self, tasks: Sequence[tuple[Task, Sequence[Comment]]], done: Mapping[str, str], note: Callable[[str, str], None], public: bool = False) -> None:
        """Create these tasks here (ADR 0027). `done`: old id -> the id here, from earlier runs; `note(old, new)` saves each new pair at once.
        What an earlier run left unfinished is completed, nothing is made twice. PartError when it cannot go on, and without `public` as for `create`."""


@dataclass(frozen=True)
class PageRow:
    id: str  # the path below wiki/, without .md
    title: str
    type: str
    tags: list[str]
    updated: str


@dataclass(frozen=True)
class Page(PageRow):
    markdown: str = ""
    backlinks: list[str] = field(default_factory=list)  # ids of the pages that link here
    created: str = ""  # these two as the author wrote them into the header
    dated: str = ""


class Wiki(Part):
    @abstractmethod
    def list(self) -> list[PageRow]: ...

    @abstractmethod
    def get(self, id: str) -> Page: ...


@dataclass(frozen=True)
class PresentationRow:
    id: str  # the folder below slides/
    title: str
    date: str
    count: int  # of slides
    updated: str


@dataclass(frozen=True)
class Presentation(PresentationRow):
    slides: list[str] = field(default_factory=list)  # Markdown, one each
    folder: Path = Path()  # for its images


class Presentations(Part):
    @abstractmethod
    def list(self) -> list[PresentationRow]:
        """Newest first."""

    @abstractmethod
    def get(self, id: str) -> Presentation: ...
