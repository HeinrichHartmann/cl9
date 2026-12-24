"""The project manifest: `.cl9/project.toml`."""

from __future__ import annotations

import os
import shlex
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

MANIFEST = Path(".cl9") / "project.toml"
LOCAL_DIR = Path(".cl9") / "local"

TYPES = ("development", "project", "domain", "operations", "research", "publishing")
HARNESSES = ("claude", "opencode")
SCREEN_MANAGERS = ("herdr", "tmux", "none")
TASK_PROVIDERS = ("beads",)
STANDARD = 1  # bump only together with a migration (ADR 0004)


class ManifestError(Exception):
    pass


@dataclass
class Main:
    harness: str = "claude"
    session: str = ""
    resume: list[str] = field(default_factory=list)
    sandbox: str = ""


@dataclass
class Manifest:
    name: str
    type: str
    parent: str = ""
    main: Main = field(default_factory=Main)
    screen_manager: str = "herdr"
    screen_space: str = ""
    tools: list[str] = field(default_factory=list)
    tasks_provider: str = "beads"
    standard: int = STANDARD

    @classmethod
    def load(cls, root: Path) -> Manifest:
        path = root / MANIFEST
        try:
            data = tomllib.loads(path.read_text())
        except FileNotFoundError:
            raise ManifestError(f"no manifest at {path}") from None
        except tomllib.TOMLDecodeError as e:
            raise ManifestError(f"invalid TOML in {path}: {e}") from None
        main = data.get("master", {})
        screen = data.get("screen", {})
        return cls(
            name=data.get("name", ""),
            type=data.get("type", ""),
            parent=data.get("parent", ""),
            main=Main(
                harness=main.get("harness", "claude"),
                session=main.get("session", ""),
                resume=list(main.get("resume", [])),
                sandbox=main.get("sandbox", ""),
            ),
            screen_manager=screen.get("manager", "herdr"),
            screen_space=screen.get("space", ""),
            tools=list(data.get("tools", {}).get("cli", [])),
            tasks_provider=data.get("tasks", {}).get("provider", "beads"),
            standard=int(data.get("standard", 0)),
        )

    def problems(self) -> list[str]:
        out = []
        if not self.name:
            out.append("`name` is missing")
        if self.type not in TYPES:
            out.append(f"`type` must be one of {', '.join(TYPES)} (got {self.type!r})")
        if self.main.harness not in HARNESSES:
            out.append(f"`master.harness` must be one of {', '.join(HARNESSES)}")
        if self.screen_manager not in SCREEN_MANAGERS:
            out.append(f"`screen.manager` must be one of {', '.join(SCREEN_MANAGERS)}")
        if self.tasks_provider not in TASK_PROVIDERS:
            out.append(f"`tasks.provider` must be one of {', '.join(TASK_PROVIDERS)}")
        if self.main.session and not self.main.resume:
            out.append("`master.session` is set but `master.resume` is empty")
        return out

    def to_toml(self) -> str:
        q = lambda s: '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'
        arr = lambda xs: "[" + ", ".join(q(x) for x in xs) + "]"
        return (
            f"# cl9 project manifest (see `cl9 doctor`)\n"
            f"standard = {self.standard}\n"
            f"name = {q(self.name)}\n"
            f"type = {q(self.type)}            # {' | '.join(TYPES)}\n"
            f"parent = {q(self.parent)}             # advisory: who this project reports to\n"
            f"\n[master]\n"
            f"harness = {q(self.main.harness)}          # {' | '.join(HARNESSES)}\n"
            f"session = {q(self.main.session)}\n"
            f"resume = {arr(self.main.resume)}\n"
            f"sandbox = {q(self.main.sandbox)}             # nono profile, empty = none\n"
            f"\n[screen]\n"
            f"manager = {q(self.screen_manager)}         # {' | '.join(SCREEN_MANAGERS)}\n"
            f"space = {q(self.screen_space)}\n"
            f"\n[tools]\n"
            f"cli = {arr(self.tools)}              # must be on PATH inside the harness/sandbox\n"
            f"\n[tasks]\n"
            f"provider = {q(self.tasks_provider)}\n"
        )


def find_root(start: Path) -> Path | None:
    """Nearest directory at or above `start` that holds a manifest."""
    start = start.resolve()
    for d in (start, *start.parents):
        if (d / MANIFEST).is_file():
            return d
    return None


def portfolio_root() -> Path:
    return Path(os.environ.get("CL9_ROOT", str(Path.home() / "Projects")))


def projects(root: Path | None = None) -> list[tuple[Path, Manifest]]:
    root = root or portfolio_root()
    out = []
    if not root.is_dir():
        return out
    for d in sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith(".")):
        try:
            out.append((d, Manifest.load(d)))
        except ManifestError:
            pass
    return out


def children_of(name: str, root: Path | None = None) -> list[str]:
    return [m.name for _, m in projects(root) if m.parent == name]


def default_resume(harness: str, session: str, extra: str = "") -> list[str]:
    if not session:
        return []
    base = {"claude": ["claude", "--resume", session], "opencode": ["opencode", "--session", session]}[harness]
    return base + shlex.split(extra)
