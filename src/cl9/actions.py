"""Start, stop and restart a project's agent: one code path for `cl9 agent` and the web UI's buttons (ADR 0033). What goes
wrong is a ClickException with the words for the owner; what was done is echoed."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable

import click

from . import migration, sending
from .manifest import STANDARD
from .parts import PartError
from .project import Project

WAIT = 600.0  # seconds `--wait` waits for the turn to end when it is not told how long
Ask = Callable[[str], bool] | None  # puts a yes-or-no question to the owner; None where there is nobody to ask


class Cancelled(click.ClickException):
    pass


class Wait:
    """A wait for the turn that another thread may call off, until what was waited for has begun."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._off = threading.Event()
        self.waiting = True

    def cancel(self) -> bool:
        """False when it is too late: the agent is being ended."""
        with self._lock:
            if self.waiting:
                self._off.set()
            return self.waiting

    def pause(self, seconds: float) -> None:
        if self._off.wait(seconds):
            raise Cancelled("cancelled")

    def go(self) -> None:
        with self._lock:
            if self._off.is_set():
                raise Cancelled("cancelled")
            self.waiting = False


def set_status(project: Project, value: str) -> None:
    if project.spec.standard < STANDARD:
        raise click.ClickException("needs `cl9 doctor --fix`")
    project.spec.labels["status"] = value
    project.save()
    click.echo(f"{project.spec.name}: status={value}")


def _activate(project: Project) -> None:
    """Whoever starts an agent wants the project active; one that is stays untouched."""
    if project.spec.labels.get("status") != "active":
        set_status(project, "active")


def start(project: Project, yes: bool = False, ask: Ask = None) -> None:
    if rec := project.agent.status():
        if project.spec.standard >= STANDARD:
            _activate(project)
        click.echo(f"{project.spec.name}: already running in {rec.terminal}")
        return
    _may_start(project, yes, ask)
    _start(project)


def stop(project: Project, force: bool = False, wait: float | None = None, turn: Wait | None = None) -> None:
    """`wait`: while it works or is blocked, up to that many seconds, then stop it."""
    if project.agent.status() is None:
        click.echo(f"{project.spec.name}: not running")
        return
    _after_turn(project, wait, turn, "stopped")
    _stop(project, force)
    click.echo(f"{project.spec.name}: stopped")


def restart(project: Project, force: bool = False, outdated: bool = False, wait: float | None = None, yes: bool = False,
            ask: Ask = None, turn: Wait | None = None) -> None:
    if project.agent.status() is None:
        click.echo(f"{project.spec.name}: not running")
        return
    if outdated and not project.agent.outdated():
        click.echo(f"{project.spec.name}: up to date")
        return
    _may_start(project, yes, ask)  # before the agent is ended: a no leaves it running
    _after_turn(project, wait, turn, "restarted")
    _stop(project, force)
    _start(project)


def _may_start(project: Project, yes: bool, ask: Ask) -> None:
    """A project whose own isolation differs from the node's default is started after a yes, which is kept until either of the
    two changes (ADR 0031 §2). Binary: no isolation ranks above another."""
    m, node = project.spec, project.node
    if m.standard < STANDARD:
        raise click.ClickException("needs `cl9 doctor --fix`")
    if project.node_blocks:
        raise click.ClickException(node.problem)
    if node.problem or node.unseen:  # nothing to compare with: what was agreed to stays
        return
    differs = bool(m.isolation and node.isolation) and m.isolation != node.isolation
    now = (m.isolation, node.isolation) if differs else ("", "")
    if now == (project.state.isolation_agreed, project.state.isolation_default):
        return
    if differs and not yes:
        question = f"{m.name} runs with {m.isolation}, this node's default is {node.isolation}. Start it so?"
        if ask is None:
            raise click.ClickException(f"{question} Nothing started: answer on a terminal, or pass --yes")
        if not ask(question):
            raise click.ClickException("not agreed to, nothing started")
    project.state.isolation_agreed, project.state.isolation_default = now
    project.state.save(project.path)


def _start(project: Project) -> None:
    m = project.spec
    if why := migration.hindrance(project.path):
        raise click.ClickException(why)
    _activate(project)
    try:
        project.agent.start()
    except PartError as e:
        raise click.ClickException(str(e)) from None
    click.echo(f"{m.name}: started in {m.screen_manager}")
    for d in project.isolation.diff():  # only told here: to change it is `doctor`'s
        click.echo(f"  {d.severity} isolation: {d.text}")


def _stop(project: Project, force: bool) -> None:
    rec = project.agent.status()
    if rec and rec.state in sending.BUSY and not force:
        raise click.ClickException(f"the agent is {rec.state}; wait, or use --force")
    try:
        project.agent.stop()
    except PartError as e:
        raise click.ClickException(str(e)) from None


def _after_turn(project: Project, seconds: float | None, turn: Wait | None, done: str) -> None:
    """Until the agent neither works nor waits for an answer, as its hook says; the same under every screen manager."""
    turn = turn or Wait()
    if seconds is not None:
        end = time.monotonic() + seconds
        while (rec := project.agent.status()) and rec.state in sending.BUSY:
            if time.monotonic() >= end:
                raise click.ClickException(f"the agent is still {rec.state} after {seconds:g} s, nothing {done}")
            turn.pause(0.5)
    turn.go()
