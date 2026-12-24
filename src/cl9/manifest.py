"""The project manifest: `.cl9/project.toml`."""

from __future__ import annotations

import re
import shlex
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from . import env

MANIFEST = Path(".cl9") / "project.toml"
LOCAL_DIR = Path(".cl9") / "local"

TYPES = ("development", "project", "domain", "operations", "research", "publishing")
HARNESSES = ("claude", "opencode")
SCREEN_MANAGERS = ("herdr", "tmux", "none")
TASK_PROVIDERS = ("beads", "none")
STANDARD = 2  # bump only together with a migration (ADR 0004)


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
    uuid: str = ""
    id: int = 0
    parent_uuid: str = ""
    main: Main = field(default_factory=Main)
    screen_manager: str = "herdr"
    screen_space: str = ""
    tools: list[str] = field(default_factory=list)
    tasks_provider: str = "beads"
    standard: int = STANDARD
    labels: dict = field(default_factory=dict)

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
            uuid=data.get("uuid", ""),
            id=int(data.get("id", 0)),
            parent_uuid=data.get("parent_uuid", ""),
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
            labels=dict(data.get("labels", {})),
        )

    def selector_labels(self) -> dict:
        """Labels as selection sees them: `type` is a label unless [labels] sets it."""
        return {"type": self.type, **self.labels}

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
        out += [f"label `{k}` must be a string" for k, v in self.labels.items() if not isinstance(v, str)]
        return out

    def resume_command(self) -> list[str]:
        """The master session's resume command line as run (CL9_CLAUDE applied; the manifest keeps `claude`)."""
        return env.claude_cmd(self.main.resume)

    def save(self, root: Path) -> None:
        (root / MANIFEST).write_text(self.to_toml())

    def to_toml(self) -> str:
        q = lambda s: '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'
        arr = lambda xs: "[" + ", ".join(q(x) for x in xs) + "]"
        return (
            f"# cl9 project manifest (see `cl9 doctor`)\n"
            f"standard = {self.standard}\n"
            f"uuid = {q(self.uuid)}             # identity, never changes\n"
            f"id = {self.id}                 # slot in the index (cl9 global ls)\n"
            f"name = {q(self.name)}\n"
            f"type = {q(self.type)}            # {' | '.join(TYPES)}\n"
            f"parent = {q(self.parent)}             # advisory: who this project reports to\n"
            f"parent_uuid = {q(self.parent_uuid)}\n"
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
            + ("\n[labels]\n" + "".join(f"{q(k)} = {q(str(v))}\n" for k, v in self.labels.items()) if self.labels else "")
        )


def set_label(root: Path, key: str, value: str) -> None:
    """Set one `[labels]` entry by editing the text, so comments and other content survive."""
    path = root / MANIFEST
    lines = path.read_text().splitlines(keepends=True)
    new = f'{key} = "{value}"\n'
    start = next((i for i, l in enumerate(lines) if l.strip() == "[labels]"), None)
    if start is None:
        if lines and not lines[-1].endswith("\n"):
            lines[-1] += "\n"
        lines += ["\n[labels]\n", new]
    else:
        end = next((i for i in range(start + 1, len(lines)) if lines[i].lstrip().startswith("[")), len(lines))
        hit = next((i for i in range(start + 1, end) if re.match(rf'\s*"?{re.escape(key)}"?\s*=', lines[i])), None)
        if hit is None:
            lines.insert(start + 1, new)
        else:
            lines[hit] = new
    path.write_text("".join(lines))


def find_root(start: Path) -> Path | None:
    """Nearest directory at or above `start` that holds a manifest."""
    start = start.resolve()
    for d in (start, *start.parents):
        if (d / MANIFEST).is_file():
            return d
    return None


def default_resume(harness: str, session: str, extra: str = "") -> list[str]:
    if not session:
        return []
    base = {"claude": ["claude", "--resume", session], "opencode": ["opencode", "--session", session]}[harness]
    return base + shlex.split(extra)
