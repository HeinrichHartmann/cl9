"""`cl9 X` and `cl9 broadcast X` are one definition, registered twice (ADR 0016): checked on the click objects."""

import socket

import click
import pytest

from cl9 import index, registry
from cl9.broadcast import DEEPEST, _parse, gather
from cl9.cli import main
from cl9.manifest import Manifest

# not about one project, so there is nothing to repeat (`import` makes one); and `migrate`: each project's plan needs a yes of its own (ADR 0027)
ABOUT_ALL = {"import", "migrate", "list", "init", "ui", "broadcast", "skill", "global", "daemon", "cron", "registry", "_look", "_at", "_watch", "_started"}


def leaves(group: click.Group, path: tuple[str, ...] = ()) -> dict[tuple[str, ...], click.Command]:
    out = {}
    for name, c in group.commands.items():
        out |= leaves(c, (*path, name)) if isinstance(c, click.Group) else {(*path, name): c}
    return out


def per_project() -> dict[tuple[str, ...], click.Command]:
    one = {("secrets", "get"), ("snapshot", "restore"), ("snapshot", "drop"), ("export",)}  # a value, a folder, a yes, a terminal, leaving: for one
    return {p: c for p, c in leaves(main).items() if p[0] not in ABOUT_ALL and p not in one}


def broadcast() -> click.Group:
    b = main.commands["broadcast"]
    assert isinstance(b, click.Group), "`cl9 broadcast` takes words and passes them on; it should have commands of its own"
    return b


def looks(c: click.Command) -> tuple:
    """All that a user can see or type."""
    ps = [(type(p).__name__, p.name, tuple(p.opts), tuple(p.secondary_opts), repr(p.type), p.nargs, p.required, p.multiple, repr(p.default),
           getattr(p, "is_flag", None), getattr(p, "help", None)) for p in c.params]
    return c.help, ps, c.context_settings.get("ignore_unknown_options"), c.context_settings.get("allow_interspersed_args")


def test_broadcast_offers_exactly_the_commands_about_one_project():
    assert set(leaves(broadcast())) == set(per_project())


@pytest.mark.parametrize("path", sorted(per_project()), ids=" ".join)
def test_both_take_the_same(path):
    many = leaves(broadcast()).get(path)
    assert many, f"no `cl9 broadcast {' '.join(path)}`"
    assert looks(many) == looks(per_project()[path])


@pytest.mark.parametrize(("group", "commands"), [("task", {"list", "create"}), ("wiki", {"list"}), ("presentation", {"list"})])
def test_what_can_be_done_with_the_content(group, commands):
    c = main.commands[group]
    assert isinstance(c, click.Group) and set(c.commands) == commands


# ---- which projects -----------------------------------------------------------------------------

MARS, VENUS, IO = ("aaaa1111-0000-0000-0000-000000000000", "bbbb2222-0000-0000-0000-000000000000",
                   "cccc3333-0000-0000-0000-000000000000")


@pytest.fixture
def known(tmp_path, monkeypatch):
    """mars here, venus and io on two other nodes; `asked` collects the nodes that are asked."""
    monkeypatch.setenv("CL9_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(socket, "gethostname", lambda: "laptop.example")
    root = tmp_path / "mars"
    (root / ".cl9").mkdir(parents=True)
    Manifest(name="mars", type="research", uuid=MARS, labels={"crew": "a", "node": "server"}).save(root)
    idx = index.Index()
    idx.register(MARS, root)
    idx.remote = [index.RemoteEntry(VENUS, "ssh://me@server:2222/p/venus"), index.RemoteEntry(IO, "ssh://moon/p/io")]
    idx.save()
    asked = []

    def reach(wanted):
        asked.extend(at.server for _, at in wanted)
        labels = {VENUS: {"type": "research", "node": "moon"}, IO: {"type": "domain", "crew": "a"}}
        return [("", {"project": at.path.rsplit("/", 1)[-1], "labels": labels[u], "standard": 5}) for u, at in wanted]

    monkeypatch.setattr(registry, "reach", reach)
    return asked


@pytest.mark.parametrize(("uuids", "wanted", "local", "names", "asked"), [
    ([], [], False, ["io", "mars", "venus"], ["server", "moon"]),
    ([], [], True, ["mars"], []),
    ([], [("type", "research")], False, ["mars", "venus"], ["server", "moon"]),
    ([], [("crew", "a")], False, ["io", "mars"], ["server", "moon"]),
    ([], [("crew", "a"), ("type", "domain")], False, ["io"], ["server", "moon"]),
    ([], [("node", "server")], False, ["venus"], ["server"]),  # not what a manifest or an answer says about `node`
    ([], [("node", "LAPTOP")], False, ["mars"], []),
    ([], [("node", "server"), ("node", "moon")], False, [], []),
    ([IO], [], False, ["io"], ["moon"]),
    ([MARS], [("node", "moon")], False, [], []),
])
def test_selection(known, uuids, wanted, local, names, asked):
    assert [t.name for t in gather(uuids, wanted, local)] == names
    assert known == asked


def test_a_uuid_in_two_places_is_in_no_selection_to_run(known):
    idx = index.load()
    idx.remote.append(index.RemoteEntry(MARS, "ssh://moon/p/mars"))
    idx.save()
    (t,) = [t for t in gather([], [], False) if t.uuid == MARS]
    assert "several places" in t.problem and "ssh://moon/p/mars" in t.problem
    assert [t.problem for t in gather([MARS], [], True)] == [""]


def test_the_table_names_this_node_as_the_attribute_does():
    from cl9 import lists, registry
    row = {"project": "p", "uuid": "ab12", "path": "/p", "agent": None, "outdated": False, "machine": registry.LOCAL, "seen": None}
    assert lists._shown(row, [("ab12", "p")])["node"] == registry.node(None) != registry.LOCAL


@pytest.mark.parametrize("depth, taken", [(1, True), (DEEPEST, True), (DEEPEST + 1, False), (20_000, False), (100_000, False)])
def test_an_answer_nested_too_deep_is_none(depth, taken):
    """How deep Python itself goes depends on its version; printing what it took once filled the memory of the machine."""
    for text in ("[" * depth + "]" * depth, '{"a":' * (depth - 1) + "{}" + "}" * (depth - 1)):
        assert (_parse(text) is not None) == taken
