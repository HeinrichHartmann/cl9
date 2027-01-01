"""`cl9-gate`: the one door out of the sandbox (ADR 0032). Every subcommand is the `cl9` command of the same kind, called for
the calling project: nothing is implemented here, and nothing asks whether it runs in a sandbox. What needs the owner's yes
(`--force`, `--public`, a file to read) has no option here."""

from __future__ import annotations

import sys
from pathlib import Path

import click

from . import cli, env, msgs, privileges
from .broadcast import LOCAL_ONLY, here


def _caller():
    """The project of the calling agent: as the profile names it, else the one this folder is in."""
    root = env.gate_project()
    return here(Path(root) if root else None)


@click.group(invoke_without_command=True, context_settings={"help_option_names": ["-h", "--help"]})
@click.pass_context
def main(ctx: click.Context) -> None:
    """What reaches other projects, also from inside the sandbox."""
    privileges.drop()
    ctx.meta[LOCAL_ONLY] = False  # the gate has no --local
    if ctx.invoked_subcommand is None:
        click.echo(ctx.get_help())


@main.command()
@click.argument("project")
@click.argument("text")
def send(project: str, text: str) -> None:
    """Send TEXT to the master session of PROJECT, as `cl9 -p PROJECT send`; prints the msg id."""
    caller = _caller()
    cli.send(cli.other(project), text, force=False, msg_id=msgs.new_id(), sender=caller)


@main.command()
@click.argument("msg_id")
@click.option("--status", "state", type=click.Choice(msgs.STATUSES), default="done", show_default=True)
def reply(msg_id: str, state: str) -> None:
    """Reply to message MSG_ID with the text on stdin, as `cl9 msg reply`."""
    cli.msg_reply(_caller(), msg_id, None, state)


@main.command()
@click.argument("project")
@click.argument("title")
@click.option("-d", "--description", "text", default="", help="What it is about")
@click.option("-f", "--file", type=click.Choice(["-"]), help="Read that from stdin")
def task(project: str, title: str, text: str, file: str | None) -> None:
    """Leave a task TITLE for PROJECT, as `cl9 task create TITLE --to PROJECT`; prints where it is."""
    cli.task_create(_caller(), title, text, sys.stdin if file else None, to=project, public=False)


main.add_command(cli.list_, "list")  # who is there: the command itself, as the sandbox cannot read the registry
