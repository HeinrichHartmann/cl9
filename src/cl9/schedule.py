"""The owner's schedule `$CL9_HOME/cron.toml` and what has become of it, `$CL9_HOME/state/cron.json` (ADR 0018).

What is due, waiting and too late follows from the entries, the state and a given `now`. Apart from reading and writing
its two files this module does no I/O, starts no thread and never asks the clock: every rule can be tried at a fixed time.
"""

from __future__ import annotations

import json
import os
import tomllib
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta, tzinfo
from pathlib import Path
from zoneinfo import ZoneInfo

import click
from cronsim import CronSim, CronSimError

from . import env, msgs
from .broadcast import parse_to

LATE = timedelta(hours=3)  # after this a prompt is not sent any more
STALE = timedelta(minutes=2)  # without a round for this long, something is wrong with the daemon
KEYS = ("cron", "to", "text")

# a `to` -> the uuids of the projects it means now, the uuids it names that no project has, and the uuids of projects whose
# manifest cannot be read, so that nobody knows whether it means them
Select = Callable[[str], tuple[list[str], list[str], list[str]]]


class ScheduleError(click.ClickException):
    """A file that cannot be read at all."""


class StateBroken(ScheduleError):
    """The state file can be read, but it is not the state of cl9d."""


class StateOld(ScheduleError):
    """The records name projects by number (before standard 5): nobody can tell what has been sent to whom."""


@dataclass(frozen=True)
class Entry:
    name: str
    cron: str
    to: str
    text: str


@dataclass
class Schedule:
    entries: dict[str, Entry] = field(default_factory=dict)  # those that are right
    problems: dict[str, str] = field(default_factory=dict)  # name -> what is wrong with it


def file() -> Path:
    return env.home() / "cron.toml"


def state_file() -> Path:
    return env.home() / "state" / "cron.json"


def _check(name: str, table: object) -> Entry:
    """ValueError says what is wrong."""
    if not msgs.ID.fullmatch(name) or not isinstance(table, dict):
        raise ValueError("not an entry: a table named with letters, digits, . _ - only")
    if unknown := sorted(set(table) - set(KEYS)):
        raise ValueError(f"unknown key: {', '.join(unknown)}")
    for key in KEYS:
        if not isinstance(table.get(key), str) or not table[key].strip():
            raise ValueError(f"`{key}` must be a text and is required")
    cron = table["cron"]
    if len(cron.split()) != 5:
        raise ValueError(f"cron {cron!r}: five fields are needed")
    try:
        CronSim(cron, datetime(2000, 1, 1, tzinfo=UTC))
    except CronSimError as e:
        raise ValueError(f"cron {cron!r}: {e}") from None
    parse_to(table["to"])
    return Entry(name, cron, table["to"], table["text"].rstrip())


def parse(text: str) -> Schedule:
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise ScheduleError(f"invalid TOML in {file()}: {e}") from None
    out = Schedule()
    for name, table in data.items():
        try:
            out.entries[name] = _check(name, table)
        except ValueError as e:
            out.problems[name] = str(e)
    return out


def load() -> Schedule:
    """A missing file is an empty schedule."""
    try:
        return parse(file().read_text())
    except FileNotFoundError:
        return Schedule()
    except (OSError, UnicodeDecodeError) as e:
        raise ScheduleError(f"cannot read {file()}: {e}") from None


# ---- times --------------------------------------------------------------------------------------

def local_zone() -> tzinfo:
    """The machine's time zone with its clock changes (`datetime.astimezone()` only knows today's offset)."""
    try:
        if name := os.environ.get("TZ", "").removeprefix(":"):
            return ZoneInfo(name)
        with open("/etc/localtime", "rb") as f:
            return ZoneInfo.from_file(f)
    except (OSError, ValueError, KeyError):
        return UTC


def latest(cron: str, now: datetime) -> datetime | None:
    """The latest time of `cron` that is not after `now`, in `now`'s zone."""
    # CronSim's start is exclusive: one second later, counted in UTC so that a clock change does not shift it
    start = (now.astimezone(UTC).replace(microsecond=0) + timedelta(seconds=1)).astimezone(now.tzinfo)
    return next(CronSim(cron, start, reverse=True), None)


def upcoming(cron: str, now: datetime) -> datetime | None:
    return next(CronSim(cron, now), None)


def stamp(t: datetime) -> str:
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def late(due: str, now: datetime) -> bool:
    return now - datetime.fromisoformat(due) > LATE


