"""One project: its folder, its spec, and one provider for each part (ADR 0016).

- `Project` knows no tool. It picks the provider the spec names for each part, here and nowhere else, and delegates.
- Commands, `doctor` and the web UI ask the project's parts and never which provider they have.
- What makes a folder a cl9 project (manifest, index, `.gitignore`, briefs) is the project's own and has no provider.

What a provider may know and must do: `cl9/parts.py` and `cl9/providers/`. `tests/unit/test_architecture.py` checks it.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from . import projects, section
from .actions import Action, execute
from .manifest import LOCAL_DIR, MANIFEST, STANDARD, Manifest
from .parts import (
    ERROR,
    INFO,
    OK,
    WARN,
    Agent,
    Finding,
    Findings,
    Plan,
    Presentations,
    Screen,
    Storage,
    Tasks,
    Wiki,
)
from .providers.beads import Beads
from .providers.claude import ClaudeCode
from .providers.git import Fs, Git, Repository
from .providers.github import GitHub
from .providers.herdr import Herdr
from .providers.none import NoScreen, NoTasks
from .providers.opencode import OpenCode
from .providers.slides import SlidesFolder
from .providers.tmux import Tmux
from .providers.todoist import Todoist
from .providers.wiki import WikiFolder

# As the spec names them. `Manifest.problems` reports any other name; until it is corrected the fallback below is used,
# which creates nothing.
STORAGE: dict[str, type[Storage]] = {"github": GitHub, "git": Git, "none": Fs}
TASKS: dict[str, type[Tasks]] = {"beads": Beads, "todoist": Todoist, "none": NoTasks}
SCREENS: dict[str, type[Screen]] = {"herdr": Herdr, "tmux": Tmux, "none": NoScreen}
AGENTS: dict[str, type[Agent]] = {"claude": ClaudeCode, "opencode": OpenCode}


class Project:
    def __init__(self, path: Path, spec: Manifest):
        self.path = path
        self.spec = spec
        self.storage: Storage = STORAGE.get(str(spec.storage), Repository)(self)
        self.wiki: Wiki = WikiFolder(self)
        self.tasks: Tasks = TASKS.get(str(spec.tasks_provider), NoTasks)(self)
        self.presentations: Presentations = SlidesFolder(self)
        self.screen: Screen = SCREENS.get(str(spec.screen_manager), NoScreen)(self)
        self.agent: Agent = AGENTS.get(str(spec.main.harness), OpenCode)(self)  # any other is started by its name alone, too

    @classmethod
    def load(cls, path: Path) -> Project:
        """Raises ManifestError."""
        return cls(path, Manifest.load(path))

    def save(self) -> None:
        self.spec.save(self.path)

    def write_context(self) -> None:
        """Generate .cl9/AGENTS.md (cl9-owned, gitignored)."""
        p = self.path / section.FILE
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(section.expected(self))

    def screen_at(self, terminal: str) -> tuple[Screen, str] | None:
        """The screen a running agent is on and the id it has there, from `tmux:<pane>` or `herdr:<id>`: not always the one
        in the spec, the agent may have been started by hand. None for `-` or unknown."""
        kind, _, ident = terminal.partition(":")
        return (SCREENS[kind](self), ident) if ident and kind in SCREENS else None

    def check(self) -> Findings:
        return [*self.check_manifest(), *projects.check(self), *section.check_brief(self.path), *section.check(self),
                *self.agent.check(), *self.wiki.check(), *self.tasks.check(), *self.presentations.check(), *self.screen.check(),
                *self.check_tools(), *self.storage.check()]

    def plan(self) -> Plan:
        """The steps to the standard and the spec, each planned from what is there now; nothing is written. The storage
        comes first, because the repository has to exist before the rest, and last, to publish what the others committed."""
        return [*projects.plan(self), *self.storage.plan(), *self.plan_folder(), *self.agent.plan(), *section.plan(self),
                *self.wiki.plan(), *self.tasks.plan(), *self.presentations.plan(), *self.screen.plan(), *self.storage.publish()]

    def apply(self, plan: Plan) -> Path | None:
        """Carry it out, up to the first failure. Returns the backup folder if anything was backed up."""
        return execute(self.path, plan)

    # ---- what makes the folder a cl9 project ----------------------------------------------------

    def check_manifest(self) -> Findings:
        m = self.spec
        if probs := m.problems():
            return [Finding(ERROR, "manifest", p, f"edit {MANIFEST}") for p in probs]
        out = [Finding(OK, "manifest", f"{m.name} ({m.type}), standard {m.standard}")]
        if m.standard < STANDARD:
            out.append(Finding(WARN, "manifest", f"standard {m.standard} < {STANDARD}: migrations pending", "cl9 doctor --fix"))
        elif m.standard > STANDARD:
            out.append(Finding(ERROR, "manifest", f"standard {m.standard} is newer than this cl9 ({STANDARD})", "upgrade cl9"))
        if not m.main.session:
            out.append(Finding(INFO, "manifest", "no master session recorded", f"set [master] session/resume in {MANIFEST}"))
        return out

    def check_tools(self) -> Findings:
        if not self.spec.tools:
            return [Finding(INFO, "tools", "no CLI tools declared", f"list them under [tools] cli in {MANIFEST}")]
        missing = [t for t in self.spec.tools if not shutil.which(t)]
        if missing:
            return [Finding(ERROR, "tools", f"not on PATH: {', '.join(missing)}", "install or expose via .envrc")]
        return [Finding(OK, "tools", ", ".join(self.spec.tools))]

    def plan_folder(self) -> Plan:
        """Scratch, and the lines in `.gitignore`: all cl9 state, and what is only for this machine."""
        out, scratch, gi = [], self.path / LOCAL_DIR, self.path / ".gitignore"
        if not scratch.is_dir():
            out.append(Action("create", f"{LOCAL_DIR}/", apply=lambda: scratch.mkdir(parents=True, exist_ok=True)))
        lines = gi.read_text().splitlines() if gi.exists() else []
        missing = [ln for ln in (".cl9/", *self.agent.local_files) if ln not in lines]

        def ignore() -> None:
            text = gi.read_text() if gi.exists() else ""
            gi.write_text(text + ("" if not text or text.endswith("\n") else "\n") + "".join(f"{ln}\n" for ln in missing))

        if missing:
            out.append(Action("append" if gi.exists() else "create", ".gitignore", ", ".join(missing), ignore))
        return out
