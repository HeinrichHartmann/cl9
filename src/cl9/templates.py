"""Files `cl9 init` delivers. Placeholders: {name}, {type}, {today}."""

from __future__ import annotations

from importlib import resources

BRIEF_SECTIONS = ("Purpose", "Reports to", "Where things live", "How to work here", "Rules")

FILES = (
    "AGENTS.md",
    "wiki/index.md",
    "wiki/schemas/page.schema.json",
)


def render(rel: str, **values: str) -> str:
    text = resources.files("cl9").joinpath("templates", rel).read_text()
    if rel.endswith(".json"):
        return text
    for k, v in values.items():
        text = text.replace("{" + k + "}", v)
    return text