# ---- state --------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Waiting:
    """One prompt for one project that is not sent yet."""
    entry: str
    project: str  # uuid
    due: str  # UTC, as `stamp` writes it

    @property
    def msg(self) -> str:
        """The same for all projects of one time, so that `broadcast msg show` collects the replies."""
        return f"{self.entry}-{datetime.fromisoformat(self.due):%Y%m%d-%H%M}"


@dataclass(frozen=True)
class Event:
    """What happened to a prompt: a line in the audit log and in the daemon's."""
    event: str  # due | waiting | sent | outdated | dropped | uncertain | failed
    entry: str
    project: str  # uuid
    msg: str
    detail: str = ""

    def __str__(self) -> str:
        return f"{self.entry}: project {self.project[:8]}: {self.event} {self.msg}" + (f" ({self.detail})" if self.detail else "")


@dataclass
class State:
    handled: dict[str, dict[str, str]] = field(default_factory=dict)  # entry -> {cron, at}: the last time dealt with
    waiting: list[Waiting] = field(default_factory=list)
    # entry -> project uuid -> {result, time, msg, detail}; result: sent | sending | waiting | outdated | uncertain | failed
    results: dict[str, dict[str, dict[str, str]]] = field(default_factory=dict)
    last_round: str = ""  # when the daemon last got through one

    def note(self, w: Waiting, result: str, now: datetime, detail: str = "") -> None:
        self.results.setdefault(w.entry, {})[w.project] = {"result": result, "time": stamp(now), "msg": w.msg, "detail": detail}

    def drop(self, entry: str, project: str) -> None:
        self.waiting = [w for w in self.waiting if (w.entry, w.project) != (entry, project)]

    def finish(self, w: Waiting, result: str, now: datetime, detail: str = "") -> None:
        """`w` waits no more. `sending` is noted here before the text goes out, the outcome after it."""
        self.drop(w.entry, w.project)
        self.note(w, result, now, detail)

    def discard(self, w: Waiting) -> Event:
        """`w` is not to be sent after all: it and its `waiting` are gone. What to report."""
        self.drop(w.entry, w.project)
        if self.results.get(w.entry, {}).get(w.project, {}).get("msg") == w.msg:
            del self.results[w.entry][w.project]
        return Event("dropped", w.entry, w.project, w.msg, "the schedule has changed")


def load_state(numbers: bool = False) -> State:
    """Records with project numbers are an error (StateOld), except for the conversion, which asks for them."""
    try:
        data = json.loads(state_file().read_text())
        state = State(data["handled"], [Waiting(**w) for w in data["waiting"]], data["results"], data.get("last_round", ""))
        if not (isinstance(state.handled, dict) and isinstance(state.results, dict) and isinstance(state.last_round, str)):
            raise TypeError("not the state of cl9d")
        for t in [*(h["at"] for h in state.handled.values()), *(w.due for w in state.waiting)]:
            datetime.fromisoformat(t)
        for r in [r for per_project in state.results.values() for r in per_project.values()]:
            _ = r["result"], r["time"], r["msg"]
        _ = [h["cron"] for h in state.handled.values()]
        if not numbers and numbered(state):
            raise StateOld(f"{state_file()} still has project numbers: stop cl9d and run `cl9 global doctor --fix`")
        return state
    except FileNotFoundError:
        return State()
    except OSError as e:  # says nothing about the content
        raise ScheduleError(f"cannot read {state_file()}: {e}") from None
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        raise StateBroken(f"wrong content in {state_file()}: {type(e).__name__}: {e}") from None


def numbered(state: State) -> bool:
    return any(isinstance(w.project, int) for w in state.waiting) or any(
        k.isdecimal() for per_project in state.results.values() for k in per_project)


# `sent` and its like: it went out, or may have, so it is never sent again
OUT = ("sent", "sending", "uncertain")


def _weight(r: dict[str, str]) -> tuple[str, int, str]:
    """Which of two records of one entry and project says more: the later message, then what is known to be done with it."""
    return r["msg"], 2 if r["result"] in OUT else 0 if r["result"] == "waiting" else 1, r["time"]


