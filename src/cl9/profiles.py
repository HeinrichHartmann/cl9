"""Harness profiles (ADR 0020): named ways to run an agent. A project names one; it is defined by cl9 (`SHIPPED`), by the host
(`~/.cl9/harness.toml`) or by the project itself, in the same format: `[profiles.NAME]` with `harness`, `args` and `wrap`.

No surprises: a shipped name means the same everywhere, nothing is merged, and an unknown name is an error, never a fallback.
"""

from __future__ import annotations

import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from . import env
from .manifest import HARNESSES, Manifest
from .parts import PartError


@dataclass(frozen=True)
class Profile:
    name: str
    source: str  # cl9 | host | project
    harness: str
    args: tuple[str, ...] = ()
    wrap: tuple[str, ...] = ()  # argv put directly in front of the harness


class ProfileError(PartError):
    """There is no such profile, or its definition is wrong."""


YOLO = "--dangerously-skip-permissions"
NEVER_ASK = {"claude": YOLO}  # the flag for it, by harness
ISOLATED = ("nono", "unix-user")  # with one of these an agent runs without approval prompts
SHIPPED = {p.name: p for p in (
    Profile("claude", "cl9", "claude"),
    Profile("claude-yolo", "cl9", "claude", (YOLO,)),
    Profile("opencode", "cl9", "opencode"),
)}


def host_file() -> Path:
    return env.home() / "harness.toml"


def of(spec: Manifest) -> Profile:
    """The profile the project names; before it names one, its `harness` is the name. Raises ProfileError."""
    name = spec.main.profile or spec.main.harness
    if name in SHIPPED:
        return SHIPPED[name]
    if name in spec.profiles:
        return _read(name, "project", spec.profiles[name])
    host = _host()
    if name in host:
        return _read(name, "host", host[name])
    raise ProfileError(f"unknown harness profile {name!r}; there are: {', '.join(sorted({*SHIPPED, *spec.profiles, *host}))}")


def keep_flags(spec: Manifest) -> None:
    """Before a `resume` line from before there were profiles goes: flags somebody added to it become the project's profile."""
    main = spec.main
    args = tuple(main.resume[main.resume.index(main.session) + 1:]) if main.session in main.resume else ()
    if main.profile or not args:
        return
    main.profile = next((p.name for p in SHIPPED.values() if (p.harness, p.args, p.wrap) == (main.harness, args, ())), "own")
    if main.profile == "own":
        spec.profiles = {**spec.profiles, "own": {"harness": main.harness, "args": [*args]}}


def asks(spec: Manifest) -> str:
    """The profile of an isolated project whose agent would still ask for approval; empty when all is well. The isolation is what
    limits such an agent; prompts on top only make it wait (ADR 0021)."""
    try:
        profile = of(spec)
    except ProfileError:
        return ""  # `problems` says so
    hand = () if spec.main.profile else spec.main.resume
    flag = NEVER_ASK.get(profile.harness)
    return profile.name if spec.isolation in ISOLATED and flag and flag not in (*profile.args, *hand) else ""


def stop_asking(spec: Manifest) -> bool:
    """Give an isolated project a profile without prompts, keeping its other flags. False when its profile is the host's: that one
    is for others too."""
    if not (name := asks(spec)):
        return False
    keep_flags(spec)
    name = spec.main.profile or name
    if name in SHIPPED:
        spec.main.profile = "claude-yolo"
    elif name in spec.profiles:
        own = spec.profiles[name]
        spec.profiles = {**spec.profiles, name: {**own, "args": [*own.get("args", []), YOLO]}}
    else:
        return False
    return True


def problems(spec: Manifest) -> list[str]:
    """What is wrong with the profile the project uses and with those it defines."""
    out = _wrong("project", spec.profiles)
    try:
        of(spec)
    except ProfileError as e:
        if str(e) not in out:
            out.append(str(e))
    return out


def host_problems() -> list[str]:
    try:
        return _wrong("host", _host())
    except ProfileError as e:
        return [str(e)]


def _host() -> Mapping[str, object]:
    f = host_file()
    try:
        data = tomllib.loads(f.read_text())
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as e:
        raise ProfileError(f"cannot read {f}: {e}") from None
    if extra := sorted(set(data) - {"profiles"}):
        raise ProfileError(f"{f}: unknown key: {', '.join(extra)}; it only defines [profiles.NAME]")
    found = data.get("profiles", {})
    if not isinstance(found, dict):
        raise ProfileError(f"{f}: `profiles` must be tables, [profiles.NAME]")
    return found


def _wrong(source: str, defined: Mapping[str, object]) -> list[str]:
    out = []
    for name, table in defined.items():
        if name in SHIPPED:
            out.append(f"harness profile {name!r} ({source}) is one of cl9's own and cannot be redefined; give it another name")
            continue
        try:
            _read(name, source, table)
        except ProfileError as e:
            out.append(str(e))
    return out


def _read(name: str, source: str, table: object) -> Profile:
    def bad(why: str) -> ProfileError:
        return ProfileError(f"harness profile {name!r} ({source}): {why}")

    if not isinstance(table, dict):
        raise bad("must be a table")
    if extra := sorted(set(table) - {"harness", "args", "wrap"}):
        raise bad(f"unknown key: {', '.join(extra)}")
    if table.get("harness") not in HARNESSES:
        raise bad(f"`harness` must be one of {', '.join(HARNESSES)}")
    argv = {}
    for key in ("args", "wrap"):
        argv[key] = table.get(key, [])
        if not isinstance(argv[key], list) or not all(isinstance(x, str) for x in argv[key]):
            raise bad(f"`{key}` must be an array of strings")
    return Profile(name, source, table["harness"], tuple(argv["args"]), tuple(argv["wrap"]))
