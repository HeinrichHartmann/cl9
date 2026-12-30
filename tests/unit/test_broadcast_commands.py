"""`cl9 X` and `cl9 broadcast X` are one definition, registered twice (ADR 0016): checked on the click objects."""

import click
import pytest

from cl9.cli import main

# not about one project, so there is nothing to repeat; and `migrate`: each project's plan needs a yes of its own (ADR 0027)
ABOUT_ALL = {"migrate", "list", "init", "ui", "broadcast", "skill", "global", "daemon", "cron", "secrets", "registry", "_look", "_at", "_watch", "_end"}


def leaves(group: click.Group, path: tuple[str, ...] = ()) -> dict[tuple[str, ...], click.Command]:
    out = {}
    for name, c in group.commands.items():
        out |= leaves(c, (*path, name)) if isinstance(c, click.Group) else {(*path, name): c}
    return out


def per_project() -> dict[tuple[str, ...], click.Command]:
    return {p: c for p, c in leaves(main).items() if p[0] not in ABOUT_ALL}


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
