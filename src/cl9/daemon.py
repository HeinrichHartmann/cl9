"""cl9d (ADR 0018): the web UI for all projects and the scheduler, in one foreground process, one per CL9_HOME."""

from __future__ import annotations

import contextlib
import errno
import fcntl
import signal
import sys
import threading
import time
import traceback
from collections.abc import Iterator
from datetime import datetime, timedelta
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import IO

import click

from . import env, index, port, schedule, sending
from .broadcast import Target, parse_to, select
from .manifest import STANDARD
from .project import Project

SETTLE = timedelta(minutes=1)  # an agent that just started counts as idle after this
# The outcomes of `send` after which a prompt waits for another round. The owner has yet to decide about an agent that does
# not run (ADR 0018 §3): it is skipped at once; add `sending.NotRunning` here to have it waited for like a busy one.
KEEPS_WAITING: tuple[type[sending.SendError], ...] = (sending.Busy,)


def lock_file() -> Path:
    return env.home() / "daemon.lock"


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


def selected(to: str) -> tuple[list[int], list[int]]:
    """The projects a `to` means now, and the ids in it that no project has: those do not hold up the others."""
    ids, label = parse_to(to)
    found = [t.id for t in select([], label)]
    return ([i for i in found if i in ids], sorted(set(ids) - set(found))) if ids else (found, [])


# ---- a round ------------------------------------------------------------------------------------

def say(line: str) -> None:
    print(f"{datetime.now():%Y-%m-%d %H:%M:%S} {line}", flush=True)


class Scheduler:
    def __init__(self) -> None:
        self.started = False
        self.reported: list[str] = []  # what is wrong with the schedule, as last logged

    def round(self, now: datetime, stop: threading.Event) -> None:
        """Read the schedule, note what is due, and try one prompt for each project."""
        try:
            state = schedule.load_state()
        except schedule.ScheduleError as e:
            say(f"{e.message}; set aside as {schedule.set_state_aside().name}, starting anew")
            state = schedule.State()
        if not self.started:
            for line in schedule.interrupted(state):
                say(line)
            schedule.save_state(state)
            self.started = True
        current = self._read()
        for line in schedule.advance(state, current, now, selected):
            say(line)
        schedule.save_state(state)  # a time is noted as handled before anything is sent for it
        if current is not None:
            targets = {t.id: t for t in select([], None)}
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


def _starting(project: Project, now: datetime) -> bool:
    rec = project.agent.status()
    if rec is None or rec.state != "started":
        return False
    try:
        return now - datetime.fromisoformat(rec.since) < SETTLE
    except (ValueError, TypeError):  # no time to go by
        return False


def _deliver(state: schedule.State, w: schedule.Waiting, text: str, target: Target | None, now: datetime) -> None:
    """Send one waiting prompt, if the agent can take it. Each outcome is final and one line in the log; what goes wrong
    here is this project's failure only."""
    recorded = False

    def record() -> None:  # called by `send` once it has seen that the agent can take it
        nonlocal recorded
        state.finish(w, "sending", now)
        schedule.save_state(state)
        recorded = True

    result, detail = "failed", ""
    try:
        if target is None:
            detail = "not in the index"
        elif target.manifest is None:
            detail = "manifest missing or unreadable"
        elif target.manifest.standard < STANDARD:
            detail = "needs `cl9 doctor --fix`"
        else:
            project = Project(Path(target.path), target.manifest)
            if _starting(project, now):
                return
            sending.send(project, text, w.msg, record=record)
            result = "sent"
    except KEEPS_WAITING:
        return
    except sending.NotRunning:
        result = "not running"
    except sending.NoTerminal:
        detail = "master not in a screen manager"
    except sending.AlreadySent:
        result, detail = "uncertain", "a message with this id is there already"
    except sending.Uncertain as e:
        result, detail = "uncertain", str(e)
    except sending.NotReached as e:
        detail = str(e)
    except Exception as e:  # noqa: BLE001 - not the end of the round
        result, detail = "uncertain" if recorded else "failed", f"{type(e).__name__}: {e}"
    detail = " ".join(detail.split())
    state.finish(w, result, now, detail)
    schedule.save_state(state)
    say(f"{w.entry}: project {w.project}: {result} {w.msg}" + (f" ({detail})" if detail else ""))


