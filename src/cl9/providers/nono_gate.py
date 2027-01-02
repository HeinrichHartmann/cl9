"""The gate's rule in the nono profile (ADR 0032 §4): nono runs `cl9-gate`, and nothing else, outside the agent's sandbox,
as good as unrestricted: it is guarded against accidents by its own small grammar, not by a second sandbox. cl9 adds the rule
to the agreed rules and takes it out again before it compares them with the owner's: it is cl9's, not the owner's.

nono has no word for "everything" and gives a mediated command a minimal environment: the first is spelled out here, the second
keeps the agent's `CL9_*` out of the gate."""

from __future__ import annotations

import json
import os
import sys
import sysconfig
from pathlib import Path
from typing import TYPE_CHECKING

from .. import env

if TYPE_CHECKING:
    from ..project import Project

COMMAND = "cl9-gate"
MARKER = "CL9_SANDBOX"  # in the agent's environment
PARENT = "allow_parent_of_protected"  # lets macOS grant `/`, in which nono keeps its own state closed
KEPT = ("HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "LC_CTYPE", "TERM", "TMPDIR", "SSH_AUTH_SOCK")  # PATH nono passes on itself


def _executable() -> Path:
    """`cl9-gate` of this installation."""
    return Path(sysconfig.get_path("scripts")) / COMMAND


def launcher() -> Path:
    """`$CL9_HOME/bin/cl9-gate`, the file the rule pins (#226). nono pins its inode at the session's start, and every
    `uv tool install` replaces the installed file; this one only changes when what it says changes, so a reinstall leaves
    running sessions their gate. `$CL9_HOME/bin` is the one place for such launchers; no sandbox may write it."""
    return env.home() / "bin" / COMMAND


def _launcher_text() -> str:
    return f'#!/bin/sh\nexec "{_executable()}" "$@"\n'


def launcher_current() -> bool:
    """The launcher says what it should, or there is no gate to launch."""
    if not _executable().is_file():
        return True
    try:
        return launcher().read_text() == _launcher_text()
    except OSError:
        return False


def write_launcher() -> None:
    """Write the launcher where its content would change, and only then: the same content keeps the file, and its inode."""
    if launcher_current():
        return
    f = launcher()
    f.parent.mkdir(parents=True, exist_ok=True)
    new = f.with_name(f".{COMMAND}.new")
    new.write_text(_launcher_text())
    new.chmod(0o755)
    new.replace(f)


def _everything() -> list[str]:
    """All folders. nono refuses a grant that holds its own state; only macOS can leave that out of `/`, so elsewhere the
    folders on the way to it are listed by what else is in them."""
    if sys.platform == "darwin":
        return ["/"]
    state = [(Path.home() / ".nono").resolve(), (env.state_home() / "nono").resolve()]
    holding = {parent for s in state for parent in s.parents}
    return sorted(str(c) for d in holding for c in _listed(d)
                  if os.path.isdir(c) and c.resolve() not in holding and c.resolve() not in state)


def _listed(folder: Path) -> list[Path]:
    try:
        return list(folder.iterdir())
    except OSError:  # not there, or closed to who writes the rule
        return []


def _fixed() -> dict[str, str]:
    """What the operator has set up cl9 with, fixed in the profile. A variable that only says the default is none."""
    home, server, conf = env.home(), env.tmux_server(), env.tmux_conf()
    return {**({"CL9_HOME": str(home)} if home.resolve() != (Path.home() / ".cl9").resolve() else {}),
            **({"CL9_TMUX": server} if server not in ("", "default") else {}),
            **({"CL9_TMUX_CONF": conf} if conf else {})}


def rule(project: Project) -> dict:
    everything = _everything()
    gitconfig = Path.home() / ".gitconfig"  # a file beside nono's state, which the folders do not cover
    files = [str(gitconfig)] if sys.platform != "darwin" and gitconfig.is_file() else []
    return {"executable": str(launcher()), "sandbox": {
        "fs_read": everything,
        "fs_write": everything,
        **({"fs_read_file": files} if files else {}),
        "network": {"allow_all": True},
        **({"keychain_access": "readwrite"} if sys.platform == "darwin" else {}),
        "environment": {"allow_vars": list(KEPT), "set_vars": {
            **_fixed(), "CL9_GATE_PROJECT": str(project.path.resolve()), "DO_NOT_TRACK": "1"}},
    }}


def _edit(text: str, change) -> str:
    """The rules with `change` made; as they are when they are no plain JSON, which cl9 cannot edit."""
    try:
        data = json.loads(text)
        change(data)
    except (ValueError, TypeError, AttributeError):
        return text
    return json.dumps(data, indent=2) + "\n"


def _drop(data: dict, key: str, *below: str) -> None:
    """Take out the key at the end of this path, and what is empty then."""
    if below:
        inner = data.get(key)
        if inner is None:
            return
        _drop(inner, *below)
        if inner:
            return
    data.pop(key, None)


def _clear(data: dict) -> None:
    _drop(data, "command_policies", "commands", COMMAND)
    _drop(data, "environment", "set_vars", MARKER)
    data.pop(PARENT, None)


def remove(text: str) -> str:
    """The rules without what cl9 adds."""
    return _edit(text, _clear)


def add(text: str, project: Project) -> str:
    """The rules with the gate as it should be now; without one when this installation has no `cl9-gate`."""
    def change(data: dict) -> None:
        _clear(data)
        if _executable().is_file():
            data.setdefault("environment", {}).setdefault("set_vars", {})[MARKER] = "nono"
            data.setdefault("command_policies", {}).setdefault("commands", {})[COMMAND] = rule(project)
            if sys.platform == "darwin":
                data[PARENT] = True
    return _edit(text, change)
