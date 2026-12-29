"""`sudo cl9 ...`: cl9 works as the user who called sudo, so that every file stays that user's, and keeps root only for the
commands that need it (ADR 0021). Linux; without sudo nothing here does anything."""

from __future__ import annotations

import os
import pwd
import sys

_kept = False


def drop() -> None:
    """Become the user behind sudo; root stays the saved id, which no program started from here inherits."""
    global _kept
    uid = int(os.environ.get("SUDO_UID") or 0)
    if sys.platform != "linux" or os.geteuid() != 0 or not uid:
        return
    who = pwd.getpwuid(uid)
    os.initgroups(who.pw_name, who.pw_gid)
    os.setresgid(who.pw_gid, who.pw_gid, 0)
    os.setresuid(uid, uid, 0)
    os.environ.update(HOME=who.pw_dir, USER=who.pw_name, LOGNAME=who.pw_name)
    _kept = True


def kept() -> bool:
    return _kept


def is_root() -> bool:
    """Can root commands run without asking anybody?"""
    return _kept or os.geteuid() == 0


def regain() -> None:
    """In a child process, before its program starts."""
    if sys.platform == "linux":
        os.setresuid(0, 0, 0)
        os.setresgid(0, 0, 0)
        os.setgroups([])