def convert(state: State, uuids: dict[int, str]) -> list[str]:
    """Replace project numbers in the records by uuids. Records that are converted already stay as they are, so it can be
    repeated. A number that is not in `uuids` means no project: its records are left out, and told. Two numbers can be
    one project (removed, then registered again): their records are merged, and what was dealt with does not wait."""
    said: list[str] = []
    for name, per_project in state.results.items():
        merged: dict[str, dict[str, str]] = {}
        for key, r in per_project.items():
            uuid = uuids.get(int(key)) if key.isdecimal() else key
            if uuid is None:
                said.append(f"unknown project number {key}: left out the record of {r['msg']} ({r['result']}) of [{name}]")
            elif uuid not in merged or _weight(r) > _weight(merged[uuid]):
                merged[uuid] = r
        state.results[name] = merged
    waiting: dict[tuple[str, str], Waiting] = {}
    for w in sorted(state.waiting, key=lambda w: w.due):
        number = w.project if isinstance(w.project, int) else None
        uuid = uuids.get(number) if number is not None else w.project
        if uuid is None:
            said.append(f"unknown project number {number}: the waiting prompt {w.msg} is left out (it is in the backup)")
            continue
        r = state.results.get(w.entry, {}).get(uuid)
        if r is None or r["msg"] < w.msg or r["result"] == "waiting":
            waiting[w.entry, uuid] = Waiting(w.entry, uuid, w.due)
    state.waiting = list(waiting.values())
    return said


def set_state_aside() -> Path:
    """Keep what cannot be read for the owner to look at, out of the way."""
    aside = state_file().with_suffix(".unreadable")
    os.replace(state_file(), aside)
    return aside


def stale(state: State, now: datetime) -> bool:
    """The last round was too long ago for a daemon that works."""
    return bool(state.last_round) and now - datetime.fromisoformat(state.last_round) > STALE


def save_state(state: State) -> None:
    path = state_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(asdict(state), indent=1) + "\n")
    os.replace(tmp, path)


# ---- the rules ----------------------------------------------------------------------------------

def interrupted(state: State) -> list[Event]:
    """What a round finds as `sending` may or may not have arrived: the daemon ended, or could not store the outcome. It is
    not sent again."""
    said = []
    for name, per_project in state.results.items():
        for pid, r in per_project.items():
            if r["result"] == "sending":
                r["result"] = "uncertain"
                said.append(Event("uncertain", name, pid, r["msg"], "not sent again"))
    return said


def advance(state: State, schedule: Schedule | None, now: datetime, select: Select) -> list[Event | str]:
    """Bring the state up to `now`: what is outdated or no longer wanted is dropped, what has become due waits. Returns what
    to report. `schedule` None: the file cannot be read, so nothing becomes due and what waits is kept."""
    said: list[Event | str] = []
    for w in [w for w in state.waiting if late(w.due, now)]:
        why = state.results.get(w.entry, {}).get(w.project, {}).get("detail", "")
        state.finish(w, "outdated", now, why)
        said.append(Event("outdated", w.entry, w.project, w.msg, why))
    if schedule is None:
        return said
    known = {*schedule.entries, *schedule.problems}  # an entry that is wrong for now keeps what it has
    said += [state.discard(w) for w in [*state.waiting] if w.entry not in known]
    state.handled = {k: v for k, v in state.handled.items() if k in known}
    state.results = {k: v for k, v in state.results.items() if k in known}
    for name, entry in schedule.entries.items():
        seen = state.handled.get(name)
        changed = seen is None or seen["cron"] != entry.cron
        ids, unknown, unreadable = select(entry.to)
        # what waits follows the entry as it is now; a `cron` that changed starts over
        said += [state.discard(w) for w in [*state.waiting]
                 if w.entry == name and (changed or w.project not in {*ids, *unreadable})]
        if seen is None or changed:  # new: never for the past
            state.handled[name] = {"cron": entry.cron, "at": stamp(now)}
            continue
        due = latest(entry.cron, now)
        if due is None or due <= datetime.fromisoformat(seen["at"]):  # only later ones: a clock set back repeats nothing
            continue
        state.handled[name] = {"cron": entry.cron, "at": stamp(due)}
        if unknown:
            said.append(f"{name}: unknown project: {', '.join(unknown)}")
        if unreadable:
            said.append(f"{name}: left out, manifest missing or unreadable: project {', '.join(unreadable)}")
        if not ids:
            said.append(f"{name}: no project matches {entry.to!r}")
        for pid in ids:
            w = Waiting(name, pid, stamp(due))
            said += [Event("dropped", name, pid, old.msg, f"replaced by {w.msg}") for old in state.waiting
                     if (old.entry, old.project) == (name, pid)]
            state.drop(name, pid)
            said.append(Event("due", name, pid, w.msg))
            if late(w.due, now):
                state.note(w, "outdated", now)
                said.append(Event("outdated", name, pid, w.msg))
            else:
                state.waiting.append(w)
                state.note(w, "waiting", now)
    return said


def next_up(state: State, schedule: Schedule) -> list[Waiting]:
    """The prompts to try in this round: for each project its oldest one whose entry is right."""
    out: dict[str, Waiting] = {}
    for w in sorted(state.waiting, key=lambda w: (w.due, w.entry)):
        if w.entry in schedule.entries:
            out.setdefault(w.project, w)
    return list(out.values())
