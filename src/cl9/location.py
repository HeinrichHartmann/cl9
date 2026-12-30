"""Where a project is (ADR 0025 §1): a folder here, as a path, or one on another machine, as `ssh://[user@]server[:port][/path]`.
`ssh://server` without a path is that machine, and `/~/` is the home there, which only its own cl9 knows. Parsing and printing
only."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

SCHEME = "ssh://"
FORM = re.compile(r"(?:(?P<user>[^@/]+)@)?(?P<server>\[[0-9A-Fa-f:.%]+\]|[^@/:\[\]]+)(?::(?P<port>\d+))?(?P<path>/.*)?")


@dataclass(frozen=True)
class Location:
    """On another machine."""
    server: str  # an address or a name from ~/.ssh/config
    user: str = ""
    port: int | None = None
    path: str = ""  # absolute, or beginning with `~`; "" for the machine itself

    @property
    def host(self) -> str:
        """What ssh takes as its destination."""
        server = self.server.removeprefix("[").removesuffix("]")
        return f"{self.user}@{server}" if self.user else server

    @property
    def machine(self) -> Location:
        return replace(self, path="")

    @property
    def label(self) -> str:
        """The machine, as lists show it."""
        return str(self.machine).removeprefix(SCHEME)

    def __str__(self) -> str:
        user, port = f"{self.user}@" if self.user else "", f":{self.port}" if self.port is not None else ""
        path = f"/{self.path}" if self.path.startswith("~") else self.path
        return f"{SCHEME}{user}{self.server}{port}{path}"


def parse(text: str) -> Location | None:
    """None for a folder here: whatever does not begin with `ssh://`. ValueError for a wrong location."""
    if not text.startswith(SCHEME):
        return None
    m = FORM.fullmatch(text.removeprefix(SCHEME))
    if not m or m["server"].startswith("-") or (m["user"] or "").startswith("-") or any(c.isspace() for c in m["server"] + (m["user"] or "")):
        raise ValueError(f"not a location: {text!r}; expected {SCHEME}[user@]server[:port][/path]")
    path = (m["path"] or "").rstrip("/")
    if path == "/~" or path.startswith("/~/"):
        path = path[1:]
    return Location(m["server"], m["user"] or "", int(m["port"]) if m["port"] else None, path)
