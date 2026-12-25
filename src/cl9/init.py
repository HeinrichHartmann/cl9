"""`cl9 init`: create what is missing and register the project. Refuses when a manifest exists."""

from __future__ import annotations

import uuid
from pathlib import Path

from . import index, steps
from .actions import Action
from .manifest import MANIFEST, Main, Manifest, default_resume


class AlreadyInitialised(Exception):
    pass


def plan(root: Path, *, name: str, type: str, parent: str = "", harness: str = "claude",
         session: str = "", resume_args: str = "", tasks_provider: str = "beads",
         screen_manager: str = "herdr", editor: str = "", storage: str = "git") -> tuple[Manifest, list[Action]]:
    root = root.resolve()
    if (root / MANIFEST).exists():
        raise AlreadyInitialised(f"{root} is already a cl9 project; use `cl9 doctor --fix`")
    m = Manifest(name=name, type=type, parent=parent, uuid=str(uuid.uuid4()),
                 main=Main(harness=harness, session=session, resume=default_resume(harness, session, resume_args)),
                 screen_manager=screen_manager, screen_editor=editor, tasks_provider=tasks_provider,
                 storage=storage, visibility="private" if storage == "github" else "", pages=False if storage == "github" else None)

    def apply() -> None:
        idx = index.load()
        m.id = idx.next_id
        (root / MANIFEST).parent.mkdir(parents=True, exist_ok=True)
        m.save(root)  # manifest first: a failed init leaves no dangling index entry
        idx.register(m.uuid, root)
        idx.save()

    return m, [Action("create", str(MANIFEST), f"{name} ({type}); registers the project", apply)] \
        + steps.plan(root, m, steps.INIT_STEPS)
