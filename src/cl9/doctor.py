"""`cl9 doctor`: check a project against the standard."""

from __future__ import annotations

from pathlib import Path

from . import section, skills
from .manifest import Manifest, ManifestError
from .parts import ERROR, INFO, OK, WARN, Finding, Findings
from .project import Project

RANK = {ERROR: 0, WARN: 1, INFO: 2, OK: 3}


def run(root: Path) -> Findings:
    root = root.resolve()
    try:
        return Project.load(root).check()
    except ManifestError as e:  # what can be said without one, against the defaults
        p = Project(root, Manifest(name="", type="", storage=""))
        return [Finding(ERROR, "manifest", str(e), "cl9 init"), *section.check_brief(root), *p.wiki.check(), *p.tasks.check(),
                *p.check_tools(), *p.storage.check()]


def check_skill() -> Findings:
    sev, msg = skills.status()
    return [Finding(sev, "skill", msg, "cl9 skill install" if sev != OK else "")]


def worst(findings: Findings) -> str:
    return min((f.severity for f in findings), key=RANK.__getitem__, default=OK)
