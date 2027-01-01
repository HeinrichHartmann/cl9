"""cl9d (ADR 0018): the web UI for all projects and the scheduler, in one foreground process, one per CL9_HOME."""

from __future__ import annotations

import contextlib
import fcntl
import os
import shutil
import signal
import sys
import threading
import time
import traceback
from collections.abc import Iterator, Sequence
from datetime import datetime
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import IO

import click

from . import audit, env, index, listen, schedule, sending
from .broadcast import Target, parse_to, select
from .manifest import STANDARD
from .project import Project

LOG_SIZE = 1_000_000  # bytes, after which daemon.log starts anew


def lock_file() -> Path:
    return env.home() / "state" / "daemon.lock"


@contextlib.contextmanager
def locked() -> Iterator[None]:
    """Held for the life of the daemon; the system frees it however the process ends."""
    lock_file().parent.mkdir(parents=True, exist_ok=True)
    with lock_file().open("a") as f:
        for _ in range(5):  # `running()` holds it for a moment
            if _take(f, fcntl.LOCK_EX):
                break
            time.sleep(0.1)
        else:
            raise click.ClickException(f"a daemon already runs for {env.home()}")
        yield


def _take(f: IO, kind: int) -> bool:
    try:
        fcntl.flock(f, kind | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    return True


def running() -> bool:
    """Whether a daemon runs for this CL9_HOME. Creates nothing."""
    try:
        with lock_file().open() as f:
            return not _take(f, fcntl.LOCK_SH)
    except FileNotFoundError:
        return False


def selected(to: str) -> tuple[list[str], list[str], list[str]]:
    """The projects a `to` means now, and what does not hold up the others: the uuids in it that no project has, and, for a
    label, the projects whose manifest cannot be read."""
    uuids, label = parse_to(to)
    found = [t.uuid for t in select([], label)]
    if uuids:
        by_lower = {u.casefold(): u for u in found}
        return [u for u in found if u.casefold() in uuids], sorted(set(uuids) - set(by_lower)), []
    return found, [], [t.uuid for t in select([], None) if t.manifest is None] if label else []


# ---- a round ------------------------------------------------------------------------------------

def say(line: str) -> None:
    """To the daemon's log. Never raises: on a full disk the scheduler must live on."""
    with contextlib.suppress(OSError, ValueError):
        print(f"{datetime.now():%Y-%m-%d %H:%M:%S} {line}", flush=True)


def log_file() -> Path:
    return env.cache() / "daemon.log"


def trim_log() -> None:
    """When the output is daemon.log and it is full, move the content to daemon.log.1 and go on in the same file."""
    with contextlib.suppress(OSError):
        log, out = log_file().stat(), os.fstat(1)
        if (log.st_dev, log.st_ino) == (out.st_dev, out.st_ino) and log.st_size > LOG_SIZE:
            shutil.copyfile(log_file(), log_file().with_suffix(".log.1"))
            os.truncate(log_file(), 0)  # the shell opened it for appending, so the next line is the first


def report(what: Sequence[schedule.Event | str], now: datetime) -> None:
    """Into the daemon's log, and the events also into the audit log. A log that cannot be written stops nothing."""
    for w in what:
        say(str(w))
    try:
        audit.record([w for w in what if isinstance(w, schedule.Event)], now)
    except (OSError, ValueError) as e:
        say(f"cannot write the audit log: {e}")


class Scheduler:
    def __init__(self) -> None:
        self.reported: list[str] = []  # what is wrong with the schedule, as last logged

    def round(self, now: datetime, stop: threading.Event) -> None:
        """Read the schedule, note what is due, and try one prompt for each project."""
        try:
            state = schedule.load_state()
        except schedule.StateBroken as e:  # not when it cannot be read just now: that fails the round and keeps the file
            say(f"{e.message}; set aside as {schedule.set_state_aside().name}, starting anew")
            state = schedule.State()
        current = self._read()
        news = [*schedule.interrupted(state), *schedule.advance(state, current, now, selected)]
        schedule.save_state(state)  # a time is noted as handled before anything is sent for it
        report(news, now)
        if current is not None:
            targets = {t.uuid: t for t in select([], None)}
            for w in schedule.next_up(state, current):
                if stop.is_set():
                    return
                _deliver(state, w, current.entries[w.entry].text, targets.get(w.project), now)
        state.last_round = schedule.stamp(now)
        schedule.save_state(state)

    def _read(self) -> schedule.Schedule | None:
        try:
            current = schedule.load()
            wrong = [f"{name}: {why}; it does not run" for name, why in current.problems.items()]
        except schedule.ScheduleError as e:
            current, wrong = None, [e.message]
        if wrong != self.reported:
            for line in wrong:
                say(line)
            self.reported = wrong
        return current


def _deliver(state: schedule.State, w: schedule.Waiting, text: str, target: Target | None, now: datetime) -> None:
    """Send one waiting prompt if the agent is ready (ADR 0018 §3), else it goes on waiting. What goes wrong here is this
    project's failure only."""
    recorded = False

    def record() -> None:  # called by `send` once it has seen that the agent can take it
        nonlocal recorded
        state.finish(w, "sending", now)
        schedule.save_state(state)
        recorded = True

    result, detail = "waiting", ""
    before = state.results.get(w.entry, {}).get(w.project, {}).get("detail", "")
    try:
        if target is None or target.manifest is None:
            detail = "manifest missing or unreadable"
        elif target.manifest.standard < STANDARD:
            detail = "needs `cl9 doctor --fix`"
        else:
            # the text is typed with an Enter, which could answer an open question; during a turn the agent queues it
            sending.send(Project(Path(target.path), target.manifest), text, w.msg, holds=("blocked",), record=record)
            result = "sent"
    except sending.Busy:
        detail = "the agent asks the owner something"
    except sending.NotRunning:
        detail = "the agent is not ready"
    except sending.NoTerminal:
        detail = "the agent is not in a screen manager"
    except sending.NotReached as e:
        detail = str(e)
    except sending.AlreadySent:
        result, detail = "uncertain", "a message with this id is there already"
    except sending.Uncertain as e:
        result, detail = "uncertain", str(e)
    except Exception as e:  # noqa: BLE001 - not the end of the round
        result, detail = "uncertain" if recorded else "failed", f"{type(e).__name__}: {e}"
    detail = " ".join(detail.split())[:audit.MAX_DETAIL]
    state.finish(w, result, now, detail)
    if result == "waiting":
        state.waiting.append(w)
    if result != "waiting" or detail != before:  # first, so that it is told also when the state cannot be stored
        report([schedule.Event(result, w.entry, w.project, w.msg, detail)], now)
    schedule.save_state(state)


def _schedule(stop: threading.Event, interval: float) -> None:
    scheduler = Scheduler()
    while not stop.is_set():
        try:
            trim_log()
            scheduler.round(datetime.now(schedule.local_zone()), stop)
        except Exception:  # noqa: BLE001 - logged; the UI and the next round go on
            say(f"round failed:\n{traceback.format_exc()}")
        stop.wait(interval)


class Servers:
    """The web UI, with one server for each configured address."""

    def __init__(self, where: listen.Listen, local: bool = False, pin: str = ""):
        from . import ui  # the UI shows `overview`, so it imports this module
        from .ui.control import Control

        self.where, self.serve, self.hub = where, ui.serve_global, ui.global_hub(local)
        self.control = Control(self.hub, pin)
        self.up: dict[str, ThreadingHTTPServer] = {}
        self.said: dict[str, str] = {}  # address -> why it is not served, as last logged

    def open(self) -> None:
        """Serve each address that is not served yet. One that cannot be is told once and tried again by the next call."""
        for address in self.where.addresses:
            if address in self.up:
                continue
            try:
                if listen.taken(address, self.where.port):
                    raise OSError("the port is taken")
                srv = self.serve(address, self.where.port, self.hub, self.control)
            except OSError as e:
                if self.said.get(address) != str(e):
                    self.said[address] = str(e)
                    say(f"cannot serve on {address}, port {self.where.port}: {e}; prompts are sent all the same, and it is tried again")
                continue
            self.up[address] = srv
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            say(f"cl9 daemon: {listen.url(address, srv.server_address[1])}")

    def close(self) -> None:
        for srv in self.up.values():
            srv.shutdown()
            srv.server_close()


def run(local: bool = False, pin: str = "") -> None:
    """Schedule and serve until interrupted or SIGTERM. An address that cannot be served holds up nothing else. `local`: the
    UI shows this machine's projects only. `pin`: without one the UI offers no actions (ADR 0033)."""
    where = listen.load()
    with locked():
        try:  # it could not tell what it has sent already (ADR 0026 §3)
            schedule.load_state()
        except schedule.StateOld as e:
            raise click.ClickException(e.message) from None
        except schedule.ScheduleError:
            pass  # the rounds say it, and set a broken file aside
        stop = threading.Event()
        scheduler = threading.Thread(target=_schedule, args=(stop, env.daemon_round()), daemon=True)
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
        servers = Servers(where, local, pin)
        try:
            say(f"cl9 daemon: the schedule is {schedule.file()}")
            scheduler.start()
            while True:
                servers.open()
                time.sleep(env.daemon_round())
        except KeyboardInterrupt:
            pass
        finally:
            stop.set()
            if scheduler.is_alive():
                scheduler.join(5)  # let a prompt that is being sent get its outcome
            servers.close()


# ---- what `cl9 cron list` and the UI show ---------------------------------------------------------

def overview(now: datetime) -> dict:
    """The schedule and what became of it. Changes nothing. An unreadable file is in `error`."""
    out: dict = {"daemon": running(), "file": str(schedule.file()), "error": None, "last_round": None, "stale": False, "entries": []}
    try:
        current, state = schedule.load(), schedule.load_state()
        targets = {t.uuid: t for t in select([], None)}
    except (schedule.ScheduleError, index.IndexCorrupt) as e:
        return {**out, "error": e.message}
    out["last_round"], out["stale"] = state.last_round or None, out["daemon"] and schedule.stale(state, now)
    for name, entry in current.entries.items():
        ids, unknown, unreadable = selected(entry.to)
        notes = [f"unknown project: {', '.join(unknown)}" if unknown else "", "" if ids or unknown else "no project matches",
                 f"manifest missing or unreadable: project {', '.join(unreadable)}" if unreadable else ""]
        note = "; ".join(filter(None, notes)) or None
        results = state.results.get(name, {})
        projects = []
        known = lambda u: (targets[u].name.casefold() if u in targets else "", u)
        for pid in sorted({*ids, *results}, key=known):
            r = results.get(pid, {})
            result = r.get("result")
            if result == "sending":  # without a daemon nobody will ever say how it went
                result = "waiting" if out["daemon"] else "uncertain"
            there = targets.get(pid)
            projects.append({"uuid": pid, "short": there.short if there else pid[:4], "name": there.name if there else "?",
                             "selected": pid in ids, "result": result,
                             "time": r.get("time"), "msg": r.get("msg"), "detail": r.get("detail") or None})
        due = schedule.upcoming(entry.cron, now)
        out["entries"].append({"name": name, "cron": entry.cron, "to": entry.to, "next": due.isoformat() if due else None,
                               "note": note, "problem": None, "projects": projects})
    for name, why in current.problems.items():
        out["entries"].append({"name": name, "cron": None, "to": None, "next": None, "note": None, "problem": why, "projects": []})
    return out
