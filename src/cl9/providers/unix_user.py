"""Isolation by a Unix user of the project's own (ADR 0021): the kernel keeps the projects apart. Linux only."""

from __future__ import annotations

import grp
import os
import pwd
import re
import shlex
import shutil
import sys
from collections.abc import Sequence
from pathlib import Path

from .. import index
from ..manifest import MANIFEST
from ..parts import Difference, Home, Isolation, Missing, PartError
from . import account
from .process import as_root, capture

HOMES = Path("/home")
SUDOERS = "/etc/sudoers.d"
# sudo ignores a file with a dot in its name: nothing half written or wrong ever counts
ADD_RULE = 'umask 337 && echo "$1" > "$0.new" && visudo -cqf "$0.new" && mv "$0.new" "$0"'
NEEDS = {"sudo": "sudo", "useradd": "passwd", "setfacl": "acl"}  # program -> Debian package
WRITTEN = (".cl9", ".cl9/project.toml", ".cl9/AGENTS.md", ".cl9/hooks", ".cl9/hooks/status.sh", ".cl9/local", ".cl9/msgs", ".claude",
           ".claude/settings.local.json", ".gitignore", "AGENTS.md", "CLAUDE.md", "wiki", ".github", ".github/workflows")


class UnixUser(Isolation):
    _shown: Sequence[list[str]] = ()  # the commands as `pending` last showed them
    _steps: Sequence[Missing] = ()  # and what the parts put into the home
    _dest: Path | None = None  # where the folder is after those commands

    # ---- what should be ---------------------------------------------------------------------------

    @property
    def _user(self) -> str:
        """The account that has the project's uuid. Only a new one is called after the project: names change, and two projects may
        share one (ADR 0026). When the name is taken, the uuid's beginning is added."""
        if who := account.marked(self._mark):
            return who.pw_name
        slug = lambda text: re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
        user = f"cl9-{slug(self.project.spec.name)}"
        return f"{user[:27]}-{slug(self.project.spec.uuid[:4])}" if account.named(user) else user

    @property
    def _home(self) -> Path:
        return HOMES / self._user

    @property
    def _place(self) -> Path:
        """In the home, under the folder's own name: screen managers show that name. (`project`: from before.)"""
        name = self.project.path.name
        return self._home / (self._user.removeprefix("cl9-") if name == "project" or name.startswith(".") else name)

    @property
    def _mark(self) -> str:
        return account.MARK + self.project.spec.uuid

    # ---- Part -------------------------------------------------------------------------------------

    def diff(self) -> list[Difference]:
        if self.inside():
            return []
        if why := self._impossible():
            return [Difference("error", why)]
        if not self._settled():
            todo = self._todo()
            return [Difference("error", f"not isolated as {self._user} in {self._place} ({len(todo)} commands as root): "
                                        "`cl9 migrate isolation unix-user` shows them and asks")]
        out = [Difference("error", f"{p} leads out of the project; cl9 writes nothing here until it is gone") for p in self._links()]
        if not out and not self._rule():
            out += [Difference("warn", f"missing in ~{self._user}: {s.text}: `cl9 doctor --fix --yes`") for s in self._missing()]
        if rule := self._rule():
            out.append(Difference("warn", f"sudo wants a password to act as {self._user}: `cl9 doctor --fix --yes` offers the rule {rule!r}"))
        return out

    def fix(self) -> None:
        """Only checks: what needs root is done by `apply`. Nothing is written through a link the agent may have placed."""
        if not self.inside() and self._settled() and (links := self._links()):
            raise PartError(f"leads out of the project: {', '.join(links)}")

    def help(self) -> str:
        return (f"- You run as the Linux user `{self._user}`, home `{self._home}`. Other projects' files and terminals are closed to you, "
                "and you have no sudo. Do not work around it; ask the owner for what is missing.")

    # ---- Isolation --------------------------------------------------------------------------------

    def argv(self, command: Sequence[str]) -> list[str]:
        if self.inside():
            return [*command]
        if not self._settled():
            raise PartError(f"not isolated yet, nothing started: `cl9 migrate isolation unix-user` sets up {self._user}")
        if links := self._links():
            raise PartError(f"leads out of the project, nothing started: {', '.join(links)}")
        return account.argv(self._user, self.project.path, command)

    def inside(self) -> bool:
        who = account.owner(self.project.path)
        return who is not None and who.pw_uid == os.geteuid()

    def pending(self) -> list[str]:
        self._shown, self._steps, self._dest = [], [], None
        if self.inside():
            return []
        if why := self._impossible():
            raise PartError(why)
        todo = self._todo()
        if todo and self.project.path != self._place and (why := self._stays()):
            raise PartError(f"not moved: {why}")
        self._shown = todo
        self._dest = self._place if todo else None
        if not (account.named(self._user) and self._rule()):  # else nobody can look into the home yet: the next time
            self._steps = self._missing()
        return [f"sudo {shlex.join(c)}" for c in todo] + [f"as {self._user}: {s.text}" for s in self._steps]

    def moves(self) -> bool:
        return not self.inside() and not self._settled()

    def bound(self) -> str:
        return "it has, or is to get, a Linux user of its own, and `cl9 migrate location` does not move such a project yet"

    def leave(self, to: Path) -> list[str]:
        """The account stays, with its home. Each command can be run again, and the move comes last: until then the folder is
        where it was, and the operator can reach it at every step."""
        self._shown, self._steps, self._dest = [], [], None
        if self.inside():
            raise PartError("cl9 runs as the project's user here: the operator does this")
        who, there = account.marked(self._mark), account.owner(self.project.path)
        if there and (not who or there.pw_name != who.pw_name):
            raise PartError(f"the project belongs to {there.pw_name}, which was made for another uuid: change `uuid` back in {MANIFEST}")
        if not who or not self.project.path.is_relative_to(self._home):
            return []
        if why := self._cannot_leave(to):
            raise PartError(f"not moved: {why}")
        me, path = pwd.getpwuid(os.geteuid()), str(self.project.path)
        entries = ",".join([*([f"u:{me.pw_name}"] if me.pw_uid else []), f"u:{who.pw_name}"])
        # the group by its number: not every chown takes `NAME:` as "and the login group"
        self._shown = [["chown", "-R", "--no-dereference", f"{me.pw_name}:{me.pw_gid}", path],
                       ["setfacl", "-R", "-P", "-k", "-x", entries, path],  # -k: the defaults, which cl9 set
                       ["mv", "--no-target-directory", "--", path, str(to)]]
        self._dest = to
        return [*(f"sudo {shlex.join(c)}" for c in self._shown),
                f"the user {who.pw_name} stays, with its home: the logins there and what the agent noted for itself do not come along"]

    def apply(self) -> Path:
        for c in self._shown:
            if (code := as_root(c)) != 0:
                raise PartError(f"exit {code}: {shlex.join(c)}; what was done before stays, run the command again to go on")
        place = self._dest or self.project.path
        for s in self._steps:
            if as_root(["sudo", "-H", "-u", self._user, "--", *s.argv], s.input) != 0:
                raise PartError(f"failed: {s.text}; what was done before stays, run the command again to go on")
        return place

    def trusts_env(self) -> bool:
        return self.inside()

    # ---- how it is --------------------------------------------------------------------------------

    def _settled(self) -> bool:
        who = account.owner(self.project.path)
        return who is not None and (who.pw_name, account.full_name(who)) == (self._user, self._mark) and self.project.path == self._place

    def _impossible(self) -> str:
        if why := self._missing_programs():
            return why
        if not self.project.spec.uuid:
            return "the project has no uuid yet: run `cl9 doctor --fix` first"
        if not 4 < len(self._user) <= 32:
            return f"no user name can be made of the project's name ({self._user!r}: 5 to 32 characters)"
        who = account.named(self._user)
        if who and account.full_name(who) != self._mark:
            return f"the user {self._user} exists and is not this project's; remove that user, or change the project's name until this one has its own"
        there = account.owner(self.project.path)
        if there and there.pw_name != self._user:
            return f"the project belongs to {there.pw_name}, which was made for another uuid: change `uuid` back in {MANIFEST}"
        return ""

    def _missing_programs(self) -> str:
        if sys.platform != "linux":
            return "isolation by `unix-user` needs Linux"
        if missing := [p for p in NEEDS if not shutil.which(p, path=f"{os.environ.get('PATH', '')}:/usr/sbin:/sbin")]:
            return f"not installed: {', '.join(missing)}: sudo apt-get install {' '.join(NEEDS[p] for p in missing)}"
        return ""

    def _todo(self) -> list[list[str]]:
        """The commands that are missing, all for root. None follows a link."""
        path, user, home, new = self.project.path, self._user, str(self._home), str(self._place)
        me, out = pwd.getpwuid(os.geteuid()), []
        rule = [["sh", "-c", ADD_RULE, f"{SUDOERS}/cl9-{me.pw_uid}", r]] if (r := self._rule()) else []
        if self._settled():
            return rule
        if capture(["getent", "group", account.GROUP]).returncode != 0:
            out.append(["groupadd", "--system", account.GROUP])
        if not account.named(user):
            out.append(["useradd", "--create-home", "--home-dir", home, "--shell", "/bin/bash", "--user-group", "--groups", account.GROUP,
                        "--comment", self._mark, user])
        out += rule
        out.append(["chmod", "700", home])
        if me.pw_uid:
            out.append(["setfacl", "-m", f"u:{me.pw_name}:x", home])
        if str(path) != new:
            out.append(["mv", "--no-target-directory", "--", str(path), new])
        if me.pw_uid:  # files that either of the two creates later are open to both
            out.append(["setfacl", "-R", "-P", "-m", f"u:{me.pw_name}:rwX,u:{user}:rwX,d:u:{me.pw_name}:rwX,d:u:{user}:rwX", new])
        out.append(["chown", "-R", "--no-dereference", f"{user}:{user}", new])  # last: the owner says that all of it is done
        return out

    def _rule(self) -> str:
        """The sudo rule that lets the operator act as the projects' users, and as nobody else, without a password; empty when
        there is no need for one."""
        me = pwd.getpwuid(os.geteuid())
        if not me.pw_uid or not re.fullmatch(r"[A-Za-z0-9._-]+", me.pw_name):
            return ""
        try:
            others = [u for u in grp.getgrnam(account.GROUP).gr_mem if (who := account.named(u)) and account.is_ours(who)]
        except KeyError:
            others = []
        ask = self._user if account.named(self._user) else others[0] if others else "root"
        # -k: a password typed a moment ago does not count
        if capture(["sudo", "-k", "-n", "-u", ask, "--", "true"]).returncode == 0:
            return ""
        return f"{me.pw_name} ALL=(%{account.GROUP}) NOPASSWD:SETENV: ALL"

    def _stays(self) -> str:
        """Why the folder must not be moved into the user's home. A running agent is no reason: `cl9 migrate` stops it first."""
        path = self.project.path
        if why := self._anchored():
            return why
        ours = account.owner(path)
        if path.is_symlink() or path.stat().st_uid != os.geteuid() and not (ours and ours.pw_name == self._user):
            return f"{path} does not belong to you"
        if (path / ".git").is_file():
            return "it is a git worktree or submodule of another repository"
        if any((d / ".git").exists() for d in path.parents):
            return "it is a folder in another git repository"
        try:
            if any(self._place.iterdir()):
                return f"{self._place} is there already and not empty"
        except FileNotFoundError:
            pass
        except PermissionError:
            return f"cannot look into {self._home}"
        return ""

    def _cannot_leave(self, to: Path) -> str:
        """Why the folder must not be moved back to `to`."""
        if why := self._missing_programs() or self._anchored():
            return why
        if to.is_relative_to(self._home) or to.is_relative_to(self.project.path):
            return f"{to} is in the user's home"
        if not to.parent.is_dir() or to.parent.stat().st_uid != os.geteuid():
            return f"{to.parent} is not a folder of yours"
        if to.exists() and (not to.is_dir() or any(to.iterdir())):
            return f"{to} is there already and not empty"
        return ""

    def _anchored(self) -> str:
        """Why the folder cannot be moved anywhere."""
        path = self.project.path
        if path.is_mount() or path == Path.home() or path in Path.home().parents:
            return f"{path} is a mount point or holds your home"
        if (path / ".git/worktrees").is_dir() and any((path / ".git/worktrees").iterdir()):
            return "it has git worktrees, which would lose their place: `git worktree list`, then `git worktree remove`"
        idx = index.load()
        if idx.old:  # moving it means writing the index
            return "the index still has numbers: run `cl9 global doctor --fix` first"
        if inner := [e.path for e in idx.projects if path in Path(e.path).parents]:
            return f"other projects are inside: {', '.join(inner)}"
        return ""

    def _missing(self) -> list[Missing]:
        """What the parts still have to put into the home."""
        there = account.named(self._user) is not None

        def read(name: str) -> str:
            if not there:
                return ""
            r = capture(["sudo", "-n", "-H", "-u", self._user, "--", "sh", "-c", 'test ! -e "$HOME/$0" || cat "$HOME/$0"', name])
            if r.returncode != 0:  # not the same as an empty file
                raise PartError(f"cannot look into the home of {self._user}: {r.stderr.strip()}")
            return r.stdout

        # an interrupted move has the folder here already, while the index, which the agent cannot write, still says where it was
        was = index.load().by_uuid(self.project.spec.uuid)
        before = Path(was.path) if was and not os.path.exists(was.path) else self.project.path
        home = Home(before, self._place, read)
        return [s for part in self.project.parts.values() for s in part.home(home)]

    def _links(self) -> list[str]:
        """What cl9 writes with the operator's rights must be in the project, wherever the agent has put links."""
        root = self.project.path.resolve()
        return [p for p in WRITTEN if (self.project.path / p).is_symlink() and not (self.project.path / p).resolve().is_relative_to(root)]
