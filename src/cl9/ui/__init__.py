"""`cl9 ui` (spike): a read-only, mobile-first web view over a project's tasks, wiki and slides.

Python stdlib http.server serving the built Vue app in ./static (sources in /ui, `make ui`; no Node at runtime).
Live updates: live.py polls the sources of truth and pushes Server-Sent Events on /api/events.
Data logic is ported from Agent Canvas (widget/beads.mjs, widget/wiki.mjs).
"""

from __future__ import annotations

import json
import os
import queue
import re
import subprocess
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import unquote, urlparse

import yaml

from cl9 import env

if TYPE_CHECKING:
    from cl9.ui.live import Hub, Live

STATIC = Path(__file__).parent / "static"
ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
DECK = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
WIKILINK = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]+))?\]\]")
SKIP_DIRS = {"sources.d", "schemas"}
_bd_lock = threading.Lock()  # embedded Dolt: one bd at a time (as in Agent Canvas)


# ---- front matter -------------------------------------------------------------------------------

def split_frontmatter(text: str) -> tuple[dict, str]:
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end < 0:
        return {}, text
    try:
        data = yaml.safe_load(text[3:end]) or {}
    except yaml.YAMLError:
        data = {}
    rest = text[end + 4:]
    return (data if isinstance(data, dict) else {}), rest.split("\n", 1)[1] if "\n" in rest else ""


def _day(v: object) -> str:
    return str(v)[:10] if v else ""


def _strs(v: object) -> list[str]:
    if isinstance(v, list):
        return [str(x) for x in v]
    return [str(v)] if v else []


# ---- tasks (beads) ------------------------------------------------------------------------------

class BdError(Exception):
    pass


def _bd_json(root: Path, args: list[str]) -> object:
    with _bd_lock:
        try:
            r = subprocess.run([env.bd(), *args, "--json"], check=False, cwd=root, capture_output=True, text=True,
                               timeout=20, env={**os.environ, "NO_COLOR": "1"})
        except FileNotFoundError:
            raise BdError("no-bd") from None
    if r.returncode != 0:
        raise BdError((r.stderr or r.stdout).strip().split("\n")[0] or "bd failed")
    return json.loads(r.stdout) if r.stdout.strip() else None


def tasks(root: Path) -> dict:
    """All issues, newest first, each flagged `ready` (as Agent Canvas list())."""
    try:
        all_ = _bd_json(root, ["list", "--all", "-n", "0", "--sort", "updated"]) or []
        ready = _bd_json(root, ["ready", "-n", "0"]) or []
    except BdError as e:
        msg = str(e)
        if msg == "no-bd":
            return {"state": "no-bd", "hint": "bd is not installed", "issues": []}
        return {"state": "no-db", "hint": msg, "issues": []}
    ready_ids = {i["id"] for i in ready if isinstance(i, dict)}  # type: ignore[union-attr]
    issues = [{**i, "ready": i["id"] in ready_ids} for i in all_ if isinstance(i, dict)]  # type: ignore[union-attr]
    return {"state": "ok", "issues": issues}


def task(root: Path, task_id: str) -> dict:
    if not ID.match(task_id):
        raise KeyError(task_id)
    s = _bd_json(root, ["show", task_id])
    issue = s[0] if isinstance(s, list) and s else s
    if not isinstance(issue, dict):
        raise KeyError(task_id)
    try:
        comments = _bd_json(root, ["comments", task_id]) or []
    except BdError:
        comments = []
    return {**issue, "comments": comments}


# ---- wiki ---------------------------------------------------------------------------------------

def _wiki_files(wdir: Path) -> list[str]:
    out = []
    for p in sorted(wdir.rglob("*.md")):
        rel = p.relative_to(wdir)
        if any(part.startswith(".") or part in SKIP_DIRS for part in rel.parts[:-1]):
            continue
        out.append(rel.as_posix())
    return out


def _wiki_index(files: list[str]) -> dict[str, str]:
    by: dict[str, str] = {}
    for rel in files:
        stem = rel[:-3].lower()
        slug = Path(rel).stem.lower()
        by.setdefault(slug, rel)
        by[stem] = rel
    return by


def _resolve(by: dict[str, str], target: str) -> str | None:
    t = target.strip().removesuffix(".md").lower()
    return by.get(t)


def _parse(wdir: Path, rel: str) -> tuple[dict, str, str]:
    fm, body = split_frontmatter((wdir / rel).read_text(errors="replace"))
    h1 = re.search(r"^#\s+(.+)$", body, re.MULTILINE)
    title = str(fm.get("title") or (h1.group(1) if h1 else Path(rel).stem))
    return fm, body, title


