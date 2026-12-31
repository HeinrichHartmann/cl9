"""Secrets as files, the provider `envdir` (ADR 0029): `secrets/NAME` in the project's folder, the name is the variable, the content
the value. They belong to the user the project runs as, so whatever reads or writes one is a shell command run as that user.
cl9 relies on the disk for encryption.

The folder is in the open, so it ignores itself: `secrets/.gitignore` says `*`. That file also says that the folder is cl9's: one
that has files and not this one is somebody else's, and is neither changed nor read. No value is ever on a command line; `get`
alone prints one. A symlink that leads out of the folder is not followed: the agent can place one, and the operator's cl9 would
read or change what is behind it."""

from __future__ import annotations

import os
from collections.abc import Sequence

from ..parts import Difference, PartError, Secrets
from . import account
from .process import Timeout, attach, capture
from .repo import git

FOLDER = "secrets"
# $1 the project's folder. `inside FILE`: a file, and in the secrets folder of this project also when it is reached by a link.
# `foreign`: somebody else's folder
PROLOGUE = f'''_cl9r=$(cd -P "$1" && pwd -P) || exit 1
_cl9d=$1/{FOLDER}
there() {{ [ -e "$_cl9d" ] || [ -L "$_cl9d" ]; }}
folder() {{ [ "$(cd -P "$_cl9d" 2>/dev/null && pwd -P)" = "$_cl9r/{FOLDER}" ]; }}
ignored() {{ [ -f "$_cl9d/.gitignore" ] && [ ! -L "$_cl9d/.gitignore" ] && [ "$(cat "$_cl9d/.gitignore")" = "*" ]; }}
foreign() {{ ! ignored && [ -n "$(ls -A "$_cl9d")" ]; }}
inside() {{ [ -f "$1" ] && {{ [ ! -L "$1" ] || case $(readlink -f "$1") in "$_cl9r/{FOLDER}"/*) ;; *) false ;; esac; }}; }}
refuse() {{ echo "cl9: $*" >&2; exit 1; }}
'''
NOT_A_FOLDER = f"{FOLDER} is not a folder of the project"
FOREIGN = f"{FOLDER}/ is not cl9's: it has files and no {FOLDER}/.gitignore with the line *"
USABLE = f'''folder || refuse "{NOT_A_FOLDER}"
! foreign || refuse "{FOREIGN}"
'''
# the folder, ignored by git, for its owner only
MAKE = f'''umask 077
mkdir -p "$_cl9d" && folder || refuse "{NOT_A_FOLDER}"
! foreign || refuse "{FOREIGN}"
ignored || printf '*\\n' > "$_cl9d/.gitignore" || exit 1
chmod 700 "$_cl9d" || exit 1
'''
ARG_LIMIT = 131072  # Linux: the most one variable may take, `NAME=value` and the byte that ends it
# One line: a screen manager may hand the command on through a shell. Names of our own are `_cl9*`: a secret called like a
# variable of this script would be changed by it. A variable too large would stop every start, and a NUL would be lost.
# `export` says what it was given when it fails, so it is not heard
SKIP = f'''{{{{ echo "cl9: {FOLDER}/$_cl9n {{}}, not set" >&2; continue; }}}}'''
LOOP = "; ".join([
    'for _cl9f in "$_cl9d"/*',
    'do _cl9n=${_cl9f##*/}',
    'case $_cl9n in "*"|[0-9]*|*[!A-Za-z0-9_]*|_cl9*) continue ;; esac',
    f'inside "$_cl9f" || {SKIP.format("is no file in that folder")}',
    '_cl9s=$(wc -c < "$_cl9f") || continue',
    f'[ "$((_cl9s + ${{#_cl9n}} + 2))" -le {ARG_LIMIT} ] || {SKIP.format("is too large for a variable")}',
    f"[ \"$(LC_ALL=C tr -d '\\000' < \"$_cl9f\" | wc -c)\" -eq \"$_cl9s\" ] || {SKIP.format('has NUL bytes')}",
    '_cl9v=$(cat "$_cl9f" && echo .) || continue',
    '_cl9v=${_cl9v%.}',
    'command export "$_cl9n=${_cl9v%"$_cl9nl"}" 2>/dev/null',
    "done"])
LOAD = "; ".join([
    *PROLOGUE.strip().split("\n"),
    '_cl9nl=$(printf "\\n.")',
    "_cl9nl=${_cl9nl%.}",
    (f'''if ! there; then :; elif ! folder; then echo "cl9: {NOT_A_FOLDER}, no secret is set" >&2; '''
    f'''elif foreign; then echo "cl9: {FOREIGN}, no secret is set" >&2; else {LOOP}; fi'''),
    "unset _cl9r _cl9d _cl9f _cl9n _cl9s _cl9v _cl9nl",
    "shift",
    'exec "$@"'])
