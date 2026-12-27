"""Messages (add-send-msg, ADR 0005 §5): ids, `.cl9/msgs/<id>.sent` / `<id>.reply.md` and their `---` headers.
The header is `key: value` scalar lines between two `---` lines; no YAML dependency."""

from __future__ import annotations

import os
import re
import secrets
from datetime import UTC, datetime
from pathlib import Path

import click

DIR = Path(".cl9/msgs")
STATUSES = ("done", "partial", "declined")
ID = re.compile(r"[A-Za-z0-9._-]+")


def valid_id(msg: str) -> str:
    """The id itself, or a ClickException; called before any file is touched."""
    if not ID.fullmatch(msg):
        raise click.ClickException(f"invalid msg id {msg!r} (allowed: letters, digits, . _ -)")
    return msg


def new_id() -> str:
    """`$CL9_MSG_ID` when set, else `<yyyymmdd-hhmm>-<4 hex>` in UTC."""
    if env := os.environ.get("CL9_MSG_ID"):
        return valid_id(env)
    return f"{datetime.now(UTC):%Y%m%d-%H%M}-{secrets.token_hex(2)}"


def now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def sent_path(root: Path, msg: str) -> Path:
    return root / DIR / f"{valid_id(msg)}.sent"


def reply_path(root: Path, msg: str) -> Path:
    return root / DIR / f"{valid_id(msg)}.reply.md"


def write(path: Path, header: dict[str, str], body: str) -> None:
    """Atomic: a temp file in the same folder, then rename (replaces an earlier file)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    head = "".join(f"{k}: {' '.join(v.split())}\n" for k, v in header.items())
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(f"---\n{head}---\n{body.rstrip(chr(10))}\n")
    os.replace(tmp, path)


def add_reply(root: Path, project: str, msg: str, status: str, body: str) -> None:
    """Below the earlier replies, after a line with its date and status. The header is about the latest one."""
    path, date = reply_path(root, msg), now()
    if path.exists() and (earlier := read(path)):
        body = f"{earlier[1]}\n\n--- {date} {status} ---\n{body}"
    write(path, {"project": project, "msg": msg, "date": date, "status": status}, body)


def read(path: Path) -> tuple[dict[str, str], str] | None:
    """(header, body) of a message file; None when missing. A file without a header is all body."""
    try:
        lines = path.read_text().split("\n")
    except OSError:
        return None
    if lines[0] != "---" or "---" not in lines[1:]:
        return {}, "\n".join(lines).rstrip("\n")
    end = lines.index("---", 1)
    header = {k.strip(): v.strip() for k, _, v in (ln.partition(":") for ln in lines[1:end])}
    return header, "\n".join(lines[end + 1:]).rstrip("\n")


def summary(root: Path, msg: str) -> dict:
    """{msg, sent, replied, status, reply} for `msg show`."""
    sent, reply = read(sent_path(root, msg)), read(reply_path(root, msg))
    return {"msg": msg, "sent": sent is not None, "replied": reply is not None,
            "status": reply[0].get("status") if reply else None, "reply": reply[1] if reply else None}


def listing(root: Path) -> list[dict]:
    """{msg, date, replied, status} per sent message, sorted by id."""
    out = []
    for f in sorted((root / DIR).glob("*.sent")):
        msg = f.name[:-len(".sent")]
        if not ID.fullmatch(msg):
            continue
        sent, reply = read(f), read(reply_path(root, msg))
        out.append({"msg": msg, "date": sent[0].get("date") if sent else None, "replied": reply is not None,
                    "status": reply[0].get("status") if reply else None})
    return sorted(out, key=lambda d: d["msg"])
