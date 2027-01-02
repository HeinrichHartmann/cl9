"""Snapshots with restic (ADR 0028, 0031): one repository for each project, `<location>/<uuid>`.

restic runs as the user the project runs as, so it reads all of the project and needs no new rights. It inherits cl9's environment
as it is (ADR 0031 §6): the bucket key and the password are whoever's who runs cl9. A project that is to snapshot itself has them
as secrets, `SNAPSHOT_X` becoming `X`; the rule is never to have both. Nothing secret is on a command line or in what cl9 writes.

The paths in a snapshot are relative to the project's folder, because restic runs in it and stores `.`: a restore puts the files
right into the target. What is outside of the folder comes along in `.cl9/snapshot/`, which is there for the run only."""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from .. import env, migration, resticignore
from ..manifest import LOCAL_DIR, MANIFEST, location_problem
from ..parts import Difference, PartError, Snapshot, SnapshotRow
from . import account
from .process import CompletedProcess, attach, capture

RECORD = LOCAL_DIR / "snapshot.json"  # the last run, for `diff`: {time, error, done: time of the last that worked}
OLD = 8  # days
NO_REPOSITORY, WRONG_PASSWORD, INCOMPLETE = 10, 12, 3  # exit codes of restic, the first two since 0.17
PARTIAL = "incomplete"  # the tag of a snapshot that lacks files
EXPORTED = "exported"  # the tag of a snapshot that `cl9 export` took
NO_PASSWORD = "an empty password"  # what restic says when nothing gave it one and it could not ask
SKIPPED = "cl9: warning: "  # how a line of STAGE begins that is to be shown
# $1 the repository; then the names of the SNAPSHOT_ variables, `--` and the command
MAP = '''r=$1; shift
while [ "$1" != -- ]; do eval "export ${1#SNAPSHOT_}=\\"\\$$1\\""; unset "$1"; shift; done; shift
export RESTIC_REPOSITORY="$r"
exec "$@"'''
# cl9 writes below these with the rights of whoever runs it, and the agent can put links there
OWN = (".cl9", str(LOCAL_DIR))
# in the project's folder: nothing of the snapshot's goes through a link
NO_LINKS = "".join(f'[ ! -L {p} ] || {{ echo "cl9: {p} is a link: nothing is written" >&2; exit 1; }}\n' for p in OWN)
# texts that come along, such as an export of the tickets, are written here first: they are too large for a command line
ALONG = f"{LOCAL_DIR}/along"
GIT_WHOLE = "git-whole"
CLEAR = f'cd -P "$1" || exit 1\n{NO_LINKS}rm -rf {ALONG} && mkdir -p {ALONG}'
PUT = f'cd -P "$1" || exit 1\n{NO_LINKS}[ ! -L {ALONG} ] && cat > {ALONG}/"$2"'
# $1 the project's folder; then `NAME PATH` for what comes along, `--` and the command
# A folder that is copied read-only, as it is in the notes, could not be removed
STAGE = f'''cd -P "$1" || exit 1
export PWD  # for `$PWD/NAME` in .resticignore
shift
{NO_LINKS}s=.cl9/snapshot
clear() {{ [ -L "$s" ] || [ ! -d "$s" ] || chmod -R u+w "$s"; rm -rf "$s"; }}
clear && mkdir -p "$s" || exit 1
trap clear EXIT
trap 'exit 130' HUP INT TERM
while [ "$1" != -- ]; do
  # a folder that is a link may lead anywhere: it is not copied
  if [ -L "$2" ] && [ -d "$2" ]; then echo "{SKIPPED}$2 is a link: what it leads to is not in the snapshot" >&2
  elif [ -d "$2" ]; then mkdir -p "$s/$1" && cp -Rp "$2/." "$s/$1/" || exit 1
  elif [ -e "$2" ]; then mkdir -p "$(dirname "$s/$1")" && cp -p "$2" "$s/$1" || exit 1
  fi
  shift 2
done
shift
"$@"
code=$?
# cl9 may have been killed while its shell went on, and that one removes the folder when it is done: then this run lacks it
[ -d "$s" ] || [ "$code" != 0 ] || {{ echo "cl9: $s was removed during the run, by another snapshot of this project" >&2; code={INCOMPLETE}; }}
exit "$code"'''
# how much the first snapshot would take: the same run, without writing, into a repository that is thrown away
SIZE = '''t=$(mktemp -d) || exit 1
trap 'rm -rf "$t"' EXIT
export RESTIC_REPOSITORY="$t"
"$1" --no-cache init >/dev/null && "$@" --no-cache --dry-run'''
# $1 the target, then the command. The snapshot may hold links where folders are expected, which the agent can make: after
# restic nothing goes through one. The secrets, if the folder is cl9's (ADR 0029), are for their owner only again.
# `.cl9/snapshot` becomes `.cl9/restored`, because the next snapshot makes the former anew
RESTORE = '''t=$1; shift
refuse() { echo "cl9: $*" >&2; exit 1; }
if [ ! -e "$t" ]; then mkdir -p -m 700 "$t" || refuse "$t cannot be made: $(id -un) may not write there"; fi
[ -d "$t" ] || refuse "$t is not a new or empty folder"
[ -r "$t" ] && [ -w "$t" ] && [ -x "$t" ] || refuse "$t is not writable for $(id -un)"
there=$(ls -A "$t") && [ -z "$there" ] || refuse "$t is not a new or empty folder"
"$@" --target "$t" || exit
s=$t/secrets
if [ ! -L "$s" ] && [ -d "$s" ] && [ ! -L "$s/.gitignore" ] && [ -f "$s/.gitignore" ] && [ "$(cat "$s/.gitignore")" = "*" ]; then
  find "$s" -type d -exec chmod 700 {} + && find "$s" -type f -exec chmod 600 {} + || exit 1
fi
c=$t/.cl9
[ -e "$c" ] || [ -L "$c" ] || exit 0
[ ! -L "$c" ] && [ -d "$c" ] || refuse "the files are restored, but $c is a link or no folder: nothing in it is moved"
b=$c/snapshot r=$c/restored
[ -e "$b" ] || [ -L "$b" ] || exit 0
[ ! -L "$b" ] && [ -d "$b" ] || refuse "the files are restored, but $b is a link or no folder: it stays as it is"
[ -L "$r" ] || [ ! -d "$r" ] || chmod -R u+w "$r"
rm -rf "$r" && mv "$b" "$r" && chmod 700 "$r"'''

