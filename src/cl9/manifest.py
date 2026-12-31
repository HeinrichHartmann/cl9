"""The project manifest: `cl9.toml` at the project's root. It is the owner's and is committed (ADR 0030)."""

from __future__ import annotations

import os
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

MARKER = "cl9.toml"  # a folder is a cl9 project iff it has this file
MANIFEST = Path(MARKER)
LOCAL_DIR = Path(".cl9") / "local"

TYPES = ("development", "project", "domain", "operations", "research", "publishing")
AGENT_PROVIDERS = ("claude", "opencode")
SCREEN_MANAGERS = ("herdr", "tmux", "none")
TASK_PROVIDERS = ("github", "beads", "todoist", "linear", "none")
ENVIRONMENT_PROVIDERS = ("direnv", "mise")
ISOLATION_PROVIDERS = ("none", "nono", "unix-user")
SECRETS_PROVIDERS = ("none", "envdir")
SNAPSHOT_PROVIDERS = ("none", "restic")
STORAGE_PROVIDERS = ("github", "git", "none")
VISIBILITIES = ("private", "public")
DECLARED = {"github": {"visibility": "private", "pages": False}}  # what `init` writes down unasked, by storage provider
TASKS_WITH = {"github": "github"}  # the task provider `init` takes unasked, by storage provider; else beads
STANDARD = 6  # bump only together with a migration (ADR 0004)


class ManifestError(Exception):
    pass


def location_problem(location: str) -> str:
    """Why this is no location for backups (ADR 0028): it has to say by itself where it points, and holds no password."""
    full = re.fullmatch(r"(local:)?/.+|(s3|rest):https?://[^/]+(/.*)?|sftp://[^/]+/.*|sftp:[^/:]+:.*", location)
    if re.search(r"://[^/]*:[^/]*@", location):
        return "`snapshot.location` must hold no password"
    if re.match(r"s3:", location) and full and not re.fullmatch(r"s3:https?://[^/]+/[^/].*", location):
        full = None
    return "" if full else ('`snapshot.location` must be a full restic URL, such as "s3:https://ENDPOINT/BUCKET" or an absolute path '
                            f"(got {location!r})")


def snapshot_secrets(location: str) -> tuple[str, ...]:
    """The secrets without which there is no way into a repository there."""
    keys = ("SNAPSHOT_AWS_ACCESS_KEY_ID", "SNAPSHOT_AWS_SECRET_ACCESS_KEY") if location.startswith("s3:") else ()
    return ("SNAPSHOT_RESTIC_PASSWORD", *keys)


@dataclass
class AgentSpec:
    provider: str = "claude"
    args: list[str] = field(default_factory=list)  # the agent's own flags, passed on unchanged at every start


