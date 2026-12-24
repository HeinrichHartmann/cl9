"""The cl9-specific overrides. Nothing else reads these variables; tests use only these, never HOME."""

from __future__ import annotations

import os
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


def cl9_bin() -> str:
    """The cl9 executable to call back into (CL9_BIN, default cl9)."""
    return os.environ.get("CL9_BIN") or "cl9"
