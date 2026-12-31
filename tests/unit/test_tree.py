"""A tar stream from a machine that is not to be trusted must not write outside the new folder (`tree.unpack`)."""

import io
import os
import sys
import tarfile

import pytest

from cl9 import tree


def stream(*members):
    """Each: (name, kind, more): a file with this content, a folder, a link to, or a tar type."""
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w|", format=tarfile.PAX_FORMAT) as tar:
        for name, kind, more in members:
            info = tarfile.TarInfo(name)
            info.mode = 0o755
            if kind == "file":
                info.size = len(more)
                tar.addfile(info, io.BytesIO(more))
                continue
            info.type = {"dir": tarfile.DIRTYPE, "link": tarfile.SYMTYPE, "hard": tarfile.LNKTYPE, "device": tarfile.CHRTYPE, "fifo": tarfile.FIFOTYPE}[kind]
            info.linkname = more
            tar.addfile(info)
    out.seek(0)
    return out


def unpack(tmp_path, data, size=1000, entries=10):
    base = tmp_path / "base"
    (base / "tree").mkdir(parents=True)
    (base / "notes").mkdir()
    tree.unpack(data, base, size, entries)
    return base


def outside(tmp_path):
    return sorted(p.name for p in tmp_path.iterdir() if p.name != "base")


@pytest.mark.parametrize("members", [
    [("/tree/x", "file", b"x")],
    [("tree/../../x", "file", b"x")],
    [("x", "file", b"x")],
    [("other/x", "file", b"x")],
    [("tree/a", "link", "/etc")],
    [("tree/a", "link", "..")],
    [("tree/a", "link", "../../x")],
    [("tree/s1", "link", "."), ("tree/s2", "link", "s1/..")],  # each looks harmless by its text
    [("tree/a", "link", "."), ("tree/a/b", "link", "x")],  # made through the first
    [("tree/a", "link", "../tree/x")],  # leaves and comes back: not after the folder has its name
    [("tree/sub/s1", "link", ".."), ("tree/sub/s2", "link", "s1/../tree/x")],
    [("tree/a", "link", "b"), ("tree/b", "link", "a")],
    [("tree/a", "link", ".."), ("tree/a/b", "file", b"x")],
    [("tree/a", "hard", "/etc/passwd")],
    [("tree/a", "device", "")],
    [("tree/a", "fifo", "")],
    [("notes/a", "link", "x")],
    [("tree/a", "file", b"x"), ("tree/a", "file", b"y")],
    [("tree/a", "file", b"x"), ("tree/a/b", "file", b"y")],
], ids=lambda m: " ".join(f"{n}:{k}" for n, k, _ in m))
def test_refused(tmp_path, members):
    with pytest.raises((tree.Refused, OSError)):
        unpack(tmp_path, stream(*members))
    assert outside(tmp_path) == []
    assert not any(os.path.islink(p) and tree.leads_out(str(tmp_path / "base/tree"), p.name) for p in (tmp_path / "base/tree").iterdir())


def test_no_setuid_and_nothing_written_over(tmp_path):
    info = tarfile.TarInfo("tree/a")
    info.mode, info.size = 0o6755, 1
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w|") as tar:
        tar.addfile(info, io.BytesIO(b"x"))
    out.seek(0)
    assert (unpack(tmp_path, out) / "tree/a").stat().st_mode & 0o7777 == 0o755


@pytest.mark.parametrize(("members", "size", "entries"), [
    ([("tree/a", "file", b"x" * (17 * 1024 * 1024))], 1000, 10),
    ([(f"tree/{n}", "file", b"") for n in range(200)], 1000, 10),
], ids=["bytes", "entries"])
def test_no_more_than_announced(tmp_path, members, size, entries):
    with pytest.raises(tree.Refused, match="announced"):
        unpack(tmp_path, stream(*members), size, entries)


def test_a_header_that_claims_too_much_is_not_read_into_memory(tmp_path):
    info = tarfile.TarInfo("pax")
    info.type, info.size = tarfile.XHDTYPE, 1 << 40
    data = io.BytesIO(info.tobuf(tarfile.GNU_FORMAT) + b"0" * (20 * 1024 * 1024))
    with pytest.raises(tree.Refused):
        unpack(tmp_path, data)


@pytest.mark.parametrize("odd", [
    "odd-ü",
    pytest.param(os.fsdecode(b"odd-\xff"), marks=pytest.mark.skipif(sys.platform == "darwin", reason="APFS takes only UTF-8 file names")),
], ids=["utf-8", "not-utf-8"])
def test_what_is_packed_arrives(tmp_path, odd):
    src = tmp_path / "src"
    (src / "d").mkdir(parents=True)
    (src / "d/f").write_text("x")
    (src / "up").symlink_to("d/f")
    (src / odd).write_text("y")
    items = tree.walk(src).items
    data = io.BytesIO()
    tree.pack(items, data)
    data.seek(0)
    base = unpack(tmp_path, data)
    assert tree.differences(tree.listing(items), tree.listing(tree.walk(base / "tree").items)) == []


def test_an_endless_header_is_not_read(tmp_path):
    info = tarfile.TarInfo("x")
    info.type, info.size = tarfile.XHDTYPE, tree.HEADER_LIMIT + 1
    stream = io.BytesIO(info.tobuf(tarfile.USTAR_FORMAT) + b"1" * 2_000_000)
    with pytest.raises(tree.Refused, match="header"):
        tree.unpack(stream, tmp_path, 10_000_000, 10)
    assert stream.tell() < tree.HEADER_LIMIT
