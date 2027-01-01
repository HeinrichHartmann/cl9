"""`cl9 ui` and `cl9 global ui` (ADR 0011): a mobile-first web view over a project's tasks, wiki and slides.

Python stdlib http.server serving the built Vue app in ./static (sources in /ui, `make ui`; no Node at runtime).
The data come from the project's parts; live.py polls them and pushes Server-Sent Events on /api/events. For a project on
another machine they come from the cl9 there (remote.py, watch.py). There is no login, and nothing there writes. Only
`cl9 daemon run` adds the agent's stop, start and restart, behind a PIN (ADR 0033, control.py); no request chooses what runs.
"""

from __future__ import annotations

import json
import queue
import socket
from datetime import datetime
from functools import partial
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from .. import daemon, schedule
from ..parts import PartError
from ..project import Project
from .control import COOKIE, COOKIE_MAX_AGE, HEADER, Control, Refused
from .live import IMAGES, Feed, Hub, file_in, index_projects

STATIC = Path(__file__).resolve().parent / "static"
APP = {".html": "text/html", ".js": "text/javascript", ".css": "text/css"}
CHUNK = 64 * 1024
HEARTBEAT = 10.0  # seconds; the browser gives a connection up after 25 without a word (ui/src/link.js)
BODY_LIMIT = 1024  # bytes a POST may send
PING = "event: ping\ndata: {}\n\n"  # an event, not a comment: the browser's script must see it
CSP = "default-src 'self'; img-src * data:; style-src 'self' 'unsafe-inline'; base-uri 'none'"  # no inline script, ever


