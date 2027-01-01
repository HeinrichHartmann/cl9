"""Live state for `cl9 ui`: what the browser was sent, checked for changes every second, Server-Sent Event fan-out.

The project's parts say what there is (`list`, `get`) and notice cheaply that nothing has changed; here two lists are
compared. The tasks are only asked for while a browser is connected. Nothing is persisted.

A `Feed` is what the HTTP handler sees of one project: `Live` reads its folder here, `remote.RemoteLive` holds what the cl9 on
its machine sends (ADR 0025 §8).
"""

from __future__ import annotations

import contextlib
import json
import queue
import threading
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from .. import index, projects, registry
from ..location import Location
from ..manifest import Manifest, ManifestError
from ..migration import in_migration
from ..parts import Page, PartError, Presentation, Task
from ..project import Project

Times = dict[str, str]  # id -> updated
IMAGES = {".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
          ".webp": "image/webp"}  # all a project may serve
QUEUED = 16  # events a browser may be behind; one further behind is dropped, and fetches all again when it is back
LOOK_EVERY = 15.0  # seconds: how often the other machines are asked, at most


def diff(old: Times, new: Times) -> tuple[list[str], list[str]]:
    """(changed or added, removed) ids."""
    return sorted(k for k, v in new.items() if old.get(k) != v), sorted(k for k in old if k not in new)


# ---- as the browser gets them -------------------------------------------------------------------

def task_json(t: Task) -> dict:
    return {"id": t.id, "title": t.title, "description": t.description, "status": t.status, "priority": t.priority, "labels": t.labels,
            "created_at": t.created or None, "updated_at": t.updated or None, "closed_at": t.closed or None, **t.more}


def page_json(p: Page, titles: dict[str, str]) -> dict:
    return {"slug": p.id, "rel": f"{p.id}.md", "title": p.title, "type": p.type, "tags": p.tags, "created": p.created, "updated": p.dated,
            "markdown": p.markdown, "backlinks": [{"slug": b, "title": titles[b]} for b in p.backlinks]}


def deck_json(d: Presentation) -> dict:
    return {"deck": d.id, "title": d.title, "date": d.date, "slides": d.slides}


def _end(q: queue.Queue[str | None]) -> None:
    """Tell a browser's thread to end, also when its queue is full."""
    with contextlib.suppress(queue.Empty):
        while True:
            q.get_nowait()
    with contextlib.suppress(queue.Full):
        q.put_nowait(None)


def file_in(base: Path, rel: str, types: dict[str, str]) -> Path | None:
    """A file really inside base (no `..` or symlink out of it) with a suffix of `types`; `rel` is whatever a browser says."""
    try:
        p = (base / rel).resolve()
        return p if p.is_relative_to(base) and p.is_file() and p.suffix.lower() in types else None
    except (OSError, ValueError):  # a name too long, or with a NUL
        return None


