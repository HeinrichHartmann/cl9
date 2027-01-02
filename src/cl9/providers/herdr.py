"""The screen in Herdr, through its CLI `hc`. Argv builders are separate so tests can assert them."""

from __future__ import annotations

import contextlib
import json
import re
from collections.abc import Sequence

from .. import env
from ..parts import ScreenError
from .process import Timeout, capture
from .terminals import TIMEOUT, Terminals


class Herdr(Terminals):
    def _space(self) -> str:
        """`[screen] space`, else a slug of the project name (lowercase, [a-z0-9-])."""
        spec = self.project.spec
        return spec.screen_space or re.sub(r"[^a-z0-9]+", "-", spec.name.lower()).strip("-") or "cl9"

    def _run_argv(self, command: Sequence[str]) -> list[str]:
        spec, space = self.project.spec, self._space()
        mark = self.project.node.mark
        shown = f"{mark} {space}" if mark else space  # the space's name in Herdr; the tab keeps the plain slug
        return [env.hc(), "run", "--bg", "--no-parent", "--outlive-parent", "--keep", "--name", self._name(),
                "--cwd", str(self.project.path), "--label", f"cl9.project={spec.uuid}",
                "--label", f"herdr.space={shown}", "--label", f"herdr.tab={space}-master", "--", *command]

    def terminals(self) -> list[str]:
        """Live terminals on this machine that carry the project's label."""
        try:
            r = capture([env.hc(), "ls", "--json", "--label", f"cl9.project={self.project.spec.uuid}"], timeout=TIMEOUT)
            if r.returncode != 0:
                raise ScreenError(f"hc ls failed: {r.stderr.strip()}")
            found = json.loads(r.stdout)["terminals"]
            return [t["name"] for t in found if "/" not in t.get("address", "") and self._ours(t.get("name") or "")]
        except OSError as e:
            raise ScreenError(f"cannot run hc: {e}") from None
        except Timeout:
            raise ScreenError(f"hc did not answer within {TIMEOUT} s") from None
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            raise ScreenError(f"cannot read what hc ls says: {type(e).__name__}: {e}") from None

    def run(self, command: Sequence[str]) -> None:
        self._launch("hc run", self._run_argv(command))

    def _send_argv(self, terminal: str, text: str) -> list[str]:
        return [env.hc(), "send", terminal, text]

    def close(self, terminal: str) -> None:
        """End it and take it out of Herdr, with its pane: its tab, and the space, go when nothing else is in them."""
        ok, err = self._call([env.hc(), "kill", terminal], timeout=TIMEOUT)
        if not ok:
            raise ScreenError(f"hc kill failed: {err}")
        with contextlib.suppress(ScreenError):  # it has ended; a Herdr that keeps it listed as finished does no harm
            self._call([env.hc(), "rm", terminal], timeout=TIMEOUT)

    def send(self, terminal: str, text: str) -> None:
        """`hc send` pastes the text and presses enter itself."""
        ok, err = self._call(self._send_argv(terminal, text), timeout=TIMEOUT)
        if not ok:
            raise ScreenError(f"hc send failed: {err}")
