"""Standard 6 -> 7: `cl9.toml` is laid out after Kubernetes manifests (ADR 0034). Also the text of a version 7 manifest
(`render`), and what an older one says in its terms (`convert`), which is how a project not yet migrated is read."""

from __future__ import annotations

import json
import os
import re
import shutil
import tomllib
from pathlib import Path

MANIFEST = Path("cl9.toml")
BRIEF = Path("AGENTS.md")
PLACEHOLDER = "What this project is, its goal and its boundary (in scope / out of scope), and why it matters."  # of the template
WHAT = "standard 6 -> 7: cl9.toml is laid out like a Kubernetes manifest, defaults are comments, the purpose is in it"
MODULES = ("agent", "screen", "tasks", "storage", "secrets", "environment", "isolation", "snapshot", "tools")
TOP = ("standard", "uuid", "name", "type", "parent", "labels", *MODULES)  # what version 6 had
KEYS = {"agent": ("provider", "args"), "screen": ("manager", "space", "editor", "wrap"), "tasks": ("provider",),
        "storage": ("provider", "visibility", "pages"), "secrets": ("provider",), "environment": ("provider",),
        "isolation": ("provider", "preset"), "snapshot": ("provider", "location"), "tools": ("cli",)}


# ---- the text -----------------------------------------------------------------------------------

def _q(s: str) -> str:
    return json.dumps(s, ensure_ascii=False).replace("\x7f", "\\u007f")


def _value(v: object) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, str):
        return _q(v)
    if isinstance(v, list):
        return "[" + ", ".join(map(_value, v)) + "]"
    return str(v)


def key(k: str) -> str:
    return k if re.fullmatch(r"[A-Za-z0-9_-]+", k) else _q(k)


def assignment(k: str, v: object) -> str:
    """`k = v`, a text of several lines as the manifest writes it."""
    if isinstance(v, str) and "\n" in v.strip("\n"):
        body = "\n".join(_q(line)[1:-1] for line in v.rstrip("\n").split("\n"))
        return f'{key(k)} = """\n{body}\n"""'
    return f"{key(k)} = {_value(v)}"


def prune(data: dict) -> dict:
    """Only what is written as a value: what is empty, and `secrets = none`, are defaults (ADR 0034 §2)."""
    empty = ("", [], None)
    meta = data["metadata"]
    spec = {}
    for name, table in data["spec"].items():
        kept = {k: v for k, v in table.items() if v not in empty}
        if name == "secrets" and kept.get("provider") == "none":
            del kept["provider"]
        if kept:
            spec[name] = kept
    labels = {k: v for k, v in meta["labels"].items() if not (k == "parent" and v == "")}
    out = {k: v for k, v in meta.items() if k != "labels" and not (k == "purpose" and v == "")}
    return {"apiVersion": data["apiVersion"], "kind": data["kind"], "metadata": {**out, "labels": labels}, "spec": spec}


def _line(text: str, comment: str) -> str:
    if "\n" in text or not comment:
        return text + "\n"
    return f"{text.ljust(29)} # {comment}\n"


def _table(name: str, table: dict, options: list[tuple[str, str, str]]) -> str:
    """A module's table: its values, and each option that has none as a commented example; all commented when it has no value.
    `options`: key, the example's value as TOML, what it means."""
    shown = "".join(_line(assignment(k, table[k]), c) if k in table else _line(f"# {k} = {example}", c) for k, example, c in options)
    return f"\n[spec.{name}]\n{shown}" if table else f"\n# [spec.{name}]\n{shown}"