class Feed:
    """One project, as its browsers get it: `tasks()`, `comments(id)`, `wiki`, `slides`, `deck(id)`, `file(deck, path)` and the events."""
    source: tuple = ()  # where it reads; another one needs a new feed
    wiki: list[dict]
    slides: list[dict]

    def tasks(self) -> dict:
        raise NotImplementedError

    def comments(self, tid: str) -> list[dict]:
        raise NotImplementedError

    def deck(self, id: str) -> dict:
        raise NotImplementedError

    def file(self, deck: str | None, rel: str, limit: int = -1) -> tuple[str, bytes] | None:
        """An image in the deck's folder, or without a deck in wiki/: its suffix and at most `limit` bytes of it."""
        raise NotImplementedError

    def run(self) -> None:
        """Keep it current until `close`; its thread."""
        raise NotImplementedError

    def __init__(self) -> None:
        self.stopped = threading.Event()
        self.clients: list[queue.Queue[str | None]] = []  # None: closed
        self._tasks: dict | None = None  # None: nobody asked yet

    def publish(self, events: list[dict]) -> None:
        for e in events:
            msg = sse(e)
            for q in list(self.clients):
                self._put(q, msg)

    def _put(self, q: queue.Queue[str | None], msg: str) -> None:
        try:
            q.put_nowait(msg)
        except queue.Full:  # it does not read: what waits for it must not pile up
            self.unsubscribe(q)
            _end(q)

    def open_count(self) -> int | None:
        """Open (not closed) tasks if already loaded; None rather than run bd just for a count, and when it is unknown."""
        if self._tasks is None or self._tasks["state"] != "ok":
            return None
        return sum(1 for i in self._tasks["issues"] if i["status"] != "closed")

    def close(self) -> None:
        self.stopped.set()
        for q in list(self.clients):
            _end(q)

    def join(self) -> None:
        """Wait until nothing of it runs any more, after `close`."""

    def subscribe(self) -> queue.Queue[str | None]:
        q: queue.Queue[str | None] = queue.Queue(QUEUED)
        self.clients.append(q)
        if self.stopped.is_set():  # closed just before: reconnect at once
            _end(q)
        return q

    def unsubscribe(self, q: queue.Queue[str | None]) -> None:
        with contextlib.suppress(ValueError):  # gone already
            self.clients.remove(q)


class Live(Feed):
    def __init__(self, project: Project):
        super().__init__()
        self.project = project
        self.source = source(project)
        self.lock = threading.Lock()
        self._pages: Times = {}
        self._decks: Times = {}
        self.wiki: list[dict] = []
        self.slides: list[dict] = []
        self._load_wiki()
        self._load_slides()

    # -- data ----------------------------------------------------------------------------------
    def tasks(self) -> dict:
        with self.lock:
            return self._tasks or self._load_tasks()

    def comments(self, tid: str) -> list[dict]:
        return [{"id": c.id, "author": c.author, "created_at": c.created, "text": c.text} for c in self.project.tasks.comments(tid)]

    def deck(self, id: str) -> dict:
        return deck_json(self.project.presentations.get(id))

    def file(self, deck: str | None, rel: str, limit: int = -1) -> tuple[str, bytes] | None:
        base = self.project.presentations.get(deck).folder if deck is not None else self.project.path.resolve() / "wiki"
        if (p := file_in(base, rel, IMAGES)) is None:
            return None
        with p.open("rb") as f:
            return p.suffix.lower(), f.read(limit)

    def _load_tasks(self) -> dict:
        """When they cannot be listed the last good list stays."""
        tasks = self.project.tasks
        try:
            self._tasks = {"state": "ok", "issues": [task_json(tasks.get(t.id)) for t in tasks.list()]}
        except PartError as e:
            self._tasks = self._tasks or {"state": "no-db", "hint": str(e), "issues": []}
        return self._tasks

    def _load_wiki(self) -> tuple[list[str], list[str]]:
        rows = self.project.wiki.list()
        old, self._pages = self._pages, {p.id: p.updated for p in rows}
        changed, removed = diff(old, self._pages)
        if changed or removed:
            titles = {p.id: p.title for p in rows}
            self.wiki = [page_json(self.project.wiki.get(p.id), titles) for p in rows]
        return changed, removed

    def _load_slides(self) -> tuple[list[str], list[str]]:
        rows = self.project.presentations.list()
        old, self._decks = self._decks, {d.id: d.updated for d in rows}
        self.slides = [{"deck": d.id, "title": d.title, "date": d.date} for d in rows]
        return diff(old, self._decks)

    # -- polling -------------------------------------------------------------------------------
    def poll(self) -> list[dict]:
        """Check everything once; return the events to push."""
        events: list[dict] = []
        # nobody connected: no bd or td; a returning browser gets the change with the next poll
        if self.clients and (old := self._tasks) and self._load_tasks() != old:
            events.append({"type": "tasks", "data": self._tasks})
        changed, removed = self._load_wiki()
        if changed or removed:
            rel = lambda ids: [f"{i}.md" for i in ids]
            events.append({"type": "wiki", "changed": rel(changed), "removed": rel(removed), "pages": self.wiki})
        changed, removed = self._load_slides()
        if changed or removed:
            events.append({"type": "slides", "changed": changed, "removed": removed, "decks": self.slides,
                           "data": {d: self.deck(d) for d in changed}})
        return events

    def run(self, interval: float = 1.0) -> None:
        while not self.stopped.wait(interval):
            try:
                with self.lock:
                    events = self.poll()
                self.publish(events)
            except Exception:  # noqa: BLE001, S110 - a bad file must not kill the watcher
                pass


