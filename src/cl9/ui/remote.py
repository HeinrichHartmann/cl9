"""A project on another machine, as the web UI shows it (ADR 0025 §8).

`cl9 _watch` runs there while somebody looks (watch.py has the protocol). What it sends is data: only known messages and
fields are taken, each of its type, and a line and an image have a largest size. What the browser asked for goes to it as
JSON on its stdin, never on a command line. Nothing is stored; when the connection breaks, the last content stays."""

from __future__ import annotations

import base64
import binascii
import contextlib
import json
import queue
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .. import registry
from ..parts import PartError
from .live import IMAGES, Elsewhere, Feed, source, sse
from .watch import IMAGE_LIMIT, LINE_LIMIT

IMAGE_LINE = IMAGE_LIMIT // 3 * 4 + 1024  # bytes of the line with the largest image
# how `_watch` writes the beginning of such a line
LONG_IMAGE = re.compile(rb'\{"type": "answer", "id": (?P<id>\d{1,12}), "data": \{"suffix": "(?P<suffix>\.[a-z]{1,5})", "content": "')
ASK_LIMIT = 4096  # characters of a task id, deck or path: no real one is longer
FIRST_PAUSE, LAST_PAUSE = 1.0, 60.0  # seconds before trying again, doubled each time


# ---- what arrives -------------------------------------------------------------------------------

Check = Callable[[object], object]


def _a(kind: type) -> Check:
    def check(v: object) -> object:
        if type(v) is not kind:  # also: a bool is no int
            raise ValueError(f"not a {kind.__name__}")
        return v

    return check


TEXT, NUMBER, FLAG = _a(str), _a(int), _a(bool)


def _many(of: Check) -> Callable[[object], list]:
    return lambda v: [of(x) for x in _a(list)(v)]  # type: ignore[union-attr]


def _record(needs: dict[str, Check], may: dict[str, Check] | None = None) -> Callable[[object], dict]:
    """An object with these fields; those of `may` can be missing or null. Every other field is dropped."""
    def check(v: object) -> dict:
        if not isinstance(v, dict):
            raise ValueError("not an object")  # noqa: TRY004 - all of a wrong answer is one kind of error
        out = {}
        for k, c in needs.items():
            out[k] = c(v.get(k))
        for k, c in (may or {}).items():
            out[k] = None if v.get(k) is None else c(v[k])
        return out

    return check


TASK = _record({"id": TEXT, "title": TEXT, "status": TEXT},
               {"description": TEXT, "priority": NUMBER, "labels": _many(TEXT), "created_at": TEXT, "updated_at": TEXT, "closed_at": TEXT,
                "design": TEXT, "acceptance_criteria": TEXT, "notes": TEXT, "issue_type": TEXT, "assignee": TEXT, "close_reason": TEXT,
                "comment_count": NUMBER, "dependency_count": NUMBER, "comments_unknown": FLAG, "ready": FLAG,
                "dependencies": _many(_record({"depends_on_id": TEXT}))})
TASKS = _record({"state": TEXT, "issues": _many(TASK)}, {"hint": TEXT})
PAGES = _many(_record({"slug": TEXT, "rel": TEXT, "title": TEXT, "type": TEXT, "tags": _many(TEXT), "created": TEXT, "updated": TEXT,
                       "markdown": TEXT, "backlinks": _many(_record({"slug": TEXT, "title": TEXT}))}))
DECKS = _many(_record({"deck": TEXT, "title": TEXT, "date": TEXT}))
DECK = _record({"deck": TEXT, "title": TEXT, "date": TEXT, "slides": _many(TEXT)})
COMMENTS = _many(_record({"id": TEXT, "author": TEXT, "created_at": TEXT, "text": TEXT}))
NAMES = _many(TEXT)


def event(msg: dict) -> dict | None:
    """A change, as the browser gets it; None for a message this cl9 does not know. ValueError."""
    match msg.get("type"):
        case "tasks":
            return {"type": "tasks", "data": TASKS(msg.get("data"))}
        case "wiki":
            return {"type": "wiki", "changed": NAMES(msg.get("changed")), "removed": NAMES(msg.get("removed")), "pages": PAGES(msg.get("pages"))}
        case "slides":
            data = _a(dict)(msg.get("data"))
            assert isinstance(data, dict)
            return {"type": "slides", "changed": NAMES(msg.get("changed")), "removed": NAMES(msg.get("removed")),
                    "decks": DECKS(msg.get("decks")), "data": {k: DECK(v) for k, v in data.items()}}
    return None


def image(data: object) -> tuple[str, bytes]:
    found = _record({"suffix": TEXT, "content": TEXT})(data)
    if found["suffix"] not in IMAGES:
        raise ValueError("not an image")
    content = base64.b64decode(found["content"], validate=True)
    if len(content) > IMAGE_LIMIT:
        raise ValueError("an image too large")
    return found["suffix"], content


# ---- the project --------------------------------------------------------------------------------

