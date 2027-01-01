"""Asking a remote task service again when it failed in a way that passes (#176): a rate limit, an error of its server, the network.
Everything else is a real error and is said at once."""

from __future__ import annotations

import contextlib
import random
import re
import sys
import time
from collections.abc import Callable, Iterator
from contextvars import ContextVar
from dataclasses import dataclass
from typing import TypeVar

from . import env
from .parts import PartError

T = TypeVar("T")

PATIENCE = 15.0  # seconds an ordinary command goes on trying: somebody waits for it
CAP = 300.0  # the longest wait that cl9 chooses itself
LIMITED = 60.0  # a rate limit without a time: GitHub asks for a minute at least
BRIEF = 2.0  # the first wait after an error of the server or the network

RATE = re.compile(r"rate limit|too quickly|too many requests|HTTP 429", re.IGNORECASE)
SERVER = re.compile(r"HTTP 5\d\d|Something went wrong while executing your query|Internal server error|Bad Gateway|Service Unavailable|Gateway Time-?out",
                    re.IGNORECASE)
NETWORK = re.compile(r"connection (reset|refused|closed)|error connecting|network is unreachable|no such host|dial tcp|i/o timeout|TLS handshake|"
                     r"timed out|timeout|did not answer|unexpected EOF|: EOF|stream error|socket hang up|fetch failed|ECONN|ETIMEDOUT|ENOTFOUND", re.IGNORECASE)


@dataclass
class Trouble:
    what: str  # "rate-limited by GitHub"
    refused: bool  # the request was surely not carried out, so that even one that creates can be sent again
    after: float | None = None  # seconds the service asks to wait


class Passing(PartError):
    """A failure of a remote service; `trouble` is there when asking again can help."""

    def __init__(self, message: str, trouble: Trouble | None = None):
        super().__init__(message)
        self.trouble = trouble
        self.given_up = False


def trouble(service: str, said: str, headers: dict[str, str] | None = None) -> Trouble | None:
    """What the failure is, by what the tool printed and, where it showed them, the headers of the answer. None: a real error."""
    h = headers or {}
    after = float(h["retry-after"]) if h.get("retry-after", "").isdigit() else None
    if after is None and h.get("x-ratelimit-remaining") == "0" and h.get("x-ratelimit-reset", "").isdigit():
        after = max(float(h["x-ratelimit-reset"]) - time.time(), 1.0)
    if after is not None or RATE.search(said):
        return Trouble(f"rate-limited by {service}", True, after)
    if SERVER.search(said):
        return Trouble(f"{service} has an error", False)
    if NETWORK.search(said):
        return Trouble(f"{service} cannot be reached", False)
    return None


@dataclass
class Patience:
    seconds: float
    started: float = 0.0
    waited: float = 0.0
    progress: Callable[[], str] | None = None  # how far the work is, such as "72/118"


_patience: ContextVar[Patience | None] = ContextVar("patience", default=None)


@contextlib.contextmanager
def patient(seconds: float) -> Iterator[Patience]:
    """For a long piece of work: all waits in it end `seconds` after it began."""
    mine = Patience(seconds, time.monotonic())
    token = _patience.set(mine)
    try:
        yield mine
    finally:
        _patience.reset(token)


def again(ask: Callable[[], T], safe: bool = True, least: float = 0.0) -> T:
    """What `ask` returns; it is called again while it raises a `Passing` that can pass. Without `safe` (it creates something) only when the
    request was surely refused. `least`: the shortest wait. The last error is raised when the time is over."""
    mine = _patience.get() or Patience(PATIENCE, time.monotonic())
    tried = 0
    while True:
        try:
            return ask()
        except Passing as e:
            t = e.trouble
            if not t or e.given_up or not (safe or t.refused):
                raise
            wait = t.after if t.after is not None else min((LIMITED if t.refused else BRIEF) * 2 ** tried, CAP)
            wait = max(wait, least, 1.0) * random.uniform(1.0, 1.2)  # never less than asked for
            if max(time.monotonic() - mine.started, mine.waited) + wait > mine.seconds:  # no use to wait for what is past the end
                e.given_up = True
                raise
            far = f" ({mine.progress()})" if mine.progress else ""
            print(f"{t.what}, retrying in {wait:.0f} s{far}", file=sys.stderr, flush=True)
            time.sleep(wait * env.retry_scale())
            mine.waited += wait
            tried += 1
