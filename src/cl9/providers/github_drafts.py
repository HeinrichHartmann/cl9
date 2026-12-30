"""Tasks from elsewhere, written as GitHub issues (ADR 0027 §5). Text only: nothing here talks to GitHub. The same tasks give the same
drafts every time, so that a run that goes on knows what is there already.

What GitHub has no place for is written into the text; what is left out is named."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field

from ..parts import Comment, Task
from .items import unsigned

TITLE = 256  # what GitHub allows, in characters
TEXT = 65000  # of 65536 for a body or a comment: the rest is for the lines added here
LABEL = 50
BLOCKERS = 50  # an issue can be blocked by so many
AN_HOUR = 500  # things GitHub lets one create
RESERVED = {"in_progress", "p0", "p1", "p2", "p3", "p4"}  # the labels that are state and priority there
OLD_ID = "Old task id: "  # the last line of every issue

SECTIONS = {"design": "Design", "acceptance_criteria": "Acceptance criteria", "notes": "Notes", "close_reason": "Close reason"}
FACTS = {"assignee": "Assignee", "due_at": "Due", "defer_until": "Deferred until", "estimated_minutes": "Estimate in minutes",
         "external_ref": "External reference", "spec_id": "Spec"}
# Fields that are carried in another way, or only count others.
KNOWN = {"id", "title", "description", "status", "priority", "issue_type", "labels", "created_at", "updated_at", "closed_at", "dependencies",
         "dependency_count", "dependent_count", "comment_count", "ready", "parent", *SECTIONS, *FACTS}
MENTION = re.compile(r"(```.*?```|`[^`\n]*`)|(?<![\w@])@(?=[A-Za-z0-9])", re.DOTALL)


@dataclass
class Draft:
    title: str
    body: str
    comments: list[str]
    labels: list[str]
    closed: bool
    blockers: list[str] = field(default_factory=list)  # old ids


def old_id(body: str | None) -> str:
    """The id an issue was carried over from; empty when it was not."""
    lines = (body or "").rstrip().splitlines()
    return lines[-1].removeprefix(OLD_ID).strip() if lines and lines[-1].startswith(OLD_ID) else ""


def _quiet(text: str) -> str:
    """GitHub notifies whoever is named with an @. A character of no width in between, outside of code, keeps it from that."""
    return MENTION.sub(lambda m: m[1] or "@\u200b", text)


def _pieces(text: str) -> list[str]:
    return [text[i:i + TEXT] for i in range(0, len(text), TEXT)] or [""]


def drafts(tasks: Sequence[tuple[Task, Sequence[Comment]]], public: bool) -> tuple[dict[str, Draft], list[str]]:
    """Old id -> its issue, oldest first; and what is not there as it was, as lines to show."""
    ids = {t.id for t, _ in tasks}
    status = {t.id: t.status for t, _ in tasks}
    out: dict[str, Draft] = {}
    seen: Counter[str] = Counter()  # in how many tasks
    left: Counter[str] = Counter()  # fields that are not carried
    for t, comments in sorted(tasks, key=lambda x: (x[0].created, x[0].id)):
        text = t.description.strip()
        if public and unsigned(text) != text:
            text = unsigned(text)
            seen["signed"] += 1
        parts = [text, *(f"## {head}\n\n{str(t.more[k]).strip()}" for k, head in SECTIONS.items() if t.more.get(k))]

        facts = [", ".join(f"{word} {day[:10]}" for word, day in (("Created", t.created), ("closed", t.closed)) if day)]
        if (kind := t.more.get("issue_type")) and kind != "task":
            facts.append(f"Type: {kind}")
        facts += [f"{name}: {t.more[k]}" for k, name in FACTS.items() if t.more.get(k) not in (None, "")]
        left.update(k for k, v in t.more.items() if k not in KNOWN and v not in (None, "", [], {}, False))

        kinds = {d.get("depends_on_id"): d.get("type") or "blocks" for d in t.more.get("dependencies") or []}
        blockers = []
        for other in t.depends_on:
            kind = kinds.get(other, "blocks")
            if kind == "blocks" and other in ids and len(blockers) < BLOCKERS:
                blockers.append(other)
            else:
                facts.append(f"Depends on {other} ({kind}), not linked")
                seen["unlinked"] += 1

        state = str(t.more.get("status") or t.status)
        if t.status == "blocked" and not any(status[b] != "closed" for b in blockers):
            state = "blocked"
        elif state in ("open", "closed", "in_progress", "blocked"):
            state = ""
        if state:
            facts.append(f"State before: {state}")
            seen["state"] += 1

        title = " ".join(t.title.split())
        if len(title) > TITLE:
            facts.append(f"Whole title: {title}")
            title = title[:TITLE - 1] + "…"
            seen["title"] += 1

        labels = [f"P{min(max(t.priority, 0), 4)}", *(["in_progress"] if t.status == "in_progress" else [])]
        for label in t.labels:
            if label.casefold() in RESERVED:
                facts.append(f"Label: {label}")
                seen["reserved"] += 1
                continue
            if len(label) > LABEL:
                facts.append(f"Whole label: {label}")
                label = label[:LABEL - 1] + "…"
                seen["label"] += 1
            if label.casefold() not in {x.casefold() for x in labels}:
                labels.append(label)

        parts.append("---\n\n" + "\n".join(filter(None, facts)))
        whole = "\n\n".join(filter(None, parts))
        body, *more = _pieces(_quiet(whole))
        rest = [f"*The text, continued ({n}).*\n\n{piece}" for n, piece in enumerate(more, 2)]
        if more:
            body += "\n\n*The text goes on in the first comments.*"
            seen["long"] += 1
        said = False
        for c in comments:
            said |= _quiet(c.text) != c.text
            pieces = _pieces(_quiet(c.text))
            for n, piece in enumerate(pieces, 1):
                part = f" (part {n} of {len(pieces)})" if len(pieces) > 1 else ""
                rest.append(f"**{c.author or 'unknown'}**, {c.created[:16].replace('T', ' ')}{part}\n\n{piece}")
            seen["long"] += len(pieces) > 1
        seen["mention"] += said or _quiet(whole) != whole
        out[t.id] = Draft(title, f"{body}\n\n{OLD_ID}{t.id}", rest, labels, t.status == "closed", blockers)
    return out, _changes(out, seen, left)


def _changes(out: dict[str, Draft], seen: Counter[str], left: Counter[str]) -> list[str]:
    lines = ["the issues are new: they carry today's date and your GitHub login; who wrote a comment and when stands in its text",
             "what GitHub has no field for, such as design, notes, type, assignee and dates, is written into the text"]
    lines += [text.format(seen[key]) for key, text in (
        ("unlinked", "{} dependencies of other kinds than blocking, or on tasks that are not there, are named in the text, not linked"),
        ("state", "{} tasks have a state GitHub does not have: open there, the state is in the text"),
        ("title", "{} titles are too long: shortened, the whole one is in the text"),
        ("label", "{} labels are too long: shortened, the whole one is in the text"),
        ("reserved", "{} labels look like a priority or a state: named in the text, not set"),
        ("long", "{} texts are too long for one: they go on in further comments"),
        ("mention", "{} tasks name somebody with @: broken up so that GitHub notifies nobody"),
        ("signed", "{} tasks name the cl9 project that left them: the name is taken out"),
    ) if seen[key]]
    if left:
        lines.append("not carried over: " + ", ".join(f"{k} (of {n} tasks)" for k, n in sorted(left.items())))
    writes = sum(1 + len(d.comments) + d.closed + len(d.blockers) for d in out.values())
    if writes > AN_HOUR:
        lines.append(f"about {writes} things are created, and GitHub allows about {AN_HOUR} an hour: it will stop, and the same command goes on later")
    return lines
