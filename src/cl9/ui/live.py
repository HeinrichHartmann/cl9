"""Live state for `cl9 ui`: what the browser was sent, checked for changes every second, Server-Sent Event fan-out.

The project's parts say what there is (`list`, `get`) and notice cheaply that nothing has changed; here two lists are
compared. The tasks are only asked for while a browser is connected. Nothing is persisted.
"""

from __future__ import annotations

import json
import queue
import threading
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from .. import projects
from ..manifest import Manifest, ManifestError
from ..parts import Page, PartError, Presentation, Task
from ..project import Project

Times = dict[str, str]  # id -> updated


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


class Live:
    def __init__(self, project: Project):
        self.project = project
        self.lock = threading.Lock()
        self.stopped = threading.Event()
        self.clients: list[queue.Queue[str | None]] = []  # None: closed
        self._tasks: dict | None = None  # None: nobody asked yet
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
        """Open (not closed) tasks if already loaded; None rather than run bd just for a count, and when it is unknown."""
        if self._tasks is None or self._tasks["state"] != "ok":
            return None
        return sum(1 for i in self._tasks["issues"] if i["status"] != "closed")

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


Projects = list[tuple[str, Project]]  # with the key in their addresses: the uuid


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
        want = dict(current)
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
        reg = projects.registered()
        for pid, p in current:
            lv = self._live.get(pid)
            out.append({"uuid": pid, "short": projects.short(pid, reg), "name": p.spec.name, "path": str(p.path), "tasks_provider": p.spec.tasks_provider,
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
    return rec.state if rec else "stopped" if p.state.session else None


def index_projects() -> Projects:
    """Live index entries; one with a broken manifest still shows (by folder name), without tasks."""
    out = []
    for e, m in projects.registered():
        path = Path(e.path)
        if path.is_dir():
            m = m or Manifest(name="", type="", tasks_provider="none")
            out.append((e.uuid, Project(path, replace(m, name=m.name or path.name))))
    return sorted(out, key=lambda p: (p[1].spec.name.casefold(), p[0]))
