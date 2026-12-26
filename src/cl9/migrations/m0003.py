"""Standard 2 -> 3: record where the project is stored (`[storage] provider`), as found. No network.

Visibility and Pages stay unset, so cl9 leaves them on GitHub as they are until someone declares them."""

from __future__ import annotations

import re
import subprocess
import tomllib
from pathlib import Path

from ..actions import Action

MANIFEST = Path(".cl9") / "project.toml"


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], check=False, capture_output=True, text=True).stdout.strip()


def _found(root: Path) -> str:
    top = _git(root, "rev-parse", "--show-toplevel")
    if not top or Path(top).resolve() != root.resolve():  # no repo, or a folder of another project's repo
        return "none"
    return "github" if re.search(r"github\.com[:/][^/\s]+/[^/\s]+$", _git(root, "config", "--get", "remote.origin.url").rstrip("/")) else "git"


def plan(root: Path) -> list[Action]:
    path = root / MANIFEST

    def apply() -> None:
        text = re.sub(r"^standard\s*=\s*\d+", "standard = 3", path.read_text(), count=1, flags=re.MULTILINE)
        if "storage" not in tomllib.loads(text):
            text = text.rstrip("\n") + f'\n\n[storage]\nprovider = "{_found(root)}"\n'
        path.write_text(text)

    return [Action("rewrite", str(MANIFEST), f"standard 2 -> 3: storage {_found(root)}", apply, [path])]
