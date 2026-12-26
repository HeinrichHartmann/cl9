"""`cl9 init`: create what is missing and register the project. Refuses when a manifest exists."""

from __future__ import annotations

import uuid
from pathlib import Path

from . import index
from .actions import Action
from .manifest import MANIFEST, Main, Manifest
from .parts import Plan
from .project import Project


class AlreadyInitialised(Exception):
    pass


def plan(root: Path, *, name: str, type: str, parent: str = "", harness: str = "claude",
         session: str = "", resume_args: str = "", tasks: str = "beads",
         screen_manager: str = "herdr", editor: str = "", storage: str = "git") -> tuple[Project, Plan]:
    root = root.resolve()
    if (root / MANIFEST).exists():
        raise AlreadyInitialised(f"{root} is already a cl9 project; use `cl9 doctor --fix`")
    m = Manifest(name=name, type=type, parent=parent, uuid=str(uuid.uuid4()), main=Main(harness=harness, session=session),
                 screen_manager=screen_manager, screen_editor=editor, tasks_provider=tasks, storage=storage)
    project = Project(root, m)
    project.storage.declare()
    if session:
        m.main.resume = project.agent.resume_argv(session, resume_args)

    def apply() -> None:
        idx = index.load()
        m.id = idx.next_id
        (root / MANIFEST).parent.mkdir(parents=True, exist_ok=True)
        project.save()  # manifest first: a failed init leaves no dangling index entry
        idx.register(m.uuid, root)
        idx.save()

    return project, [Action("create", str(MANIFEST), f"{name} ({type}); registers the project", apply),
                     *(a for a in project.plan() if not a.repair)]