def wiki_list(root: Path) -> list[dict]:
    wdir = root / "wiki"
    pages = []
    for rel in _wiki_files(wdir) if wdir.is_dir() else []:
        fm, _, title = _parse(wdir, rel)
        pages.append({"slug": rel[:-3], "rel": rel, "title": title, "type": str(fm.get("type") or ""),
                      "tags": _strs(fm.get("tags")), "updated": _day(fm.get("updated"))})
    return pages


def wiki_all(root: Path, parse: Callable[[Path, str], tuple[dict, str, str]] | None = None) -> list[dict]:
    """Every page with its link-resolved Markdown and backlinks, so the UI can swipe without requests.

    `parse` lets the live watcher pass a cached parser so only changed pages are re-read."""
    wdir = root / "wiki"
    files = _wiki_files(wdir) if wdir.is_dir() else []
    by = _wiki_index(files)
    parsed = {rel: (parse or _parse)(wdir, rel) for rel in files}
    back: dict[str, list[dict]] = {rel: [] for rel in files}
    for rel, (_, body, title) in parsed.items():
        for hit in {_resolve(by, m.group(1)) for m in WIKILINK.finditer(body)}:
            if hit and hit != rel:
                back[hit].append({"slug": rel[:-3], "title": title})

    def link(m: re.Match) -> str:
        hit = _resolve(by, m.group(1))
        text = (m.group(2) or m.group(1)).strip()
        return f"[{text}](#/wiki/{hit[:-3]})" if hit else f"[{text}](#missing)"

    return [{"slug": rel[:-3], "rel": rel, "title": title, "type": str(fm.get("type") or ""),
             "tags": _strs(fm.get("tags")), "created": _day(fm.get("created")), "updated": _day(fm.get("updated")),
             "markdown": WIKILINK.sub(link, body), "backlinks": back[rel]}
            for rel, (fm, body, title) in parsed.items()]


def wiki_page(root: Path, target: str) -> dict:
    """One page; [[wikilinks]] become `#/wiki/<slug>` Markdown links (missing ones `#missing`)."""
    wdir = root / "wiki"
    files = _wiki_files(wdir) if wdir.is_dir() else []
    by = _wiki_index(files)
    rel = _resolve(by, target)
    if not rel:
        raise KeyError(target)
    fm, body, title = _parse(wdir, rel)

    def link(m: re.Match) -> str:
        hit = _resolve(by, m.group(1))
        text = (m.group(2) or m.group(1)).strip()
        return f"[{text}](#/wiki/{hit[:-3]})" if hit else f"[{text}](#missing)"

    backlinks = []
    for other in files:
        if other == rel:
            continue
        _, obody, otitle = _parse(wdir, other)
        if any(_resolve(by, m.group(1)) == rel for m in WIKILINK.finditer(obody)):
            backlinks.append({"slug": other[:-3], "title": otitle})
    return {"slug": rel[:-3], "rel": rel, "title": title, "type": str(fm.get("type") or ""),
            "tags": _strs(fm.get("tags")), "created": _day(fm.get("created")),
            "updated": _day(fm.get("updated")), "markdown": WIKILINK.sub(link, body), "backlinks": backlinks}


# ---- slides -------------------------------------------------------------------------------------

def slides_list(root: Path) -> list[dict]:
    sdir = root / "slides"
    decks = []
    for d in sorted(sdir.iterdir(), reverse=True) if sdir.is_dir() else []:
        f = d / "slides.md"
        if not f.is_file() or not DECK.match(d.name):
            continue
        fm, _ = split_frontmatter(f.read_text(errors="replace"))
        decks.append({"deck": d.name, "title": str(fm.get("title") or d.name),
                      "date": _day(fm.get("date")) or d.name[:10]})
    return decks


def split_slides(text: str) -> list[str]:
    """Slidev: headmatter first, then slides separated by a line `---` (per-slide frontmatter dropped)."""
    _, body = split_frontmatter(text)
    parts, cur, fence = [], [], False
    for line in body.split("\n"):
        if line.startswith("```"):
            fence = not fence
        if line.strip() == "---" and not fence:
            parts.append("\n".join(cur))
            cur = []
        else:
            cur.append(line)
    parts.append("\n".join(cur))
    out = []
    for i, p in enumerate(parts):
        # A `---` pair with only `key: value` lines between is a per-slide frontmatter block.
        if i > 0 and p.strip() and all(re.match(r"^\s*[\w-]+\s*:", ln) for ln in p.strip().split("\n")):
            continue
        if p.strip():
            out.append(p.strip())
    return out


def slide_deck(root: Path, deck: str) -> dict:
    if not DECK.match(deck):
        raise KeyError(deck)
    f = root / "slides" / deck / "slides.md"
    if not f.is_file():
        raise KeyError(deck)
    text = f.read_text(errors="replace")
    fm, _ = split_frontmatter(text)
    return {"deck": deck, "title": str(fm.get("title") or deck), "date": _day(fm.get("date")),
            "slides": split_slides(text)}


