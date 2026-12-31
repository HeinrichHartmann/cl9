"""One project: its folder, its spec, and one provider for each part (ADR 0016).

- `Project` knows no tool. It is the factory: the tables below, from the spec's value to a class, are the only place that
  chooses a provider.
- Commands, `doctor` and the web UI ask the parts and never which provider they have.
- What makes a folder a cl9 project (manifest, index, `.gitignore`, briefs, migrations) is the project's own and has no
  provider.

What a provider may know and must do: `cl9/parts.py` and `cl9/providers/`. `tests/unit/test_architecture.py` checks it.
"""

from __future__ import annotations

import datetime as dt
import os
import re
import shutil
from pathlib import Path

from . import migrations, node, projects, resticignore, section, textfile
from .manifest import LOCAL_DIR, MANIFEST, STANDARD, Manifest, manifest_file
from .parts import (
    Agent,
    Credential,
    Difference,
    Environment,
    Isolation,
    Part,
    PartError,
    Presentations,
    Screen,
    Secrets,
    Snapshot,
    Storage,
    Tasks,
    Wiki,
)
from .providers import account, disk
from .providers.beads import Beads
from .providers.claude import ClaudeCode
from .providers.direnv import Direnv
from .providers.envdir import Envdir, Given
from .providers.git import Fs, Git
from .providers.github import GitHub
from .providers.github_issues import GitHubIssues
from .providers.herdr import Herdr
from .providers.linear import Linear
from .providers.mise import Mise
from .providers.none import (
    BrokenNode,
    NoIsolation,
    NoScreen,
    NoSecrets,
    NoSnapshot,
    NoTasks,
    UnknownAgent,
    UnknownIsolation,
)
from .providers.nono import MARK as INSIDE_NONO
from .providers.nono import Nono
from .providers.opencode import OpenCode
from .providers.repo import unlisted
from .providers.restic import Restic
from .providers.slides import SlidesFolder
from .providers.tmux import Tmux
from .providers.todoist import Todoist
from .providers.unix_user import UnixUser
from .providers.wiki import WikiFolder
from .state import STATE, State

# As the spec names them. Any other name is a difference (`Manifest.problems`), and until it is corrected
# cl9 does the least: nothing. An unknown agent does not start.
ENVIRONMENTS: dict[str, type[Environment]] = {"direnv": Direnv, "mise": Mise}
ENVIRONMENT_WITH = {"unix-user": "mise"}  # when the spec names none, by isolation: a new user has no tools; else direnv
ISOLATION: dict[str, type[Isolation]] = {"none": NoIsolation, "nono": Nono, "unix-user": UnixUser}
STORAGE: dict[str, type[Storage]] = {"github": GitHub, "git": Git, "none": Fs}
TASKS: dict[str, type[Tasks]] = {"github": GitHubIssues, "beads": Beads, "todoist": Todoist, "linear": Linear, "none": NoTasks}
SECRETS: dict[str, type[Secrets]] = {"envdir": Envdir, "none": NoSecrets}
SNAPSHOTS: dict[str, type[Snapshot]] = {"restic": Restic, "none": NoSnapshot}
SCREENS: dict[str, type[Screen]] = {"herdr": Herdr, "tmux": Tmux, "none": NoScreen}
AGENTS: dict[str, type[Agent]] = {"claude": ClaudeCode, "opencode": OpenCode}
IGNORED = (".cl9/", ".claude/settings.local.json")  # all cl9 state, and the machine-local hook registration


def disk_diff(places: dict[str, Path]) -> list[Difference]:
    """Whether these folders, and the swap, are on encrypted disks (ADR 0029 §2): the machine's matter, so no part's."""
    return disk.diff(places)


def nesting(path: Path, registry: bool = True, walk: bool = True) -> str:
    """Why this folder can be no project: one is around it, or in it. Empty when none is. `registry`: the index is ours to read.
    `walk`: also look down the tree, which may take long."""
    return projects.nested(path) or projects.inner(path, unlisted(path) if walk else (), registry, walk)


def listed(names: list[str]) -> str:
    return ", ".join(names[:8]) + (f" and {len(names) - 8} more" if len(names) > 8 else "")