def sse(event: dict) -> str:
    """One Server-Sent Event frame: `event: <type>` + JSON data."""
    return f"event: {event['type']}\ndata: {json.dumps(event)}\n\n"


@dataclass(frozen=True)
class Elsewhere:
    """A project of the registry on another machine: nothing of it is here."""
    name: str  # as last seen
    at: Location  # with its path


Projects = list[tuple[str, Project | Elsewhere]]  # with the key in their addresses: the uuid


def source(p: Project | Elsewhere | None) -> tuple:
    """What a feed reads from: when it changes, the feed is made anew."""
    if isinstance(p, Elsewhere):
        return (p.at,)
    return (p.path, p.spec.tasks_provider, p.state.tasks_project) if p else ()


class Hub:
    """All projects one server shows (one for `cl9 ui`, the registry for `cl9 global ui`).

    `load` returns the current projects by id; it is asked on every request, so added, moved and removed projects are
    followed. A project's feed (file reads, bd or ssh, a thread) is created only when a client first asks for it. The other
    machines are asked in the background: no request waits for one because of the list."""

    def __init__(self, load: Callable[[], Projects]):
        self._load = load
        self._live: dict[str, Feed] = {}
        self._lock = threading.Lock()
        self._there: dict[str, dict] = {}  # uuid -> what its machine said last, as `registry.view` gives it
        self._asked: dict[Location, float] = {}  # machine -> when it was asked last
        self._asking: set[Location] = set()
        self._askers: list[threading.Thread] = []
        self._stopping = False

    def get(self, pid: str) -> Feed:
        with self._lock:
            want = self._sync(self._load())[pid]  # KeyError -> 404
            lv = self._live.get(pid)
            if lv is None:
                if isinstance(want, Elsewhere):
                    from .remote import RemoteLive  # it builds on this module

                    lv = RemoteLive(pid, want)
                else:
                    lv = Live(want)
                self._live[pid] = lv
                threading.Thread(target=lv.run, daemon=True).start()
            return lv

    def _sync(self, current: Projects) -> dict[str, Project | Elsewhere]:
        """Close opened projects whose entry is gone, or that now read from elsewhere. One uuid in several places, of which
        one is on another machine, names none of them (ADR 0025 §3)."""
        want = dict(current)
        for pid in _twice(current):
            del want[pid]
        for pid, lv in list(self._live.items()):
            if source(want.get(pid)) != lv.source:
                self._live.pop(pid).close()
        return want

    def find(self, pid: str) -> Project | Elsewhere:
        """The project as it is listed now, without opening it. KeyError for one that is not."""
        with self._lock:
            return self._sync(self._load())[pid]

    def publish(self, event: dict) -> None:
        """To every open event stream, whichever project it is about."""
        with self._lock:
            feeds = list(self._live.values())
        for lv in feeds:
            lv.publish([event])

    def loaded(self) -> list[str]:
        return list(self._live)

    def listing(self) -> list[dict]:
        out, current = [], self._load()
        with self._lock:
            self._sync(current)
            self._look({p.at.machine for _, p in current if isinstance(p, Elsewhere)})
        twice, seen = _twice(current), registry.seen()
        handles = [(pid, p.name if isinstance(p, Elsewhere) else p.spec.name) for pid, p in current]
        for pid, p in current:
            lv = self._live.get(pid)
            row = {"uuid": pid, "short": projects.shorten(pid, handles), "open": lv.open_count() if lv else None,
                   "machine": "", "problem": "", "seen": None}
            if isinstance(p, Elsewhere):
                said = self._there.get(pid, {})
                if (said.get("machine"), said.get("path")) != (p.at.label, p.at.path):
                    said = {}  # about another place
                ok = bool(said) and not said["problem"]
                row |= {"name": said["project"] if ok else p.name, "path": p.at.path, "tasks_provider": "", "tasks_project": "",
                        "master": said.get("agent"), "machine": p.at.label, "problem": said.get("problem", ""),
                        "seen": seen.get(pid) or None}
            else:
                row |= {"name": p.spec.name, "path": str(p.path), "tasks_provider": p.spec.tasks_provider,
                        "tasks_project": p.state.tasks_project, "master": master_state(p.path)}
            said = self._there.get(pid, {}) if isinstance(p, Elsewhere) else {}
            if line := said.get("migration") if said else in_migration(Path(row["path"])):
                row["problem"] = line  # the selector shows it
            if pid in twice:
                row |= {"problem": "its uuid is in several places", "open": None}
            out.append(row)
        return out

    def _look(self, machines: set[Location]) -> None:
        """Ask those not asked lately, each on its own: one that does not answer holds up no other. Under the lock."""
        now = time.monotonic()
        if self._stopping:
            return
        self._askers = [t for t in self._askers if t.is_alive()]
        for m in machines - self._asking:
            if now - self._asked.get(m, -LOOK_EVERY) >= LOOK_EVERY:
                self._asked[m] = now
                self._asking.add(m)
                self._askers.append(threading.Thread(target=self._ask, args=(m,), daemon=True))
                self._askers[-1].start()

    def _ask(self, machine: Location) -> None:
        try:
            rows, _ = registry.view(machine)
            self._there.update({r["uuid"]: r for r in rows})
        finally:
            self._asking.discard(machine)

    def stop(self) -> None:
        """End every feed, and wait for what they run."""
        with self._lock:
            self._stopping = True
            feeds, askers = list(self._live.values()), list(self._askers)
            self._live.clear()
        for lv in feeds:
            lv.close()
        for lv in feeds:
            lv.join()
        for t in askers:
            t.join()


