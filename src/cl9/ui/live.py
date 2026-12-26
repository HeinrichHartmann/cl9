"""Live state for `cl9 ui`: in-memory data, cheap polling, Server-Sent Event fan-out.

What is watched, and what a change re-reads:
- tasks: their signature, while a browser is connected -> the list once (bd or td runs). Tasks without a signature are listed
  again every ASK_AGAIN seconds
- wiki, presentations: the mtimes of their files -> only what changed is parsed again
Nothing is persisted.
"""

from __future__ import annotations

import json
import queue
import threading
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from .. import projects
from ..manifest import Manifest, ManifestError
from ..parts import Rows, Snapshot, TasksError
from ..project import Project

RETRY = 10.0  # seconds until tasks that could not be listed are tried again
ASK_AGAIN = 20.0


def diff(old: Snapshot, new: Snapshot) -> tuple[list[str], list[str]]:
    """(changed or added, removed) keys."""
    changed = sorted(k for k, v in new.items() if old.get(k) != v)
    removed = sorted(k for k in old if k not in new)
    return changed, removed


class Live:
    def __init__(self, project: Project):
        self.project = project
        self.lock = threading.Lock()
        self.stopped = threading.Event()
        self.clients: list[queue.Queue[str | None]] = []  # None: closed
        self._tasks: dict | None = None
        self._signed: bytes | None = None  # signature the tasks were read at; None: the last read failed
        self._retry = 0.0
        self._load_wiki(project.wiki.snapshot())
        self._load_slides(project.presentations.snapshot())

    # -- data ----------------------------------------------------------------------------------
    def tasks(self) -> dict:
        with self.lock:
            return self._tasks or self._load_tasks()

    def comments(self, tid: str) -> Rows:
        return self.project.tasks.comments(tid, lambda: self.tasks()["issues"])

    def _signature(self) -> bytes:
        """Changes when the tasks should be read again."""
        sig = self.project.tasks.signature()
        return str(time.monotonic() // ASK_AGAIN).encode() if sig is None else sig

    def _load_tasks(self) -> dict:
        """List the tasks. On failure keep the last good list and let the watcher try again later."""
        sig = self._signature()  # before reading, so a write in between is seen by the next poll
        try:
            self._tasks = {"state": "ok", "issues": self.project.tasks.list()}
            self._signed, self._retry = sig, 0.0
        except TasksError as e:
            self._tasks = self._tasks or {"state": e.state, "hint": str(e), "issues": []}
            self._signed, self._retry = None, time.monotonic() + RETRY
        return self._tasks

    def _load_wiki(self, snap: Snapshot) -> None:
        self._wiki_snap = snap
        self.wiki = self.project.wiki.list()

    def _load_slides(self, snap: Snapshot) -> None:
        self._slides_snap = snap
        self.decks = {d["deck"]: d for d in self.project.presentations.list()}
        self.slides = [{k: d[k] for k in ("deck", "title", "date")} for d in self.decks.values()]

    # -- polling -------------------------------------------------------------------------------
    def poll(self) -> list[dict]:
        """Check all sources once; re-read what changed; return the events to push."""
        events: list[dict] = []
        # nobody connected: no bd or td; a returning browser gets the change with the next poll
        if self.clients and self._tasks and time.monotonic() >= self._retry and self._signature() != self._signed:
            old = self._tasks
            self._load_tasks()
            if self._signed is not None and (self._tasks != old or self.project.tasks.signature() is not None):
                events.append({"type": "tasks", "data": self._tasks})
        snap = self.project.wiki.snapshot()
        changed, removed = diff(self._wiki_snap, snap)
        if changed or removed:
            self._load_wiki(snap)
            events.append({"type": "wiki", "changed": changed, "removed": removed, "pages": self.wiki})
        snap = self.project.presentations.snapshot()
        changed, removed = diff(self._slides_snap, snap)
        if changed or removed:
            self._load_slides(snap)
            events.append({"type": "slides", "changed": changed, "removed": removed, "decks": self.slides,
                           "data": {d: self.decks[d] for d in changed if d in self.decks}})
        return events

    def publish(self, events: list[dict]) -> None:
        for e in events:
            msg = sse(e)
            for q in list(self.clients):
                q.put(msg)

    def run(self, interval: float = 1.0) -> None:
        while not self.stopped.wait(interval):
            try:
                with self.lock:
                    events = self.poll()
                self.publish(events)
            except Exception:  # noqa: BLE001, S110 - a bad file must not kill the watcher
                pass

    def open_count(self) -> int | None:
        """Open (not closed) tasks if already loaded; None rather than run bd just for a count, or without tasks to count."""
        if self._tasks is None or self._tasks["state"] == "none":
            return None
        return sum(1 for i in self._tasks.get("issues", []) if i.get("status") != "closed")

    def close(self) -> None:
        self.stopped.set()
        for q in list(self.clients):
            q.put(None)

    def subscribe(self) -> queue.Queue[str | None]:
        q: queue.Queue[str | None] = queue.Queue()
        self.clients.append(q)
        if self.stopped.is_set():  # closed just before: reconnect at once
            q.put(None)
        return q

    def unsubscribe(self, q: queue.Queue[str | None]) -> None:
        if q in self.clients:
            self.clients.remove(q)


def sse(event: dict) -> str:
    """One Server-Sent Event frame: `event: <type>` + JSON data."""
    return f"event: {event['type']}\ndata: {json.dumps(event)}\n\n"


Projects = list[tuple[int | str, Project]]  # with their ids


class Hub:
    """All projects one server shows (one for `cl9 ui`, the index for `cl9 global ui`).

    `load` returns the current projects by id; it is asked on every request, so added, moved and removed projects are
    followed. A project's Live (file reads, bd, a watcher thread) is created only when a client first asks for it."""

    def __init__(self, load: Callable[[], Projects]):
        self._load = load
        self._live: dict[str, Live] = {}
        self._lock = threading.Lock()

    def get(self, pid: str) -> Live:
        with self._lock:
            want = self._sync(self._load())[pid]  # KeyError -> 404
            lv = self._live.get(pid)
            if lv is None:
                lv = self._live[pid] = Live(want)
                threading.Thread(target=lv.run, daemon=True).start()
            return lv

    def _sync(self, current: Projects) -> dict[str, Project]:
        """Close opened projects whose index entry is gone, or that now read their tasks elsewhere."""
        want = {str(pid): p for pid, p in current}
        source = lambda p: p and (p.path, p.spec.tasks_provider, p.spec.tasks_project)
        for pid, lv in list(self._live.items()):
            if source(want.get(pid)) != source(lv.project):
                self._live.pop(pid).close()
        return want

    def loaded(self) -> list[str]:
        return list(self._live)

    def listing(self) -> list[dict]:
        out, current = [], self._load()
        with self._lock:
            self._sync(current)
        for pid, p in current:
            lv = self._live.get(str(pid))
            out.append({"id": pid, "name": p.spec.name, "path": str(p.path), "tasks_provider": p.spec.tasks_provider,
                        "tasks_project": p.spec.tasks_project, "open": lv.open_count() if lv else None, "master": master_state(p.path)})
        return out

    def stop(self) -> None:
        for lv in self._live.values():
            lv.close()


def master_state(root: Path) -> str | None:
    """As `cl9 info` shows it, from the manifest as it is now; None without a recorded master."""
    try:
        p = Project.load(root)
    except ManifestError:
        return None
    rec = p.agent.status()
    return rec.state if rec else "stopped" if p.spec.main.session else None


def index_projects() -> Projects:
    """Live index entries; one with a broken manifest still shows (by folder name), without tasks."""
    out = []
    for e, m in projects.registered():
        path = Path(e.path)
        if path.is_dir():
            m = m or Manifest(name="", type="", tasks_provider="none")
            out.append((e.id, Project(path, replace(m, name=m.name or path.name))))
    return out
