"""The cl9-specific overrides. Nothing else reads these variables; tests use only these, never HOME."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path


def home() -> Path:
    """cl9's own global state (CL9_HOME, default ~/.cl9)."""
    return Path(os.environ.get("CL9_HOME") or Path.home() / ".cl9")


def skill_home() -> Path:
    """Base under which skills are installed (CL9_SKILL_HOME, default HOME)."""
    return Path(os.environ.get("CL9_SKILL_HOME") or Path.home())


def claude_cmd(argv: list[str]) -> list[str]:
    """A stored Claude command line, with CL9_CLAUDE in place of `claude` (manifests keep `claude`)."""
    exe = os.environ.get("CL9_CLAUDE")
    return [exe, *argv[1:]] if exe and argv and argv[0] == "claude" else list(argv)


def bd() -> str:
    """The bd executable cl9 runs and checks for (CL9_BD, default bd)."""
    return os.environ.get("CL9_BD") or "bd"


def gh() -> str:
    """The GitHub CLI (CL9_GH, default gh)."""
    return os.environ.get("CL9_GH") or "gh"


def td() -> str:
    """The Todoist CLI (CL9_TD, default td)."""
    return os.environ.get("CL9_TD") or "td"


def cl9_bin() -> list[str]:
    """The cl9 command to call back into: CL9_BIN, else the running build (`sys.executable -m cl9`)."""
    exe = os.environ.get("CL9_BIN")
    return [exe] if exe else [sys.executable, "-m", "cl9"]


def project_argv(root: Path, argv: list[str]) -> list[str]:
    """argv run inside a project's environment: `direnv exec <root>` when it has an .envrc and direnv exists."""
    if (root / ".envrc").exists() and shutil.which("direnv"):
        return ["direnv", "exec", str(root), *argv]
    return list(argv)


def hc() -> str:
    """Herdr CLI (CL9_HC, default hc)."""
    return os.environ.get("CL9_HC") or "hc"


def tmux_server() -> str:
    """tmux server socket name for `tmux -L` (CL9_TMUX); empty = the default server."""
    return os.environ.get("CL9_TMUX") or ""


def tmux_conf() -> str:
    """tmux config file for `tmux -f` (CL9_TMUX_CONF); empty = tmux's own default."""
    return os.environ.get("CL9_TMUX_CONF") or ""