def _twice(current: Projects) -> set[str]:
    count = Counter(pid for pid, _ in current)
    there = {pid for pid, p in current if isinstance(p, Elsewhere)}
    return {pid for pid, _ in current if count[pid] > 1 and pid in there}


def master_state(root: Path) -> str | None:
    """As `cl9 info` shows it, from the manifest as it is now; None without a recorded master."""
    try:
        p = Project.load(root)
    except ManifestError:
        return None
    rec = p.agent.status()
    return rec.state if rec else "stopped" if p.state.session else None


def index_projects(local: bool = False) -> Projects:
    """The entries of the registry, with `local` those of this machine. A local one with a broken manifest still shows (by
    folder name), without tasks; one whose folder is gone does not."""
    out: Projects = []
    for e, m in projects.registered():
        path = Path(e.path)
        if path.is_dir():
            m = m or Manifest(name="", type="", tasks_provider="none")
            out.append((e.uuid, Project(path, replace(m, name=m.name or path.name))))
    if not local:
        idx = index.load()
        for r in idx.remote:
            if not idx.stopped(r) and (at := registry.located(r)):
                out.append((r.uuid, Elsewhere(r.name or at.path.rsplit("/", 1)[-1], at)))
    return sorted(out, key=lambda p: ((p[1].name if isinstance(p[1], Elsewhere) else p[1].spec.name).casefold(), p[0]))
