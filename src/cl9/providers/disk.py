"""Whether folders and the swap are on an encrypted disk (ADR 0029 §2). It belongs to the machine, so it is no part of a
project. It only looks: no root, no question, nothing changed. What it cannot tell it says, and never takes for encrypted."""

from __future__ import annotations

import json
import os
import re
import sys
from collections.abc import Callable
from pathlib import Path

from ..parts import Difference
from .process import Timeout, capture

LIMIT = 5.0  # seconds for each program
SWAPS = Path("/proc/swaps")
BLOCKS = Path("/sys/block")
CONTAINER = (Path("/.dockerenv"), Path("/run/.containerenv"), Path("/run/systemd/container"))  # one of these is there in one


class _Unknown(Exception):
    """The message says why it cannot be told."""


class _Look:
    def __init__(self):
        self.clear: list[str] = []  # not encrypted
        self.unknown: dict[str, list[str]] = {}  # why -> what
        self._hung: set[str] = set()  # programs that are not asked again
        self._devices: dict[str, bool] = {}

    def see(self, what: str, encrypted: Callable[[], bool]) -> None:
        try:
            if not encrypted():
                self.clear.append(what)
        except _Unknown as e:
            self.unknown.setdefault(str(e), []).append(what)

    def _ask(self, *argv: str) -> str:
        if argv[0] in self._hung:
            raise _Unknown(f"{argv[0]} does not answer")
        try:
            r = capture([*argv], timeout=LIMIT)
        except Timeout:
            self._hung.add(argv[0])
            raise _Unknown(f"{argv[0]} does not answer") from None
        except FileNotFoundError:
            raise _Unknown(f"{argv[0]} not found") from None
        except OSError as e:
            raise _Unknown(f"{argv[0]}: {e.strerror}") from None
        if r.returncode:
            raise _Unknown(f"{argv[0]} failed")
        return r.stdout

    def _list(self, key: str, *argv: str) -> list[dict]:
        try:
            if found := json.loads(self._ask(*argv))[key]:
                return found
        except (ValueError, KeyError, TypeError):
            pass
        raise _Unknown(f"{argv[0]} gave no answer that cl9 understands")

    # ---- Linux ----------------------------------------------------------------------------------

    def folder(self, path: Path, behind: tuple[str, ...] = ()) -> bool:
        """The file system `path` is on, or would be: encrypted, or in memory."""
        there = Path(os.path.realpath(path))
        while not os.path.exists(there) and there != there.parent:  # not made yet, or closed to us
            there = there.parent
        found = self._list("filesystems", "findmnt", "-J", "-v", "-o", "SOURCE,FSTYPE", "-T", str(there))[-1]  # the last of those mounted over each other
        kind, source = str(found.get("fstype")), str(found.get("source"))
        if kind in ("tmpfs", "ramfs"):
            return True
        if kind in ("zfs", "bcachefs", "overlay") or not source.startswith("/dev/"):
            raise _Unknown(f"{kind} file system")
        if kind == "btrfs":
            self._one_device(source)
        return self.device(source, behind)

    def device(self, source: str, behind: tuple[str, ...] = ()) -> bool:
        if source not in self._devices:
            tree = self._list("blockdevices", "lsblk", "-J", "-s", "-o", "NAME,KNAME,TYPE", source)
            self._devices[source] = all(self._below(node, behind) for node in tree)
        return self._devices[source]

    def _below(self, node: dict, behind: tuple[str, ...]) -> bool:
        """`lsblk -s`: the children of a device are what it lies on. All of them have to lead through encryption."""
        name, kind = str(node.get("name")), node.get("type")
        if name.startswith("zram") or (kind == "crypt" and self._enciphers(str(node.get("kname")))):
            return True
        if children := node.get("children"):
            return all(self._below(c, behind) for c in children)
        if kind != "loop":
            return False
        try:
            file = Path((BLOCKS / name / "loop/backing_file").read_text().removesuffix("\n"))
        except OSError:
            raise _Unknown(f"the file behind /dev/{name} is not known") from None
        if name in behind or not os.path.exists(file):
            raise _Unknown(f"the file behind /dev/{name} is out of sight")
        return self.folder(file, (*behind, name))

    def _enciphers(self, kname: str) -> bool:
        """cryptsetup also makes devices that only check what is read; `lsblk` calls them `crypt` too."""
        try:
            return not (BLOCKS / kname / "dm/uuid").read_text().startswith(("CRYPT-INTEGRITY-", "CRYPT-VERITY-"))
        except OSError:
            raise _Unknown(f"the kind of /dev/{kname} is not known") from None

    def _one_device(self, source: str) -> None:
        """btrfs can span devices, and findmnt names only one of them."""
        uuid = self._list("blockdevices", "lsblk", "-J", "-s", "-o", "NAME,TYPE,UUID", source)[0].get("uuid")
        todo, names = self._list("blockdevices", "lsblk", "-J", "-o", "NAME,UUID"), set()
        while todo:
            node = todo.pop()
            todo += node.get("children", [])
            if node.get("uuid") == uuid:
                names.add(node.get("name"))
        if not uuid or len(names) != 1:
            raise _Unknown("btrfs that may have several devices")

    def swaps(self) -> None:
        try:
            lines = SWAPS.read_text().splitlines()[1:]
        except OSError:
            self.unknown.setdefault(f"{SWAPS} cannot be read", []).append("swap")
            return
        for line in lines:
            name, kind = line.split()[:2]
            name = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), name)  # as the kernel writes spaces
            if Path(name).name.startswith("zram"):  # compressed memory
                continue
            self.see(f"swap {name}", lambda name=name, kind=kind: self.folder(Path(name)) if kind == "file" else self.device(name))

    # ---- macOS ----------------------------------------------------------------------------------

    def filevault(self, places: dict[str, Path]) -> None:
        """FileVault is about the startup disk, swap included."""
        def on(path: Path) -> bool:
            if os.path.realpath(path).startswith("/Volumes/"):
                raise _Unknown("on another volume, which FileVault does not cover")
            said = self._ask("fdesetup", "status")
            if "in progress" not in said:
                if "FileVault is On." in said:
                    return True
                if "FileVault is Off." in said:
                    return False
            raise _Unknown("FileVault is neither on nor off")

        for what, path in places.items():
            self.see(what, lambda path=path: on(path))


def diff(places: dict[str, Path]) -> list[Difference]:
    """Of these folders, by what to call each, and of the swap: at most one warning, with what is not encrypted and what
    cannot be told."""
    look = _Look()
    if sys.platform == "darwin":
        look.filevault(places)
    elif sys.platform != "linux":
        look.unknown[f"cl9 does not know how on {sys.platform}"] = ["the disk"]
    elif any(p.exists() for p in CONTAINER):
        look.unknown["in a container"] = ["the disk"]
    else:
        for what, path in places.items():
            look.see(what, lambda path=path: look.folder(path))
        look.swaps()
    said = [f"not encrypted: {', '.join(look.clear)}"] if look.clear else []
    said += [f"cannot tell whether encrypted: {', '.join(what)} ({why})" for why, what in look.unknown.items()]
    return [Difference("warn", "; ".join(said))] if said else []
