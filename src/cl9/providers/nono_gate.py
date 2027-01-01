"""The gate's rule in the nono profile (ADR 0032 §4): nono runs `cl9-gate`, and nothing else, outside the agent's sandbox,
under a sandbox of its own that may write the projects' folders. cl9 adds it to the agreed rules and takes it out again before it
compares them with the owner's: it is cl9's, not the owner's.

The command sandbox starts with nothing: what may be read, run and reached is listed here."""

from __future__ import annotations

import json
import os
import shutil
import sys
import sysconfig
from pathlib import Path
from typing import TYPE_CHECKING

from .. import env, index

if TYPE_CHECKING:
    from ..project import Project

COMMAND = "cl9-gate"
MARKER = "CL9_SANDBOX"  # in the agent's environment
TOOLS = ("bd", "hc", "git", "gh", "td", "linear", "tmux", "direnv", "mise")  # what delivery may start
SYSTEM = ("/usr", "/bin", "/sbin", "/lib", "/lib64", "/etc", "/private/etc", "/System", "/Library", "/dev", "/opt/homebrew", "/nix")
PATH = ("/usr/bin", "/bin", "/usr/sbin", "/sbin")  # after the tools' folders
READ = (".gitconfig", ".config/git", ".config/gh", ".config/direnv", ".local/share/direnv", ".config/mise", ".local/share/mise",
        ".local/share/herdr-core", ".local/state/herdr-core", ".config/td", ".config/linear")  # below the home
WRITE = (".dolt",)  # below the home: what bd writes besides the project
KEPT = ("HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "LC_CTYPE", "TERM", "TMPDIR")
# what the operator, not the agent, has chosen for cl9: fixed in the profile when `doctor` runs with it
FIXED = ("CL9_HOME", "CL9_TMUX", "CL9_TMUX_CONF")


def _executable() -> Path:
    """`cl9-gate` of this installation."""
    return Path(sysconfig.get_path("scripts")) / COMMAND


def _there(paths) -> list[str]:
    return sorted({str(p) for p in paths if os.path.exists(p)})  # never raises: closed is not there


def _projects(project: Project) -> list[str]:
    """The folders delivery writes to: the projects here, and the folder the node puts new ones in."""
    idx = index.load()
    folders = [Path(e.path) for e in idx.projects if not idx.stopped(e)] + [project.path.resolve()]
    if project.node.root:
        folders.append(project.node.root.resolve())
    found = _there(folders)
    return [p for p in found if not any(Path(p).is_relative_to(q) for q in found if q != p)]


def rule(project: Project) -> dict:
    home, mine = Path.home(), Path(__file__).resolve().parents[2]
    tools = [Path(found) for name in TOOLS if (found := shutil.which(name))]
    path = list(dict.fromkeys([*(str(t.parent) for t in tools), *PATH]))
    writes = _projects(project) + _there(home / p for p in WRITE)
    tmux = Path("/tmp").resolve() / f"tmux-{os.getuid()}"
    reads = ["/tmp", *SYSTEM,  # `tmux -L` looks for its socket's folder there
              *path, *(t.resolve().parent for t in tools), sys.prefix, sys.base_prefix, mine, env.home(), *(home / p for p in READ)]
    sockets = [s for s in (home / ".local/state/herdr-core/default/default.sock", tmux / (env.tmux_server() or "default")) if os.path.isdir(s.parent)]
    fixed = {k: os.environ[k] for k in FIXED if os.environ.get(k)}
    return {"executable": str(_executable()), "sandbox": {
        "fs_read": sorted({*_there(reads), *writes}),
        "fs_write": writes,
        "unix_socket_bind": [str(s) for s in sockets],
        "network": {"allow_all": True},  # tasks at GitHub, Todoist and Linear
        **({"keychain_access": "read"} if sys.platform == "darwin" else {}),  # `gh` keeps its login there
        "environment": {"allow_vars": list(KEPT), "set_vars": {
            **fixed, "CL9_GATE_PROJECT": str(project.path.resolve()), "CL9_GATE_PATH": os.pathsep.join(path), "DO_NOT_TRACK": "1"}},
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
    return _edit(text, change)
