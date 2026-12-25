"""Live state for `cl9 ui`: in-memory data, cheap mtime polling, Server-Sent Event fan-out.

Sources of truth and what a change re-reads:
- tasks: `.beads/last-touched` (bd touches it on every write) -> one `bd list` (+ `bd ready`)
- wiki:  mtimes of `wiki/**/*.md` -> only changed pages are re-parsed; index/backlinks rebuilt in memory
- slides: mtimes of `slides/*/slides.md` -> only changed decks are re-read
Nothing is persisted.
"""

from __future__ import annotations

import json
import queue
import threading
from collections.abc import Callable
from pathlib import Path

from cl9 import ui

Snapshot = dict[str, float]


def _mtime(p: Path) -> float:
    try:
        return p.stat().st_mtime
    except OSError:
        return 0.0


def beads_signature(root: Path) -> float:
    """mtime of `.beads/last-touched`; 0 when there is none."""
    return _mtime(root / ".beads" / "last-touched")


def wiki_snapshot(root: Path) -> Snapshot:
    wdir = root / "wiki"
    return {rel: _mtime(wdir / rel) for rel in ui._wiki_files(wdir)} if wdir.is_dir() else {}


def slides_snapshot(root: Path) -> Snapshot:
    sdir = root / "slides"
    if not sdir.is_dir():
        return {}
    return {d.name: _mtime(d / "slides.md") for d in sdir.iterdir() if (d / "slides.md").is_file() and ui.DECK.match(d.name)}


def diff(old: Snapshot, new: Snapshot) -> tuple[list[str], list[str]]:
    """(changed or added, removed) keys."""
    changed = sorted(k for k, v in new.items() if old.get(k) != v)
    removed = sorted(k for k in old if k not in new)
    return changed, removed


class Live:
    def __init__(self, root: Path, tasks_enabled: bool = True):
        self.root = root
        self.tasks_enabled = tasks_enabled  # False for tasks provider `none`: no bd calls at all
        self.lock = threading.Lock()
        self.clients: list[queue.Queue[str]] = []
        self._tasks: dict | None = None
        self._beads = beads_signature(root)
        self._wiki_snap: Snapshot = {}
        self._wiki_parsed: dict[str, tuple[float, tuple[dict, str, str]]] = {}
        self.wiki: list[dict] = []
        self._slides_snap: Snapshot = {}
        self.decks: dict[str, dict] = {}
        self.slides: list[dict] = []
        self._load_wiki(wiki_snapshot(root))
        self._load_slides(slides_snapshot(root))

    # -- data ----------------------------------------------------------------------------------
    def tasks(self) -> dict:
        if not self.tasks_enabled:
            return {"state": "none", "hint": "This project has no task provider.", "issues": []}
        if self._tasks is None or self._tasks["state"] != "ok":  # a failed bd call is retried, not remembered
            self._tasks = ui.tasks(self.root)
        return self._tasks

    def _parse_cached(self, wdir: Path, rel: str) -> tuple[dict, str, str]:
        m = self._wiki_snap.get(rel, 0.0)
        hit = self._wiki_parsed.get(rel)
        if hit and hit[0] == m:
            return hit[1]
        parsed = ui._parse(wdir, rel)
        self._wiki_parsed[rel] = (m, parsed)
        return parsed

    def _load_wiki(self, snap: Snapshot) -> None:
        self._wiki_snap = snap
        self._wiki_parsed = {k: v for k, v in self._wiki_parsed.items() if k in snap}
        self.wiki = ui.wiki_all(self.root, self._parse_cached)

    def _load_slides(self, snap: Snapshot, changed: list[str] | None = None) -> None:
        for deck in snap if changed is None else changed:
            try:
                self.decks[deck] = ui.slide_deck(self.root, deck)
            except KeyError:
                self.decks.pop(deck, None)
        for deck in [d for d in self.decks if d not in snap]:
            del self.decks[deck]
        self._slides_snap = snap
        self.slides = ui.slides_list(self.root)

    # -- polling -------------------------------------------------------------------------------
    def poll(self) -> list[dict]:
        """Check all sources once; re-read what changed; return the events to push."""
        events: list[dict] = []
        sig = beads_signature(self.root)
        if sig != self._beads and self.tasks_enabled:
            self._beads = sig
            self._tasks = ui.tasks(self.root)
            events.append({"type": "tasks", "data": self._tasks})
        snap = wiki_snapshot(self.root)
        changed, removed = diff(self._wiki_snap, snap)
        if changed or removed:
            self._load_wiki(snap)
            events.append({"type": "wiki", "changed": changed, "removed": removed, "pages": self.wiki})
        snap = slides_snapshot(self.root)
        changed, removed = diff(self._slides_snap, snap)
        if changed or removed:
            self._load_slides(snap, changed)
            events.append({"type": "slides", "changed": changed, "removed": removed, "decks": self.slides,
                           "data": {d: self.decks[d] for d in changed if d in self.decks}})
        return events

    def publish(self, events: list[dict]) -> None:
        for e in events:
            msg = sse(e)
            for q in list(self.clients):
                q.put(msg)

    def run(self, stop: threading.Event, interval: float = 1.0) -> None:
        while not stop.wait(interval):
            try:
                with self.lock:
                    events = self.poll()
                self.publish(events)
            except Exception:  # noqa: BLE001, S110 - a bad file must not kill the watcher
                pass

    def open_count(self) -> int | None:
        """Open (not closed) tasks if already loaded; None rather than run bd just for a count."""
        if self._tasks is None:
            return None
        return sum(1 for i in self._tasks.get("issues", []) if i.get("status") != "closed")

    def subscribe(self) -> queue.Queue[str]:
        q: queue.Queue[str] = queue.Queue()
        self.clients.append(q)
        return q

    def unsubscribe(self, q: queue.Queue[str]) -> None:
        if q in self.clients:
            self.clients.remove(q)


