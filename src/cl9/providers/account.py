"""The Unix accounts cl9 made, one for each isolated project (ADR 0021). /etc/passwd is the record: only root can write it, and
the comment field names the project. No project can change what is said about it there."""

from __future__ import annotations

import os
import pwd
from collections.abc import Sequence
from pathlib import Path

GROUP = "cl9-agents"
MARK = "cl9 "  # comment field: `cl9 <uuid of the project>`; a colon is not allowed there
# the status hook records the terminal, and the login of an agent may exist only in memory; sudo would drop them
KEEP = "TMUX_PANE,HC_TERMINAL_ID,TERM,CLAUDE_CODE_OAUTH_TOKEN"
# a temporary folder of its own: programs that use a fixed name in /tmp fail once another user has made it
ENTER = 'export TMPDIR="$HOME/.cache/tmp" && mkdir -p "$TMPDIR" && cd "$0" && exec "$@"'


def is_ours(who: pwd.struct_passwd) -> bool:
    return who.pw_name.startswith("cl9-") and who.pw_gecos.startswith(MARK)


def full_name(who: pwd.struct_passwd) -> str:
    """The part of the comment only root can change; what follows a comma is the user's own (`chfn`)."""
    return who.pw_gecos.partition(",")[0]


def named(name: str) -> pwd.struct_passwd | None:
    try:
        return pwd.getpwnam(name)
    except KeyError:
        return None


def marked(mark: str) -> pwd.struct_passwd | None:
    """The cl9 account with this comment, whatever it is called."""
    return next((who for who in pwd.getpwall() if is_ours(who) and full_name(who) == mark), None)


def owner(folder: Path) -> pwd.struct_passwd | None:
    """The cl9 account the folder belongs to, if it belongs to one."""
    try:
        who = pwd.getpwuid(folder.stat().st_uid)
    except (OSError, KeyError):
        return None
    return who if is_ours(who) else None


def other(folder: Path) -> str:
    """The cl9 account to become for anything that runs in this folder; empty when there is none, or cl9 runs as it already."""
    who = owner(folder)
    return who.pw_name if who and who.pw_uid != os.geteuid() else ""


def argv(user: str, folder: Path, command: Sequence[str], ask: bool = True) -> list[str]:
    """Run `command` in `folder` as `user`, with the environment of that user's login."""
    return ["sudo", *([] if ask else ["-n"]), f"--preserve-env={KEEP}", "-H", "-u", user, "--",
            "bash", "-lc", ENTER, str(folder), *command]