def make_handler(hub: Hub, single: str | None, control: Control | None = None) -> type[BaseHTTPRequestHandler]:
    """Routes: /api/p/<uuid>/... for any project of the hub; in single mode also /api/... for that one. With a `control`
    also the POSTs of the actions; without one every POST is refused."""
    class H(BaseHTTPRequestHandler):
        timeout = 30  # a client that stops reading or never asks gives its thread back

        def log_message(self, format: str, *args: object) -> None:  # quiet
            pass

        def _send(self, code: int, body: bytes, ctype: str, cache: str = "no-store", cookie: str = "") -> None:
            self.send_response(code)
            if cookie:
                self.send_header("set-cookie", f"{COOKIE}={cookie}; Max-Age={COOKIE_MAX_AGE}; Path=/; HttpOnly; SameSite=Strict")
            self.send_header("content-type", ctype + ("; charset=utf-8" if ctype.startswith("text") else ""))
            self.send_header("cache-control", cache)
            self.send_header("content-security-policy", CSP)
            self.send_header("x-content-type-options", "nosniff")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            for i in range(0, len(body), CHUNK):  # `timeout` is per write: slow phones may take longer for a big image
                self.wfile.write(body[i:i + CHUNK])

        def _json(self, data: object, code: int = 200, cookie: str = "") -> None:
            self._send(code, json.dumps(data).encode(), "application/json", cookie=cookie)

        def _cookie(self) -> str:
            try:
                found = SimpleCookie(self.headers.get("cookie", "")).get(COOKIE)
            except CookieError:
                return ""
            return found.value if found else ""

        def _post(self) -> None:
            """Unlocking, and the actions. Each carries the page's own header, and comes from a page of this server."""
            assert control is not None
            try:
                length = int(self.headers.get("content-length") or 0)
                if not 0 <= length <= BODY_LIMIT:
                    return self._json({"error": "too large"}, 413)
                body = self.rfile.read(length)
                origin = urlparse(self.headers.get("origin", "")).netloc
                if self.headers.get(HEADER) is None or not origin or origin != self.headers.get("host"):
                    return self._json({"error": "not from this page"}, 403)
                match [unquote(x) for x in urlparse(self.path).path.split("/") if x]:
                    case ["api", "unlock"]:
                        try:
                            typed = str(json.loads(body)["pin"])
                        except (ValueError, KeyError, TypeError):
                            return self._json({"error": "no PIN"}, 400)
                        self._json({"unlocked": True}, cookie=control.unlock(typed))
                    case ["api", "p", pid, "agent", name]:
                        state = control.state(self._cookie())
                        if not state["enabled"]:
                            return self._json({"error": "no PIN is configured"}, 403)
                        if not state["unlocked"]:
                            return self._json({"error": "locked"}, 401)
                        control.act(pid, name)
                        self._json({"accepted": name}, 202)
                    case _:
                        self._json({"error": "not found"}, 404)
            except ValueError:
                self._json({"error": "bad request"}, 400)
            except Refused as e:
                self._json({"error": str(e)}, e.code)
            except KeyError:
                self._json({"error": "not found"}, 404)

        def _static(self, rel: str, cache: str) -> None:
            if (p := file_in(STATIC, rel, APP)) is None:
                return self._json({"error": "not found"}, 404)
            self._send(200, p.read_bytes(), APP[p.suffix.lower()], cache)

        def _image(self, found: tuple[str, bytes] | None) -> None:
            """Cacheable so slide swipes never refetch. The type is from our own table, whatever the content is."""
            if found is None:
                return self._json({"error": "not found"}, 404)
            self._send(200, found[1], IMAGES[found[0]], "max-age=300")

        def _events(self, live: Feed) -> None:
            """Server-Sent Events: one frame per change, and a `ping` when there is none for HEARTBEAT seconds."""
            self.send_response(200)
            self.send_header("content-type", "text/event-stream")
            self.send_header("cache-control", "no-store")
            self.end_headers()
            q = live.subscribe()
            try:
                self.wfile.write(PING.encode())
                self.wfile.flush()
                while True:
                    try:
                        msg = q.get(timeout=HEARTBEAT)
                    except queue.Empty:
                        msg = PING
                    if msg is None:  # the project moved or left the index: the browser reconnects
                        return
                    self.wfile.write(msg.encode())
                    self.wfile.flush()
            except OSError:  # gone, or stalled for `timeout` seconds
                pass
            finally:
                live.unsubscribe(q)

        def _project(self, live: Feed, rest: list[str]) -> None:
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
                    self._image(live.file(deck, "/".join(f)))
                case ["files", "wiki", *f]:
                    self._image(live.file(None, "/".join(f)))
                case _:
                    self._json({"error": "not found"}, 404)

        def do_GET(self) -> None:
            parts = [unquote(x) for x in urlparse(self.path).path.split("/") if x]
            try:
                match parts:
                    case []:
                        self._static("index.html", "no-store")
                    case ["static", *rest]:
                        self._static("/".join(rest), "max-age=31536000, immutable")
                    case ["api", "project"]:
                        self._json({"mode": "single" if single else "global",
                                    "name": hub.listing()[0]["name"] if single else "cl9"})
                    case ["api", "projects"]:
                        self._json(control.rows(hub.listing()) if control else hub.listing())
                    case ["api", "actions"]:
                        self._json(control.state(self._cookie()) if control else {"enabled": False, "unlocked": False, "digits": 0})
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

    if control:  # without it there is no do_POST, and the server refuses every method but GET
        H.do_POST = H._post  # type: ignore[attr-defined]
    return H


def serve(project: Project, host: str = "127.0.0.1", port: int = 0) -> ThreadingHTTPServer:
    """`cl9 ui`: one project. Its sources are polled (~1 s) once a client opens it."""
    key = project.spec.uuid or "local"
    return _server(Hub(lambda: [(key, project)]), key, host, port)


def global_hub(local: bool = False) -> Hub:
    return Hub(partial(index_projects, local))


def serve_global(host: str = "127.0.0.1", port: int = 0, hub: Hub | None = None,
                 control: Control | None = None) -> ThreadingHTTPServer:
    """`cl9 global ui`: every project of the registry (never a folder scan), each loaded lazily. Servers on several addresses
    share one `hub`."""
    return _server(hub or global_hub(), None, host, port, control)


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 128  # the default, 5, has macOS reset connections that come together
    hub: Hub | None = None  # set once it listens: a failed one must not end what the others serve

    def __init__(self, host: str, port: int, handler: type[BaseHTTPRequestHandler]):
        self.address_family = socket.AF_INET6 if ":" in host else socket.AF_INET
        super().__init__((host, port), handler)

    def server_close(self) -> None:
        super().server_close()
        if self.hub:
            self.hub.stop()  # nothing is left running, on this machine or another


def _server(hub: Hub, single: str | None, host: str, port: int, control: Control | None = None) -> ThreadingHTTPServer:
    srv = _Server(host, port, make_handler(hub, single, control))
    srv.hub = hub
    return srv
