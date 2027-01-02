"""The cl9-specific overrides. Nothing else reads these variables; tests use only these, never HOME."""

from __future__ import annotations

import os
from pathlib import Path


def home() -> Path:
    """cl9's own global state (CL9_HOME, default ~/.cl9)."""
    return Path(os.environ.get("CL9_HOME") or Path.home() / ".cl9")


def cache() -> Path:
    """What may be lost, such as logs: `cache` in CL9_HOME when that is set, else cl9's folder in the XDG cache."""
    if os.environ.get("CL9_HOME"):
        return home() / "cache"
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "cl9"


def skill_home() -> Path:
    """Base under which skills are installed (CL9_SKILL_HOME, default HOME)."""
    return Path(os.environ.get("CL9_SKILL_HOME") or Path.home())


def claude_home() -> Path:
    """Claude Code's own folder (CLAUDE_CONFIG_DIR, its own override; default ~/.claude)."""
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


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


def gh_pace() -> float:
    """Seconds before each thing created on GitHub, which limits how fast that may happen (CL9_GH_PACE, default 1). Only the tests set it."""
    return float(os.environ.get("CL9_GH_PACE") or 1)


def retry_scale() -> float:
    """What the waits before asking a remote service again are multiplied with (CL9_RETRY_SCALE, default 1). Only the tests set it."""
    return float(os.environ.get("CL9_RETRY_SCALE") or 1)


def td() -> str:
    """The Todoist CLI (CL9_TD, default td)."""
    return os.environ.get("CL9_TD") or "td"


def linear() -> str:
    """The Linear CLI (CL9_LINEAR, default linear)."""
    return os.environ.get("CL9_LINEAR") or "linear"


def hc() -> str:
    """Herdr CLI (CL9_HC, default hc)."""
    return os.environ.get("CL9_HC") or "hc"


def herdr_app() -> str:
    """Herdr's app commands, such as renaming a space (CL9_HERDR_APP, default herdr-app)."""
    return os.environ.get("CL9_HERDR_APP") or "herdr-app"


def tmux_server() -> str:
    """tmux server socket name for `tmux -L` (CL9_TMUX); empty = the default server."""
    return os.environ.get("CL9_TMUX") or ""


def tmux_conf() -> str:
    """tmux config file for `tmux -f` (CL9_TMUX_CONF); empty = tmux's own default."""
    return os.environ.get("CL9_TMUX_CONF") or ""


def restic() -> str:
    """The snapshot program (CL9_RESTIC, default restic)."""
    return os.environ.get("CL9_RESTIC") or "restic"


def nono() -> str:
    """The sandbox program (CL9_NONO, default nono)."""
    return os.environ.get("CL9_NONO") or "nono"


def mise() -> str:
    """The tool manager (CL9_MISE, default mise)."""
    return os.environ.get("CL9_MISE") or "mise"


def agent_wait() -> float:
    """Seconds an agent has to come up or to end (CL9_AGENT_WAIT, default 45)."""
    return float(os.environ.get("CL9_AGENT_WAIT") or 45)


def handover_wait() -> float:
    """Seconds an agent has to write its handover (CL9_HANDOVER_WAIT, default 600)."""
    return float(os.environ.get("CL9_HANDOVER_WAIT") or 600)


def launchctl() -> str:
    """The launchd control program (CL9_LAUNCHCTL, default launchctl)."""
    return os.environ.get("CL9_LAUNCHCTL") or "launchctl"


def launch_agents() -> Path:
    """Where launchd looks for the user's agents (CL9_LAUNCH_AGENTS, default ~/Library/LaunchAgents)."""
    return Path(os.environ.get("CL9_LAUNCH_AGENTS") or Path.home() / "Library" / "LaunchAgents")


def ssh() -> str:
    """The SSH client cl9 asks other machines with (CL9_SSH, default ssh)."""
    return os.environ.get("CL9_SSH") or "ssh"


def ssh_timeout() -> float:
    """Seconds another machine has to answer a question (CL9_SSH_TIMEOUT, default 15). Only the tests set it."""
    return float(os.environ.get("CL9_SSH_TIMEOUT") or 15)


def daemon_round() -> float:
    """Seconds between two rounds of the scheduler (CL9_DAEMON_ROUND, default 30). Only the tests set it."""
    return float(os.environ.get("CL9_DAEMON_ROUND") or 30)


def state_home() -> Path:
    """XDG_STATE_HOME, below which nono keeps its state."""
    return Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state")


def sandbox() -> str:
    """The isolation an agent was started in, as cl9's profile says it (CL9_SANDBOX=nono); empty outside."""
    return os.environ.get("CL9_SANDBOX") or ""


def gate_project() -> str:
    """The folder of the project `cl9-gate` acts for (CL9_GATE_PROJECT), fixed in the profile cl9 writes (ADR 0032 §5)."""
    return os.environ.get("CL9_GATE_PROJECT") or ""