def _schedule(stop: threading.Event, interval: float) -> None:
    scheduler = Scheduler()
    while not stop.is_set():
        try:
            scheduler.round(datetime.now(schedule.local_zone()), stop)
        except Exception:  # noqa: BLE001 - logged; the UI and the next round go on
            say("round failed:")
            traceback.print_exc()
            sys.stderr.flush()
        stop.wait(interval)


def _serve(host: str, at: int) -> ThreadingHTTPServer | None:
    """The UI's server; None while the port is taken."""
    from . import ui  # the UI shows `overview`, so it imports this module

    if port.taken(host, at):
        return None
    try:
        return ui.serve_global(host, at)
    except OSError as e:
        if e.errno == errno.EADDRINUSE:
            return None
        raise click.ClickException(f"cannot serve on {host}:{at}: {e}") from None


def run(host: str, at: int) -> None:
    """Schedule and serve until interrupted or SIGTERM. A taken port holds up only the UI."""
    with locked():
        stop = threading.Event()
        scheduler = threading.Thread(target=_schedule, args=(stop, env.daemon_round()), daemon=True)
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
        srv = None
        try:
            say(f"cl9 daemon: the schedule is {schedule.file()}")
            scheduler.start()
            srv = _serve(host, at)
            if srv is None:
                say(f"port {at} on {host} is taken: prompts are sent all the same, the UI follows once the port is free")
            while srv is None:
                time.sleep(env.daemon_round())
                srv = _serve(host, at)
            shown = "127.0.0.1" if host in ("0.0.0.0", "::") else host
            say(f"cl9 daemon: http://{shown}:{srv.server_address[1]}/")
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            stop.set()
            if scheduler.is_alive():
                scheduler.join(5)  # let a prompt that is being sent get its outcome
            if srv:
                srv.server_close()


# ---- what `cl9 cron list` and the UI show ---------------------------------------------------------

def overview(now: datetime) -> dict:
    """The schedule and what became of it. Changes nothing. An unreadable file is in `error`."""
    out: dict = {"daemon": running(), "file": str(schedule.file()), "error": None, "last_round": None, "stale": False, "entries": []}
    try:
        current, state = schedule.load(), schedule.load_state()
        names = {t.id: t.name for t in select([], None)}
    except (schedule.ScheduleError, index.IndexCorrupt) as e:
        return {**out, "error": e.message}
    out["last_round"], out["stale"] = state.last_round or None, out["daemon"] and schedule.stale(state, now)
    for name, entry in current.entries.items():
        ids, unknown = selected(entry.to)
        notes = [f"unknown project id: {', '.join(map(str, unknown))}" if unknown else "", "" if ids or unknown else "no project matches"]
        note = " ".join(filter(None, notes)) or None
        results = state.results.get(name, {})
        projects = []
        for pid in sorted({*ids, *map(int, results)}):
            r = results.get(str(pid), {})
            result = r.get("result")
            if result == "sending":  # without a daemon nobody will ever say how it went
                result = "waiting" if out["daemon"] else "uncertain"
            projects.append({"id": pid, "name": names.get(pid, "?"), "selected": pid in ids, "result": result,
                             "time": r.get("time"), "msg": r.get("msg"), "detail": r.get("detail") or None})
        due = schedule.upcoming(entry.cron, now)
        out["entries"].append({"name": name, "cron": entry.cron, "to": entry.to, "next": due.isoformat() if due else None,
                               "note": note, "problem": None, "projects": projects})
    for name, why in current.problems.items():
        out["entries"].append({"name": name, "cron": None, "to": None, "next": None, "note": None, "problem": why, "projects": []})
    return out
