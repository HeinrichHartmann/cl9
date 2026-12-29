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
import shutil
from pathlib import Path

from . import migrations, profiles, projects, section, textfile
from .manifest import LOCAL_DIR, MANIFEST, STANDARD, Manifest
from .parts import (
    Agent,
    Difference,
    Environment,
    Isolation,
    Part,
    Presentations,
    Screen,
    Secret,
    Secrets,
    Storage,
    Tasks,
    Wiki,
)
from .providers.beads import Beads
from .providers.claude import ClaudeCode
from .providers.direnv import Direnv
from .providers.git import Fs, Git
from .providers.github import GitHub
from .providers.github_issues import GitHubIssues
from .providers.gopass import Gopass
from .providers.herdr import Herdr
from .providers.linear import Linear
from .providers.mise import Mise
from .providers.none import NoIsolation, NoScreen, NoSecrets, NoTasks, UnknownIsolation
from .providers.nono import Nono
from .providers.opencode import OpenCode
from .providers.slides import SlidesFolder
from .providers.tmux import Tmux
from .providers.todoist import Todoist
from .providers.unix_user import UnixUser
from .providers.wiki import WikiFolder

# As the spec names them. Any other name is a difference (`Manifest.problems`, `profiles.problems`), and until it is corrected
# cl9 does the least: nothing. An agent without a usable profile does not start.
ENVIRONMENTS: dict[str, type[Environment]] = {"direnv": Direnv, "mise": Mise}
ENVIRONMENT_WITH = {"unix-user": "mise"}  # when the spec names none, by isolation: a new user has no tools; else direnv
ISOLATION: dict[str, type[Isolation]] = {"none": NoIsolation, "nono": Nono, "unix-user": UnixUser}
STORAGE: dict[str, type[Storage]] = {"github": GitHub, "git": Git, "none": Fs}
TASKS: dict[str, type[Tasks]] = {"github": GitHubIssues, "beads": Beads, "todoist": Todoist, "linear": Linear, "none": NoTasks}
SECRETS: dict[str, type[Secrets]] = {"none": NoSecrets, "gopass": Gopass}
SCREENS: dict[str, type[Screen]] = {"herdr": Herdr, "tmux": Tmux, "none": NoScreen}
AGENTS: dict[str, type[Agent]] = {"claude": ClaudeCode, "opencode": OpenCode}
IGNORED = (".cl9/", ".claude/settings.local.json")  # all cl9 state, and the machine-local hook registration


