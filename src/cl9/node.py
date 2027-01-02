"""The node's settings, `$CL9_HOME/node.toml` of the operator (ADR 0031 §1): what holds for the projects of this machine. It is the
operator's file, cl9 only reads it, and without it the node has no opinion."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

from . import env
from .manifest import ISOLATION_PROVIDERS, location_problem


@dataclass(frozen=True)
class Node:
    isolation: str = ""  # of a project that says none itself; empty: no default
    snapshot: str = ""  # the store of projects that name none
    mark: str = "🟦"  # `[screen] mark`: follows the name of the Herdr spaces cl9 opens, so they stand out; "" for none
    problem: str = ""  # why the file cannot be read as it is meant; then nothing else here is set
    unseen: bool = False  # isolation keeps this process from reading the file: what the node says is not known, and no problem


def file() -> Path:
    return env.home() / "node.toml"


def load(isolated: bool = False) -> Node:
    """`isolated`: cl9 runs inside isolation, which may close the operator's folder to it."""
    try:
        data = tomllib.loads(file().read_text())
        isolation = data.get("isolation", {}).get("default", "")
        snapshot = data.get("snapshot", {}).get("location", "")
        mark = data.get("screen", {}).get("mark", Node.mark)
    except FileNotFoundError:
        return Node()
    except PermissionError as e:
        return Node(unseen=True) if isolated else Node(problem=f"{file()}: {e}")
    except (OSError, ValueError, AttributeError) as e:  # not readable, not TOML, or a value where a table belongs
        return Node(problem=f"{file()}: {e}")
    if isolation not in ("", *ISOLATION_PROVIDERS):
        return Node(problem=f"{file()}: `isolation.default` must be one of {', '.join(ISOLATION_PROVIDERS)} (got {isolation!r})")
    if "projects" in data:
        return Node(problem=f"{file()}: there is no `[projects] root`: remove `[projects]`; where a project lives is always explicit")
    if not isinstance(snapshot, str) or snapshot and location_problem(snapshot):
        return Node(problem=f"{file()}: {location_problem(str(snapshot)) or '`snapshot.location` must be a text'}")
    if not isinstance(mark, str):
        return Node(problem=f"{file()}: `screen.mark` must be a text")
    return Node(isolation, snapshot, mark)
