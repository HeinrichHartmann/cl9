"""`cl9 ui` and `cl9 global ui` (ADR 0011): a read-only, mobile-first web view over a project's tasks, wiki and slides.

Python stdlib http.server serving the built Vue app in ./static (sources in /ui, `make ui`; no Node at runtime).
The data come from the project's parts; live.py polls them and pushes Server-Sent Events on /api/events.
"""

from __future__ import annotations

import json
import queue
import socket
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from .. import daemon, schedule
from ..parts import PartError
from ..project import Project
from .live import Hub, Live, index_projects

STATIC = Path(__file__).resolve().parent / "static"
APP = {".html": "text/html", ".js": "text/javascript", ".css": "text/css"}
IMAGES = {".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
          ".webp": "image/webp"}  # all a project may serve
CHUNK = 64 * 1024
CSP = "default-src 'self'; img-src * data:; style-src 'self' 'unsafe-inline'; base-uri 'none'"  # no inline script, ever


def make_handler(hub: Hub, single: str | None) -> type[BaseHTTPRequestHandler]:
    """Routes: /api/p/<uuid>/... for any project of the hub; in single mode also /api/... for that one."""
    class H(BaseHTTPRequestHandler):
        timeout = 30  # a client that stops reading or never asks gives its thread back

        def log_message(self, format: str, *args: object) -> None:  # quiet
            pass

        def _send(self, code: int, body: bytes, ctype: str, cache: str = "no-store") -> None:
            self.send_response(code)
            self.send_header("content-type", ctype + ("; charset=utf-8" if ctype.startswith("text") else ""))
            self.send_header("cache-control", cache)
            self.send_header("content-security-policy", CSP)
            self.send_header("x-content-type-options", "nosniff")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            for i in range(0, len(body), CHUNK):  # `timeout` is per write: slow phones may take longer for a big image
                self.wfile.write(body[i:i + CHUNK])

        def _json(self, data: object, code: int = 200) -> None:
            self._send(code, json.dumps(data).encode(), "application/json")

        def _file(self, base: Path, rel: str, types: dict[str, str], cache: str = "max-age=300") -> None:
            """A file really inside base (no symlink out of it); cacheable so slide swipes never refetch."""
            p = (base / rel).resolve()
            if not p.is_relative_to(base) or not p.is_file() or p.suffix.lower() not in types:
                return self._json({"error": "not found"}, 404)
            self._send(200, p.read_bytes(), types[p.suffix.lower()], cache)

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
                    if msg is None:  # the project moved or left the index: the browser reconnects
                        return
                    self.wfile.write(msg.encode())
                    self.wfile.flush()
            except OSError:  # gone, or stalled for `timeout` seconds
                pass
            finally:
                live.unsubscribe(q)

        def _project(self, live: Live, rest: list[str]) -> None:
            project = live.project
            match rest:
                case ["tasks"]:
                    self._json(live.tasks())
                case ["tasks", tid]:
                    self._json(live.comments(tid))
                case ["wiki"]:
                    self._json(live.wiki)
                case ["slides"]:
                    self._json(live.slides)
                case ["slides", deck]:
                    self._json(live.deck(deck))
                case ["events"]:
                    self._events(live)
                case ["files", "slides", deck, *f]:
                    self._file(project.presentations.get(deck).folder, "/".join(f), IMAGES)
                case ["files", "wiki", *f]:
                    self._file(project.path.resolve() / "wiki", "/".join(f), IMAGES)
                case _:
                    self._json({"error": "not found"}, 404)

        def do_GET(self) -> None:
            parts = [unquote(x) for x in urlparse(self.path).path.split("/") if x]
            try:
                match parts:
                    case []:
                        self._file(STATIC, "index.html", APP, "no-store")
                    case ["static", *rest]:
                        self._file(STATIC, "/".join(rest), APP, "max-age=31536000, immutable")
                    case ["api", "project"]:
                        self._json({"mode": "single" if single else "global",
                                    "name": hub.listing()[0]["name"] if single else "cl9"})
                    case ["api", "projects"]:
                        self._json(hub.listing())
                    case ["api", "cron"] if not single:  # what `cl9 cron list` shows; there is nothing to write with
                        self._json(daemon.overview(datetime.now(schedule.local_zone())))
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
            except PartError as e:
                self._json({"error": str(e)}, 502)

    return H


def serve(project: Project, host: str = "127.0.0.1", port: int = 0) -> ThreadingHTTPServer:
    """`cl9 ui`: one project. Its sources are polled (~1 s) once a client opens it."""
    key = project.spec.uuid or "local"
    return _server(Hub(lambda: [(key, project)]), key, host, port)


def global_hub() -> Hub:
    return Hub(index_projects)


def serve_global(host: str = "127.0.0.1", port: int = 0, hub: Hub | None = None) -> ThreadingHTTPServer:
    """`cl9 global ui`: every live project in the index (never a folder scan), each loaded lazily. Servers on several
    addresses share one `hub`."""
    return _server(hub or global_hub(), None, host, port)


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, host: str, port: int, handler: type[BaseHTTPRequestHandler]):
        self.address_family = socket.AF_INET6 if ":" in host else socket.AF_INET
        super().__init__((host, port), handler)


def _server(hub: Hub, single: str | None, host: str, port: int) -> ThreadingHTTPServer:
    return _Server(host, port, make_handler(hub, single))
