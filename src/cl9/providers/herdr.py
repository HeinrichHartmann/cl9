"""The screen in Herdr, through its CLI `hc`. Argv builders are separate so tests can assert them."""

from __future__ import annotations

import contextlib
import json
import re
import time
from collections.abc import Sequence

from .. import env
from ..parts import Difference, ScreenError
from .process import Timeout, capture
from .terminals import TIMEOUT, Terminals

PLACED = 10  # seconds a new terminal has to show up in its space, so that it can be named


class _NotPlaced(Exception):
    """The terminal has no space yet."""


class Herdr(Terminals):
    def _space(self) -> str:
        """`[spec.screen] space`, else a slug of the project name (lowercase, [a-z0-9-])."""
        spec = self.project.spec
        return spec.screen_space or re.sub(r"[^a-z0-9]+", "-", spec.name.lower()).strip("-") or "cl9"

    def _shown(self) -> str:
        """The space's name in Herdr: the node's mark, a dot, the slug (`cl9 · penny`). Herdr's app draws a space's icon from the
        first character, so the mark is a word, not an emoji that would show twice. The tab keeps the plain slug."""
        mark, space = self.project.node.mark, self._space()
        return f"{mark} · {space}" if mark else space

    def _run_argv(self, command: Sequence[str]) -> list[str]:
        spec, space, shown = self.project.spec, self._space(), self._shown()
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
        with contextlib.suppress(ScreenError):  # the name is kept right by the next start or `doctor --fix` too
            self._rename(wait=PLACED)

    def _misnamed(self, placed: bool = False) -> dict[str, str]:
        """The project's spaces whose shown name is not what it should be: space id, the name shown now. Herdr keeps a space's
        name once it has one, whatever label a new terminal brings, so cl9 renames it (#227)."""
        shown, out = self._shown(), {}
        for t in self.terminals():
            r = capture([env.hc(), "get", t, "--json"], timeout=TIMEOUT)
            if r.returncode != 0:
                raise ScreenError(f"hc get failed: {r.stderr.strip()}")
            try:
                labels = json.loads(r.stdout)["labels"]
                space, now = labels["herdr.space"], labels.get("where", "").split(" / ")[0]
            except (ValueError, KeyError, TypeError, AttributeError):
                continue  # not one cl9 placed in a space
            if placed and not now:
                raise _NotPlaced
            if now != shown:
                out[space] = now
        return out

    def _rename(self, wait: float = 0) -> None:
        """`wait`: seconds to give a terminal just started to be placed in its space. Renamed before that, Herdr names the
        new space after the folder."""
        deadline = time.monotonic() + wait
        while True:
            try:
                wrong = self._misnamed(placed=wait > 0)
                if wait and not self.terminals():
                    raise _NotPlaced
                break
            except _NotPlaced:
                if time.monotonic() >= deadline:
                    return
                time.sleep(0.25)
        for space in wrong:
            ok, err = self._call([env.herdr_app(), "do", "space.rename", "--id", space, "--name", self._shown()], timeout=TIMEOUT)
            if not ok:
                raise ScreenError(f"herdr-app space.rename failed: {err}")

    def diff(self) -> list[Difference]:
        try:
            wrong = self._misnamed()
        except ScreenError:
            return []  # Herdr is not running here: nothing to name
        return [Difference("warn", f"the Herdr space shows {now!r}, not {self._shown()!r}: `cl9 doctor --fix`")
                for now in wrong.values()]

    def fix(self) -> None:
        try:
            wrong = self._misnamed()
        except ScreenError:
            return  # Herdr is not running here: nothing to name
        if wrong:
            print(f"  rename the Herdr space to {self._shown()!r}")
            try:
                self._rename()
            except ScreenError as e:
                print(f"  cannot name the Herdr space: {e}")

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
