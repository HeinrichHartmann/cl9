"""`cl9 init`: write the manifest, then add whatever is missing. Never overwrites."""

from __future__ import annotations

from pathlib import Path

from . import steps
from .actions import Action
from .manifest import MANIFEST, Main, Manifest, ManifestError, default_resume


def plan(root: Path, *, name: str, type: str, parent: str = "", harness: str = "claude",
         session: str = "", resume_args: str = "") -> tuple[Manifest, list[Action]]:
    root = root.resolve()
    acts: list[Action] = []
    try:
        m = Manifest.load(root)
        acts.append(Action("skip", str(MANIFEST), f"exists ({m.name}, {m.type})"))
    except ManifestError:
        m = Manifest(name=name, type=type, parent=parent,
                     main=Main(harness=harness, session=session,
                               resume=default_resume(harness, session, resume_args)))
        path, text = root / MANIFEST, m.to_toml()

        def apply() -> None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)

        acts.append(Action("create", str(MANIFEST), f"{name} ({type})", apply))
    return m, acts + steps.plan(root, m, steps.INIT_STEPS)
