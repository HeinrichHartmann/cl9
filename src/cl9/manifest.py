"""The project manifest: `cl9.toml` at the project's root. It is the owner's and is committed (ADR 0030)."""

from __future__ import annotations

import os
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from . import textfile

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
STANDARD = 7  # bump only together with a migration (ADR 0004)
KIND = "Project"


class ManifestError(Exception):
    pass


def location_problem(location: str) -> str:
    """Why this is no location for snapshots (ADR 0028): it has to say by itself where it points, and holds no password."""
    full = re.fullmatch(r"(local:)?/.+|(s3|rest):https?://[^/]+(/.*)?|sftp://[^/]+/.*|sftp:[^/:]+:.*", location)
    if re.search(r"://[^/]*:[^/]*@", location):
        return "`spec.snapshot.location` must hold no password"
    if re.match(r"s3:", location) and full and not re.fullmatch(r"s3:https?://[^/]+/[^/].*", location):
        full = None
    return "" if full else ('`spec.snapshot.location` must be a full restic URL, such as "s3:https://ENDPOINT/BUCKET" or an absolute path '
                            f"(got {location!r})")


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
    tools: list[str] = field(default_factory=list)
    tasks_provider: str = "beads"
    environment: str = ""  # empty: not declared, see `project.ENVIRONMENT_WITH`
    secrets: str = "envdir"  # of a new project; a manifest that does not say is `none`
    isolation: str = ""  # empty: not declared, the node's default applies (ADR 0031)
    isolation_preset: str = ""  # the rules to start from, for a provider that has some; what counts afterwards is its file
    snapshot: str = ""  # not declared: `restic` where there is a location, the project's own or the node's
    snapshot_location: str = ""
    storage: str = "git"
    visibility: str = ""  # GitHub; empty: not declared, left as it is
    pages: bool | None = None  # GitHub Pages; None: not declared, left as it is
    standard: int = STANDARD  # of `apiVersion = "cl9/vN"`
    labels: dict = field(default_factory=dict)  # the project's own, and `status`; `type` and `parent` are above
    purpose: str = ""
    stray: list[str] = field(default_factory=list, compare=False)  # tables the file has that are no part of it

    @classmethod
    def parse(cls, text: str) -> Manifest:
        """Of a manifest that is not in a folder here, as another machine sent it. ManifestError."""
        try:
            return cls._read(tomllib.loads(text))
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
            spec = cls._read(data)
        except (AttributeError, TypeError, ValueError, OverflowError) as e:  # valid TOML, wrong shape (`spec = "x"`)
            raise ManifestError(f"unexpected value in {path}: {e}") from None
        if old:  # whatever it says: the migration is what is left to do
            spec.standard = min(spec.standard, m0006.FROM)
        return spec

    @classmethod
    def _read(cls, data: dict) -> Manifest:
        """There is one reader, of version 7. Of an older manifest, the migration says what it means (ADR 0034 §6)."""
        if "apiVersion" in data:
            found = re.fullmatch(r"cl9/v(\d+)", str(data["apiVersion"]))
            if not found or int(found[1]) < STANDARD:
                raise ValueError(f'`apiVersion` must be "cl9/v{STANDARD}" (got {data["apiVersion"]!r})')
            if data.get("kind") != KIND:
                raise ValueError(f'`kind` must be "{KIND}" (got {data.get("kind")!r})')
            return cls._from(data, int(found[1]))
        standard = int(data.get("standard", 0))
        from .migrations import m0007  # it imports this module

        return cls._from(m0007.convert(data), min(standard, STANDARD - 1))

    @classmethod
    def _from(cls, data: dict, standard: int) -> Manifest:
        from .migrations import m0007

        meta, spec = data.get("metadata", {}), data.get("spec", {})
        agent = spec.get("agent", {})
        args = agent.get("args", [])
        if not isinstance(args, list) or not all(isinstance(x, str) for x in args):
            raise ValueError("`spec.agent.args` must be an array of strings")
        # the name is sorted and compared across all projects: one manifest must not stop what is done for the others
        if not isinstance(meta.get("name", ""), str):
            raise TypeError("`metadata.name` must be a text")
        if not isinstance(meta.get("purpose", ""), str):
            raise TypeError("`metadata.purpose` must be a text")
        labels = dict(meta.get("labels", {}))
        screen, snapshot, storage = spec.get("screen", {}), spec.get("snapshot", {}), spec.get("storage", {})
        stray = [k for k in data if k not in ("apiVersion", "kind", "metadata", "spec")]
        stray += [f"spec.{k}" for k in spec if k not in m0007.MODULES]
        return cls(
            name=meta.get("name", ""),
            type=labels.pop("type", ""),
            parent=labels.pop("parent", ""),
            uuid=meta.get("uuid", ""),
            purpose=meta.get("purpose", "").strip(),
            agent=AgentSpec(str(agent.get("provider", "claude")), args),
            screen_manager=screen.get("manager", "herdr"),
            screen_space=screen.get("space", ""),
            tools=list(spec.get("tools", {}).get("cli", [])),
            tasks_provider=str(spec.get("tasks", {}).get("provider", "beads")),  # as texts: the UI lists them for all projects
            environment=str(spec.get("environment", {}).get("provider", "")),
            secrets=str(spec.get("secrets", {}).get("provider", "none")),
            isolation=str(spec.get("isolation", {}).get("provider", "")),
            isolation_preset=str(spec.get("isolation", {}).get("preset", "")),
            snapshot=str(snapshot.get("provider", "")),
            snapshot_location=str(snapshot.get("location", "")),
            storage=storage.get("provider", "none" if standard >= STANDARD else ""),
            visibility=storage.get("visibility", ""),
            pages=storage.get("pages"),
            standard=standard,
            labels=labels,
            stray=stray,
        )

    def selector_labels(self) -> dict:
        """Labels as selection sees them: all of `[metadata.labels]`."""
        return {"type": self.type, **({"parent": self.parent} if self.parent else {}), **self.labels}

    def problems(self) -> list[str]:
        out = []
        if not self.name:
            out.append("`metadata.name` is missing")
        if self.type not in TYPES:
            out.append(f"`metadata.labels.type` must be one of {', '.join(TYPES)} (got {self.type!r})")
        if self.agent.provider not in AGENT_PROVIDERS:
            out.append(f"`spec.agent.provider` must be one of {', '.join(AGENT_PROVIDERS)}")
        if self.screen_manager not in SCREEN_MANAGERS:
            out.append(f"`spec.screen.manager` must be one of {', '.join(SCREEN_MANAGERS)}")
        if self.tasks_provider not in TASK_PROVIDERS:
            out.append(f"`spec.tasks.provider` must be one of {', '.join(TASK_PROVIDERS)}")
        if self.environment not in ("", *ENVIRONMENT_PROVIDERS):
            out.append(f"`spec.environment.provider` must be one of {', '.join(ENVIRONMENT_PROVIDERS)}")
        if self.secrets not in SECRETS_PROVIDERS:
            out.append(f"`spec.secrets.provider` must be one of {', '.join(SECRETS_PROVIDERS)}")
        if self.isolation not in ("", *ISOLATION_PROVIDERS):
            out.append(f"`spec.isolation.provider` must be one of {', '.join(ISOLATION_PROVIDERS)}")
        if self.snapshot not in ("", *SNAPSHOT_PROVIDERS):
            out.append(f"`spec.snapshot.provider` must be one of {', '.join(SNAPSHOT_PROVIDERS)}")
        if self.snapshot_location and (problem := location_problem(self.snapshot_location)):
            out.append(problem)
        if self.standard >= 3 and self.storage not in STORAGE_PROVIDERS:
            out.append(f"`spec.storage.provider` must be one of {', '.join(STORAGE_PROVIDERS)}")
        if self.visibility not in ("", *VISIBILITIES):
            out.append(f"`spec.storage.visibility` must be one of {', '.join(VISIBILITIES)}")
        if self.pages not in (None, True, False):
            out.append("`spec.storage.pages` must be true or false")
        if "node" in self.labels:
            out.append("label `node` is cl9's own, the machine a project is on: remove it from [metadata.labels]")
        out += [f"label `{k}` must be a string" for k, v in {"parent": self.parent, **self.labels}.items() if not isinstance(v, str)]
        out += [f"`[{k}]` is no part of the manifest, so it counts for nothing: a module's table is [spec.NAME]" for k in self.stray]
        return out

    def save(self, root: Path) -> None:
        """Into a manifest that is there, only what has changed, so that the owner's comments and order stay."""
        if self.standard < STANDARD:
            raise ManifestError(f"{root / MANIFEST} is of standard {self.standard}: `cl9 doctor --fix` first")
        path = root / MANIFEST
        raw, end = textfile.read(path) if path.exists() else ("", "\n")
        text = raw.replace("\r\n", "\n")
        new = self._edited(text) if text else None
        new = self.to_toml() if new is None else new
        if new != text:
            textfile.write(path, new.replace("\n", end))

    def _edited(self, text: str) -> str | None:
        """`text`, changed where it says something else than this; None when that cannot be done."""
        from .migrations import m0007

        try:
            there = Manifest.parse(text)
        except ManifestError:
            return None
        if there.standard != self.standard:
            return None
        before, after = _flat(there._data()), _flat(self._data())
        for table, k in [*before, *(x for x in after if x not in before)]:
            if before.get((table, k)) != after.get((table, k)):
                line = m0007.assignment(k, after[table, k]) if (table, k) in after else None
                text = textfile.set_toml(text, table, k, line)
        try:
            return text if Manifest.parse(text) == self else None
        except ManifestError:
            return None

    def _data(self) -> dict:
        """As `cl9.toml` is laid out."""
        storage = {"provider": self.storage, "visibility": self.visibility, "pages": self.pages}
        spec = {"agent": {"provider": self.agent.provider, "args": self.agent.args},
                "screen": {"manager": self.screen_manager, "space": self.screen_space},
                "tasks": {"provider": self.tasks_provider},
                "storage": storage,
                "secrets": {"provider": self.secrets},
                "environment": {"provider": self.environment},
                "isolation": {"provider": self.isolation, "preset": self.isolation_preset},
                "snapshot": {"provider": self.snapshot, "location": self.snapshot_location},
                "tools": {"cli": self.tools}}
        purpose = self.purpose.strip()
        meta = {"uuid": self.uuid, "name": self.name, "purpose": purpose + "\n" if purpose else "",
                "labels": {"type": self.type, "parent": self.parent, **self.labels}}
        return {"apiVersion": f"cl9/v{self.standard}", "kind": KIND, "metadata": meta, "spec": spec}

    def to_toml(self) -> str:
        from .migrations import m0007

        return m0007.render(self._data())


def _flat(data: dict) -> dict[tuple[str, str], object]:
    """The values that are written, by table and key."""
    from .migrations import m0007

    data = m0007.prune(data)
    tables = {"": {k: data[k] for k in ("apiVersion", "kind")},
              "metadata": {k: v for k, v in data["metadata"].items() if k != "labels"},
              "metadata.labels": data["metadata"]["labels"],
              **{f"spec.{name}": table for name, table in data["spec"].items()}}
    return {(table, k): v for table, values in tables.items() for k, v in values.items()}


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
