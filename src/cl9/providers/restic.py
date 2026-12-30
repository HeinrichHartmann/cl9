"""Backups with restic (ADR 0028): one repository for each project, `<location>/<uuid>`.

restic runs as the user the project runs as, so it reads all of the project and needs no new rights. It gets everything secret by
its environment: the secret `BACKUP_X` becomes `X`, the other secrets are taken away, and so is what the environment would say
about restic's repository, its password or a key. Nothing secret is on a command line or in what cl9 writes.

The paths in a snapshot are relative to the project's folder, because restic runs in it and backs up `.`: a restore puts the files
right into the target. What is outside of the folder comes along in `.cl9/backup/`, which is there for the run only."""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import shlex
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from .. import env, migration
from ..manifest import LOCAL_DIR, backup_secrets, location_problem
from ..parts import NO_SECRETS, Backup, Difference, PartError, Snapshot
from . import account
from .process import CompletedProcess, attach, capture

RECORD = LOCAL_DIR / "backup.json"  # the last run, for `diff`: {time, error, done: time of the last that worked}
OLD = 8  # days
NO_REPOSITORY, WRONG_PASSWORD, INCOMPLETE = 10, 12, 3  # exit codes of restic, the first two since 0.17
UNSET = ("RESTIC_REPOSITORY", "RESTIC_REPOSITORY_FILE", "RESTIC_PASSWORD", "RESTIC_PASSWORD_FILE", "RESTIC_PASSWORD_COMMAND", "RESTIC_KEY_HINT",
         "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN", "AWS_PROFILE")
# $1 the repository; then the names to remove, `--`, the names of the BACKUP_ variables, `--` and the command
MAP = f'''r=$1; shift
unset {" ".join(UNSET)}
while [ "$1" != -- ]; do unset "$1"; shift; done; shift
while [ "$1" != -- ]; do eval "export ${{1#BACKUP_}}=\\"\\$$1\\""; unset "$1"; shift; done; shift
export RESTIC_REPOSITORY="$r"
exec "$@"'''
# texts that come along, such as an export of the tickets, are written here first: they are too large for a command line
ALONG = f"{LOCAL_DIR}/along"
CLEAR = f'cd -P "$1" && rm -rf {ALONG} && mkdir -p {ALONG}'
PUT = f'cd -P "$1" && cat > {ALONG}/"$2"'
# $1 the project's folder; then `NAME PATH` for what comes along, `--` and the command
STAGE = '''cd -P "$1" || exit 1
shift
s=.cl9/backup
rm -rf "$s" && mkdir -p "$s" || exit 1
trap 'rm -rf "$s"' EXIT
trap 'exit 130' HUP INT TERM
while [ "$1" != -- ]; do
  if [ -d "$2" ]; then mkdir "$s/$1" && cp -Rp "$2/." "$s/$1/" || exit 1
  elif [ -e "$2" ]; then cp "$2" "$s/$1" || exit 1
  fi
  shift 2
done
shift
"$@"'''
# how much the first backup would take: the same run, without writing, into a repository that is thrown away
SIZE = '''t=$(mktemp -d) || exit 1
trap 'rm -rf "$t"' EXIT
export RESTIC_REPOSITORY="$t"
"$1" --no-cache init >/dev/null && "$@" --no-cache --dry-run'''
# $1 the target, then the command. `.cl9/restored`, because the next backup makes `.cl9/backup` anew
RESTORE = '''t=$1; shift
mkdir -p "$t" && [ -r "$t" ] && there=$(ls -A "$t") && [ -z "$there" ] || { echo "cl9: $t is not a new or empty folder" >&2; exit 1; }
"$@" --target "$t" || exit
[ -d "$t/.cl9/backup" ] || exit 0
mkdir -p "$t/.cl9/restored" && cp -Rp "$t/.cl9/backup/." "$t/.cl9/restored/" && rm -rf "$t/.cl9/backup"'''