@dataclass
class Manifest:
    name: str
    type: str
    parent: str = ""
    uuid: str = ""
    agent: AgentSpec = field(default_factory=AgentSpec)
    screen_manager: str = "herdr"
    screen_space: str = ""
    screen_editor: str = ""
    screen_wrap: list[str] = field(default_factory=list)
    screen_wrap_bad: bool = False  # `screen.wrap` was not an array of strings; reported by `problems`
    tools: list[str] = field(default_factory=list)
    tasks_provider: str = "beads"
    environment: str = ""  # empty: not declared, see `project.ENVIRONMENT_WITH`
    secrets: str = "envdir"  # of a new project; a manifest that does not say is `none`
    isolation: str = "none"
    isolation_preset: str = ""  # the rules to start from, for a provider that has some; what counts afterwards is its file
    snapshot: str = "none"
    snapshot_location: str = ""
    snapshot_exclude: list[str] = field(default_factory=list)  # relative to the project's folder
    storage: str = "git"
    visibility: str = ""  # GitHub; empty: not declared, left as it is
    pages: bool | None = None  # GitHub Pages; None: not declared, left as it is
    standard: int = STANDARD
    labels: dict = field(default_factory=dict)

    @classmethod
    def parse(cls, text: str) -> Manifest:
        """Of a manifest that is not in a folder here, as another machine sent it. ManifestError."""
        try:
            return cls._from(tomllib.loads(text))
        except (tomllib.TOMLDecodeError, AttributeError, TypeError, ValueError, OverflowError) as e:
            raise ManifestError(f"not a manifest: {e}") from None

    @classmethod
    def load(cls, root: Path) -> Manifest:
        from .migrations import m0006  # it imports this module

        path = root / MANIFEST
        try:
            old = m0006.unmigrated(root)
            if old and path.exists():
                raise ManifestError(m0006.both(root))
            path = old or path
            data = tomllib.loads(path.read_text())
        except FileNotFoundError:
            raise ManifestError(f"no manifest at {path}") from None
        except (OSError, UnicodeDecodeError) as e:
            raise ManifestError(f"cannot read {path}: {e}") from None
        except tomllib.TOMLDecodeError as e:
            raise ManifestError(f"invalid TOML in {path}: {e}") from None
        try:
            spec = cls._from(data)
        except (AttributeError, TypeError, ValueError, OverflowError) as e:  # valid TOML, wrong shape (`master = "x"`)
            raise ManifestError(f"unexpected value in {path}: {e}") from None
        if old:  # whatever it says: the migration is what is left to do
            spec.standard = min(spec.standard, m0006.FROM)
        return spec

    @classmethod
    def _from(cls, data: dict) -> Manifest:
        agent = data.get("agent") or {"provider": data.get("master", {}).get("harness", "claude")}  # of an older standard; migration 4 converts the rest
        args = agent.get("args", [])
        if not isinstance(args, list) or not all(isinstance(x, str) for x in args):
            raise ValueError("`agent.args` must be an array of strings")
        # the name is sorted and compared across all projects: one manifest must not stop what is done for the others
        if not isinstance(data.get("name", ""), str):
            raise TypeError("`name` must be a text")
        snapshot = data.get("snapshot", {})
        exclude = snapshot.get("exclude", [])
        if not isinstance(exclude, list) or not all(isinstance(x, str) for x in exclude):
            raise ValueError("`snapshot.exclude` must be an array of strings")
        screen = data.get("screen", {})
        wrap = screen.get("wrap", [])
        wrap_ok = isinstance(wrap, list) and all(isinstance(x, str) for x in wrap)
        return cls(
            name=data.get("name", ""),
            type=data.get("type", ""),
            parent=data.get("parent", ""),
            uuid=data.get("uuid", ""),
            agent=AgentSpec(str(agent.get("provider", "claude")), args),
            screen_manager=screen.get("manager", "herdr"),
            screen_space=screen.get("space", ""),
            screen_editor=screen.get("editor", ""),
            screen_wrap=wrap if wrap_ok else [],
            screen_wrap_bad=not wrap_ok,
            tools=list(data.get("tools", {}).get("cli", [])),
            tasks_provider=str(data.get("tasks", {}).get("provider", "beads")),  # as texts: the UI lists them for all projects
            environment=str(data.get("environment", {}).get("provider", "")),
            secrets=str(data.get("secrets", {}).get("provider", "none")),
            isolation=str(data.get("isolation", {}).get("provider", "none")),
            isolation_preset=str(data.get("isolation", {}).get("preset", "")),
            snapshot=str(snapshot.get("provider", "none")),
            snapshot_location=str(snapshot.get("location", "")),
            snapshot_exclude=exclude,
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
        if self.agent.provider not in AGENT_PROVIDERS:
            out.append(f"`agent.provider` must be one of {', '.join(AGENT_PROVIDERS)}")
        if self.screen_manager not in SCREEN_MANAGERS:
            out.append(f"`screen.manager` must be one of {', '.join(SCREEN_MANAGERS)}")
        if not isinstance(self.screen_editor, str):
            out.append("`screen.editor` must be a string")
        if self.screen_wrap_bad:
            out.append("`screen.wrap` must be an array of strings")
        if self.tasks_provider not in TASK_PROVIDERS:
            out.append(f"`tasks.provider` must be one of {', '.join(TASK_PROVIDERS)}")
        if self.environment not in ("", *ENVIRONMENT_PROVIDERS):
            out.append(f"`environment.provider` must be one of {', '.join(ENVIRONMENT_PROVIDERS)}")
        if self.secrets not in SECRETS_PROVIDERS:
            out.append(f"`secrets.provider` must be one of {', '.join(SECRETS_PROVIDERS)}")
        if self.isolation not in ISOLATION_PROVIDERS:
            out.append(f"`isolation.provider` must be one of {', '.join(ISOLATION_PROVIDERS)}")
        if self.snapshot not in SNAPSHOT_PROVIDERS:
            out.append(f"`snapshot.provider` must be one of {', '.join(SNAPSHOT_PROVIDERS)}")
        if self.snapshot_location and (problem := location_problem(self.snapshot_location)):
            out.append(problem)
        if any(x.startswith("/") or ".." in x.split("/") or not x.strip("./") for x in self.snapshot_exclude):
            out.append("`snapshot.exclude` must name what is below the project's folder, relative to it")
        if self.standard >= 3 and self.storage not in STORAGE_PROVIDERS:
            out.append(f"`storage.provider` must be one of {', '.join(STORAGE_PROVIDERS)}")
        if self.visibility not in ("", *VISIBILITIES):
            out.append(f"`storage.visibility` must be one of {', '.join(VISIBILITIES)}")
        if self.pages not in (None, True, False):
            out.append("`storage.pages` must be true or false")
        if "node" in self.labels:
            out.append("label `node` is cl9's own, the machine a project is on: remove it from [labels]")
        out += [f"label `{k}` must be a string" for k, v in self.labels.items() if not isinstance(v, str)]
        return out

    def save(self, root: Path) -> None:
        (root / MANIFEST).write_text(self.to_toml())

    def to_toml(self) -> str:
        q = lambda s: '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'
        arr = lambda xs: "[" + ", ".join(q(x) for x in xs) + "]"
        return (
            f"# cl9 project manifest (see `cl9 doctor`); commit it\n"
            f"standard = {self.standard}\n"
            f"uuid = {q(self.uuid)}             # identity, never changes\n"
            f"name = {q(self.name)}\n"
            f"type = {q(self.type)}            # {' | '.join(TYPES)}\n"
            f"parent = {q(self.parent)}             # advisory: who this project reports to\n"
            f"\n[agent]\n"
            f"provider = {q(self.agent.provider)}          # {' | '.join(AGENT_PROVIDERS)}\n"
            f"args = {arr(self.agent.args)}  # its own flags, e.g. [\"--model\", \"sonnet\"]\n"
            f"\n[screen]\n"
            f"manager = {q(self.screen_manager)}         # {' | '.join(SCREEN_MANAGERS)}\n"
            f"space = {q(self.screen_space)}\n"
            f"editor = {q(self.screen_editor)}  # command line for the editor pane, empty = none\n"
            f"wrap = {arr(self.screen_wrap)}  # argv prefix for the master, e.g. [\"caffeinate\", \"-i\"]\n"
            f"\n[tools]\n"
            f"cli = {arr(self.tools)}              # must be on PATH inside the harness/sandbox\n"
            f"\n[tasks]\n"
            f"provider = {q(self.tasks_provider)}         # {' | '.join(TASK_PROVIDERS)}\n"
            f"\n[storage]\n"
            f"provider = {q(self.storage)}         # {' | '.join(STORAGE_PROVIDERS)}\n"
            + (f"visibility = {q(self.visibility)}      # {' | '.join(VISIBILITIES)}; applied by `cl9 doctor --fix`\n" if self.visibility else "")
            + (f"pages = {str(self.pages).lower()}              # GitHub Pages, public even for a private repo\n" if self.pages is not None else "")
            + (f"\n[environment]\nprovider = {q(self.environment)}      # {' | '.join(ENVIRONMENT_PROVIDERS)}\n" if self.environment else "")
            + f"\n[secrets]\nprovider = {q(self.secrets)}      # {' | '.join(SECRETS_PROVIDERS)}; envdir: one file each in secrets/\n"
            + f"\n[isolation]\nprovider = {q(self.isolation)}         # {' | '.join(ISOLATION_PROVIDERS)}; applied by `cl9 doctor --fix`, unix-user by `cl9 migrate`\n"
            + (f"preset = {q(self.isolation_preset)}      # nono: project (default) | global-read; for the first .cl9/nono.json only\n" if self.isolation_preset else "")
            + (f"\n[snapshot]\nprovider = {q(self.snapshot)}      # {' | '.join(SNAPSHOT_PROVIDERS)}; `cl9 backup`\nlocation = {q(self.snapshot_location)}\n"
               + (f"exclude = {arr(self.snapshot_exclude)}\n" if self.snapshot_exclude else "")
               if self.snapshot != Manifest.snapshot or self.snapshot_location or self.snapshot_exclude else "")
            + ("\n[labels]\n" + "".join(f"{q(k)} = {q(str(v))}\n" for k, v in self.labels.items()) if self.labels else "")
        )


def worktree(folder: Path) -> bool:
    """Whether this is a linked git worktree: its `.git` is a file that points to a folder git made for it, with a `commondir`
    (also for bare repositories and separate git folders). It has the committed manifest of a project and is not one. A
    submodule's git folder has no `commondir`, so a submodule is not meant."""
    git = os.path.join(folder, ".git")
    if not os.path.isfile(git):
        return False
    try:
        with open(git, "rb") as f:
            text = os.fsdecode(f.read(8192))
    except OSError:
        return False
    if not text.startswith("gitdir:"):
        return False
    gitdir = Path(os.path.normpath(os.path.join(folder, text.removeprefix("gitdir:").strip())))  # may be relative
    return gitdir.parent.name == "worktrees" and (gitdir / "commondir").is_file()


def manifest_file(root: Path) -> Path | None:
    """The file that makes `root` a project. Of one the migration to standard 6 has yet to reach, that migration says which."""
    from .migrations import m0006  # it imports this module

    if worktree(root):
        return None
    if old := m0006.unmigrated(root):
        return old
    return root / MANIFEST if (root / MANIFEST).is_file() else None


def find_root(start: Path) -> Path | None:
    """Nearest directory at or above `start` that is a project."""
    start = start.resolve()
    return next((d for d in (start, *start.parents) if manifest_file(d)), None)
