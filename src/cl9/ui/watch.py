"""`cl9 _watch PATH UUID` (ADR 0025 §8): one project for the web UI of another machine, over stdin and stdout of an SSH
connection. Like a `Live` whose only client is stdout. It only reads.

Out, one JSON object on each line, of at most `LINE_LIMIT` bytes unless it answers with an image (those begin exactly as
`{"type": "answer", "id": N, "data": {"suffix": ".png", "content": "`): first `tasks`, `wiki` and `slides`, then the same events a browser gets, and answers:
`{"type": "answer", "id": N, "data": …}`, or with `"missing": true` or `"error": "…"` in place of `data`.

In, one JSON object on each line:
    {"id": N, "ask": "comments", "task": ID}
    {"id": N, "ask": "deck", "deck": NAME}
    {"id": N, "ask": "file", "deck": NAME or null (the wiki), "path": PATH}    data: {"suffix": ".png", "content": base64}
    {"ask": "ping"}
What is asked for came from a browser and is checked as this machine's own UI does.

It ends when stdin ends, when nothing has arrived for `silence` seconds (a connection that is gone without a word), and when
the project is not as it was: the other side then starts a new one."""

from __future__ import annotations

import base64
import json
import os
import queue
import threading
import time
from collections.abc import Iterator

from ..manifest import MANIFEST, Manifest, ManifestError
from ..parts import PartError
from ..project import Project
from .live import Live, source

LINE_LIMIT = 4 * 1024 * 1024  # bytes of a line from here, images aside: parsed, it takes many times that
IMAGE_LIMIT = 16 * 1024 * 1024  # bytes of an image
TOO_LARGE = "too large to be shown from another machine"
ASK_LINE = 64 * 1024  # bytes of a request
CHUNK = 64 * 1024
SILENCE = 150.0  # seconds; a ping comes every 30


def _line(message: dict) -> bytes:
    return json.dumps(message, ensure_ascii=False).encode(errors="replace") + b"\n"


def instead(message: dict) -> dict:
    """What says, in the place of a message that is too large, that it is: something the browser shows as it is."""
    match message["type"]:
        case "tasks":
            return {"type": "tasks", "data": {"state": "no-db", "hint": f"The tasks are {TOO_LARGE}.", "issues": []}}
        case "wiki":
            page = {"slug": "too-large", "rel": "too-large.md", "title": f"The wiki is {TOO_LARGE}", "type": "", "tags": [],
                    "created": "", "updated": "", "markdown": f"# The wiki is {TOO_LARGE}\n\nRead it there.", "backlinks": []}
            return {"type": "wiki", "changed": [], "removed": [], "pages": [page]}
        case "slides":
            deck = {"deck": "too-large", "title": f"The slides are {TOO_LARGE}", "date": ""}
            return {"type": "slides", "changed": [], "removed": [], "decks": [deck], "data": {}}
    return {"type": "answer", "id": message["id"], "error": TOO_LARGE}


def fitting(message: dict) -> bytes:
    """The line for a message, or for what goes in its place when it is too long for one."""
    line = _line(message)
    if len(line) <= LINE_LIMIT or message["type"] == "answer" and isinstance(data := message.get("data"), dict) and "suffix" in data:
        return line
    if message["type"] == "slides" and message["data"]:  # without the decks, which the browser then asks for
        return fitting(message | {"data": {}, "removed": sorted({*message["removed"], *message["changed"]})})
    return _line(instead(message))


def _lines(fd: int) -> Iterator[bytes]:
    """The lines of `fd`, without Python's buffers: a thread that waits there must not stop the process from ending."""
    held = b""
    while chunk := os.read(fd, 4096):
        held += chunk
        *lines, held = held.split(b"\n")
        yield from lines
        if len(held) > ASK_LINE:
            return


class Watch:
    def __init__(self, project: Project, uuid: str, out: int = 1):
        self.live, self.uuid, self.out = Live(project), uuid, out
        self.done = threading.Event()
        self.heard = time.monotonic()
        self._writing = threading.Lock()

    def send(self, message: dict) -> None:
        data = memoryview(fitting(message))
        with self._writing:
            try:
                sent = 0
                while sent < len(data):
                    sent += os.write(self.out, data[sent:sent + CHUNK])
                    if sent > CHUNK:  # a large one is getting through, on a slow line: the other side is there
                        self.heard = time.monotonic()
            except OSError:  # nobody reads any more
                self.done.set()

    def answer(self, request: dict) -> dict:
        """KeyError: there is no such thing."""
        match request:
            case {"ask": "comments", "task": str(tid)}:
                if all(i["id"] != tid for i in self.live.tasks()["issues"]):
                    raise KeyError(tid)  # only one of the list ever gets to the tool
                return {"data": self.live.comments(tid)}
            case {"ask": "deck", "deck": str(deck)}:
                return {"data": self.live.deck(deck)}
            case {"ask": "file", "deck": str() | None as deck, "path": str(path)}:
                if (found := self.live.file(deck, path, IMAGE_LIMIT + 1)) is None:
                    raise KeyError(path)
                if len(found[1]) > IMAGE_LIMIT:
                    return {"error": "the image is too large to be shown from another machine"}
                return {"data": {"suffix": found[0], "content": base64.b64encode(found[1]).decode()}}
        raise KeyError("no such request")

    def listen(self, fd: int = 0) -> None:
        """Answer one request after the other, until the end of stdin."""
        try:
            for line in _lines(fd):
                self.heard = time.monotonic()
                try:
                    request = json.loads(line)
                    number = request["id"]
                except (ValueError, KeyError, TypeError, RecursionError):
                    continue  # a ping, or nothing we know
                if type(number) is not int:
                    continue
                try:
                    body = self.answer(request)
                except KeyError:
                    body = {"missing": True}
                except PartError as e:
                    body = {"error": str(e)}
                except Exception as e:  # noqa: BLE001 - one request, not the end of the watch
                    body = {"error": type(e).__name__}
                self.send({"type": "answer", "id": number, **body})
        finally:
            self.done.set()

    def _as_it_was(self) -> bool:
        """Whether the folder still holds this project, reading its tasks where it did."""
        root = self.live.project.path
        try:
            m = Manifest.load(root)
        except ManifestError:
            return (root / MANIFEST).is_file()  # being edited, perhaps
        return m.uuid == self.uuid and source(Project(root, m)) == self.live.source

    def follow(self, interval: float = 1.0) -> None:
        """Everything once, then every change."""
        try:
            self.send({"type": "tasks", "data": self.live.tasks()})
            self.send({"type": "wiki", "changed": [], "removed": [], "pages": self.live.wiki})
            self.send({"type": "slides", "changed": [], "removed": [], "decks": self.live.slides, "data": {}})
        except Exception:  # the other side would wait for the rest: better end
            self.done.set()
            raise
        self.live.clients.append(queue.Queue())  # somebody looks: tasks are asked for
        while not self.done.wait(interval):
            try:
                if not self._as_it_was():
                    return self.done.set()
                with self.live.lock:
                    events = self.live.poll()
                for e in events:
                    self.send(e)
            except Exception:  # noqa: BLE001, S110 - a bad file must not end the watch
                pass


def watch(project: Project, uuid: str, stdin: int = 0, stdout: int = 1, silence: float = SILENCE) -> None:
    """Serve until the other side is gone. What blocks, reading or writing, is left to threads that end with the process."""
    w = Watch(project, uuid, stdout)
    for target, args in ((w.listen, (stdin,)), (w.follow, ())):
        threading.Thread(target=target, args=args, daemon=True).start()
    while not w.done.wait(0.2):
        if time.monotonic() - w.heard > silence:
            return