class Restic(Backup):
    def diff(self) -> list[Difference]:
        out = [Difference("error", f"cannot back up: {text}") for text in self._missing()]
        last = self._last()
        if last.get("error"):
            out.append(Difference("warn", f"the last backup failed ({last.get('time', '')[:16]}): {last['error']}"))
        if not last.get("done"):
            out.append(Difference("warn", "no backup yet: `cl9 backup create`"))
        elif not last.get("error") and _age(last["done"]) > dt.timedelta(days=OLD):
            out.append(Difference("warn", f"the last backup is older than {OLD} days ({last['done'][:10]}): `cl9 backup create`"))
        return out

    def fix(self) -> None:
        """Nothing: the secrets are the owner's to give, and a backup is made when somebody asks for it."""

    def help(self) -> str:
        return ("- Backup: `cl9 backup create | list | check` (restic). Its password and keys are the owner's (`BACKUP_…` secrets): "
                "when one is missing, ask. Deleting backups is the owner's.")

    def needs(self) -> list[str]:
        return [env.restic()]

    def create(self, paths: Mapping[str, Path | str], exclude: Sequence[str], agree: Callable[[int], None]) -> Snapshot:
        self._ready()
        (self.project.path / LOCAL_DIR).mkdir(parents=True, exist_ok=True)
        with migration.locked(self.project.path / LOCAL_DIR / "backup.lock", wait=False) as mine:
            if not mine:
                raise PartError("a backup of this project is running")
            try:
                snapshot = self._create(paths, exclude, agree)
            except PartError as e:
                self._note(str(e))
                raise
            self._note("")
        return snapshot

    def list(self) -> Sequence[Snapshot]:
        self._ready()
        r = self._capture([env.restic(), "snapshots", "--json"])
        if r.returncode == NO_REPOSITORY:
            return []
        self._ok(r)
        try:
            found = [Snapshot(s["id"], s["time"], s.get("summary", {}).get("total_bytes_processed", 0)) for s in json.loads(r.stdout) or []]
        except (ValueError, KeyError, TypeError, AttributeError):
            raise PartError("restic did not list the snapshots as expected") from None
        return sorted(found, key=lambda s: dt.datetime.fromisoformat(s.time))

    def restore(self, id: str, target: Path) -> None:
        self._ready()
        self._shown(["sh", "-c", RESTORE, "sh", str(target), env.restic(), "restore", id], "restore")

    def check(self) -> None:
        self._ready()
        self._shown([env.restic(), "check", "--read-data-subset=5%"], "check")

    def drop(self, id: str) -> None:
        self._ready()
        self._shown([env.restic(), "forget", "--prune", id], "drop")

    def run(self, args: Sequence[str]) -> int:
        self._ready()
        return self._attach([env.restic(), *args])

    # ---- what it needs ----------------------------------------------------------------------------

    def _missing(self) -> list[str]:
        """All that stands between this project and a backup, each with what to do. A location that is there and wrong is the
        manifest's own check."""
        out = [] if self.project.spec.backup_location else ['there is no location: set `backup.location` in .cl9/project.toml']
        if not self.project.environment.has(env.restic()):
            out.append(f"the program `{env.restic()}` is not installed: restic 0.17 or newer")
        try:
            there = self.project.secrets.names()
        except PartError as e:
            return [*out, f"the secrets cannot be listed: {e}"]
        if there is None:
            out.append(NO_SECRETS)
        name = shlex.quote(self.project.spec.name)
        return out + [f"the secret {s} is missing; the owner sets it: cl9 -p {name} secrets set {s}"
                      + ("   # from your password manager; without it nobody can restore" if s == "BACKUP_RESTIC_PASSWORD" else "")
                      for s in backup_secrets(self.project.spec.backup_location) if s not in (there or [])]

    def _ready(self) -> None:
        location = self.project.spec.backup_location
        problem = location_problem(location) if location else ""
        if missing := ([f"{problem}: set it in .cl9/project.toml"] if problem else []) + self._missing():
            raise PartError("cannot back up yet:\n" + "\n".join(f"  {m}" for m in missing))
        if not re.fullmatch(r"[0-9a-fA-F-]{36}", self.project.spec.uuid):
            raise PartError("the project has no uuid: `cl9 doctor --fix`")

    # ---- restic -----------------------------------------------------------------------------------

    def _line(self, command: Sequence[str]) -> list[str]:
        names = self.project.secrets.names() or []
        ours = [n for n in names if re.fullmatch(r"BACKUP_[A-Za-z_]\w*", n, re.ASCII)]
        rest = [n for n in names if n not in ours and re.fullmatch(r"[A-Za-z_]\w*", n, re.ASCII)]
        repository = f"{self.project.spec.backup_location.rstrip('/')}/{self.project.spec.uuid}"
        line = self.project.secrets.argv(["sh", "-c", MAP, "sh", repository, *rest, "--", *ours, "--", *command])
        # as for any program of a part: in the project's environment, which cl9 may not always load itself
        return line if self.project.isolation.trusts_env() else self.project.environment.argv(line)

    def _capture(self, command: Sequence[str]) -> CompletedProcess[str]:
        try:
            return capture(self._line(command), cwd=self.project.path, env=self.project.environment.vars(), input="")
        except OSError as e:
            raise PartError(f"cannot run restic: {e}") from None

    def _attach(self, command: Sequence[str]) -> int:
        line, path = self._line(command), self.project.path
        if user := account.other(path):
            line = account.argv(user, path, line)
        try:
            return attach(line, path, self.project.environment.vars())
        except OSError as e:
            raise PartError(f"cannot run restic: {e}") from None

    def _shown(self, command: Sequence[str], what: str) -> None:
        """In the user's terminal, where restic says itself what is wrong."""
        if code := self._attach(command):
            why = {NO_REPOSITORY: ": no backup yet", WRONG_PASSWORD: ": wrong password"}.get(code, "")
            raise PartError(f"{what} failed (exit {code}){why}")

    def _ok(self, r: CompletedProcess[str]) -> None:
        if r.returncode == WRONG_PASSWORD:
            raise PartError("wrong password: BACKUP_RESTIC_PASSWORD does not open the repository")
        if r.returncode != 0:
            said = [ln.strip() for ln in r.stderr.splitlines() if ln.strip()]
            raise PartError(f"restic failed (exit {r.returncode}): {' '.join(said[-2:]) or 'no message'}")

    def _create(self, paths: Mapping[str, Path | str], exclude: Sequence[str], agree: Callable[[int], None]) -> Snapshot:
        r = self._capture([env.restic(), "cat", "config", "--no-lock"])
        new = r.returncode == NO_REPOSITORY  # and only then: not when it was not reached, or the password is wrong
        if not new:
            self._ok(r)
        self._script(CLEAR)
        along: list[str] = []
        for name, what in paths.items():
            if isinstance(what, str):
                self._script(PUT, name, input=what)
                what = Path(ALONG) / name
            along += [name, str(what)]
        stage = ["sh", "-c", STAGE, "sh", str(self.project.path), *along, "--"]
        root = re.sub(r"([*?\[\\])", r"\\\1", os.path.realpath(self.project.path))  # the folder's name is no pattern
        backup = [env.restic(), "backup", "--json", "--exclude-caches", *(a for x in exclude for a in ("--exclude", f"{root}/{x.strip('/')}")), "."]
        if new:
            agree(self._summary([*stage, "sh", "-c", SIZE, "sh", *backup])["total_bytes_processed"])
            self._ok(self._capture([env.restic(), "init"]))
        said = self._summary([*stage, *backup])
        return Snapshot(said.get("snapshot_id", ""), _now(), said["total_bytes_processed"])

    def _script(self, script: str, *args: str, input: str = "") -> None:
        """A shell script about the project's files, as the user they belong to."""
        r = capture(["sh", "-c", script, "sh", str(self.project.path), *args], cwd=self.project.path, input=input)
        if r.returncode != 0:
            raise PartError(f"cannot prepare the backup: {r.stderr.strip()[-300:]}")

    def _summary(self, command: Sequence[str]) -> dict:
        r = self._capture(command)
        if r.returncode == INCOMPLETE:
            said = [ln for ln in r.stderr.splitlines() if ln.strip()]
            raise PartError(f"the backup is not whole, some files could not be read: {' '.join(said[:3])}")
        self._ok(r)
        for line in reversed(r.stdout.splitlines()):
            try:
                said = json.loads(line)
                if said["message_type"] == "summary" and "total_bytes_processed" in said:
                    return said
            except (ValueError, KeyError, TypeError):
                continue
        raise PartError("restic did not say what it backed up")

    # ---- the last run -----------------------------------------------------------------------------

    def _last(self) -> dict[str, str]:
        try:
            said = json.loads((self.project.path / RECORD).read_text())
            return {k: str(said[k]) for k in ("time", "error", "done")}
        except (OSError, ValueError, KeyError, TypeError):
            return {}

    def _note(self, error: str) -> None:
        now, path = _now(), self.project.path / RECORD
        said = {"time": now, "error": error, "done": self._last().get("done", "") if error else now}
        try:
            tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
            tmp.write_text(json.dumps(said) + "\n")
            os.replace(tmp, path)
        except OSError as e:
            print(f"cannot write {path}, so `cl9 doctor` does not know of this run: {e}")


def _now() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _age(time: str) -> dt.timedelta:
    try:
        return dt.datetime.now().astimezone() - dt.datetime.fromisoformat(time)
    except (ValueError, TypeError):
        return dt.timedelta.max