OLDEST = (0, 17)  # the first restic with the exit codes above


class Restic(Snapshot):
    def diff(self) -> list[Difference]:
        out = [Difference("error", f"cannot take a snapshot: {text}") for text in self._missing()]
        last = self._last()
        if last.get("error"):
            out.append(Difference("warn", f"the last snapshot failed ({last.get('time', '')[:16]}): {last['error']}"))
        if not last.get("done"):
            out.append(Difference("warn", "no snapshot yet: `cl9 snapshot create`"))
        elif not last.get("error") and _age(last["done"]) > dt.timedelta(days=OLD):
            out.append(Difference("warn", f"the last snapshot is older than {OLD} days ({last['done'][:10]}): `cl9 snapshot create`"))
        return out

    def fix(self) -> None:
        """Nothing: the credentials are the owner's to give, and a snapshot is taken when somebody asks for it."""

    def help(self) -> str:
        return ("- Snapshots: `cl9 snapshot create | list` (restic): the whole project, with its secrets and conversation. Its password and keys are the owner's, "
                "given by whoever runs the command: when they are missing, ask the owner to take it; do not look for them. Restoring (`cl9 snapshot restore` replaces the project's folder) and deleting snapshots are the owner's.")

    def needs(self) -> list[str]:
        return [env.restic()]

    def create(self, paths: Mapping[str, Path | str], exclude: Sequence[str], agree: Callable[[int], None]) -> SnapshotRow:
        self._ready()
        if linked := self._linked():
            raise PartError(f"{linked} is a link: nothing is written, no snapshot taken")
        (self.project.path / LOCAL_DIR).mkdir(parents=True, exist_ok=True)
        lock = self.project.path / LOCAL_DIR / "snapshot.lock"
        if lock.is_symlink():
            raise PartError(f"{lock} is a link: remove it")
        with migration.locked(lock, wait=False, follow=False) as mine:
            if not mine:
                raise PartError("a snapshot of this project is being taken")
            try:
                snapshot = self._create(paths, exclude, agree)
            except PartError as e:
                self._note(str(e))
                raise
            self._note("")
        return snapshot

    def list(self) -> Sequence[SnapshotRow]:
        self._ready()
        r = self._capture([env.restic(), "snapshots", "--json"])
        if r.returncode == NO_REPOSITORY:
            return []
        self._ok(r)
        try:
            found = [SnapshotRow(s["id"], s["time"], s.get("summary", {}).get("total_bytes_processed", 0), PARTIAL not in (s.get("tags") or []),
                                 exported=EXPORTED in (s.get("tags") or []))
                     for s in json.loads(r.stdout) or []]
        except (ValueError, KeyError, TypeError, AttributeError):
            raise PartError("restic did not list the snapshots as expected") from None
        return sorted(found, key=lambda s: dt.datetime.fromisoformat(s.time))

    def tag_exported(self, id: str) -> SnapshotRow:
        # restic writes a tagged snapshot anew, under another id and with the same time
        time = next((s.time for s in self.list() if s.id == id), "")
        self._ok(self._capture([env.restic(), "tag", "--add", EXPORTED, id]))
        if tagged := next((s for s in self.list() if s.exported and s.time == time), None):
            return tagged
        raise PartError(f"the snapshot {id[:8]} could not be marked as exported")

    def untag_exported(self, id: str) -> SnapshotRow:
        time = next((s.time for s in self.list() if s.id == id), "")
        r = self._capture([env.restic(), "tag", "--remove", EXPORTED, id])
        self._ok(r)
        there = [s for s in self.list() if s.time == time]
        # restic may exit 0 with the old snapshot still there, or with nothing to do because another run was faster
        if "no snapshots were modified" in r.stdout or not there or any(s.exported for s in there):
            raise PartError(f"the mark `{EXPORTED}` of the snapshot {id[:8]} could not be removed")
        return there[-1]

    def restore(self, id: str, target: Path) -> None:
        self._ready()
        self._shown(["sh", "-c", RESTORE, "sh", str(target), env.restic(), "restore", id], "restore")

    def drop(self, id: str) -> None:
        self._ready()
        self._shown([env.restic(), "forget", "--prune", id], "drop")

    # ---- what it needs ----------------------------------------------------------------------------

    def _missing(self) -> list[str]:
        """All that stands between this project and a snapshot, each with what to do. A location that is there and wrong is the
        manifest's own check."""
        out = [] if self.project.snapshot_location else [f'there is no location: set `spec.snapshot.location` in {MANIFEST}, or in ~/.cl9/node.toml for all projects']
        if not self.project.environment.has(env.restic()):
            out.append(f"the program `{env.restic()}` is not installed: restic 0.17 or newer")
        elif unfit := self._unfit():
            out.append(unfit)
        try:
            self.project.secrets.names()
        except PartError as e:
            out.append(f"the secrets cannot be listed: {e}")
        return out

    def _unfit(self) -> str:
        """Why the restic that is there cannot be used, or nothing. It is run for this, without the secrets: a program can be on
        PATH and still not run."""
        e = self.project.environment
        line = [env.restic(), "version"]
        try:
            r = capture(line if self.project.isolation.trusts_env() else e.argv(line), cwd=self.project.path, env=e.vars(), input="")
        except OSError as error:
            return f"restic does not run: {error}"
        if r.returncode != 0:
            return f"restic does not run: {_said(r.stderr)}"
        version = re.match(r"restic (\d+)\.(\d+)", r.stdout)
        if not version:
            return "restic does not run: `restic version` did not say which version it is"
        if (there := (int(version[1]), int(version[2]))) < OLDEST:
            return f"restic {there[0]}.{there[1]} is too old, {OLDEST[0]}.{OLDEST[1]} or newer is needed"
        return ""

    def _ready(self) -> None:
        location = self.project.snapshot_location
        problem = location_problem(location) if location else ""
        if missing := ([f"{problem}: set it in {MANIFEST}"] if problem else []) + self._missing():
            raise PartError("cannot take a snapshot yet:\n" + "\n".join(f"  {m}" for m in missing))
        if not re.fullmatch(r"[0-9a-fA-F-]{36}", self.project.spec.uuid):
            raise PartError("the project has no uuid: `cl9 doctor --fix`")

    # ---- restic -----------------------------------------------------------------------------------

    def _line(self, command: Sequence[str]) -> list[str]:
        names = self.project.secrets.names() or []
        ours = [n for n in names if re.fullmatch(r"SNAPSHOT_[A-Za-z_]\w*", n, re.ASCII)]
        line = self.project.secrets.argv(["sh", "-c", MAP, "sh", self._repository(), *ours, "--", *command])
        # as for any program of a part: in the project's environment, which cl9 may not always load itself
        return line if self.project.isolation.trusts_env() else self.project.environment.argv(line)

    def _repository(self) -> str:
        return f"{self.project.snapshot_location.rstrip('/')}/{self.project.spec.uuid}"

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
            why = {NO_REPOSITORY: ": no snapshot yet", WRONG_PASSWORD: ": wrong password"}.get(code, "")
            raise PartError(f"{what} failed (exit {code}){why}")

    def _ok(self, r: CompletedProcess[str]) -> None:
        if r.returncode == WRONG_PASSWORD:
            raise PartError("wrong password: it does not open the repository")
        if r.returncode != 0:
            hint = "\nno password: set RESTIC_PASSWORD_COMMAND or RESTIC_PASSWORD_FILE where cl9 is run" if NO_PASSWORD in r.stderr else ""
            raise PartError(f"restic failed (exit {r.returncode}): {_said(r.stderr)}{hint}")

    def _create(self, paths: Mapping[str, Path | str], exclude: Sequence[str], agree: Callable[[int], None]) -> SnapshotRow:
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
        files: list[str] = []
        if (self.project.path / resticignore.FILE).is_file():
            # after it, what it must not take: a branch in git's folder may be called like a cache
            self._script(PUT, GIT_WHOLE, input="!.git/**\n")
            files = [resticignore.FILE, f"{ALONG}/{GIT_WHOLE}"]
        stage = ["sh", "-c", STAGE, "sh", str(self.project.path), *along, "--"]
        root = re.sub(r"([*?\[\\])", r"\\\1", os.path.realpath(self.project.path))  # the folder's name is no pattern
        backup = [env.restic(), "backup", "--json", "--exclude-caches", *(a for f in files for a in ("--exclude-file", f)),
                  *(a for x in exclude for a in ("--exclude", f"{root}/{x.strip('/')}")), "."]
        if new:
            r = self._capture([*stage, "sh", "-c", SIZE, "sh", *backup])
            if r.returncode != INCOMPLETE:  # the size will do; the backup says what could not be read
                self._ok(r)
            agree(self._summary(r)["total_bytes_processed"])
            self._ok(self._capture([env.restic(), "init"]))
        r = self._capture([*stage, *backup])
        for line in r.stderr.splitlines():
            if line.startswith(SKIPPED):
                print(line.removeprefix("cl9: "), file=sys.stderr)
        if r.returncode == INCOMPLETE:
            raise PartError(self._partial(r))
        self._ok(r)
        said = self._summary(r)
        return SnapshotRow(said.get("snapshot_id", ""), _now(), said["total_bytes_processed"], new=said.get("files_new", 0),
                           changed=said.get("files_changed", 0), added=said.get("data_added", 0))

    def _partial(self, r: CompletedProcess[str]) -> str:
        """restic has kept a snapshot that lacks files: mark it, so that nobody takes it for a whole one."""
        unread = " ".join([ln for ln in r.stderr.splitlines() if ln.strip() and not ln.startswith(SKIPPED)][:3])
        why = f"the snapshot is not whole, not all of it could be read: {unread}"
        try:
            ident = self._summary(r)["snapshot_id"]
        except (PartError, KeyError):
            return why
        if self._capture([env.restic(), "tag", "--add", PARTIAL, ident]).returncode != 0:
            return f"{why}. Its snapshot {ident[:8]} could not be marked as incomplete: `cl9 snapshot drop {ident[:8]}`"
        return f"{why}. Its snapshot is kept, marked as incomplete"

    def _script(self, script: str, *args: str, input: str = "") -> None:
        """A shell script about the project's files, as the user they belong to."""
        r = capture(["sh", "-c", script, "sh", str(self.project.path), *args], cwd=self.project.path, input=input)
        if r.returncode != 0:
            raise PartError(f"cannot prepare the snapshot: {r.stderr.strip()[-300:]}")

    def _summary(self, r: CompletedProcess[str]) -> dict:
        for line in reversed(r.stdout.splitlines()):
            try:
                said = json.loads(line)
                if said["message_type"] == "summary" and "total_bytes_processed" in said:
                    return said
            except (ValueError, KeyError, TypeError):
                continue
        raise PartError("restic did not say what it stored")

    # ---- the last run -----------------------------------------------------------------------------

    def _linked(self) -> str:
        """The folder of cl9's own that is a link, if one is."""
        return next((p for p in OWN if (self.project.path / p).is_symlink()), "")

    def _last(self) -> dict[str, str]:
        if self._linked():
            return {}
        try:
            with open(self.project.path / RECORD, opener=_no_follow) as f:
                said = json.load(f)
            return {k: str(said[k]) for k in ("time", "error", "done")}
        except (OSError, ValueError, KeyError, TypeError):
            return {}

    def _note(self, error: str) -> None:
        now, path = _now(), self.project.path / RECORD
        said = {"time": now, "error": error, "done": self._last().get("done", "") if error else now}
        try:
            if linked := self._linked():
                raise OSError(f"{linked} is a link")
            tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
            tmp.unlink(missing_ok=True)
            with open(tmp, "x", opener=_no_follow) as f:
                f.write(json.dumps(said) + "\n")
            os.replace(tmp, path)  # a link at `path` is replaced, not followed
        except OSError as e:
            print(f"cannot write {path}, so `cl9 doctor` does not know of this run: {e}")


def _said(stderr: str) -> str:
    """What a failed run says is wrong: it may stand first, with other lines after it, or last, after warnings."""
    lines = [ln.strip() for ln in stderr.splitlines() if ln.strip()]
    said = " ".join(lines)
    if len(said) > 300:
        said = f"{said[:300]} ... {lines[-1][-300:]}"
    return said or "no message"


def _no_follow(path: str, flags: int) -> int:
    return os.open(path, flags | os.O_NOFOLLOW, 0o666)


def _now() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _age(time: str) -> dt.timedelta:
    try:
        return dt.datetime.now().astimezone() - dt.datetime.fromisoformat(time)
    except (ValueError, TypeError):
        return dt.timedelta.max
