"""Live state for `cl9 ui`: in-memory data, cheap mtime polling, Server-Sent Event fan-out.

Sources of truth and what a change re-reads:
- tasks: content of the Dolt manifest under `.beads/embeddeddolt/` (changes on every bd write, never on a
  read; `last-touched` does neither) -> one `bd list` (+ `bd ready`)
- wiki:  mtimes of `wiki/**/*.md` -> only changed pages are re-parsed; index/backlinks rebuilt in memory
- slides: mtimes of `slides/*/slides.md` -> only changed decks are re-read
Nothing is persisted.
"""

from __future__ import annotations

import contextlib
import json
import queue
import threading
import time
from collections.abc import Callable
from pathlib import Path

from cl9 import projects, status, ui
from cl9.manifest import Manifest, ManifestError

Snapshot = dict[str, float]
BD_RETRY = 10.0  # seconds until a failed bd call is tried again


def _mtime(p: Path) -> float:
    try:
        return p.stat().st_mtime
    except OSError:
        return 0.0


def beads_signature(root: Path) -> bytes:
    """The state of the task database: its root hash. Empty when there is none."""
    out = b""
    for p in sorted((root / ".beads" / "embeddeddolt").glob("*/.dolt/noms/manifest")):
        with contextlib.suppress(OSError):  # replaced this moment: seen on the next poll
            out += p.read_bytes()
    return out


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
        self.stopped = threading.Event()
        self.clients: list[queue.Queue[str | None]] = []  # None: closed
        self._tasks: dict | None = None
        self._beads: bytes | None = None  # signature the tasks were read at; None: the last read failed
        self._retry = 0.0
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
        with self.lock:
            return self._tasks or self._load_tasks()

    def _load_tasks(self) -> dict:
        """Run bd. On failure keep the last good list and let the watcher try again later."""
        sig = beads_signature(self.root)  # before reading, so a write in between is seen by the next poll
        t = ui.tasks(self.root)
        ok = t["state"] == "ok"
        self._beads, self._retry = (sig, 0.0) if ok else (None, time.monotonic() + BD_RETRY)
        if ok or self._tasks is None:
            self._tasks = t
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
        self.slides = [{k: d[k] for k in ("deck", "title", "date")} for _, d in sorted(self.decks.items(), reverse=True)]

    # -- polling -------------------------------------------------------------------------------
    def poll(self) -> list[dict]:
        """Check all sources once; re-read what changed; return the events to push."""
        events: list[dict] = []
        if self._tasks and time.monotonic() >= self._retry and beads_signature(self.root) != self._beads:
            self._load_tasks()
            if self._beads is not None:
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

    def run(self, interval: float = 1.0) -> None:
        while not self.stopped.wait(interval):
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

    def close(self) -> None:
        self.stopped.set()
        for q in list(self.clients):
            q.put(None)

    def subscribe(self) -> queue.Queue[str | None]:
        q: queue.Queue[str | None] = queue.Queue()
        self.clients.append(q)
        return q

    def unsubscribe(self, q: queue.Queue[str | None]) -> None:
        if q in self.clients:
            self.clients.remove(q)


def sse(event: dict) -> str:
    """One Server-Sent Event frame: `event: <type>` + JSON data."""
    return f"event: {event['type']}\ndata: {json.dumps(event)}\n\n"


class Hub:
    """All projects one server shows (one for `cl9 ui`, the index for `cl9 global ui`).

    `load` returns the current projects ({id, name, path, tasks_provider}); it is asked on every request, so
    added, moved and removed projects are followed. A project's Live (file reads, bd, a watcher thread) is
    created only when a client first asks for it."""

    def __init__(self, load: Callable[[], list[dict]]):
        self._load = load
        self._live: dict[str, Live] = {}
        self._lock = threading.Lock()

    def get(self, pid: str) -> Live:
        with self._lock:
            p = next((p for p in self._load() if str(p["id"]) == pid), None)
            root, tasks = (Path(p["path"]), p["tasks_provider"] != "none") if p else (None, False)
            lv = self._live.get(pid)
            if lv and (lv.root, lv.tasks_enabled) != (root, tasks):
                self._live.pop(pid).close()
                lv = None
            if root is None:
                raise KeyError(pid)
            if lv is None:
                lv = self._live[pid] = Live(root, tasks)
                threading.Thread(target=lv.run, daemon=True).start()
            return lv

    def loaded(self) -> list[str]:
        return list(self._live)

    def listing(self) -> list[dict]:
        out = []
        for p in self._load():
            lv = self._live.get(str(p["id"]))
            out.append({**p, "open": lv.open_count() if lv else None, "master": master_state(Path(p["path"]))})
        return out

    def stop(self) -> None:
        for lv in self._live.values():
            lv.close()


def master_state(root: Path) -> str | None:
    """As `cl9 info` shows it; None without a recorded master."""
    try:
        m = Manifest.load(root)
    except ManifestError:
        return None
    rec = status.master_pid(root, m)
    return rec.state if rec else "stopped" if m.main.session else None


def index_projects() -> list[dict]:
    """Live index entries with their manifests; a broken manifest still shows (by folder name)."""
    return [{"id": e.id, "name": (m.name if m else "") or Path(e.path).name, "path": e.path,
             "tasks_provider": m.tasks_provider if m else "none"}
            for e, m in projects.registered() if Path(e.path).is_dir()]
