"""The check of the disk (ADR 0029 §2), with what findmnt, lsblk and fdesetup print. `{root}` in a key is the test's folder."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from click.testing import CliRunner

from cl9.cli import main
from cl9.providers import disk


def fs(source, fstype="ext4"):
    return {"filesystems": [{"source": source, "fstype": fstype}]}


def node(name, kind, *below, uuid=None):
    return {"name": name, "kname": name, "type": kind, "uuid": uuid, **({"children": [*below]} if below else {})}


def blocks(*nodes):
    return {"blockdevices": [*nodes]}


PART = node("vda1", "part", node("vda", "disk"), uuid="1111")
LUKS = node("home", "crypt", node("vda2", "part", node("vda", "disk")), uuid="2222")
LVM = node("vg0-root", "lvm", node("cryptlvm", "crypt", node("sda2", "part", node("sda", "disk"))))
HALF = node("vg0-data", "lvm", node("cryptlvm", "crypt", node("sda2", "part", node("sda", "disk"))),
            node("sdb1", "part", node("sdb", "disk")))  # one of two volumes is in the clear
FILE = node("home", "crypt", node("loop0", "loop"))  # a LUKS file, mounted by a loop device
NO_SWAP = "Filename\t\t\t\tType\t\tSize\t\tUsed\t\tPriority\n"


def swap(name, kind="partition"):
    return f"{NO_SWAP}{name}                               {kind}\t\t4194300\t\t0\t\t-2\n"


class Machine:
    """A Linux machine as its programs describe it; the folders to look at are real ones below `root`."""

    def __init__(self, root, monkeypatch):
        self.root, self.said, self.asked = root, {}, []
        for name in ("project", "cl9"):
            (root / name).mkdir()
        for name in ("home", "cryptlvm", "swap"):
            self.mapped(name, "CRYPT-LUKS2-2222-home")
        (root / "swaps").write_text(NO_SWAP)
        monkeypatch.setattr(disk.sys, "platform", "linux")
        monkeypatch.setattr(disk, "SWAPS", root / "swaps")
        monkeypatch.setattr(disk, "BLOCKS", root / "block")
        monkeypatch.setattr(disk, "CONTAINER", (root / "in-a-container",))
        monkeypatch.setattr(disk, "capture", self.capture)

    def capture(self, argv, timeout):
        assert timeout == disk.LIMIT
        self.asked.append(argv[0])
        key = argv[-1] if argv[0] != "lsblk" or "-s" in argv else "all"
        answer = self.said.get(f"{argv[0]} {key.replace(str(self.root), '{root}')}") or self.said.get(argv[0])
        if answer is None:
            raise FileNotFoundError(argv[0])
        if answer == "hangs":
            raise subprocess.TimeoutExpired(argv, timeout)
        if answer == "fails":
            return subprocess.CompletedProcess(argv, 32, "", "not a block device")
        return subprocess.CompletedProcess(argv, 0, answer if isinstance(answer, str) else json.dumps(answer), "")

    def on(self, source, tree, fstype="ext4"):
        """Both folders lie on this device."""
        self.said["findmnt"] = fs(source, fstype)
        self.said[f"lsblk {source}"] = blocks(tree)

    def backing(self, loop, file):
        (self.root / "block" / loop / "loop").mkdir(parents=True)
        (self.root / "block" / loop / "loop/backing_file").write_text(f"{file}\n")

    def mapped(self, kname, uuid):
        (self.root / "block" / kname / "dm").mkdir(parents=True, exist_ok=True)
        (self.root / "block" / kname / "dm/uuid").write_text(f"{uuid}\n")

    def told(self):
        found = disk.diff({"project": self.root / "project", "cl9": self.root / "cl9"})
        assert all(d.severity == "warn" for d in found) and len(found) < 2
        return found[0].text if found else ""


@pytest.fixture
def machine(tmp_path, monkeypatch):
    return Machine(tmp_path, monkeypatch)


def test_plain_partition(machine):
    machine.on("/dev/vda1", PART)
    assert machine.told() == "not encrypted: project, cl9"


@pytest.mark.parametrize(("source", "tree"), [("/dev/mapper/home", LUKS), ("/dev/mapper/vg0-root", LVM)], ids=["luks", "lvm-on-luks"])
def test_encrypted_and_no_swap(machine, source, tree):
    machine.on(source, tree)
    assert machine.told() == ""


@pytest.mark.parametrize("kind", ["INTEGRITY", "VERITY"])
def test_a_device_that_only_checks_is_not_encryption(machine, kind):
    machine.on("/dev/mapper/home", LUKS)
    machine.mapped("home", f"CRYPT-{kind}-home")
    assert machine.told() == "not encrypted: project, cl9"
    machine.on("/dev/mapper/home", node("home", "crypt", node("cryptlvm", "crypt", node("vda", "disk"))))  # it checks what is encrypted
    assert machine.told() == ""


def test_a_mapped_device_of_unknown_kind(machine):
    machine.on("/dev/mapper/other", node("dm-9", "crypt", node("vda", "disk")))
    assert machine.told() == "cannot tell whether encrypted: project, cl9 (the kind of /dev/dm-9 is not known)"


@pytest.mark.parametrize(("below", "above", "told"), [
    (fs("tmpfs", "tmpfs"), fs("/dev/vda1"), "not encrypted: project, cl9"),
    (fs("/dev/mapper/home"), fs("/dev/vda1"), "not encrypted: project, cl9"),
    (fs("systemd-1", "autofs"), fs("/dev/mapper/home"), "")], ids=["over-memory", "over-luks", "automount"])
def test_mounted_over_each_other_the_last_counts(machine, below, above, told):
    machine.on("/dev/vda1", PART)
    machine.on("/dev/mapper/home", LUKS)
    machine.said["findmnt"] = {"filesystems": below["filesystems"] + above["filesystems"]}
    assert machine.told() == told


def test_a_volume_that_is_only_partly_encrypted(machine):
    machine.on("/dev/mapper/vg0-data", HALF)
    assert machine.told() == "not encrypted: project, cl9"


def test_luks_in_a_file_on_a_plain_disk(machine):
    (machine.root / "home.luks").touch()
    machine.backing("loop0", machine.root / "home.luks")
    machine.on("/dev/mapper/home", FILE)
    assert machine.told() == ""


@pytest.mark.parametrize(("source", "tree", "told"), [("/dev/mapper/home", LUKS, ""), ("/dev/vda1", PART, "not encrypted: project, cl9")])
def test_a_loop_device_is_as_its_file_is(machine, source, tree, told):
    (machine.root / "disk.img").touch()
    machine.backing("loop1", machine.root / "disk.img")
    machine.on("/dev/loop1", node("loop1", "loop"))
    machine.said["findmnt {root}/disk.img"] = fs(source)
    machine.said[f"lsblk {source}"] = blocks(tree)
    assert machine.told() == told


def test_a_loop_device_whose_file_cannot_be_seen(machine):
    machine.on("/dev/loop1", node("loop1", "loop"))
    assert machine.told() == "cannot tell whether encrypted: project, cl9 (the file behind /dev/loop1 is not known)"
    machine.backing("loop1", machine.root / "gone.img")
    assert "out of sight" in machine.told()


def test_encrypted_disk_with_a_plain_swap_partition(machine):
    machine.on("/dev/mapper/home", LUKS)
    machine.said["lsblk /dev/vda3"] = blocks(node("vda3", "part", node("vda", "disk")))
    (machine.root / "swaps").write_text(swap("/dev/vda3"))
    assert machine.told() == "not encrypted: swap /dev/vda3"


def test_swap_partition_encrypted_at_every_start(machine):
    machine.on("/dev/mapper/home", LUKS)
    machine.said["lsblk /dev/dm-1"] = blocks(node("swap", "crypt", node("vda3", "part")))
    (machine.root / "swaps").write_text(swap("/dev/dm-1"))
    assert machine.told() == ""


@pytest.mark.parametrize(("source", "tree", "told"), [("/dev/mapper/home", LUKS, ""), ("/dev/vda1", PART, "not encrypted: swap {}")])
def test_swap_file(machine, source, tree, told):
    file = machine.root / "swap file"
    file.touch()
    machine.on("/dev/mapper/home", LUKS)
    machine.said["findmnt {root}/swap file"] = fs(source)
    machine.said[f"lsblk {source}"] = blocks(tree)
    (machine.root / "swaps").write_text(swap(str(file).replace(" ", "\\040"), "file"))
    assert machine.told() == told.format(file)


def test_zram_and_memory_are_no_finding(machine):
    machine.said["findmnt"] = fs("tmpfs", "tmpfs")
    (machine.root / "swaps").write_text(swap("/dev/zram0"))
    assert machine.told() == "" and "lsblk" not in machine.asked


def test_a_folder_that_is_not_there_yet(machine):
    machine.on("/dev/vda1", PART)
    shutil.rmtree(machine.root / "cl9")
    machine.said["findmnt {root}"] = fs("/dev/vda1")
    assert machine.told() == "not encrypted: project, cl9"


def test_folders_on_different_file_systems(machine):
    machine.said["findmnt {root}/project"] = fs("/dev/vda1")
    machine.said["findmnt {root}/cl9"] = fs("server:/export", "nfs4")
    machine.said["lsblk /dev/vda1"] = blocks(PART)
    assert machine.told() == "not encrypted: project; cannot tell whether encrypted: cl9 (nfs4 file system)"


@pytest.mark.parametrize(("source", "fstype"), [("overlay", "overlay"), ("tank/home", "zfs"), ("//server/share", "cifs"),
                                                ("user@server:/home", "fuse.sshfs"), ("/dev/sda1:/dev/sdb1", "bcachefs")])
def test_file_systems_that_say_nothing(machine, source, fstype):
    machine.said["findmnt"] = fs(source, fstype)
    assert machine.told() == f"cannot tell whether encrypted: project, cl9 ({fstype} file system)"


@pytest.mark.parametrize(("others", "told"), [([], ""), ([node("sdb", "disk", uuid="2222")], "btrfs that may have several devices")])
def test_btrfs(machine, others, told):
    machine.on("/dev/mapper/home", LUKS, "btrfs")
    machine.said["lsblk all"] = blocks(node("vda", "disk", node("vda2", "part", node("home", "crypt", uuid="2222"))), *others)
    assert told in machine.told() and bool(told) == bool(machine.told())


def test_in_a_container(machine):
    machine.on("/dev/mapper/home", LUKS)
    (machine.root / "in-a-container").touch()
    assert machine.told() == "cannot tell whether encrypted: the disk (in a container)" and not machine.asked


@pytest.mark.parametrize(("answers", "why"), [
    ({}, "findmnt not found"),
    ({"findmnt": fs("/dev/vda1")}, "lsblk not found"),
    ({"findmnt": fs("/dev/root"), "lsblk": "fails"}, "lsblk failed"),
    ({"findmnt": "no json"}, "findmnt gave no answer that cl9 understands")])
def test_tools_missing_or_of_no_use(machine, answers, why):
    machine.said = answers
    assert machine.told() == f"cannot tell whether encrypted: project, cl9 ({why})"


def test_a_tool_that_hangs_is_asked_once(machine):
    machine.said["findmnt"] = "hangs"
    assert machine.told() == "cannot tell whether encrypted: project, cl9 (findmnt does not answer)"
    assert machine.asked == ["findmnt"]


def test_a_real_program_that_hangs(tmp_path, monkeypatch):
    (tmp_path / "findmnt").write_text("#!/bin/sh\nexec sleep 30\n")
    (tmp_path / "findmnt").chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setattr(disk.sys, "platform", "linux")
    monkeypatch.setattr(disk, "CONTAINER", ())
    monkeypatch.setattr(disk, "SWAPS", tmp_path / "swaps")
    (tmp_path / "swaps").write_text(NO_SWAP)
    monkeypatch.setattr(disk, "LIMIT", 0.2)
    assert "findmnt does not answer" in disk.diff({"project": tmp_path})[0].text


@pytest.mark.parametrize(("said", "told"), [
    ("FileVault is On.\n", ""),
    ("FileVault is Off.\n", "not encrypted: project, cl9"),
    ("FileVault is On.\nEncryption in progress: Percent completed = 12\n", "FileVault is neither on nor off"),
    (None, "fdesetup not found")])
def test_filevault(machine, monkeypatch, said, told):
    monkeypatch.setattr(disk.sys, "platform", "darwin")
    if said:
        machine.said["fdesetup"] = said
    assert told in machine.told() and bool(told) == bool(machine.told())


def test_filevault_says_nothing_about_other_volumes(machine, monkeypatch):
    monkeypatch.setattr(disk.sys, "platform", "darwin")
    machine.said["fdesetup"] = "FileVault is On.\n"
    (found,) = disk.diff({"project": Path("/Volumes/stick/project")})
    assert found.text == "cannot tell whether encrypted: project (on another volume, which FileVault does not cover)"


# ---- in doctor ----------------------------------------------------------------------------------

def test_doctor_warns_and_its_exit_code_stays(machine, monkeypatch, tmp_path):
    cl9 = lambda *args: CliRunner().invoke(main, [*args])
    monkeypatch.setenv("CL9_HOME", str(tmp_path / "cl9"))
    monkeypatch.setenv("CL9_SKILL_HOME", str(tmp_path / "skills"))
    machine.on("/dev/mapper/home", LUKS)
    for name in ("one", "two"):
        r = cl9("init", str(tmp_path / "project" / name), "-t", "project", "--storage", "none", "--tasks", "none", "--screen-manager", "none")
        assert r.exit_code == 0, r.output
    cl9("skill", "install")
    root = str(tmp_path / "project/one")
    assert cl9("doctor", root, "--strict").exit_code == 0 and " disk " not in cl9("doctor", root).output

    machine.on("/dev/vda1", PART)
    for args in (["doctor", root, "--strict"], ["doctor", root, "--fix", "--strict"]):
        r = cl9(*args)
        assert r.exit_code == 0 and f"not encrypted: project folder, {tmp_path / 'cl9'}" in r.output, r.output
        assert r.output.endswith("result: warn\n")
    found = json.loads(cl9("doctor", root, "--json").output)["findings"]
    assert [d["severity"] for d in found if d["part"] == "disk"] == ["warn"]

    r = cl9("global", "doctor")
    (line,) = [ln for ln in r.output.splitlines() if "encrypted" in ln]
    assert r.exit_code == 0 and all(str(tmp_path / p) in line for p in ("cl9", "project/one", "project/two")), r.output