LIST = PROLOGUE + f'''there || exit 0
{USABLE}for f in "$_cl9d"/*; do inside "$f" && printf '%s\\n' "${{f##*/}}"; done; exit 0'''
GET = PROLOGUE + f'''there || refuse "no secret $2"
{USABLE}f=$_cl9d/$2
[ -e "$f" ] || [ -L "$f" ] || refuse "no secret $2"
inside "$f" || refuse "{FOLDER}/$2 is no file in that folder"
exec cat "$f"'''
# mktemp makes the file for its owner only, and the rename replaces the old one at once
SET = PROLOGUE + MAKE + f'''f=$_cl9d/$2
[ ! -e "$f" ] && [ ! -L "$f" ] || inside "$f" || refuse "{FOLDER}/$2 is no file in that folder"
t=$(mktemp "$_cl9d/.new.XXXXXX") || exit 1
trap 'rm -f "$t"' EXIT
cat > "$t" && mv -f "$t" "$f"'''
# the .gitignore is no secret
OPEN = '! -path "$_cl9d/.gitignore" \\( -perm -040 -o -perm -020 -o -perm -010 -o -perm -004 -o -perm -002 -o -perm -001 \\)'
CHECK = PROLOGUE + f'''there || {{ echo absent; exit 0; }}
folder || {{ echo folder; exit 0; }}
! foreign || {{ echo foreign; exit 0; }}
ignored || echo unignored
find "$_cl9d" ! -type l {OPEN} -exec echo open \\;
for f in "$_cl9d"/*; do [ ! -L "$f" ] || inside "$f" || printf 'link %s\\n' "${{f##*/}}"; done; exit 0'''
CLOSE = PROLOGUE + f'''find "$_cl9d" -type d {OPEN} -exec chmod 700 {{}} + && find "$_cl9d" -type f {OPEN} -exec chmod 600 {{}} +'''


class Envdir(Secrets):
    def diff(self) -> list[Difference]:
        try:
            found = self._sh(CHECK).splitlines()
        except PartError as e:
            return [Difference("warn", f"cannot look at {FOLDER}/: {e}")]
        if "folder" in found:
            return [Difference("error", f"{NOT_A_FOLDER}: nothing in it is used")]
        if "foreign" in found:
            return [Difference("error", f"{FOREIGN}: nothing is changed or set. If these are secrets: `echo '*' > {FOLDER}/.gitignore`; "
                                        "if not, move them elsewhere, or set [secrets] provider = \"none\"")]
        out = [Difference("info", f"{FOLDER}/ missing")] if "absent" in found else []
        if "unignored" in found:
            out.append(Difference("error", f"{FOLDER}/.gitignore is missing: git could take a secret: `cl9 doctor --fix`"))
        if tracked := git(self.project.path, "ls-files", "--", FOLDER):
            out.append(Difference("error", f"{len(tracked.splitlines())} files under {FOLDER}/ are tracked in git: git rm -r --cached {FOLDER}"))
        if "open" in found:
            out.append(Difference("error", f"others can read or change what is in {FOLDER}/: `cl9 doctor --fix`"))
        return out + [Difference("error", f"{FOLDER}/{line.removeprefix('link ')} is a link that leads out of the folder or nowhere: not used")
                      for line in found if line.startswith("link ")]

    def fix(self) -> None:
        found = self._sh(CHECK).splitlines()
        if "folder" in found or "foreign" in found:
            return  # `diff` says what to do
        if "absent" in found or "unignored" in found:
            print(f"  create {FOLDER}/, ignored by git" if "absent" in found else f"  write {FOLDER}/.gitignore")
            self._sh(PROLOGUE + MAKE)
            found = self._sh(CHECK).splitlines()
        if "open" in found:
            print(f"  change permissions in {FOLDER}/: for its owner only")
            self._sh(CLOSE)

    def help(self) -> str:
        return (f"- Secrets: one file each in `{FOLDER}/`, the name is the variable (`cl9 secrets list | get NAME | set NAME`); they are in your "
                "environment from the start. Never write one into another file, a message or a command line. When one is missing, ask the owner.")

    def names(self) -> list[str]:
        return sorted(self._sh(LIST).splitlines())  # the shell's order follows the locale, which differs between machines

    def argv(self, command: Sequence[str]) -> list[str]:
        return ["sh", "-c", LOAD, "sh", str(self.project.path), *command] if self._holds() else [*command]

    def get(self, name: str) -> int:
        command = self._line(GET, self._name(name))
        user = account.other(self.project.path)
        return attach(account.argv(user, self.project.path, command) if user else command, self.project.path)

    def set(self, name: str, value: str) -> None:
        self._sh(SET, self._name(name), input=value)

    def _holds(self) -> bool:
        """Is there anything to set? Without, a command line is left as it is."""
        try:
            return any(not n.startswith(".") for n in os.listdir(self.project.path / FOLDER))
        except FileNotFoundError:
            return False
        except OSError:  # closed to us, not to the project's user
            return True

    @staticmethod
    def _name(name: str) -> str:
        if not name or name.startswith(".") or "/" in name or not name.isprintable():
            raise PartError(f"not a name for a secret: {name!r}: a file name in {FOLDER}, not hidden")
        return name

    def _line(self, script: str, *args: str) -> list[str]:
        return ["sh", "-c", script, "sh", str(self.project.path), *args]

    def _sh(self, script: str, *args: str, input: str | None = None) -> str:
        try:
            r = capture(self._line(script, *args), cwd=self.project.path, input=input, timeout=60)
        except Timeout:
            raise PartError(f"no answer within 60 s about {FOLDER}") from None
        if r.returncode != 0:
            said = r.stderr.strip().splitlines()
            raise PartError(said[-1].removeprefix("cl9: ") if said else f"exit {r.returncode}")
        return r.stdout


class Given(Secrets):
    """What `cl9 snapshot restore --from` has instead: there is no project, and cl9's own `SNAPSHOT_…` variables are the secrets."""

    settable = False

    def diff(self) -> list[Difference]:
        return []

    def fix(self) -> None: ...

    def help(self) -> str:
        return ""

    def names(self) -> list[str]:
        return [n for n in os.environ if n.startswith("SNAPSHOT_")]

    def argv(self, command: Sequence[str]) -> list[str]:
        return [*command]  # they are there already

    def get(self, name: str) -> int:
        raise PartError("there is no project whose secrets these would be")

    def set(self, name: str, value: str) -> None:
        raise PartError("there is no project whose secrets these would be")
