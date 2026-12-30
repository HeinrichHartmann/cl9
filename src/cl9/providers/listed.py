"""Tasks from a tool that is asked for all of them at once: the answer is kept until something has changed."""

from __future__ import annotations

import time
from abc import abstractmethod
from collections.abc import Callable, Mapping, Sequence
from typing import TYPE_CHECKING

from ..parts import Comment, PartError, Takeover, Task, TaskRow, Tasks
from .items import row

if TYPE_CHECKING:
    from ..project import Project

RETRY = 10.0  # seconds until a tool that failed is asked again


class Listed(Tasks):
    def __init__(self, project: Project):
        super().__init__(project)
        self._tasks: dict[str, Task] | None = None  # the last good answer
        self._mark = b""  # what `_signature` was for it
        self._failed: tuple[float, PartError] | None = None  # when to try again, and what it said

    @abstractmethod
    def _signature(self) -> bytes:
        """Changes when the tasks should be read again. Cheap; raises PartError when it has to ask and cannot."""

    @abstractmethod
    def _read(self) -> list[Task]:
        """Ask the tool; raises PartError."""

    def get(self, id: str) -> Task:
        """As last listed."""
        if self._tasks is None:
            self._refresh()
        return (self._tasks or {})[id]

    def _refresh(self) -> None:
        if self._failed and time.monotonic() < self._failed[0]:
            raise self._failed[1]
        try:
            mark = self._signature()  # before reading, so a write in between is seen the next time
            if self._tasks is not None and not self._failed and mark == self._mark:
                return
            self._tasks = {t.id: t for t in self._read()}
            self._mark, self._failed = mark, None
        except PartError as e:
            self._failed = (time.monotonic() + RETRY, e)
            raise

    def _all(self) -> list[Task]:
        """Every task there ever was, asked now. Only for a tool that can promise that."""
        raise PartError("cl9 cannot be sure to read every task from this provider, old closed ones too")

    def list(self, everything: bool = False) -> list[TaskRow]:
        if everything:
            self._tasks = {t.id: t for t in self._all()}
        else:
            self._refresh()
        return [row(TaskRow, t) for t in (self._tasks or {}).values()]

    def check_take(self, tasks: Sequence[tuple[Task, Sequence[Comment]]]) -> Takeover:
        raise PartError("cl9 cannot carry tasks over to this provider")

    def take(self, tasks: Sequence[tuple[Task, Sequence[Comment]]], done: Mapping[str, str], note: Callable[[str, str], None], public: bool = False) -> None:
        raise PartError("cl9 cannot carry tasks over to this provider")