def sse(event: dict) -> str:
    """One Server-Sent Event frame: `event: <type>` + JSON data."""
    return f"event: {event['type']}\ndata: {json.dumps(event)}\n\n"


class Hub:
    """All projects one server shows (one for `cl9 ui`, the index for `cl9 global ui`).

    `load` returns the current projects ({id, name, path, tasks_provider, ...}); it is called for every
    listing, so projects added while the server runs show up. A project's Live (file reads, bd, a watcher
    thread) is created only when a client first asks for it."""

    def __init__(self, load: Callable[[], list[dict]]):
        self._load = load
        self._live: dict[str, Live] = {}
        self._lock = threading.Lock()
        self._stop = threading.Event()

    def get(self, pid: str) -> Live:
        with self._lock:
            if pid not in self._live:
                p = {str(p["id"]): p for p in self._load()}[pid]  # KeyError -> 404
                lv = Live(Path(p["path"]), p.get("tasks_provider", "beads") != "none")
                self._live[pid] = lv
                threading.Thread(target=lv.run, args=(self._stop,), daemon=True).start()
            return self._live[pid]

    def loaded(self) -> list[str]:
        return list(self._live)

    def listing(self) -> list[dict]:
        out = []
        for p in self._load():
            lv = self._live.get(str(p["id"]))
            out.append({**p, "open": lv.open_count() if lv else None})
        return out

    def stop(self) -> None:
        self._stop.set()


def index_projects() -> list[dict]:
    """Live index entries with their manifests and master state; a broken manifest still shows (by folder name)."""
    from cl9 import projects, status

    out = []
    for e, m in projects.registered():
        root = Path(e.path)
        if not root.is_dir():
            continue
        rec = status.master_pid(root, m) if m else None
        out.append({"id": e.id, "name": (m.name if m else "") or root.name, "path": e.path,
                    "tasks_provider": m.tasks_provider if m else "none", 
                    "master": rec.state if rec else "stopped" if m and m.main.session else None})
    return out
