"""`cl9 migrate`: the same way for every migration (ADR 0027 §2). What is carried, and how, is in the migrations themselves."""

from __future__ import annotations

import os
import sys
import time

import click

from . import env, msgs, privileges, sending
from .migrate_isolation import ToOperator, ToUser
from .migrate_tasks import MoveTasks
from .migration import HANDOVER, Migration, Options, Record, now
from .parts import PartError
from .project import Project

# WHAT -> TARGET -> migration. An empty target stands for any, such as a path.
KNOWN: dict[str, dict[str, type[Migration]]] = {
    "isolation": {"unix-user": ToUser, "none": ToOperator},
    "tasks": {"github": MoveTasks},
}

ASK = (f"This project is about to change: `cl9 migrate {{what}} {{target}}`. You will be ended, and a new conversation goes on in your place. Write what it needs to know "
       f"into {HANDOVER}: what is in work, what was decided, what is open, and the next steps. No secrets. Start nothing new. Reply when the file is written.")


def known() -> str:
    lines = [f"  cl9 migrate {what} {target or 'PATH'}" for what, targets in KNOWN.items() for target in targets]
    return "\n".join([*lines, "  cl9 migrate location PATH | ssh://SERVER/PATH"])  # `migrate_location`: it has two ends, not one folder


def find(what: str, target: str) -> type[Migration]:
    targets = KNOWN.get(what, {})
    if kind := targets.get(target) or targets.get(""):
        return kind
    raise PartError(f"no migration {what} {target}; there are:\n{known()}")


def run(project: Project, what: str, target: str, options: Options, handover: bool = True, force: bool = False) -> bool:
    """False when the owner did not agree. PartError when it cannot be done or failed; what was done before stays, and the same command goes on."""
    kind = find(what, target)
    record = Record.load(project.path)
    if record and (record.moved or (record.what, record.target) != (what, target)):
        raise PartError(record.text())
    again = record is not None
    record = record or Record(what, target, since=now())
    migration = kind(project, target, options, record)
    lines = migration.plan()
    if not lines and not again:
        click.echo("nothing to do")
        return True
    may_stop(project, force)
    rec = project.agent.status()
    writes = bool(rec and handover and migration.new_conversation)
    click.echo("this needs your OK:\n" + "\n".join(f"  {ln}" for ln in lines))
    if rec:
        click.echo(f"  the agent {f'writes {HANDOVER}, ' if writes else ''}is stopped, and started again afterwards")
    if migration.new_conversation and project.state.session:
        click.echo(f"  the conversation {project.state.session} stays where it was; a new one begins")
    if not privileges.is_root() and not (sys.stdin.isatty() and click.confirm("do it?")):
        click.echo("not agreed to, nothing changed" + ("" if sys.stdin.isatty() else ": confirm on a terminal"))
        return False
    record.ran = record.ran or rec is not None
    record.save(project.path)  # the mark comes first: from here on the project is "in migration"
    if writes:
        try:
            hand_over(project, what, target, force)
        except PartError:
            if not again:  # nothing has changed yet
                record.remove(project.path)
            raise
    if project.agent.status():
        project.agent.stop()
    migration.carry()
    there = migration.switch()
    if there is None:
        return True
    if there.path != project.path:
        os.chdir(there.path)  # the old folder may be gone
        click.echo(f"the project is now in {there.path}")
    if migration.new_conversation:
        there.state.session = ""
        there.state.save(there.path)
    record.remove(there.path)  # it is done; `fix` would leave an unfinished one alone
    try:
        there.fix()
    except (OSError, RuntimeError) as e:
        raise PartError(f"the migration is done, but what follows failed: {e}: `cl9 doctor --fix`" + (", then `cl9 agent start`" if record.ran else "")) from None
    if record.ran:
        there.agent.start()
        click.echo(f"{there.spec.name}: started")
    return True


def may_stop(project: Project, force: bool) -> None:
    rec = project.agent.status()
    if rec and project.agent.here() == rec.session:
        raise PartError("called by the project's own agent, which has to be stopped for it: the owner runs this in another terminal")
    if rec and rec.state in sending.BUSY and not force:
        raise PartError(f"the agent is {rec.state}; wait, or use --force")


def hand_over(project: Project, what: str, target: str, force: bool) -> None:
    """Ask the agent for the handover and wait for its reply. Without one nothing goes on."""
    msg = msgs.new_id()
    try:
        sending.send(project, ASK.format(what=what, target=target), msg, () if force else sending.BUSY)
    except sending.SendError as e:
        raise PartError(f"the agent could not be asked for a handover ({type(e).__name__} {e}); --no-handover goes on without") from None
    click.echo(f"waiting for the agent to write {HANDOVER} (message {msg})")
    end = time.monotonic() + env.handover_wait()
    while not msgs.summary(project.path, msg)["replied"]:
        if time.monotonic() > end:
            raise PartError(f"no reply within {env.handover_wait():g} s, nothing changed: look at the agent's terminal, or use --no-handover")
        time.sleep(0.5)
    if not (project.path / HANDOVER).is_file():
        raise PartError(f"the agent replied, but there is no {HANDOVER}, nothing changed: `cl9 msg show {msg}`")
