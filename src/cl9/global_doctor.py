"""`cl9 global doctor`: index health (ADR 0005 §7), and the one-time conversion of a machine from project numbers to uuids
(ADR 0026 §3)."""

from __future__ import annotations

from pathlib import Path

import click

from . import daemon, env, index, projects, schedule
from .migration import moves, moving_lines
from .project import disk_diff


def check() -> tuple[list[tuple[str, str]], list[str]]:
    """(errors: uuid and message, warnings) for the entries and the disk; reads manifests and the schedule, starts no project's tool.
    Nothing here removes an entry: whether a project is there is `registry refresh`'s observation (ADR 0031 §7)."""
    errors = [(uuid, f"active at two locations: {', '.join(places)}; cl9 does not choose") for uuid, places in
              projects.doubled(index.load()).items()]
    warns = []
    reg = projects.registered()
    names: dict[str, set[str]] = {}
    for e, m in reg:
        short = projects.short(e.uuid, reg)
        if not Path(e.path).is_dir():
            warns.append(f"{short}  folder missing: {e.path}: `cl9 registry refresh` notes it")
        elif m is None:
            warns.append(f"{short}  manifest missing or unreadable: {e.path}")
        elif m.uuid != e.uuid:
            warns.append(f"{short}  manifest uuid differs from the entry (folder holds another project): {e.path}")
        else:
            names.setdefault(m.name, set()).add(short)
    warns += [f"name {n!r} is shared by projects {', '.join(sorted(ids))}" for n, ids in names.items() if len(ids) > 1]
    begun = moves()
    warns += [f"{begun[u]['name']}: {line}" for u, line in moving_lines().items() if u in begun]
    try:
        warns += [f"{schedule.file()}: [{name}] does not run: {why}" for name, why in schedule.load().problems.items()]
    except schedule.ScheduleError as e:
        warns.append(e.message)
    folders = [env.home(), *(Path(e.path) for e, _ in reg if Path(e.path).is_dir())]  # one line for them all
    warns += [f"disk {d.text}" for d in disk_diff({str(f): f for f in folders})]
    return errors, warns


def unconverted() -> bool:
    """Whether the index or cl9d's records still have numbers. Records that cannot be read say nothing about it."""
    if index.load().old:
        return True
    try:
        return schedule.numbered(schedule.load_state(numbers=True))
    except schedule.ScheduleError:
        return False


def convert() -> list[str]:
    """Numbers to uuids: cl9d's records first, then the index, which is what translates them. Both are backed up first.
    Refused while cl9d runs. It can run again after it was interrupted anywhere. What it did, to print."""
    stop = "cl9d runs: stop it first (`cl9 daemon uninstall`, or end `cl9 daemon run`); nothing was changed"
    if daemon.running():
        raise click.ClickException(stop)
    with daemon.locked():  # none starts meanwhile
        idx = index.load()
        try:
            state = schedule.load_state(numbers=True)
        except schedule.ScheduleError as e:
            raise click.ClickException(f"{e.message}; nothing was changed: move the file aside, then again") from None
        if schedule.numbered(state) and not idx.numbers:
            raise click.ClickException(
                f"{schedule.state_file()} names projects by number, and {index.file()} has no numbers to translate them: it is "
                f"missing, or was written without them. Nothing was changed: restore index.toml from before (a folder below "
                f"{env.home() / 'backups'}, or your own backup) and run this again. To give up the prompts that wait instead, move "
                "the records aside.")
        said = [f"backup: {index.backup(index.file(), schedule.state_file())}"]
        if schedule.numbered(state):
            said += schedule.convert(state, idx.numbers)
            schedule.save_state(state)
            said.append("converted cl9d's records to uuids")
        if idx.old:
            said += _numbers(idx)
            index.Index(idx.projects, remote=idx.remote, retired=idx.retired).save()
            said.append("rewrote the index without numbers")
        return said


def _numbers(idx: index.Index) -> list[str]:
    """What the numbers meant, for the owner: the index is the last to know, and cron.toml is theirs to change."""
    reg, live = projects.registered(), {e.uuid for e in idx.projects}
    names = {e.uuid: m.name if m else "(manifest missing)" for e, m in reg}
    said = ["the numbers were (for `to` in cron.toml, which takes whole uuids):"]
    said += [f"  {n:<4} {uuid}  {names.get(uuid, '?')}" for n, uuid in sorted(idx.numbers.items()) if uuid in live]
    return said
