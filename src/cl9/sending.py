"""The core of `cl9 send`, without click: cl9d delivers its prompts the same way (ADR 0018). The errors are types, so that
each caller says in its own words what they mean for it."""

from __future__ import annotations

from collections.abc import Callable

from . import msgs
from .parts import ScreenError
from .project import Project

BUSY = ("working", "blocked")  # the states in which `cl9 send` does not disturb the agent


class SendError(Exception):
    """Nothing was sent, except for `Uncertain`."""


class NotRunning(SendError):
    pass


class NoTerminal(SendError):
    """The agent runs, but not in a screen manager."""


class Busy(SendError):
    def __init__(self, state: str):
        super().__init__(state)
        self.state = state  # working | blocked


class AlreadySent(SendError):
    pass


class NotReached(SendError):
    """The screen manager did not take it."""


class Uncertain(SendError):
    """It may have arrived; the message is kept."""


def send(project: Project, text: str, msg_id: str, holds: tuple[str, ...] = BUSY,
         record: Callable[[], None] = lambda: None) -> None:
    """Type TEXT and the reply clause into the master's terminal, unless its state is one of `holds`. `record` is called when nothing speaks against sending,
    just before anything is written: who must not send twice notes it there."""
    sent = msgs.sent_path(project.path, msg_id)
    if sent.exists():
        raise AlreadySent(msg_id)
    rec = project.agent.status()
    if rec is None:
        raise NotRunning
    target = project.screen_at(rec.terminal)
    if target is None:
        raise NoTerminal
    screen, terminal = target
    if rec.state in holds:
        raise Busy(rec.state)
    record()
    msgs.write(sent, {"msg": msg_id, "date": msgs.now()}, text)  # before sending: the reply needs it
    try:
        screen.send(terminal, f"{text} (reply with `cl9 msg reply {msg_id}`)")
    except ScreenError as e:
        if e.reached:
            raise Uncertain(str(e)) from None
        sent.unlink(missing_ok=True)
        raise NotReached(str(e)) from None