# ---- server -------------------------------------------------------------------------------------

TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml",
         ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}


def make_handler(hub: Hub, single: str | None) -> type[BaseHTTPRequestHandler]:
    """Routes: /api/p/<id>/... for any project of the hub; in single mode also /api/... for that one."""
    class H(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:  # quiet
            pass

        def _send(self, code: int, body: bytes, ctype: str, cache: str = "no-store") -> None:
            self.send_response(code)
            self.send_header("content-type", ctype + ("; charset=utf-8" if ctype.startswith("text") else ""))
            self.send_header("cache-control", cache)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, data: object, code: int = 200) -> None:
            self._send(code, json.dumps(data).encode(), "application/json")

        def _file(self, base: Path, rel: str, cache: str = "max-age=300") -> None:
            """A file under `base`; images and hashed assets are cacheable so slide swipes never refetch."""
            p = (base / rel).resolve()
            if not p.is_relative_to(base.resolve()) or not p.is_file() or p.suffix.lower() not in TYPES:
                return self._json({"error": "not found"}, 404)
            self._send(200, p.read_bytes(), TYPES[p.suffix.lower()], cache)

        def _events(self, live: Live) -> None:
            """Server-Sent Events: one frame per change; a comment every 15 s keeps proxies open."""
            self.send_response(200)
            self.send_header("content-type", "text/event-stream")
            self.send_header("cache-control", "no-store")
            self.end_headers()
            q = live.subscribe()
            try:
                self.wfile.write(b": hello\n\n")
                self.wfile.flush()
                while True:
                    try:
                        msg = q.get(timeout=15)
                    except queue.Empty:
                        msg = ": ping\n\n"
                    self.wfile.write(msg.encode())
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass
            finally:
                live.unsubscribe(q)

        def _project(self, live: Live, rest: list[str]) -> None:
            root = live.root
            match rest:
                case ["tasks"]:
                    self._json(live.tasks())
                case ["tasks", tid] if live.tasks_enabled:
                    self._json(task(root, tid))
                case ["wiki"]:
                    self._json(live.wiki)
                case ["wiki", *page] if page:
                    self._json(wiki_page(root, "/".join(page)))
                case ["slides"]:
                    self._json(live.slides)
                case ["slides", deck]:
                    self._json(live.decks[deck])
                case ["events"]:
                    self._events(live)
                case ["files", "slides", deck, *f] if DECK.match(deck):
                    self._file(root / "slides" / deck, "/".join(f))
                case ["files", "wiki", *f]:
                    self._file(root / "wiki", "/".join(f))
                case _:
                    self._json({"error": "not found"}, 404)

        def do_GET(self) -> None:
            parts = [unquote(x) for x in urlparse(self.path).path.split("/") if x]
            try:
                match parts:
                    case []:
                        self._file(STATIC, "index.html", "no-store")
                    case ["static", *rest]:
                        self._file(STATIC, "/".join(rest), "max-age=31536000, immutable")
                    case ["api", "project"]:
                        p = hub.projects[single] if single else None
                        self._json({"mode": "single" if p else "global", "id": single or "", "name": p["name"] if p else "cl9"})
                    case ["api", "projects"]:
                        self._json(hub.listing())
                    case ["api", "p", pid, *rest]:
                        self._project(hub.get(pid), rest)
                    case ["api", *rest] if single:
                        self._project(hub.get(single), rest)
                    case ["p", pid, "files", *rest]:
                        self._project(hub.get(pid), ["files", *rest])
                    case ["files", *rest] if single:
                        self._project(hub.get(single), ["files", *rest])
                    case _:
                        self._json({"error": "not found"}, 404)
            except KeyError:
                self._json({"error": "not found"}, 404)
            except BdError as e:
                self._json({"error": str(e)}, 502)

    return H


def serve(root: Path, project: str, host: str = "127.0.0.1", port: int = 0,
          tasks_provider: str = "beads") -> ThreadingHTTPServer:
    """`cl9 ui`: one project. Its sources are polled (~1 s) once a client opens it."""
    from cl9.ui.live import Hub

    hub = Hub([{"id": "local", "name": project, "path": str(root), "tasks_provider": tasks_provider}])
    return _server(hub, "local", host, port)


def serve_global(host: str = "127.0.0.1", port: int = 0) -> ThreadingHTTPServer:
    """`cl9 global ui`: every live project in the index (never a folder scan), each loaded lazily."""
    from cl9.ui.live import Hub, index_projects

    return _server(Hub(index_projects()), None, host, port)


def _server(hub: Hub, single: str | None, host: str, port: int) -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer((host, port), make_handler(hub, single))
    srv.daemon_threads = True
    return srv