class Project:
    def __init__(self, path: Path, spec: Manifest):
        self.path = path
        self.state = State.load(path)
        self._use(spec)

    def _use(self, spec: Manifest) -> None:
        self.spec = spec
        inside = INSIDE_NONO in os.environ
        self.node = node.load(isolated=inside)
        # A project that says nothing runs with the node's default (ADR 0031 §2). One with a user of its own is `unix-user` also where
        # that user's cl9 reads no node.toml of the operator's: /etc/passwd is the record. Inside nono it is nono, whatever the file says.
        declared = spec.isolation or ("unix-user" if account.owner(self.path) else "nono" if inside else "")
        isolation = declared or self.node.isolation or "none"
        self.node_blocks = bool(self.node.problem) and not declared  # it is left to the node, whose file cannot be read
        self.isolation: Isolation = BrokenNode(self) if self.node_blocks else ISOLATION.get(isolation, UnknownIsolation)(self)
        self.storage: Storage = STORAGE.get(str(spec.storage), Fs)(self)
        self.environment: Environment = ENVIRONMENTS.get(spec.environment or ENVIRONMENT_WITH.get(isolation, ""), Direnv)(self)
        self.secrets: Secrets = SECRETS.get(spec.secrets, NoSecrets)(self)
        self.wiki: Wiki = WikiFolder(self)
        self.tasks: Tasks = TASKS.get(str(spec.tasks_provider), NoTasks)(self)
        self.presentations: Presentations = SlidesFolder(self)
        self.screen: Screen = SCREENS.get(str(spec.screen_manager), NoScreen)(self)
        self.snapshot: Snapshot = SNAPSHOTS.get(spec.snapshot, NoSnapshot)(self)
        self.agent: Agent = AGENTS.get(spec.agent.provider, UnknownAgent)(self)
        # by name, in the order they are compared and fixed: nothing is written before the isolation agrees, the others need the repository, the agent its screen
        self.parts: dict[str, Part] = {"isolation": self.isolation, "storage": self.storage, "environment": self.environment, "secrets": self.secrets, "wiki": self.wiki, "tasks": self.tasks,
                                       "presentations": self.presentations, "screen": self.screen, "agent": self.agent, "snapshot": self.snapshot}

    @classmethod
    def load(cls, path: Path) -> Project:
        """Raises ManifestError."""
        return cls(path, Manifest.load(path))

    @classmethod
    def of_snapshot(cls, folder: Path, location: str, uuid: str) -> Project:
        """For `restore --from`: of the project there is only its repository. `folder`: an empty one, to run in."""
        project = cls(folder, Manifest(name=uuid, type="project", uuid=uuid, secrets="none", isolation="none", snapshot="restic", snapshot_location=location))
        project.secrets = project.parts["secrets"] = Given(project)
        return project

    def save(self) -> None:
        self._backup()
        self.spec.save(self.path)
        if self.state != State() or not (self.path / STATE).exists():
            self.state.save(self.path)

    def _backup(self) -> None:
        """The manifest is out of git's reach, so it is copied before it is rewritten; the first one of a second is kept."""
        mf, folder = manifest_file(self.path), self.path / LOCAL_DIR / "backups" / dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        if mf and not (copy := folder / mf.relative_to(self.path)).exists():
            copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(mf, copy)

    def caches(self) -> resticignore.Caches:
        """The folders of what can be built again: those snapshots leave out, and those nobody has decided about. None for a
        project that takes no snapshots: it needs no list of what they leave out."""
        return resticignore.scan(self.path) if self.snapshot.taken else resticignore.Caches()

    def screen_at(self, terminal: str) -> tuple[Screen, str] | None:
        """The screen a running agent is on and the id it has there, from `tmux:<pane>` or `herdr:<id>`: not always the one
        in the spec, the agent may have been started by hand. None for `-` or unknown."""
        kind, _, ident = terminal.partition(":")
        return (SCREENS[kind](self), ident) if ident and kind in SCREENS else None

    def needs(self) -> list[str]:
        """The programs its parts need, each once."""
        return [*dict.fromkeys(n for part in self.parts.values() for n in part.needs())]

    def tools(self) -> dict[str, str | None]:
        """The programs of the host its parts cannot do without, each with its version."""
        return {name: version for part in self.parts.values() for name, version in part.tools().items()}

    def credentials(self) -> list[Credential]:
        """The credentials its parts need, each once."""
        return [*dict.fromkeys(c for part in self.parts.values() for c in part.credentials())]

    def diff(self, *names: str) -> list[Difference]:
        """What differs from the spec: `project` (what makes the folder one) and every part, or only those named."""
        return [d for n in names or ("project", *self.parts) for d in (self.parts[n].diff() if n in self.parts else self._diff())]

    def check(self) -> None:
        """PartError when the folder cannot be set up as this project."""
        if why := nesting(self.path, registry=not self.isolation.inside()):
            raise PartError(why)
        self.storage.check()

    def fix(self, register: bool = False) -> None:
        """Create the target state; stops at the first failure. `register`: `init` adds it to the registry.

        The files at the root come after the parts: `bd init` must find them as the owner left them, and the context
        names what a part has just created. The storage has a second turn at the end, for what others committed."""
        self.check()  # before anything is written
        if self.spec.standard < STANDARD:
            print(f"  migrate: {'; '.join(migrations.pending(self.spec.standard))}")
            self._backup()
            migrations.run(self.path, self.spec.standard)
            self.state = State.load(self.path)
            self._use(Manifest.load(self.path))
        self.isolation.fix()
        projects.fix(self, register)
        for name, part in self.parts.items():
            if name != "isolation":
                part.fix()
        self._fix_folder()
        section.fix(self)
        self.storage.fix()

    # ---- what makes the folder a cl9 project ----------------------------------------------------

    def _diff(self) -> list[Difference]:
        m = self.spec
        out = [Difference("error", f"{p}: edit {MANIFEST}") for p in m.problems()]
        if self.node.problem:
            out.append(Difference("error" if self.node_blocks else "warn", self.node.problem))
        if why := nesting(self.path, registry=not self.isolation.inside(), walk=False):  # `fix` looks down the tree
            out.append(Difference("error", why))
        if not re.fullmatch(r"[A-Za-z0-9]*", self.state.tasks_project):
            out.append(Difference("error", f"`tasks.project` in {STATE} must be the id of the project at Todoist or Linear "
                                           "(the last part of its URL, after the last dash)"))
        if not manifest_file(self.path):
            out.append(Difference("error", f"{MANIFEST} missing"))
        if m.standard < STANDARD:
            out.append(Difference("warn", f"standard {m.standard} < {STANDARD}: migrations pending: {'; '.join(migrations.pending(m.standard))}"))
        elif m.standard > STANDARD:
            out.append(Difference("error", f"standard {m.standard} is newer than this cl9 ({STANDARD}): upgrade cl9"))
        if not self.state.session:
            out.append(Difference("info", "no conversation yet: `cl9 agent start` records one, or `cl9 agent pin` inside a running one"))
        out += projects.diff(self)
        if not (self.path / LOCAL_DIR).is_dir():
            out.append(Difference("info", f"{LOCAL_DIR}/ missing"))
        if missing := self._not_ignored():
            out.append(Difference("warn", f"not in .gitignore: {', '.join(missing)}"))
        if found := self.caches().unconsidered:
            out.append(Difference("warn", f"cache folders that {resticignore.FILE} says nothing about: {listed(found)}: `cl9 doctor --fix` "
                                          "excludes them; a `!name` line there keeps one"))
        return out + section.diff(self)

    def _not_ignored(self) -> list[str]:
        gi = self.path / ".gitignore"
        lines = gi.read_text().splitlines() if gi.exists() else []
        return [ln for ln in IGNORED if ln not in lines]

    def _fix_folder(self) -> None:
        scratch, gi = self.path / LOCAL_DIR, self.path / ".gitignore"
        if not scratch.is_dir():
            print(f"  create {LOCAL_DIR}/")
            scratch.mkdir(parents=True)
        if missing := self._not_ignored():
            print(f"  add to .gitignore: {', '.join(missing)}")
            textfile.append(gi, "".join(f"{ln}\n" for ln in missing))
        if found := self.caches().unconsidered:
            added = resticignore.add(self.path, resticignore.lines_for(found))
            print(f"  add to {resticignore.FILE}, so that snapshots leave them out: {', '.join(added)}")
