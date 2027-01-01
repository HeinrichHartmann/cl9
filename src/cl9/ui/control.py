"""The web UI's three actions, stop, start and restart, behind a PIN (ADR 0033). Only `cl9 daemon run` has them; `cl9 ui`
and `cl9 global ui` stay read-only. The PIN is given to the daemon when it starts and is kept in its memory only.

An action runs in a thread of its own and calls what `cl9 agent` calls (actions.py); what it is doing and how it ended is in
the project list, and every open event stream is told to fetch that again."""

from __future__ import annotations

import hashlib
import hmac
import threading
import time
from dataclasses import dataclass, field

import click

from .. import actions, daemon
from ..manifest import ManifestError
from ..parts import PartError
from ..project import Project
from .live import Elsewhere, Hub

COOKIE = "cl9_unlock"
HEADER = "x-cl9-action"  # a page of another site cannot set it without being allowed to, which nothing here does
MAX_FAILURES = 5
LOCKOUT_SECONDS = 30
COOKIE_MAX_AGE = 365 * 24 * 3600
NAMES = ("start", "stop", "restart")


class Refused(Exception):
    def __init__(self, code: int, why: str):
        super().__init__(why)
        self.code = code


@dataclass
class Job:
    name: str  # of NAMES
    turn: actions.Wait = field(default_factory=actions.Wait)


def token(pin: str) -> str:
    """The cookie's value: changing the PIN invalidates every cookie issued for the old one."""
    return hmac.new(pin.encode(), b"cl9-unlock", hashlib.sha256).hexdigest()


def same(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(errors="replace"), b.encode(errors="replace"))


class Control:
    """One for all addresses the daemon serves: the lockout and what is pending are the daemon's."""

    def __init__(self, hub: Hub, pin: str):
        self.hub, self._pin = hub, pin  # an empty PIN: no actions
        self._lock = threading.Lock()
        self._failures = 0
        self._locked_until = 0.0
        self.jobs: dict[str, Job] = {}  # uuid -> what is pending
        self.errors: dict[str, str] = {}  # uuid -> why its last action failed

    # -- the PIN --------------------------------------------------------------------------------
    def state(self, cookie: str) -> dict:
        pin = self._pin
        return {"enabled": bool(pin), "unlocked": bool(pin) and same(cookie, token(pin)), "digits": len(pin)}

    def unlock(self, typed: str) -> str:
        """The cookie's value for the right PIN."""
        if not self._pin:
            raise Refused(403, "no PIN is configured")
        with self._lock:
            if time.monotonic() < self._locked_until:
                raise Refused(429, "Too many tries. Wait a moment.")
            if not same(typed, self._pin):
                self._failures += 1
                if self._failures >= MAX_FAILURES:
                    self._failures = 0
                    self._locked_until = time.monotonic() + LOCKOUT_SECONDS
                raise Refused(401, "Wrong PIN.")
            self._failures = 0
            return token(self._pin)

    # -- the actions ----------------------------------------------------------------------------
    def rows(self) -> list[dict]:
        """The project list with what is pending and what went wrong."""
        jobs = dict(self.jobs)  # before the states are read: an action that ends meanwhile must not show the state from before it
        listing = self.hub.listing()
        for row in listing:
            job = jobs.get(row["uuid"])
            row["action"] = {"name": job.name, "waiting": job.name != "start" and job.turn.waiting} if job else None
            row["error"] = self.errors.get(row["uuid"])
        return listing

    def act(self, pid: str, name: str) -> None:
        """Begin it; the answer does not wait for it. `cancel` calls off a stop or restart that still waits for the turn."""
        if name == "cancel":
            job = self.jobs.get(pid)
            if not job or job.name == "start" or not job.turn.cancel():
                raise Refused(409, "nothing to cancel: it is not waiting")
            return
        if name not in NAMES:
            raise Refused(404, "not found")
        project = self._project(pid)
        with self._lock:
            if job := self.jobs.get(pid):
                raise Refused(409, f"a {job.name} is pending already")
            job = self.jobs[pid] = Job(name)
            self.errors.pop(pid, None)
        threading.Thread(target=self._run, args=(pid, project, job), daemon=True).start()

    def _project(self, pid: str) -> Project:
        """Read anew from its folder, as a command would. KeyError for an unknown one."""
        there = self.hub.find(pid)
        if isinstance(there, Elsewhere):
            raise Refused(409, "the project is on another machine")
        try:
            project = Project.load(there.path)
        except ManifestError as e:
            raise Refused(409, str(e)) from None
        if project.spec.uuid not in ("", pid):
            raise Refused(409, "its folder has another project by now")
        return project

    def _run(self, pid: str, project: Project, job: Job) -> None:
        error = ""
        try:
            self._tell(pid)
            match job.name:
                case "start":
                    actions.start(project)
                case "stop":
                    actions.stop(project, wait=actions.WAIT, turn=job.turn)
                case "restart":
                    actions.restart(project, wait=actions.WAIT, turn=job.turn)
        except actions.Cancelled:
            pass
        except click.ClickException as e:
            error = e.format_message()
        except PartError as e:
            error = str(e)
        except Exception as e:  # noqa: BLE001 - the row says it; the daemon goes on
            error = f"{type(e).__name__}: {e}"
        if error:
            daemon.say(f"{project.spec.name}: {job.name} failed: {error}")
        with self._lock:
            if error:
                self.errors[pid] = error
            del self.jobs[pid]
        self._tell(pid)

    def _tell(self, pid: str) -> None:
        self.hub.publish({"type": "agent", "uuid": pid})