@dataclass
class _Asked:
    for_image: bool = False  # only then may the answer be a long line
    done: threading.Event = field(default_factory=threading.Event)
    answer: dict | None = None  # None at the end of the session
    image: tuple[str, bytes] | None = None  # in place of `answer`, when it came as a long line


class RemoteLive(Feed):
    """One `cl9 _watch` at a time: started when a browser asks, ended `idle` seconds after the last one left, and started
    again with growing pauses when it breaks off while somebody looks."""
    idle = 180.0  # seconds it goes on after the last browser left
    ping = 30.0  # seconds between two signs of life sent there
    first = 120.0  # seconds until everything must have arrived
    wait = 30.0  # seconds a request waits for the machine to be reached
    transfer = 90.0  # seconds it waits for an answer, an image among them

    def __init__(self, uuid: str, project: Elsewhere):
        super().__init__()
        self.uuid, self.at = uuid, project.at
        self.source = source(project)
        self._changed = threading.Condition()  # guards what follows
        self._session: registry.Session | None = None
        self._got: dict[str, list[dict]] = {}  # "wiki", "slides": the last content; tasks are `_tasks`
        self._fresh: set[str] = set()  # what this session has sent
        self._problem = ""  # why it is not up to date, when something went wrong
        self._asked: dict[int, _Asked] = {}
        self._number = 0
        self._used = time.monotonic()
        self._over = threading.Event()  # `run` has returned
        self._wake = threading.Event()

    # -- what the handler asks -----------------------------------------------------------------
    def tasks(self) -> dict:
        self._await(lambda: self._tasks is not None)
        assert self._tasks is not None
        return self._tasks

    @property
    def wiki(self) -> list[dict]:  # pyright: ignore[reportIncompatibleVariableOverride] - a read may have to wait
        self._await(lambda: "wiki" in self._got)
        return self._got["wiki"]

    @property
    def slides(self) -> list[dict]:  # pyright: ignore[reportIncompatibleVariableOverride]
        self._await(lambda: "slides" in self._got)
        return self._got["slides"]

    def comments(self, tid: str) -> list[dict]:
        return self._ask(COMMENTS, ask="comments", task=tid)

    def deck(self, id: str) -> dict:
        return self._ask(DECK, ask="deck", deck=id)

    def file(self, deck: str | None, rel: str, limit: int = -1) -> tuple[str, bytes] | None:
        if not rel.lower().endswith(tuple(IMAGES)):
            return None
        return self._ask(image, ask="file", deck=deck, path=rel)

    def subscribe(self) -> queue.Queue[str | None]:
        q = super().subscribe()
        self._demand()
        self._put(q, sse(self._state()))
        return q

    def unsubscribe(self, q: queue.Queue[str | None]) -> None:
        self._used = time.monotonic()
        super().unsubscribe(q)

    def _demand(self) -> None:
        self._used = time.monotonic()
        self._wake.set()

    def _looked_at(self) -> bool:
        return bool(self.clients) or time.monotonic() - self._used < self.idle

    @property
    def _current(self) -> bool:
        return len(self._fresh) == 3

    def _await(self, ready: Callable[[], bool]) -> None:
        """Until there is something to answer with. PartError once the machine has failed, or after `wait` seconds."""
        self._demand()
        with self._changed:
            self._changed.wait_for(lambda: ready() or bool(self._problem) or self.stopped.is_set(), self.wait)
            if not ready():
                raise PartError(f"{self.at.label}: {self._problem or 'no answer'}")

    def _ask(self, check: Callable, **what: str | None) -> Any:
        """One request over the running session. KeyError when there is no such thing there, PartError when nobody answers."""
        if any(v is not None and len(v) > ASK_LIMIT for v in what.values()):
            raise KeyError("too long")
        self._await(lambda: self._current)
        asked = _Asked(what["ask"] == "file")
        with self._changed:
            session = self._session
            self._number += 1
            number = self._number
            self._asked[number] = asked
        try:
            if session is not None:
                session.send(_line({"id": number, **what}))
                asked.done.wait(self.transfer)
        finally:
            with self._changed:
                self._asked.pop(number, None)
        if asked.image is not None:
            return asked.image
        a = asked.answer
        if a is None:
            raise PartError(f"{self.at.label}: {self._problem or 'no answer'}")
        if a.get("missing") is True:
            raise KeyError(what)
        if isinstance(error := a.get("error"), str):
            raise PartError(f"{self.at.label}: {registry.clean(error[:500])}")
        try:
            return check(a.get("data"))
        except (ValueError, binascii.Error):
            raise PartError(f"{self.at.label}: wrong answer") from None

    def _state(self) -> dict:
        return {"type": "state", "current": self._current, "problem": self._problem, "machine": self.at.label,
                "seen": registry.seen().get(self.uuid, ("", ""))[0] or None}

    # -- the session ---------------------------------------------------------------------------
    def run(self) -> None:
        pause = FIRST_PAUSE
        try:
            while not self.stopped.is_set():
                self._wake.clear()
                if not self._looked_at():
                    pause = FIRST_PAUSE
                    self._wake.wait(1)
                    continue
                began = time.monotonic()
                if not self._watch():
                    continue  # ended from here
                if time.monotonic() - began > LAST_PAUSE:
                    pause = FIRST_PAUSE  # it had worked
                self.stopped.wait(pause)
                pause = min(pause * 2, LAST_PAUSE)
        finally:
            self._over.set()

    def _watch(self) -> bool:
        """One session from start to end. Whether it failed."""
        try:
            session = registry.watch(self.at, self.uuid)
        except registry.SshError:
            self._ended("not reached")
            return True
        with self._changed:
            self._session = session
        ours, over, wrong = threading.Event(), threading.Event(), ""
        keeper = threading.Thread(target=self._keep, args=(session, ours, over), daemon=True)
        keeper.start()
        try:
            while raw := session.line(LINE_LIMIT + 1):
                if len(raw) > LINE_LIMIT:
                    self._take_image(raw, session)
                else:
                    self._take(raw)
        except (ValueError, RecursionError, binascii.Error):
            wrong = "wrong answer"
            session.kill()
        except Exception:  # noqa: BLE001 - the next session starts clean
            wrong = "failed here"
            session.kill()
        over.set()
        if wrong or ours.is_set():
            with contextlib.suppress(registry.SshError):
                session.result()
        else:
            wrong = registry.why_ended(session)
        keeper.join()  # only now: with the session dead it cannot hang on it
        self._ended("" if ours.is_set() else wrong)
        return not ours.is_set()

    def _keep(self, session: registry.Session, ours: threading.Event, over: threading.Event) -> None:
        """Beside the reading: signs of life, and the end when nobody looks."""
        began = pinged = noted = time.monotonic()
        while not over.wait(0.2):
            now = time.monotonic()
            if self.stopped.is_set() or not self._looked_at():
                ours.set()
                session.close()
                if not over.wait(5):
                    session.kill()
                return
            if not self._current and now - began > self.first:
                return session.kill()
            if now - pinged >= self.ping:
                pinged = now
                session.send(_line({"ask": "ping"}))
            if self._current and now - noted >= 60:
                noted = now
                self._saw()

    def _take(self, raw: bytes) -> None:
        """One line from there. ValueError when it is not one of ours."""
        msg = json.loads(raw)
        if not isinstance(msg, dict):
            raise ValueError("not a message")  # noqa: TRY004
        if msg.get("type") == "answer":
            with self._changed:
                if asked := self._asked.get(NUMBER(msg.get("id"))):  # type: ignore[arg-type]
                    asked.answer = msg
                    asked.done.set()
            return
        if (e := event(msg)) is None:
            return
        with self._changed:
            was = self._current
            if e["type"] == "tasks":
                self._tasks = e["data"]
            else:
                self._got[e["type"]] = e["pages" if e["type"] == "wiki" else "decks"]
            self._fresh.add(e["type"])
            if self._current:
                self._problem = ""
            self._changed.notify_all()
        self.publish([e])
        if self._current and not was:
            self._saw()
            self.publish([self._state()])

    def _take_image(self, start: bytes, session: registry.Session) -> None:
        """A line longer than any but an image's: the answer to a request for one that waits. It is not parsed as JSON, which
        would take many times its size for whatever else it holds. ValueError."""
        head = LONG_IMAGE.match(start)
        with self._changed:
            asked = head and self._asked.get(int(head["id"]))
        if not head or not asked or not asked.for_image or asked.done.is_set():
            raise ValueError("a line too long")
        line = start if start.endswith(b"\n") else start + session.line(IMAGE_LINE - len(start))
        if not line.endswith(b'"}}\n'):
            raise ValueError("a line too long")
        suffix, content = head["suffix"].decode(), base64.b64decode(line[head.end():-4], validate=True)
        if suffix not in IMAGES or len(content) > IMAGE_LIMIT:
            raise ValueError("not an image")
        asked.image = suffix, content
        asked.done.set()

    def _saw(self) -> None:
        """Note the contact, under the name the registry has: this does not ask for one."""
        if name := registry.seen().get(self.uuid, ("", ""))[1]:
            registry.saw({self.uuid: name})

    def _ended(self, problem: str) -> None:
        with self._changed:
            if self._current:
                self._saw()
            self._session, self._problem = None, problem
            self._fresh.clear()
            for asked in self._asked.values():
                asked.done.set()
            self._changed.notify_all()
        self.publish([self._state()])

    def close(self) -> None:
        super().close()
        self._wake.set()
        with self._changed:
            self._changed.notify_all()

    def join(self) -> None:
        if not self._over.wait(8) and (session := self._session):
            session.kill()


def _line(msg: dict) -> bytes:
    return json.dumps(msg).encode() + b"\n"
