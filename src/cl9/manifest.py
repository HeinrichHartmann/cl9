"""The project manifest: `.cl9/project.toml`."""

from __future__ import annotations

import json
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

MANIFEST = Path(".cl9") / "project.toml"
LOCAL_DIR = Path(".cl9") / "local"

TYPES = ("development", "project", "domain", "operations", "research", "publishing")
HARNESSES = ("claude", "opencode")
SCREEN_MANAGERS = ("herdr", "tmux", "none")
TASK_PROVIDERS = ("github", "beads", "todoist", "linear", "none")
ENVIRONMENT_PROVIDERS = ("direnv", "mise")
ISOLATION_PROVIDERS = ("none", "nono", "unix-user")
SECRETS_PROVIDERS = ("none", "gopass")
STORAGE_PROVIDERS = ("github", "git", "none")
VISIBILITIES = ("private", "public")
DECLARED = {"github": {"visibility": "private", "pages": False}}  # what `init` writes down unasked, by storage provider
TASKS_WITH = {"github": "github"}  # the task provider `init` takes unasked, by storage provider; else beads
STANDARD = 3  # bump only together with a migration (ADR 0004)


class ManifestError(Exception):
    pass


@dataclass
class Main:
    profile: str = ""  # how to run the agent (ADR 0020); empty in manifests from before: then `harness` is the name
    harness: str = "claude"
    session: str = ""
    resume: list[str] = field(default_factory=list)  # edited by hand before there were profiles; unused once `profile` is set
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
    tasks_project: str = ""  # id of the project at Todoist or Linear; empty until cl9 created it
    environment: str = ""  # empty: not declared, see `project.ENVIRONMENT_WITH`
    secrets: str = "none"
    isolation: str = "none"
    isolation_preset: str = ""  # the rules to start from, for a provider that has some; what counts afterwards is its file
    storage: str = "git"
    visibility: str = ""  # GitHub; empty: not declared, left as it is
    pages: bool | None = None  # GitHub Pages; None: not declared, left as it is
    standard: int = STANDARD
    labels: dict = field(default_factory=dict)
    profiles: dict = field(default_factory=dict)  # harness profiles only this project has, as written; read by `cl9.profiles`

    @classmethod
    def load(cls, root: Path) -> Manifest:
        path = root / MANIFEST
        try:
            data = tomllib.loads(path.read_text())
        except FileNotFoundError:
            raise ManifestError(f"no manifest at {path}") from None
        except (OSError, UnicodeDecodeError) as e:
            raise ManifestError(f"cannot read {path}: {e}") from None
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
                profile=str(main.get("profile", "")),
                harness=str(main.get("harness", "claude")),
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
            environment=str(data.get("environment", {}).get("provider", "")),
            secrets=str(data.get("secrets", {}).get("provider", "none")),
            isolation=str(data.get("isolation", {}).get("provider", "none")),
            isolation_preset=str(data.get("isolation", {}).get("preset", "")),
            storage=data.get("storage", {}).get("provider", ""),
            visibility=data.get("storage", {}).get("visibility", ""),
            pages=data.get("storage", {}).get("pages"),
            standard=int(data.get("standard", 0)),
            labels=dict(data.get("labels", {})),
            profiles={k: dict(v) for k, v in data.get("profiles", {}).items()},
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
        if self.screen_manager not in SCREEN_MANAGERS:
            out.append(f"`screen.manager` must be one of {', '.join(SCREEN_MANAGERS)}")
        if not isinstance(self.screen_editor, str):
            out.append("`screen.editor` must be a string")
        if self.screen_wrap_bad:
            out.append("`screen.wrap` must be an array of strings")
        if self.tasks_provider not in TASK_PROVIDERS:
            out.append(f"`tasks.provider` must be one of {', '.join(TASK_PROVIDERS)}")
        if not re.fullmatch(r"[A-Za-z0-9]*", str(self.tasks_project)):
            out.append("`tasks.project` must be the id of the project at Todoist or Linear (the last part of its URL, after the last dash)")
        if self.environment not in ("", *ENVIRONMENT_PROVIDERS):
            out.append(f"`environment.provider` must be one of {', '.join(ENVIRONMENT_PROVIDERS)}")
        if self.secrets not in SECRETS_PROVIDERS:
            out.append(f"`secrets.provider` must be one of {', '.join(SECRETS_PROVIDERS)}")
        if self.isolation not in ISOLATION_PROVIDERS:
            out.append(f"`isolation.provider` must be one of {', '.join(ISOLATION_PROVIDERS)}")
        if self.standard >= 3 and self.storage not in STORAGE_PROVIDERS:
            out.append(f"`storage.provider` must be one of {', '.join(STORAGE_PROVIDERS)}")
        if self.visibility not in ("", *VISIBILITIES):
            out.append(f"`storage.visibility` must be one of {', '.join(VISIBILITIES)}")
        if self.pages not in (None, True, False):
            out.append("`storage.pages` must be true or false")
        out += [f"label `{k}` must be a string" for k, v in self.labels.items() if not isinstance(v, str)]
        return out

    def save(self, root: Path) -> None:
        (root / MANIFEST).write_text(self.to_toml())

    def to_toml(self) -> str:
        q = lambda s: '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'
        arr = lambda xs: "[" + ", ".join(q(x) for x in xs) + "]"
        old = "" if self.main.profile else (
            f"harness = {q(self.main.harness)}          # the harness profile, until `profile` names one\n"
            f"resume = {arr(self.main.resume)}\n")
        return (
            f"# cl9 project manifest (see `cl9 doctor`)\n"
            f"standard = {self.standard}\n"
            f"uuid = {q(self.uuid)}             # identity, never changes\n"
            f"id = {self.id}                 # slot in the index (cl9 list)\n"
            f"name = {q(self.name)}\n"
            f"type = {q(self.type)}            # {' | '.join(TYPES)}\n"
            f"parent = {q(self.parent)}             # advisory: who this project reports to\n"
            f"parent_uuid = {q(self.parent_uuid)}\n"
            f"\n[master]\n"
            + (f"profile = {q(self.main.profile)}          # harness profile: claude | claude-yolo | opencode, or one defined in"
               " [profiles.NAME] here or in ~/.cl9/harness.toml\n" if self.main.profile else "")
            + f"session = {q(self.main.session)}\n"
            + old
            + (f"sandbox = {q(self.main.sandbox)}\n" if self.main.sandbox else "") +
            f"\n[screen]\n"
            f"manager = {q(self.screen_manager)}         # {' | '.join(SCREEN_MANAGERS)}\n"
            f"space = {q(self.screen_space)}\n"
            f"editor = {q(self.screen_editor)}  # command line for the editor pane, empty = none\n"
            f"wrap = {arr(self.screen_wrap)}  # argv prefix for the master, e.g. [\"caffeinate\", \"-i\"]\n"
            f"\n[tools]\n"
            f"cli = {arr(self.tools)}              # must be on PATH inside the harness/sandbox\n"
            f"\n[tasks]\n"
            f"provider = {q(self.tasks_provider)}         # {' | '.join(TASK_PROVIDERS)}\n"
            + (f"project = {q(self.tasks_project)}      # id of the project there\n" if self.tasks_project else "") +
            f"\n[storage]\n"
            f"provider = {q(self.storage)}         # {' | '.join(STORAGE_PROVIDERS)}\n"
            + (f"visibility = {q(self.visibility)}      # {' | '.join(VISIBILITIES)}; applied by `cl9 doctor --fix`\n" if self.visibility else "")
            + (f"pages = {str(self.pages).lower()}              # GitHub Pages, public even for a private repo\n" if self.pages is not None else "")
            + (f"\n[environment]\nprovider = {q(self.environment)}      # {' | '.join(ENVIRONMENT_PROVIDERS)}\n" if self.environment else "")
            + f"\n[secrets]\nprovider = {q(self.secrets)}      # {' | '.join(SECRETS_PROVIDERS)}\n"
            + f"\n[isolation]\nprovider = {q(self.isolation)}         # {' | '.join(ISOLATION_PROVIDERS)}; applied by `cl9 doctor --fix`, unix-user with --yes\n"
            + (f"preset = {q(self.isolation_preset)}      # nono: project (default) | global-read; for the first .cl9/nono.json only\n" if self.isolation_preset else "")
            + ("\n[labels]\n" + "".join(f"{q(k)} = {q(str(v))}\n" for k, v in self.labels.items()) if self.labels else "")
            + "".join(f"\n[profiles.{q(k)}]\n" + "".join(f"{q(x)} = {_toml(y)}\n" for x, y in v.items())
                      for k, v in self.profiles.items())
        )


def find_root(start: Path) -> Path | None:
    """Nearest directory at or above `start` that holds a manifest."""
    start = start.resolve()
    for d in (start, *start.parents):
        if (d / MANIFEST).is_file():
            return d
    return None


def _toml(v: object) -> str:
    """A value as it was read, so that saving never loses what the owner wrote, right or wrong."""
    if isinstance(v, dict):
        return "{" + ", ".join(f"{json.dumps(k)} = {_toml(x)}" for k, x in v.items()) + "}"
    if isinstance(v, list):
        return "[" + ", ".join(map(_toml, v)) + "]"
    return json.dumps(v, ensure_ascii=False) if isinstance(v, (str, bool)) else str(v)