def render(data: dict) -> str:
    """The whole text of a version 7 manifest."""
    data = prune(data)
    meta, spec = data["metadata"], data["spec"]
    labels = meta["labels"]
    out = (f"# cl9 project manifest (see `cl9 doctor`); commit it\n"
           f"apiVersion = {_q(data['apiVersion'])}\n"
           f"kind = {_q(data['kind'])}\n"
           f"\n[metadata]\n"
           + _line(assignment("uuid", meta.get("uuid", "")), "identity, never changes")
           + f"{assignment('name', meta.get('name', ''))}\n"
           + (assignment("purpose", meta["purpose"]) + "\n" if "purpose" in meta else
              '# purpose = """\n# What this project is for, in a few lines: every agent reads it.\n# """\n'))
    out += "\n[metadata.labels]\n" + _line(assignment("type", labels.get("type", "")),
                                           "development | project | domain | operations | research | publishing")
    status = "active | inactive: `cl9 activate`, `cl9 deactivate`"
    out += _line(assignment("status", labels["status"]) if "status" in labels else '# status = "active"', status)
    out += _line(assignment("parent", labels["parent"]) if "parent" in labels else '# parent = "NAME"', "advisory: who it reports to")
    out += "".join(assignment(k, v) + "\n" for k, v in labels.items() if k not in ("type", "status", "parent"))
    out += _table("agent", spec.get("agent", {}), [("provider", '"claude"', "claude | opencode"),
                                                   ("args", '["--model", "opus"]', "its flags at every start")])
    out += _table("screen", spec.get("screen", {}), [("manager", '"herdr"', "herdr | tmux | none"),
                                                     ("space", '"NAME"', "the Herdr space's name; default: the project's name")])
    out += _table("tasks", spec.get("tasks", {}), [("provider", '"beads"', "github | beads | todoist | linear | none")])
    storage = spec.get("storage", {})
    github = [("visibility", '"private"', "private | public; applied by `cl9 doctor --fix`"),
              ("pages", "true", "publish site/ to GitHub Pages, public even for a private repo")]
    out += _table("storage", storage, [("provider", '"git"', "github | git | none"),
                                       *(o for o in github if storage.get("provider") == "github" or o[0] in storage)])
    out += _table("secrets", spec.get("secrets", {}), [("provider", '"envdir"', "none (default) | envdir: one file each in secrets/")])
    out += _table("environment", spec.get("environment", {}),
                  [("provider", '"mise"', "direnv | mise; default: direnv, mise with unix-user")])
    out += _table("isolation", spec.get("isolation", {}),
                  [("provider", '"nono"', "none | nono | unix-user; default: the node's"),
                   ("preset", '"global-read"', "nono: project (default) | global-read; for the first .cl9/nono.json only")])
    out += _table("snapshot", spec.get("snapshot", {}),
                  [("provider", '"restic"', "none | restic; default: restic where there is a location"),
                   ("location", '"s3:https://ENDPOINT/BUCKET"', "default: the node's [snapshot] location")])
    out += _table("tools", spec.get("tools", {}), [("cli", '["gh", "jq"]', "must be on PATH inside the sandbox")])
    return out


# ---- from version 6 -----------------------------------------------------------------------------

def convert(data: dict) -> dict:
    """What a manifest of standard 6 or older says, laid out as version 7. Wrong shapes raise as reading them would."""
    agent = data.get("agent") or {"provider": data.get("master", {}).get("harness", "claude")}  # before standard 4
    labels = dict(data.get("labels", {}))
    spec = {name: {k: v for k, v in dict(data[name]).items() if k in KEYS[name] and k not in ("editor", "wrap")}
            for name in MODULES if name in data}
    spec["agent"] = {k: v for k, v in dict(agent).items() if k in KEYS["agent"]}
    meta = {"uuid": data.get("uuid", ""), "name": data.get("name", ""),
            "labels": {"type": data.get("type", ""), "parent": data.get("parent", ""), **labels}}
    return {"apiVersion": "cl9/v7", "kind": "Project", "metadata": meta, "spec": spec}


def _dropped(data: dict) -> list[str]:
    out = [k for k in data if k not in (*TOP, "master")]
    out += [f"{name}.{k}" for name in MODULES if isinstance(data.get(name), dict) for k in data[name] if k not in KEYS[name]]
    return out


def _purpose(root: Path) -> str:
    """The text of the `## Purpose` section of AGENTS.md, up to the next `## `; empty when there is none of its own."""
    try:
        text = (root / BRIEF).read_text()
    except (OSError, UnicodeDecodeError):
        return ""
    found = re.search(r"^## +Purpose[ \t]*\n(.*?)(?=^##? |\Z)", text, re.MULTILINE | re.DOTALL)
    said = found[1].strip() if found else ""
    return "" if said == PLACEHOLDER else said


def run(root: Path) -> None:
    path = root / MANIFEST
    data = tomllib.loads(path.read_text())
    if "apiVersion" in data:
        return
    labels = data.get("labels", {})
    for k in ("type", "parent"):
        if k in labels and labels[k] != data.get(k, ""):
            raise RuntimeError(f"{path} has `{k}` twice, with two values (also under [labels]): remove one, then again")
    new = convert(data)
    if purpose := _purpose(root):
        new["metadata"]["purpose"] = purpose + "\n"
    text = render(new)
    if tomllib.loads(text) != prune(new):
        raise RuntimeError(f"cannot rewrite {path}: write its values as cl9 does, then again")
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(text)
    shutil.copymode(path, tmp)
    os.replace(tmp, path)
    name = data.get("name", root.name)
    if purpose:
        print(f"  {name}: copied the purpose from `## Purpose` of {BRIEF} into {MANIFEST} (the section stays)")
    screen = data.get("screen", {})
    for k, why in (("wrap", "the master's command line gets no prefix any more"), ("editor", "nothing read it")):
        if screen.get(k):
            print(f"  {name}: dropped `screen.{k}`, which said {json.dumps(screen[k], default=str)}: {why}")
    if lost := [k for k in _dropped(data) if k not in ("screen.editor", "screen.wrap")]:
        print(f"  {name}: not carried over, cl9 does not know them: {', '.join(lost)} (the old file is in .cl9/local/backups)")
