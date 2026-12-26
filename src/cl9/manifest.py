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
TASK_PROVIDERS = ("beads", "todoist", "none")
STORAGE_PROVIDERS = ("github", "git", "none")
VISIBILITIES = ("private", "public")
STANDARD = 3  # bump only together with a migration (ADR 0004)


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
    screen_editor: str = ""
    screen_wrap: list[str] = field(default_factory=list)
    screen_wrap_bad: bool = False  # `screen.wrap` was not an array of strings; reported by `problems`
    tools: list[str] = field(default_factory=list)
    tasks_provider: str = "beads"
    tasks_project: str = ""  # id of the Todoist project; empty until cl9 created it
    storage: str = "git"
    visibility: str = ""  # GitHub; empty: not declared, left as it is
    pages: bool | None = None  # GitHub Pages; None: not declared, left as it is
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
        try:
            return cls._from(data)
        except (AttributeError, TypeError, ValueError) as e:  # valid TOML, wrong shape (`master = "x"`)
            raise ManifestError(f"unexpected value in {path}: {e}") from None

    @classmethod
    def _from(cls, data: dict) -> Manifest:
        main = data.get("master", {})
        screen = data.get("screen", {})
        wrap = screen.get("wrap", [])
        wrap_ok = isinstance(wrap, list) and all(isinstance(x, str) for x in wrap)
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
            screen_editor=screen.get("editor", ""),
            screen_wrap=wrap if wrap_ok else [],
            screen_wrap_bad=not wrap_ok,
            tools=list(data.get("tools", {}).get("cli", [])),
            tasks_provider=data.get("tasks", {}).get("provider", "beads"),
            tasks_project=data.get("tasks", {}).get("project", ""),
            storage=data.get("storage", {}).get("provider", ""),
            visibility=data.get("storage", {}).get("visibility", ""),
            pages=data.get("storage", {}).get("pages"),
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
        if not isinstance(self.screen_editor, str):
            out.append("`screen.editor` must be a string")
        if self.screen_wrap_bad:
            out.append("`screen.wrap` must be an array of strings")
        if self.tasks_provider not in TASK_PROVIDERS:
            out.append(f"`tasks.provider` must be one of {', '.join(TASK_PROVIDERS)}")
        if not re.fullmatch(r"[A-Za-z0-9]*", str(self.tasks_project)):
            out.append("`tasks.project` must be a Todoist project id (the last part of its URL, after the last dash)")
        if self.standard >= 3 and self.storage not in STORAGE_PROVIDERS:
            out.append(f"`storage.provider` must be one of {', '.join(STORAGE_PROVIDERS)}")
        if self.visibility not in ("", *VISIBILITIES):
            out.append(f"`storage.visibility` must be one of {', '.join(VISIBILITIES)}")
        if self.pages not in (None, True, False):
            out.append("`storage.pages` must be true or false")
        if self.main.session and not self.main.resume:
            out.append("`master.session` is set but `master.resume` is empty")
        out += [f"label `{k}` must be a string" for k, v in self.labels.items() if not isinstance(v, str)]
        return out

    def resume_command(self) -> list[str]:
        """The master session's resume command line as run (CL9_CLAUDE applied; the manifest keeps `claude`)."""
        return env.claude_cmd(self.main.resume)

    def launch_argv(self, root: Path) -> list[str]:
        """The master's command line: wrap, then the project environment, then resume.

        For a fresh session the bare harness name is the executable (CL9_CLAUDE applies to claude).
        """
        master = self.resume_command() if self.main.session else env.claude_cmd([self.main.harness])
        return [*self.screen_wrap, *env.project_argv(root, master)]

    def fresh_argv(self, root: Path, sid: str) -> list[str]:
        """A fresh claude master that takes the session id `sid` (recorded in the manifest before launch)."""
        return [*self.screen_wrap, *env.project_argv(root, env.claude_cmd(["claude", "--session-id", sid]))]

    def editor_argv(self, root: Path) -> list[str]:
        """The editor pane's command line, in the project environment; empty when there is no editor pane.

        Used by `start` (not yet built).
        """
        return env.project_argv(root, ["sh", "-c", self.screen_editor]) if self.screen_editor else []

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
            f"editor = {q(self.screen_editor)}  # command line for the editor pane, empty = none\n"
            f"wrap = {arr(self.screen_wrap)}  # argv prefix for the master, e.g. [\"caffeinate\", \"-i\"]\n"
            f"\n[tools]\n"
            f"cli = {arr(self.tools)}              # must be on PATH inside the harness/sandbox\n"
            f"\n[tasks]\n"
            f"provider = {q(self.tasks_provider)}         # {' | '.join(TASK_PROVIDERS)}\n"
            + (f"project = {q(self.tasks_project)}      # id of the Todoist project\n" if self.tasks_project else "") +
            f"\n[storage]\n"
            f"provider = {q(self.storage)}         # {' | '.join(STORAGE_PROVIDERS)}\n"
            + (f"visibility = {q(self.visibility)}      # {' | '.join(VISIBILITIES)}; applied by `cl9 doctor --fix`\n" if self.visibility else "")
            + (f"pages = {str(self.pages).lower()}              # GitHub Pages, public even for a private repo\n" if self.pages is not None else "")
            + ("\n[labels]\n" + "".join(f"{q(k)} = {q(str(v))}\n" for k, v in self.labels.items()) if self.labels else "")
        )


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
