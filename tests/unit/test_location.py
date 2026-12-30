"""A location is a folder here or `ssh://[user@]server[:port][/path]` (ADR 0025 §1)."""

import pytest

from cl9 import index
from cl9.location import Location, parse


@pytest.mark.parametrize(("text", "location"), [
    ("ssh://server", Location("server")),
    ("ssh://server/", Location("server")),
    ("ssh://server/home/me/math/", Location("server", path="/home/me/math")),
    ("ssh://me@server/~/math", Location("server", "me", path="~/math")),
    ("ssh://me@server:2222/~", Location("server", "me", 2222, "~")),
    ("ssh://[::1]:22/x y", Location("[::1]", port=22, path="/x y"))])
def test_parse_and_print(text, location):
    assert parse(text) == location and parse(str(location)) == location


@pytest.mark.parametrize("text", ["~/Projects/math", "me@server/math", "server:/x", "."])
def test_everything_else_is_a_folder_here(text):
    assert parse(text) is None


@pytest.mark.parametrize("text", ["ssh://", "ssh:///x", "ssh://-x/y", "ssh://-u@server", "ssh://a b/x", "ssh://s:x/y"])
def test_wrong(text):
    with pytest.raises(ValueError, match="not a location"):
        parse(text)


def test_what_ssh_gets():
    at = parse("ssh://me@[::1]:2222/x")
    assert (at.host, at.port, at.label, at.machine.path) == ("me@::1", 2222, "me@[::1]:2222", "")


def test_the_index_keeps_both_kinds_apart(tmp_path, monkeypatch):
    monkeypatch.setenv("CL9_HOME", str(tmp_path))
    idx = index.Index([index.Entry("u1", "/p")], remote=[index.RemoteEntry("u2", "ssh://s/q", 'a "b"', "2026-12-30T14:00:00+01:00")])
    idx.save()
    read = index.load()
    assert read.remote == idx.remote and [e.uuid for e in read.projects] == ["u1"] and read.by_uuid("u2") is None
    assert not read.old and list(tmp_path.iterdir()) == [index.file()]