class Project:
    def __init__(self, path: Path, spec: Manifest):
        self.path = path
        self._use(spec)

    def _use(self, spec: Manifest) -> None:
        self.spec = spec
        self.isolation: Isolation = ISOLATION.get(spec.isolation, UnknownIsolation)(self)
        self.storage: Storage = STORAGE.get(str(spec.storage), Fs)(self)
        self.environment: Environment = ENVIRONMENTS.get(spec.environment or ENVIRONMENT_WITH.get(spec.isolation, ""), Direnv)(self)
        self.secrets: Secrets = SECRETS.get(spec.secrets, NoSecrets)(self)
        self.wiki: Wiki = WikiFolder(self)
        self.tasks: Tasks = TASKS.get(str(spec.tasks_provider), NoTasks)(self)
        self.presentations: Presentations = SlidesFolder(self)
        self.screen: Screen = SCREENS.get(str(spec.screen_manager), NoScreen)(self)
        self.agent: Agent = AGENTS[self._harness()](self)
        # by name, in the order they are compared and fixed: nothing is written before the isolation agrees, the others need the repository, the agent its screen
        self.parts: dict[str, Part] = {"isolation": self.isolation, "storage": self.storage, "environment": self.environment, "secrets": self.secrets, "wiki": self.wiki, "tasks": self.tasks,
                                       "presentations": self.presentations, "screen": self.screen, "agent": self.agent}

    def _harness(self) -> str:
        try:
            return profiles.of(self.spec).harness
        except profiles.ProfileError:
            return next(iter(AGENTS))

    @classmethod
    def load(cls, path: Path) -> Project:
        """Raises ManifestError."""
        return cls(path, Manifest.load(path))

    def save(self) -> None:
        self._backup()
        (self.path / MANIFEST).parent.mkdir(parents=True, exist_ok=True)
        self.spec.save(self.path)

    def _backup(self) -> None:
        """The manifest is out of git's reach, so it is copied before it is rewritten; the first one of a second is kept."""
        mf, folder = self.path / MANIFEST, self.path / LOCAL_DIR / "backups" / dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        if mf.exists() and not (folder / MANIFEST).exists():
            (folder / MANIFEST).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(mf, folder / MANIFEST)

    def screen_at(self, terminal: str) -> tuple[Screen, str] | None:
        """The screen a running agent is on and the id it has there, from `tmux:<pane>` or `herdr:<id>`: not always the one
        in the spec, the agent may have been started by hand. None for `-` or unknown."""
        kind, _, ident = terminal.partition(":")
        return (SCREENS[kind](self), ident) if ident and kind in SCREENS else None

    def needs(self) -> list[str]:
        """The programs its parts need, each once."""
        return [*dict.fromkeys(n for part in self.parts.values() for n in part.needs())]

    def wanted(self) -> list[Secret]:
        """The secrets its parts would like to have, each once."""
        return [*{s.name: s for part in self.parts.values() for s in part.secrets()}.values()]

    def diff(self, *names: str) -> list[Difference]:
        """What differs from the spec: `project` (what makes the folder one) and every part, or only those named."""
        return [d for n in names or ("project", *self.parts) for d in (self.parts[n].diff() if n in self.parts else self._diff())]

    def fix(self) -> None:
        """Create the target state; stops at the first failure.

        The files at the root come after the parts: `bd init` must find them as the owner left them, and the context
        names what a part has just created. The storage has a second turn at the end, for what others committed."""
        if self.spec.standard < STANDARD:
            print(f"  migrate: {'; '.join(migrations.pending(self.spec.standard))}")
            self._backup()
            migrations.run(self.path, self.spec.standard)
            self._use(Manifest.load(self.path))
        self.isolation.fix()
        if profiles.stop_asking(self.spec):
            print(f"  write {MANIFEST}: profile {self.spec.main.profile!r}, the agent is isolated and need not ask")
            self.save()
        projects.fix(self)
        for name, part in self.parts.items():
            if name != "isolation":
                part.fix()
        self._fix_folder()
        section.fix(self)
        self.storage.fix()

    # ---- what makes the folder a cl9 project ----------------------------------------------------

    def _diff(self) -> list[Difference]:
        m = self.spec
        out = [Difference("error", f"{p}: edit {MANIFEST}") for p in [*m.problems(), *profiles.problems(m)]]
        if not (self.path / MANIFEST).exists():
            out.append(Difference("error", f"{MANIFEST} missing"))
        if m.standard < STANDARD:
            out.append(Difference("warn", f"standard {m.standard} < {STANDARD}: migrations pending: {'; '.join(migrations.pending(m.standard))}"))
        elif m.standard > STANDARD:
            out.append(Difference("error", f"standard {m.standard} is newer than this cl9 ({STANDARD}): upgrade cl9"))
        if not m.main.session:
            out.append(Difference("info", f"no master session recorded: `cl9 start` records one, or set [master] session in {MANIFEST}"))
        if name := profiles.asks(m):
            out.append(Difference("warn", f"the agent is isolated and still asks for approval (profile {name!r}): an isolated agent runs without, "
                                          "e.g. with `claude-yolo`"))
        out += projects.diff(self)
        if not (self.path / LOCAL_DIR).is_dir():
            out.append(Difference("info", f"{LOCAL_DIR}/ missing"))
        if missing := self._not_ignored():
            out.append(Difference("warn", f"not in .gitignore: {', '.join(missing)}"))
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
