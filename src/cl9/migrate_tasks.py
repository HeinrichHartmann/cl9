"""`cl9 migrate tasks TARGET`: the tickets come along to another task provider (ADR 0027 §5). The old ones stay where they are."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

import click

from . import retry
from .manifest import MANIFEST
from .migration import Migration
from .parts import Comment, PartError, Takeover, Task, Tasks
from .project import Project

Tickets = Sequence[tuple[Task, Sequence[Comment]]]


class MoveTasks(Migration):
    def plan(self) -> list[str]:
        if self._switched():
            return ["the tickets are there already: only the end is left"] if self.record.done else []
        with retry.patient(self.options.retry_for):
            tickets = self._read()
            over = self._new().check_take(tickets)
        closed = sum(t.status == "closed" for t, _ in tickets)
        if over.public and not self.options.public:
            raise PartError(f"{over.place} is public: everybody could read all {len(tickets)} tickets ({closed} of them closed), which were never "
                            "written for that; nothing changed. With the owner's go: --public")
        return [f"{len(tickets) - closed} open and {closed} closed tickets, with {sum(len(c) for _, c in tickets)} comments, to {over.place}",
                *([f"{len(tickets)} tickets become public: everybody can read them"] if over.public else []),
                *over.changed,
                f"the old tickets stay; [spec.tasks] provider in {MANIFEST} becomes {self.target}"]

    def carry(self) -> None:
        if self._switched():
            return
        with retry.patient(self.options.retry_for) as patience:
            tickets, new = self._read(), self._new()
            patience.progress = lambda: f"{len(self.record.done)}/{len(tickets)}"
            over = new.check_take(tickets)
            click.echo(f"carrying {len(tickets)} tickets to {over.place}")
            new.take(tickets, self.record.done, self.note, self.options.public)
            try:
                self._verify(tickets, new, over)
            except retry.Passing as e:
                raise PartError(f"all {len(tickets)} tickets are sent, but they could not be read back ({e}). The same command goes on") from None

    def switch(self) -> Project:
        if not self._switched():
            old = self.project.spec.tasks_provider
            self.project.spec.tasks_provider = self.target
            self.project.save()
            click.echo(f"the old tickets are untouched, with the provider {old} in {self.project.path}: delete them when you no longer want them")
        return Project.load(self.project.path)

    def _switched(self) -> bool:
        return self.project.spec.tasks_provider == self.target

    def _new(self) -> Tasks:
        """The tasks of this project as they will be."""
        return Project(self.project.path, replace(self.project.spec, tasks_provider=self.target)).tasks

    def _read(self) -> Tickets:
        tasks = self.project.tasks
        return [(tasks.get(row.id), tasks.comments(row.id)) for row in tasks.list(everything=True)]

    def _verify(self, tickets: Tickets, new: Tasks, over: Takeover) -> None:
        """Read back what is there now. Comments somebody added meanwhile are no fault."""
        listed = {row.id for row in new.list(everything=True)}
        ids = [self.record.done.get(t.id, "") for t, _ in tickets]
        wrong = [] if len(set(ids) & listed) == len(tickets) else [f"{len(set(ids) & listed)} of {len(tickets)} tickets are there"]
        for (task, _), id in zip(tickets, ids, strict=True):
            if id not in listed:
                continue
            title, comments = over.there[task.id]
            got = new.get(id)
            if got.title != title:
                wrong.append(f"{task.id} -> {id}: another title")
            if (got.status == "closed") != (task.status == "closed"):
                wrong.append(f"{task.id} -> {id}: {got.status}, not {task.status}")
            if comments and (found := len(new.comments(id))) < comments:
                wrong.append(f"{task.id} -> {id}: {found} of {comments} comments")
        if wrong:
            raise PartError(f"what is at {over.place} is not what was sent, so the manifest stays as it is: " + "; ".join(wrong[:10])
                            + (f"; and {len(wrong) - 10} more" if len(wrong) > 10 else ""))
