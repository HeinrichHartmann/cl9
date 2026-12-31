"""A file that is gone by the time it is looked at is left out of a move (git's maintenance lock, for one). The folder
that holds it all being gone is still an error."""

import io
import os
import shutil
import tarfile

import pytest

from cl9 import moving, tree


@pytest.fixture
def src(tmp_path):
    root = tmp_path / "src"
    (root / "d/sub").mkdir(parents=True)
    (root / "d/sub/inner").write_text("i")
    (root / "keep").write_text("k")
    (root / "lock").write_text("l")
    (root / "link").symlink_to("keep")
    return root


def remove(path):
    if os.path.isdir(path) and not os.path.islink(path):
        shutil.rmtree(path)
    else:
        os.unlink(path)


def names(rows):
    return [r[0] for r in rows]


def vanishing_after(monkeypatch, function, at, victim):
    """`victim` goes right after `os.function(at)` has answered for the first time."""
    real, done = getattr(os, function), []

    def call(path, *a, **kw):
        out = real(path, *a, **kw)
        if str(path) == str(at) and not done:
            done.append(1)  # first: removing looks at it too
            remove(victim)
        return out

    monkeypatch.setattr(os, function, call)


@pytest.mark.parametrize("gone", ["lock", "link", "d"])
def test_gone_between_the_listing_of_a_folder_and_the_look_at_its_entries(src, monkeypatch, gone):
    real = os.scandir

    class Entries:
        def __init__(self, folder):
            with real(folder) as entries:
                self.all = list(entries)  # listed, not yet looked at
            if folder == src and os.path.lexists(src / gone):
                remove(src / gone)

        def __enter__(self):
            return iter(self.all)

        def __exit__(self, *a):
            return None

    monkeypatch.setattr(os, "scandir", Entries)
    found = tree.walk(src)
    assert f"tree/{gone}" not in [i[0] for i in found.items] and "tree/keep" in [i[0] for i in found.items]


def test_a_folder_gone_before_it_is_listed(src, monkeypatch):
    real = os.scandir

    def scandir(folder):
        if folder == src / "d" and (src / "d").exists():
            remove(src / "d")
        return real(folder)

    monkeypatch.setattr(os, "scandir", scandir)
    assert [i[0] for i in tree.walk(src).items] == ["tree", "tree/keep", "tree/link", "tree/lock"]


def packed(items):
    out = io.BytesIO()
    tree.pack(items, out)
    out.seek(0)
    with tarfile.open(fileobj=out, mode="r|") as tar:
        return [m.name for m in tar]


@pytest.mark.parametrize("gone", ["lock", "link", "d"])
def test_gone_after_the_walk(src, gone):
    items = tree.walk(src).items
    remove(src / gone)
    left = [i[0] for i in items if os.path.lexists(i[2])]
    assert f"tree/{gone}" not in left
    assert names(tree.listing(items)) == left
    assert packed(items) == left
    assert tree.snapshot(items) == tree.snapshot([i for i in items if i[0] in left])
    assert gone not in tree.changed(items, 0)


@pytest.mark.parametrize(("use", "gone"), [(tree.listing, "lock"), (packed, "lock"), (tree.listing, "link"), (packed, "link")])
def test_gone_between_the_stat_and_the_read(src, monkeypatch, use, gone):
    items = tree.walk(src).items
    vanishing_after(monkeypatch, "lstat", src / gone, src / gone)
    assert f"tree/{gone}" not in [r if isinstance(r, str) else r[0] for r in use(items)]
    assert not os.path.lexists(src / gone)


@pytest.mark.parametrize("use", [tree.listing, tree.snapshot, packed, lambda items: tree.changed(items, 0)],
                         ids=["listing", "snapshot", "pack", "changed"])
def test_the_source_itself_gone_is_an_error(src, use):
    items = tree.walk(src).items
    shutil.rmtree(src)
    with pytest.raises(FileNotFoundError):
        use(items)
    with pytest.raises(FileNotFoundError):
        tree.walk(src)


def test_a_note_gone_before_it_is_taken(tmp_path, monkeypatch):
    folder, memory = tmp_path / "notes", tmp_path / "memory"
    folder.mkdir()
    (folder / "gone.md").write_text("g")
    (folder / "kept.md").write_text("k")
    found = tree.notes(folder)
    (folder / "gone.md").unlink()
    monkeypatch.setattr(tree, "notes", lambda _: found)
    moving._take_notes(folder, memory)
    assert [p.name for p in memory.iterdir()] == ["kept.md"]
