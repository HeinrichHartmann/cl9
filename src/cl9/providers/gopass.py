"""Secrets in gopass (ADR 0023): one store for each project, in `.cl9/gopass`, encrypted with age. Its own agent holds the key in
memory after `cl9 secret unlock`; after a reboot it is locked again. cl9 never prints a secret and never puts one on a command line."""

from __future__ import annotations

import shlex
from collections.abc import Sequence
from pathlib import Path

from ..parts import Difference, PartError, Secrets
from .process import CompletedProcess, Timeout, capture

STORE = Path(".cl9/gopass")
QUIET = ("GOPASS_NO_NOTIFY=1", "GOPASS_NO_REMINDER=1")
# the store, the number of secrets, then variable and entry of each, then the command. An entry that is not there is left out
WITH = ('export GOPASS_HOMEDIR="$1" GOPASS_NO_NOTIFY=1 GOPASS_NO_REMINDER=1; n=$2; shift 2; while [ "$n" -gt 0 ]; do '
        'v=$(gopass show -o "$2" 2>/dev/null </dev/null) && export "$1=$v"; shift 2; n=$((n-1)); done; unset v; exec "$@"')
# the passphrase comes on stdin: a command line can be read by everybody
PASSPHRASE = 'IFS= read -r p; export GOPASS_AGE_PASSWORD="$p"; exec "$@"'


class Gopass(Secrets):
    def needs(self) -> list[str]:
        return ["gopass"]

    def diff(self) -> list[Difference]:
        if not self._exists():
            return [Difference("error", "no store for secrets yet: `cl9 secret unlock` makes one, with the passphrase you give it")]
        out = [Difference("warn", "the secrets are locked: `cl9 secret unlock`")] if self._locked() else []
        there = self._gopass("ls", "--flat").stdout.split()
        return out + [Difference("warn", f"missing: {s.name}. {s.hint} Then, in the project: `cl9 run -- gopass insert -f {s.name}`")
                      for s in self.project.wanted() if s.name not in there]

    def fix(self) -> None:
        """Nothing: a store needs a passphrase, and a secret somebody who has it."""

    def help(self) -> str:
        given = ", ".join(f"`{s.var}` (`{s.name}`)" for s in self.project.wanted())
        return ("- Secrets: this project's own gopass store. " + (f"Set in your environment at the start, when they are there: {given}. " if given else "")
                + "Others: `gopass ls`, `gopass show -o NAME`. Never print one, and never write one into a file, a message or a command line. "
                "When one is missing or the store is locked, ask the owner.")

    def argv(self, command: Sequence[str]) -> list[str]:
        pairs = [x for s in self.project.wanted() for x in (s.var, s.name)]
        return ["sh", "-c", WITH, "sh", str(self.project.path / STORE), str(len(pairs) // 2), *pairs, *command]

    def ready(self) -> None:
        if not self._exists():
            raise PartError("no store for secrets yet: `cl9 secret unlock`")
        if self._locked():
            raise PartError("the secrets are locked: `cl9 secret unlock`")

    def unlock(self, passphrase: str) -> None:
        """Make the store with this passphrase when there is none."""
        store = str(self.project.path / STORE)
        if not self._exists():
            print(f"  create {STORE}")
            self._must("cannot make the store", self._call(["mkdir", "-p", "-m", "700", store]))
            self._must("cannot set up gopass", self._gopass("config", "age.agent-enabled", "true"))
            name = self.project.spec.name
            self._must("cannot make the store", self._gopass("--yes", "setup", "--crypto", "age", "--storage", "fs", "--name", name,
                                                             "--email", "cl9@localhost", passphrase=passphrase))
        elif self._gopass("age", "agent", "status").returncode != 0:  # after a reboot its socket is still there, and in the way
            self._call(["rm", "-f", f"{store}/.run/gopass-age-agent.sock"])
        self._must("not unlocked", self._gopass("age", "agent", "unlock", passphrase=passphrase))

    def lock(self) -> None:
        if self._exists():
            self._must("not locked", self._gopass("age", "agent", "lock"))

    # ---- gopass, as whoever the project runs as -----------------------------------------------------

    def _exists(self) -> bool:
        return self._call(["test", "-e", str(self.project.path / STORE / ".config/gopass/age/identities")], plain=True).returncode == 0

    def _locked(self) -> bool:
        r = self._gopass("age", "agent", "status")
        return r.returncode != 0 or "(locked)" in r.stdout + r.stderr

    def _gopass(self, *args: str, passphrase: str = "") -> CompletedProcess[str]:
        command = ["env", f"GOPASS_HOMEDIR={self.project.path / STORE}", *QUIET, "gopass", *args]
        return self._call(["sh", "-c", PASSPHRASE, "sh", *command] if passphrase else command, passphrase + "\n" if passphrase else "")

    def _call(self, command: list[str], input: str = "", plain: bool = False) -> CompletedProcess[str]:
        try:
            return capture(command if plain else self.project.environment.argv(command), cwd=self.project.path, input=input, timeout=60)
        except Timeout:
            raise PartError(f"no answer within 60 s: {shlex.join(command[:6])}") from None

    @staticmethod
    def _must(what: str, r: CompletedProcess[str]) -> None:
        if r.returncode != 0:
            said = (r.stderr or r.stdout).strip().splitlines()
            raise PartError(f"{what}: {'wrong passphrase' if 'incorrect passphrase' in r.stderr else said[-1] if said else 'failed'}")
