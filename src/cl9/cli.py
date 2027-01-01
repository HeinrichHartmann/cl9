"""cl9 command line. The commands about one project are functions of it, for `cl9` and `cl9 broadcast` (see broadcast.py)."""

from __future__ import annotations

import contextlib
import json
import os
import re
import select
import shlex
import shutil
import sys
import termios
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import TextIO

import click

from . import (
    __version__,
    daemon,
    doctor,
    env,
    global_doctor,
    index,
    listen,
    lists,
    location,
    migrate,
    migration,
    msgs,
    privileges,
    procinfo,
    projects,
    registry,
    schedule,
    sending,
    skills,
    snapshot,
    transfer,
)
from .broadcast import (
    CHOSEN,
    LOCAL_ONLY,
    ONCE,
    OneProject,
    Unrepeated,
    Words,
    broadcast,
    command,
    group,
    here,
)
from .doctor import COLORS
from .manifest import (
    AGENT_PROVIDERS,
    DECLARED,
    SCREEN_MANAGERS,
    STANDARD,
    STORAGE_PROVIDERS,
    TASK_PROVIDERS,
    TASKS_WITH,
    TYPES,
    AgentSpec,
    Manifest,
    find_root,
    manifest_file,
    worktree,
)
from .parts import NO_SECRETS, PartError
from .project import Project, nesting
from .providers import launchd


class Main(Words):
    """The top of `cl9`: the one place that tells an agent in a sandbox about the gate (ADR 0032 §7)."""

    def invoke(self, ctx: click.Context) -> object:
        try:
            return super().invoke(ctx)
        except (OSError, click.ClickException) as e:
            said = e.format_message() if isinstance(e, click.ClickException) else str(e)
            if not env.sandbox() or not (isinstance(e, PermissionError) or REFUSED.search(said)):
                raise
            raise click.ClickException(f"{said}\n{GATE_HINT}") from None


REFUSED = re.compile("Permission denied|Operation not permitted")
GATE_HINT = ("You are in the sandbox: what reaches other projects goes through `cl9-gate` (`cl9-gate send PROJECT TEXT`, "
             "`cl9-gate reply ID`, `cl9-gate task PROJECT TITLE`).")


@click.group(cls=Main, context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(__version__, prog_name="cl9")
@click.option("-p", "--project", "which", multiple=True, metavar="PROJECT",
              help="Run the command for this project, wherever it is: its name or the beginning of its uuid")
@click.option("--local", is_flag=True, help="This machine only: no other one is asked")
@click.pass_context
def main(ctx: click.Context, which: tuple[str, ...], local: bool, words: list[str]) -> None:
    """cl9: scaffold and lint projects to a common standard."""
    privileges.drop()
    ctx.meta[LOCAL_ONLY], ctx.meta[WORDS] = local, words
    if len(which) > 1 or which and "," in which[0]:
        words = _unsaid(words)
        raise click.UsageError(f"-p names one project; for several: `cl9 broadcast {'--local ' if local else ''}"
                               f"-p {shlex.quote(','.join(which))} {shlex.join(words)}`; nothing ran")
    if which:
        _for_project(ctx, which[0], local, words)


def _unsaid(words: list[str]) -> list[str]:
    """The words as they may be repeated: after `secrets set`, the NAME only."""
    for i in range(len(words) - 1):
        if words[i:i + 2] == ["secrets", "set"]:
            n = i + 3 if words[i + 2:i + 3] == ["--"] else i + 2
            return [*words[:n], *(w.partition("=")[0] for w in words[n:n + 1])]
    return words


WORDS = "cl9.words"  # in click's `meta`


def _for_project(ctx: click.Context, which: str, local: bool, words: list[str]) -> None:
    """`cl9 -p`: a project here is handed to the command that follows; for one elsewhere, the words go to the cl9 there."""
    name, args = _one_project_command(ctx, words)
    if isinstance(name, Unrepeated):  # first of all: no word too many, and none repeated
        name.make_context(name.name, list(args), parent=ctx)
    given = _given(ctx, name, args)
    _refuse_elsewhere(given)
    try:
        found = registry.find(which, local)
    except LookupError as e:
        raise click.ClickException(str(e.args[0])) from None
    if found.at is None:
        ctx.meta[CHOSEN] = found.uuid, Path(found.path)
        if projects.holds(found.path, found.uuid):
            registry.saw([found.uuid])
        return
    if given.get("file", "-") != "-":
        raise click.UsageError(f"-f names a file on this machine, which {found.at.label} cannot read: pipe it in instead, "
                               "`-f - < FILE`")
    if name is SECRETS[0].commands["set"]:
        secret, sep, value = str(given.get("name", "")).partition("=")
        if sep:  # the value goes there by stdin, never in a command line
            if not value:
                raise click.ClickException("empty value, nothing stored")
            ctx.exit(registry.run(found, ["secrets", "set", "--", secret], os.fsencode(value)))
        if sys.stdin.isatty() and not sys.stdout.isatty():
            raise click.UsageError("the value would show on the screen: do not pipe the output of `secrets set`")
    code = registry.run(found, words)
    if name is export_ and code == 0:
        registry.gone(found.uuid, str(found.at))
    ctx.exit(code)


def _refuse_elsewhere(given: dict[str, object]) -> None:
    """What the words of a command for one project may not say."""
    if isinstance(given.get("path"), str):
        raise click.UsageError("-p says which project: no PATH with it")
    if given.get("everywhere"):
        raise click.UsageError("-p says which project: no --all with it")


def _one_project_command(ctx: click.Context, words: list[str]) -> tuple[click.Command, list[str]]:
    """The command that `words` call, and its own words. UsageError unless it is about one project."""
    cmd, n = main.get_command(ctx, words[0]), 1
    while isinstance(cmd, click.Group) and n < len(words) and words[n] in cmd.commands:
        cmd, n = cmd.commands[words[n]], n + 1
    # a group without a command: click says what is missing, or shows its help
    leaves = cmd.commands.values() if isinstance(cmd, click.Group) else [cmd]
    if cmd is None or not all(isinstance(c, OneProject) for c in leaves):
        raise click.UsageError(f"-p goes with the commands about one project, not with `cl9 {' '.join(words[:n])}`")
    return cmd, words[n:]


def _given(ctx: click.Context, cmd: click.Command, args: list[str]) -> dict[str, object]:
    """What the words say, by parameter, as text: nothing is converted, so no file is opened and no path looked up."""
    sub = cmd.context_class(cmd, info_name=cmd.name, parent=ctx, **cmd.context_settings)
    opts, _, _ = cmd.make_parser(sub).parse_args(args=list(args))
    return opts


main.add_command(broadcast)
BOTH = (main, broadcast)


# ---- this project, or each selected one ---------------------------------------------------------

@command(BOTH, "doctor", "lint", changes="fix", old_standard=True)
@click.argument("path", required=False, type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("-v", "--verbose", is_flag=True, help="Also show the parts without a difference")
@click.option("--strict", is_flag=True, help="Fail on warnings too")
@click.option("--fix", is_flag=True, help="Fix what differs, then show what is left")
@click.option("--yes", is_flag=True, help="With --fix: also what needs your OK, such as repairing the home of the project's user or new "
              "rules for nono ([isolation]). Shows it and asks; does not ask when run with sudo")
@click.option("--json", "as_json", is_flag=True, help="Print result and findings as JSON")
def doctor_(project: Project, verbose: bool, strict: bool, fix: bool, yes: bool, as_json: bool) -> int:
    """Show what differs from the standard and the manifest. Exit 1 on errors (or warnings with --strict)."""
    if yes and not fix:
        raise click.UsageError("--yes goes with --fix")
    return doctor.run(project, verbose, strict, fix, as_json, yes)


@command(BOTH, "info", changes=False)
@click.option("--json", "as_json", is_flag=True, help="Print one JSON object")
def info(project: Project, as_json: bool) -> None:
    """Show this project: uuid, name, type, labels, standard, path; --json adds the screen config and launch argv."""
    m, rec = project.spec, project.agent.status()
    sid = project.state.session
    state = rec.state if rec else "stopped" if sid else None
    try:
        launch = project.agent.command()
    except PartError:  # `doctor` says what is wrong
        launch = None
    if as_json:
        click.echo(json.dumps({"uuid": m.uuid, "name": m.name, "type": m.type, "labels": m.selector_labels(),
                               "standard": m.standard, "path": str(project.path),
                               "screen": {"manager": m.screen_manager, "space": m.screen_space,
                                          "editor": m.screen_editor, "wrap": m.screen_wrap,
                                          "launch": launch},
                               "agent": {"provider": m.agent.provider, "args": m.agent.args},
                               "master": {"session": sid or None, "state": state, "since": rec.since if rec else None,
                                          "pid": rec.pid if rec else None, "terminal": rec.terminal if rec else None}}))
        return
    labels = ",".join(f"{k}={v}" for k, v in m.labels.items()) or "-"
    click.echo(f"{projects.short(m.uuid, projects.registered())}  {m.name:<24} {m.type:<12} {labels}  standard {m.standard}  agent {shlex.join([m.agent.provider, *m.agent.args])}  master {state or '-'}  {project.path}")


def _set_status(project: Project, value: str) -> None:
    if project.spec.standard < STANDARD:
        raise click.ClickException("needs `cl9 doctor --fix`")
    project.spec.labels["status"] = value
    project.save()
    click.echo(f"{project.spec.name}: status={value}")


def _activate(project: Project) -> None:
    """Whoever starts an agent wants the project active; one that is stays untouched."""
    if project.spec.labels.get("status") != "active":
        _set_status(project, "active")


@command(BOTH, "activate", changes=True)
def activate(project: Project) -> None:
    """Mark this project active (label status=active): it is restored after a reboot."""
    _set_status(project, "active")


@command(BOTH, "deactivate", changes=True)
def deactivate(project: Project) -> None:
    """Mark this project inactive (label status=inactive)."""
    _set_status(project, "inactive")


AGENT = group(BOTH, "agent", "Start and end this project's agent. Nothing here changes the project: that is `doctor`'s.")


@command(AGENT, "start", changes=True, passes_yes=True)
@click.option("--yes", is_flag=True, help="Start it also when its isolation differs from this node's default, without asking")
def agent_start(project: Project, yes: bool = False) -> None:
    """Start the agent in the environment and isolation the project declares, with its conversation. Fails when any of it is not
    there, or the agent does not come up. Never sends input. Sets the project active."""
    if rec := project.agent.status():
        if project.spec.standard >= STANDARD:
            _activate(project)
        click.echo(f"{project.spec.name}: already running in {rec.terminal}")
        return
    _may_start(project, yes)
    _start(project)


@command(AGENT, "stop", changes=True)
@click.option("--force", is_flag=True, help="Also when it is working or waits for an answer")
def agent_stop(project: Project, force: bool) -> None:
    """End the agent. Its conversation is kept, and the next start goes on with it."""
    if project.agent.status() is None:
        click.echo(f"{project.spec.name}: not running")
        return
    _stop(project, force)
    click.echo(f"{project.spec.name}: stopped")


@command(AGENT, "restart", changes=True, passes_yes=True)
@click.option("--force", is_flag=True, help="Also when it is working or waits for an answer")
@click.option("--outdated", is_flag=True, help="Only when it runs with other flags than the project declares")
@click.option("--yes", is_flag=True, help="Start it also when its isolation differs from this node's default, without asking")
@click.option("--wait", metavar="[SECONDS]", type=click.FloatRange(min=0), is_flag=False, flag_value=600,
              help="Wait up to SECONDS (600) while it is working or blocked, then restart")
def agent_restart(project: Project, force: bool, outdated: bool, wait: float | None, yes: bool = False) -> None:
    """End the agent and start it again with its conversation. Does nothing when it is not running."""
    if force and wait is not None:
        raise click.UsageError("--wait and --force exclude each other")
    if project.agent.status() is None:
        click.echo(f"{project.spec.name}: not running")
        return
    if outdated and not project.agent.outdated():
        click.echo(f"{project.spec.name}: up to date")
        return
    _may_start(project, yes)  # before the agent is ended: a no leaves it running
    if wait is not None:
        _wait_for_turn(project, wait)
    _stop(project, force)
    _start(project)


@command(AGENT, "pin", changes=True)
def agent_pin(project: Project) -> None:
    """Run inside a session: make this conversation the project's agent. `cl9 agent start` resumes it from now on, and messages go to it."""
    session = project.agent.here()
    if not session:
        raise click.ClickException("not called from an agent's session: run it inside the one to pin, e.g. `! cl9 agent pin`")
    if find_root(Path.cwd()) != project.path.resolve():  # e.g. under broadcast
        raise click.ClickException("this session is in another folder: a conversation belongs to the project it runs in")
    if session == project.state.session:
        click.echo(f"{project.spec.name}: this session is its agent already")
        return
    if rec := project.agent.status():
        raise click.ClickException(f"another session is the agent and runs in {rec.terminal}: `cl9 agent stop` first")
    old, project.state.session = project.state.session, session
    project.state.save(project.path)
    click.echo(f"{project.spec.name}: this session is its agent now" + (f"; before it was {old}, which stays as it is" if old else ""))


@command(AGENT, "reset", changes=True)
def agent_reset(project: Project) -> None:
    """Forget the conversation: the next start begins a new one. The old one is not deleted."""
    if project.agent.status() is not None:
        raise click.ClickException("the agent is running: `cl9 agent stop` first")
    old, project.state.session = project.state.session, ""
    project.state.save(project.path)
    click.echo(f"{project.spec.name}: " + (f"forgot {old}; the next start begins a new conversation" if old else "there was none"))


def _may_start(project: Project, yes: bool) -> None:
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
        if not sys.stdin.isatty():
            raise click.ClickException(f"{question} Nothing started: answer on a terminal, or pass --yes")
        if not click.confirm(question):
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


def _wait_for_turn(project: Project, seconds: float) -> None:
    """Until the agent neither works nor waits for an answer, as its hook says; the same under every screen manager."""
    end = time.monotonic() + seconds
    while (rec := project.agent.status()) and rec.state in sending.BUSY:
        if time.monotonic() >= end:
            raise click.ClickException(f"the agent is still {rec.state} after {seconds:g} s, nothing restarted")
        time.sleep(0.5)


def _working_project() -> Project | None:
    """The project of the working folder, which a message is from; None outside any."""
    return here(Path.cwd()) if find_root(Path.cwd()) else None


@command(BOTH, "send", changes=True, once=lambda: {"msg_id": msgs.new_id()}, here_only=lambda: {"sender": _working_project()})
@click.argument("text")
@click.option("--force", is_flag=True, help="Send even when the master is working or blocked")
def send(project: Project, text: str, force: bool, msg_id: str, sender: Project | None = None) -> None:
    """Send TEXT to this project's master session, plus a reply instruction; prints the msg id."""
    if sender and sender.path.resolve() == project.path.resolve():
        sender = None
    text = text.rstrip()
    if not text:
        raise click.ClickException("empty text")
    try:
        sending.send(project, text, msg_id, () if force else sending.BUSY, sender=sender)
    except sending.AlreadySent:
        raise click.ClickException(f"message {msg_id} was already sent; nothing sent") from None
    except sending.NotRunning:
        raise click.ClickException("the agent is not running: `cl9 agent start`") from None
    except sending.NoTerminal:
        raise click.ClickException("master not in a screen manager") from None
    except sending.Busy as e:
        raise click.ClickException(f"master is {e.state}; wait, or use --force") from None
    except sending.Uncertain as e:
        raise click.ClickException(f"delivery uncertain (message {msg_id} kept): {e}") from None
    except sending.NotReached as e:
        raise click.ClickException(str(e)) from None
    click.echo(msg_id)


@command(BOTH, "run", changes=True, ignore_unknown_options=True)
@click.argument("argv", nargs=-1, required=True, type=click.UNPROCESSED)
def run(project: Project, argv: tuple[str, ...]) -> int:
    """Run ARGV in this project's folder and environment (use `--` before it). Exit code passes through."""
    try:
        return project.environment.run(argv)
    except (OSError, PartError) as e:
        raise click.ClickException(str(e)) from None


MSG = group(BOTH, "msg", "Messages sent to this project's master and the replies (.cl9/msgs/).")


@command(MSG, "reply", changes=True, reads=True)
@click.argument("msg_id")
@click.option("-f", "--file", "file", type=click.Path(dir_okay=False, path_type=Path), help="Reply text file (default: stdin)")
@click.option("--status", "state", type=click.Choice(msgs.STATUSES), default="done", show_default=True)
def msg_reply(project: Project, msg_id: str, file: Path | None, state: str) -> None:
    """Reply to message MSG_ID (text from FILE or stdin); a further reply is added below the earlier ones. A message from
    another project gets it there too, and its master is told."""
    sent = msgs.read(msgs.sent_path(project.path, msg_id))
    if sent is None:
        raise click.ClickException(f"no message {msg_id} was sent to this project")
    try:
        body = file.read_text() if file and str(file) != "-" else sys.stdin.read()
    except OSError as e:
        raise click.ClickException(str(e)) from None
    sender = _sender(project, sent[0])
    if sender:  # first: where that is refused, nothing is written, and the same reply goes through `cl9-gate`
        msgs.add_reply(sender.path, project.spec.name, msg_id, state, body)
    msgs.add_reply(project.path, project.spec.name, msg_id, state, body)
    click.echo(f"replied to {msg_id} ({state})")
    if sender:
        click.echo(f"delivered to {sender.spec.name}{_tell(sender, project, msg_id, state)}")


def _sender(project: Project, header: dict[str, str]) -> Project | None:
    """The other project a message came from; None for the owner's, and for one that is not here any more, which is said."""
    which = header.get("from-uuid") or header.get("from")
    if not which:
        return None
    try:
        sender = other(which)
    except click.ClickException as e:
        if index.load().denied:  # not gone: closed to us
            raise
        click.echo(f"not delivered to {header.get('from')}: {e.format_message()}", err=True)
        return None
    return None if sender.path.resolve() == project.path.resolve() else sender


def _tell(sender: Project, replier: Project, msg_id: str, state: str) -> str:
    """The note about a reply, typed as a message is; what is added to `delivered to ...` when it could not be."""
    try:
        sending.notify(sender, f"{' '.join(replier.spec.name.split())} replied ({state}) to message {msg_id}: `cl9 msg show {msg_id}`")
    except sending.NotRunning:
        return "; its agent is not running, so it was not told"
    except sending.NoTerminal:
        return "; its agent is in no screen manager, so it was not told"
    except sending.Busy as e:
        return f"; its agent is {e.state}, so it was not told"
    except sending.SendError as e:
        return f"; telling its agent failed: {e}"
    return " and told its agent"


@command(MSG, "ls", changes=False)
@click.option("--json", "as_json", is_flag=True, help="Print a JSON array")
def msg_ls(project: Project, as_json: bool) -> None:
    """List the messages sent to this project: id, date, replied, reply status."""
    rows = msgs.listing(project.path)
    if as_json:
        click.echo(json.dumps(rows))
        return
    for r in rows:
        click.echo(f"{r['msg']:<24} {r['date'] or '-':<22} {'replied' if r['replied'] else 'open':<8} {r['status'] or '-'}")


@command(MSG, "show", changes=False)
@click.argument("msg_id")
@click.option("--json", "as_json", is_flag=True, help="Print one JSON object")
def msg_show(project: Project, msg_id: str, as_json: bool) -> None:
    """Show message MSG_ID: sent, replied and the reply."""
    s = msgs.summary(project.path, msg_id)
    if as_json:
        click.echo(json.dumps(s))
        return
    replied = f"replied ({s['status'] or '-'})" if s["replied"] else "not replied"
    if s["replied"] and not s["sent"]:  # the reply to what was sent from here
        replied = f"reply received ({s['status'] or '-'})"
    else:
        replied = f"{'sent' if s['sent'] else 'not sent'}, {replied}"
    click.echo(f"{msg_id}: {replied}")
    if s["reply"]:
        click.echo(s["reply"])


_json = click.option("--json", "as_json", is_flag=True, help="Print a JSON array")
TASK = group(BOTH, "task", "This project's tasks: GitHub issues, beads, Todoist or Linear.")
command(TASK, "list", changes=False)(
    click.option("--all", "closed", is_flag=True, help="Also closed tasks")(_json(lists.tasks)))


def other(which: str) -> Project:
    """Another project of this machine, by its name or the beginning of its uuid: where a task or a message is left."""
    try:
        return here(Path(projects.resolve(which, projects.registered()).path))
    except LookupError as e:
        raise click.ClickException(str(e.args[0])) from None


@command(TASK, "create", changes=True)
@click.argument("title")
@click.option("-d", "--description", "text", default="", help="What it is about")
@click.option("-f", "--file", type=click.File(), help="Read that from FILE (`-`: stdin)")
@click.option("--to", metavar="PROJECT", help="Leave it for another project: its name or the beginning of its uuid (`cl9 list`)")
@click.option("--public", is_flag=True, help="Also where everybody can read it: an issue of a public repository")
def task_create(project: Project, title: str, text: str, file: TextIO | None, to: str | None, public: bool) -> None:
    """Add a task TITLE to this project, or leave it for another one; prints where it is. Tells nobody."""
    if not title.strip():
        raise click.ClickException("empty title")
    if file and text:
        raise click.UsageError("either -d or -f")
    sender = ""
    if to is not None:
        target = other(to)
        project, sender = target, "" if target.path == project.path else project.spec.name
    try:
        where = project.tasks.create(title.strip(), file.read() if file else text, sender, public)
    except PartError as e:
        raise click.ClickException(f"{project.spec.name}: {e}") from None
    click.echo(where)


SECRETS = group(BOTH, "secrets", "The project's secrets: one file each in secrets/, the name is the variable, the content the value.")


def _value(name: str) -> str:
    return _typed(name) if sys.stdin.isatty() else os.fsdecode(sys.stdin.buffer.read())


@command(SECRETS, "set", changes=True, secret=_value)
@click.argument("name", metavar="NAME[=VALUE]")
def secrets_set(project: Project, name: str, value: str) -> None:
    """Store a value: one line, typed without being shown, or all of stdin. It arrives at the next start.

    NAME=VALUE works too, split at the first `=`. That value is part of your command line: it stays in the shell's history,
    and other users of this machine can see it in the list of processes while cl9 runs. It goes to another node by stdin."""
    try:
        project.secrets.set(name, value)
    except (OSError, PartError) as e:
        raise click.ClickException(str(e)) from None


@SECRETS[0].command("get", cls=OneProject)
@click.argument("name")
def secrets_get(name: str) -> None:
    """Print a value, exactly as it is in the file."""
    try:
        code = here().secrets.get(name)
    except (OSError, PartError) as e:
        raise click.ClickException(str(e)) from None
    sys.exit(code)


@command(SECRETS, "list", changes=False)
def secrets_list(project: Project) -> None:
    """Show the names."""
    try:
        names = project.secrets.names()
    except (OSError, PartError) as e:
        raise click.ClickException(str(e)) from None
    if names is None:
        raise click.ClickException(NO_SECRETS)
    for name in names:
        click.echo(name)


SNAPSHOT = group(BOTH, "snapshot", "Snapshots of the whole project with restic, with the password and keys of whoever runs it.")


@command(SNAPSHOT, "create", changes=True)
@click.option("--force", is_flag=True, help="Take the snapshot although .resticignore says nothing about some cache folders")
@click.option("--yes", is_flag=True, help="Make the repository for the first snapshot without asking")
def snapshot_create(project: Project, force: bool, yes: bool) -> None:
    """Take a snapshot of the whole project now. The first one shows the size and asks."""
    snapshot.create(project, force, yes)


command(SNAPSHOT, "list", changes=False)(snapshot.snapshots)


@SNAPSHOT[0].command("restore", cls=OneProject)
@click.argument("id", default="latest")
def snapshot_restore(id: str) -> None:
    """Put the project back as the latest snapshot, or ID, has it. The folder as it is now is kept beside it."""
    snapshot.restore(here(), id)


@SNAPSHOT[0].command("drop", cls=OneProject)
@click.argument("wanted", metavar="SNAPSHOT-ID")
def snapshot_drop(wanted: str) -> None:
    """Delete one snapshot, and what only it needed; asks on the terminal. It cannot be undone."""
    snapshot.drop(here(), wanted)


@main.command("export", cls=OneProject)
@click.option("--to", "store", metavar="STORE", help="A restic repository location; default: `snapshot.location` in cl9.toml")
@click.option("--delete", is_flag=True, help="Remove the folder, once the snapshot is listed")
@click.option("--force", is_flag=True, help="Also when the agent is working or waits, or cache folders are undecided")
@click.option("--yes", is_flag=True, help="Do not ask: make the repository for the first snapshot, and remove the folder with --delete")
def export_(store: str | None, delete: bool, force: bool, yes: bool) -> None:
    """Take this project off this machine: stop its agent, take a snapshot, note it as not there. The folder says where it went,
    and cl9 starts nothing in it any more. The operator's command, not the project's agent's."""
    transfer.export(here(), store, delete, force, yes)


@main.command("import")
@click.argument("source", metavar="STORE/UUID|DIR")
@click.argument("node", required=False, metavar="[ssh://NODE]")
@click.option("--to", metavar="DIR", help="Where to put it; needed, unless the project gets a Unix user of its own")
@click.option("--yes", is_flag=True, help="Open an exported folder again without asking. Commands as root are asked nevertheless")
@click.option("--force", is_flag=True, help="Also when the newest snapshot is no export, and an exported folder when the store has "
              "a newer one or cannot be reached")
def import_(source: str, node: str | None, to: str | None, yes: bool, force: bool) -> None:
    """Open a project here or on NODE: STORE/UUID unpacks its latest snapshot, with its conversation, and registers it; DIR, a
    folder with cl9.toml such as a clone, is registered where it is. The agent is not started: `cl9 agent start` does that."""
    if node is not None:
        at = _location(node)
        if at is None or at.path:
            raise click.UsageError("give the machine alone, ssh://[user@]server; the folder there with --to")
        if click.get_current_context().meta[LOCAL_ONLY]:
            raise click.UsageError("--local: the node is another machine")
        transfer.import_there(at, source, to, yes, force)
        return
    transfer.import_(source, to, yes, force)


command(group(BOTH, "wiki", "This project's knowledge, in wiki/."), "list", changes=False)(_json(lists.pages))
command(group(BOTH, "presentation", "This project's presentations, in slides/."), "list", changes=False)(_json(lists.presentations))


def _seconds(text: str) -> float:
    if not (m := re.fullmatch(r"(\d+)([smh]?)", text)):
        raise click.BadParameter(f"{text!r} is not a duration such as 90s, 10m or 2h")
    return int(m[1]) * {"": 1, "s": 1, "m": 60, "h": 3600}[m[2]]


@main.command("migrate")
@click.argument("what")
@click.argument("target", required=False)
@click.option("--to", type=click.Path(file_okay=False, path_type=Path), help="The folder to move to, where TARGET does not say it")
@click.option("--public", is_flag=True, help="Also when everybody will be able to read what is carried over")
@click.option("--retry-for", default="30m", show_default=True, metavar="DURATION", callback=lambda _c, _p, v: _seconds(v),
              help="tasks: how long to go on while the other side refuses or fails, such as 90s, 10m or 2h")
@click.option("--no-handover", is_flag=True, help="Do not ask the agent to write down what is in work")
@click.option("--force", is_flag=True, help="Also when the agent is working or waits for an answer")
def migrate_(what: str, target: str | None, to: Path | None, public: bool, retry_for: float, no_handover: bool, force: bool) -> None:
    """Change where or how this project lives, and carry its data along: `isolation unix-user`, `isolation none --to PATH`, `tasks github`.
    Shows what it will do and asks. After a failure the same command goes on."""
    if target is None:
        raise click.UsageError("TARGET is missing")
    project = here()
    if project.spec.standard < STANDARD:
        raise click.ClickException("needs `cl9 doctor --fix`")
    try:
        done = migrate.run(project, what, target, migration.Options(to.resolve() if to else None, public, retry_for), not no_handover, force)
    except (OSError, RuntimeError) as e:
        raise click.ClickException(str(e)) from None
    sys.exit(0 if done else 1)


# ---- not about one project ----------------------------------------------------------------------

@main.command("list")
@click.option("--all", "stopped", is_flag=True, help="Also the stopped projects, and each one's state")
@_json
def list_(as_json: bool, stopped: bool) -> None:
    """List the active and unknown projects, also those on other machines: what each agent is doing, and the folder."""
    lists.everything(as_json, click.get_current_context().meta[LOCAL_ONLY], stopped)


@main.command()
@click.argument("where", metavar="[LOCATION]", default=".")
@click.option("-n", "--name", help="Project name (default: folder name)")
@click.option("-t", "--type", "ptype", type=click.Choice(TYPES), required=True, help="Project type")
@click.option("--parent", default="", help="Advisory parent project")
@click.option("--agent", type=click.Choice(AGENT_PROVIDERS), default="claude", show_default=True)
@click.option("--agent-args", default="", help="Its own flags, e.g. '--model sonnet --dangerously-skip-permissions'")
@click.option("--session", default="", help="Id of an existing conversation to resume")
@click.option("--tasks", type=click.Choice(TASK_PROVIDERS), help="Default: github with --storage github, else beads. "
              "todoist, linear: a project of the same name there, created with `td` or `linear`")
@click.option("--storage", type=click.Choice(STORAGE_PROVIDERS), default="git", show_default=True,
              help="github: git, plus a private GitHub repo as origin, created if there is none")
@click.option("--screen-manager", type=click.Choice(SCREEN_MANAGERS), default="herdr", show_default=True)
@click.option("--editor", default="", help="Command line for the editor pane (empty = no editor pane)")
@click.option("--dry-run", is_flag=True, help="Show what is missing, write nothing")
def init(where: str, name: str | None, ptype: str, parent: str, agent: str, agent_args: str, session: str,
         tasks: str | None, storage: str, screen_manager: str, editor: str, dry_run: bool) -> None:
    """Make LOCATION a cl9 project: create what is missing and register it. Refuses on a cl9 project.

    LOCATION is a folder, or `ssh://[user@]server/path` on another machine, whose own cl9 then makes it. The folder is made
    when only it is missing."""
    if (at := _location(where)) is not None:
        _init_there(at, where, dry_run)
        return
    path = Path(os.path.expanduser(where))  # a location on this machine comes with its `~`
    missing = not path.exists() and path.resolve().parent.is_dir()
    if not (path.is_dir() or missing):
        raise click.UsageError(f"{path} is not a directory")
    root = path.resolve()
    if not dry_run and index.load().old:
        raise index.IndexOld
    if manifest_file(root):
        raise click.ClickException(f"{root} is already a cl9 project; use `cl9 doctor --fix`")
    if worktree(root):
        raise click.ClickException(f"{root} is a git worktree, which cannot be a cl9 project of its own")
    if why := nesting(root):
        raise click.ClickException(why)
    spec = Manifest(
        name=name or root.name, type=ptype, parent=parent, uuid=str(uuid.uuid4()),
        agent=AgentSpec(agent, shlex.split(agent_args)),
        screen_manager=screen_manager, screen_editor=editor, tasks_provider=tasks or TASKS_WITH.get(storage, "beads"), storage=storage, **DECLARED.get(storage, {}))
    project = Project(root, spec)
    project.state.session = session
    click.echo(str(root))
    if missing:
        if dry_run:
            click.echo("dry run: the folder would be made; nothing written")
            return
        root.mkdir()
    if not dry_run and not doctor.fixed(project, register=True):
        if missing and not any(root.iterdir()):
            root.rmdir()  # made just now, and refused before anything was put in it
        sys.exit(1)
    doctor.show(doctor.look(project))
    if not dry_run:
        registry.saw([spec.uuid])
    if dry_run:
        click.echo("dry run: nothing written")


def _location(text: str) -> location.Location | None:
    try:
        return location.parse(text)
    except ValueError as e:
        raise click.UsageError(str(e)) from None


def _init_there(at: location.Location, typed: str, dry_run: bool) -> None:
    """`cl9 init` on another machine: its cl9 gets the words as typed, with the path there, and the project is added here."""
    ctx = click.get_current_context()
    if not at.path:
        raise click.UsageError(f"{typed} is a machine: say which folder, such as {at}/~/name")
    if ctx.meta[LOCAL_ONLY]:
        raise click.UsageError("--local: the location is on another machine")
    if not dry_run and index.load().old:
        raise index.IndexOld
    words = list(ctx.meta[WORDS])
    words[words.index(typed)] = at.path
    if code := registry.attach(at, words):
        ctx.exit(code)
    if not dry_run:
        place = registry.made(at)
        registry.apply([place])
        click.echo(f"added {place}")


@main.group("registry")
def registry_() -> None:
    """The registry: the projects this machine knows, here and on others (~/.cl9/index.toml)."""


@registry_.command("import")
@click.argument("locations", nargs=-1, required=True, metavar="LOCATION...")
@click.option("--yes", is_flag=True, help="Add what is found without asking")
def registry_import(locations: tuple[str, ...], yes: bool) -> None:
    """Add the projects at each LOCATION: a project's folder, a pattern such as 'ssh://server/~/Projects/*', or
    ssh://server for all projects of that machine. Also offers the new location of a known one. Changes nothing in the
    projects, nor on the other machine."""
    ctx = click.get_current_context()
    if ctx.meta[LOCAL_ONLY] and any(_location(w) for w in locations):
        raise click.UsageError("--local: a location is on another machine")
    found = registry.plan_import(locations)
    offered = [*found.new, *found.moved, *found.back]
    hs = registry.handles() + [(p.uuid, p.name) for p in found.new]
    for p in offered:
        note = "  (new location)" if p in found.moved else "  (there again)" if p in found.back else ""
        click.echo(f"  {projects.shorten(p.uuid, hs)}  {p.name:<24} {p}{note}")
    if found.passed:
        click.echo(f"passed over {found.passed} folder(s) that are not projects")
    for error in found.errors:
        click.echo(f"Error: {error}", err=True)
    for warn in found.warns:
        click.echo(f"Warning: {warn}", err=True)
    changed = len(found.moved) + len(found.back)
    if not offered:
        if not found.errors:
            click.echo("nothing new")
    elif not yes and not sys.stdin.isatty():
        click.echo("Error: confirm on a terminal or pass --yes; nothing added", err=True)
        ctx.exit(1)
    elif yes or click.confirm(f"add {len(found.new)}, change {changed}?"):
        registry.apply(offered, found.replaced)
        click.echo(f"added {len(found.new)}, changed {changed}")
    else:
        click.echo("nothing added")
    ctx.exit(1 if found.errors else 0)


@registry_.command("list")
@click.option("--json", "as_json", is_flag=True, help="Print a JSON array")
def registry_list(as_json: bool) -> None:
    """What the registry holds, with when each was last reached and its state. Asks nobody."""
    local = click.get_current_context().meta[LOCAL_ONLY]
    known, idx, silent = registry.seen(), index.load(), index.unreached()
    names = {e.path: m.name for e, m in projects.registered(stopped=True) if m}
    rows = [(names.get(e.place) or e.name, e.uuid, e.place, registry.state_of(idx, e, silent))
            for e in (idx.projects if local else idx.entries())]
    rows.sort(key=lambda r: (r[0].casefold(), r[1]))
    data = [{"name": name, "uuid": uuid, "location": at, "seen": known.get(uuid) or None, "state": state}
            for name, uuid, at, state in rows]
    for d in data:  # what a folder here says
        if line := not d["location"].startswith("ssh://") and migration.in_migration(Path(d["location"])):
            d["migration"] = line
    if as_json:
        click.echo(json.dumps(data))
        return
    hs = [(d["uuid"], d["name"]) for d in data]
    shown = [{**d, "uuid": projects.shorten(d["uuid"], hs), "location": lists.home(d["location"]),
              "seen": lists.local_time(d["seen"]) if d["seen"] else None} for d in data]
    lists.show(shown, ("name", "uuid", "location", "seen", "state"), False, "no projects yet: `cl9 init`")
    for d in data:
        if "migration" in d:
            click.echo(f"{d['name']}: {d['migration']}", err=True)


@registry_.command("refresh")
def registry_refresh() -> None:
    """Look at every project: is it at its location? Only observations are noted: found or not there. A machine that does not
    answer changes nothing, and no entry is removed."""
    ctx = click.get_current_context()
    observed = registry.refresh(ctx.meta[LOCAL_ONLY])
    hs = registry.handles()
    for o in observed:
        click.echo(f"  {projects.shorten(o.uuid, hs)}  {o.name or '-':<24} {o.place}: {o.text}")
    failed = sum(o.failed for o in observed)
    click.echo(f"{failed} could not be looked at" if failed else "all looked at")
    ctx.exit(1 if failed else 0)


@registry_.command("retire")
@click.argument("node", metavar="ssh://NODE")
def registry_retire(node: str) -> None:
    """Note that a machine is gone: its projects read as stopped and stay known, to be imported elsewhere. Changes no files."""
    at = _location(node)
    if at is None or at.path:
        raise click.UsageError("give the machine alone: ssh://[user@]server")
    try:
        count = registry.retire(at)
    except LookupError as e:
        raise click.ClickException(str(e.args[0])) from None
    click.echo(f"{at.label} is retired: {count} project(s) stopped")


@registry_.command("forget")
@click.argument("uuid")
def registry_forget(uuid: str) -> None:
    """Remove the project with this UUID (or its beginning) from this registry. Its files stay."""
    try:
        gone = registry.forget(uuid)
    except LookupError as e:
        raise click.ClickException(str(e.args[0])) from None
    for e in gone:
        click.echo(f"forgotten: {e.uuid}  {e.name or '-'}  {e.place}")


@main.command("_look", hidden=True)
@click.argument("paths", nargs=-1)
@click.option("--json", "as_json", is_flag=True, help="The only form")
def look_(paths: tuple[str, ...], as_json: bool) -> None:
    """What is at these paths and patterns, without any at the folders of the registry. For another machine."""
    click.echo(json.dumps(registry.look(paths)))


@main.command("_started", hidden=True)
@click.argument("pid", type=int)
def started_(pid: int) -> None:
    """When process PID was started, or an empty line. For the status hook, which cannot ask that in shell."""
    click.echo(procinfo.started_of(pid))


@main.command("_watch", hidden=True)
@click.argument("path")
@click.argument("uuid")
@click.pass_context
def watch_(ctx: click.Context, path: str, uuid: str) -> None:
    """Send what the web UI shows of the project at PATH, if it is the one with UUID, until stdin ends. For another machine."""
    from .ui import watch

    root = Path(os.path.expanduser(path))
    if not projects.holds(str(root), uuid):
        click.echo(f"cl9: no project {uuid} at {path} on this machine", err=True)
        ctx.exit(registry.NOT_THERE)
    with contextlib.redirect_stdout(sys.stderr):  # stdout is for the protocol only
        watch.watch(Project.load(root.resolve()), uuid)


@main.command("_at", hidden=True, context_settings={"ignore_unknown_options": True, "allow_interspersed_args": False})
@click.option("--once", multiple=True, metavar="KEY=VALUE", help="An argument of a broadcast, the same for all projects")
@click.argument("path")
@click.argument("uuid")
@click.argument("words", nargs=-1, required=True, type=click.UNPROCESSED)
@click.pass_context
def at_(ctx: click.Context, once: tuple[str, ...], path: str, uuid: str, words: tuple[str, ...]) -> None:
    """Run `cl9 WORDS` for the project at PATH, if it is the one with UUID. For another machine; its registry is not asked."""
    root = Path(os.path.expanduser(path))
    if not projects.holds(str(root), uuid):
        click.echo(f"cl9: no project {uuid} at {path} on this machine", err=True)
        ctx.exit(registry.NOT_THERE)
    assert ctx.parent is not None  # a command of `main`
    top = ctx.parent
    name, args = _one_project_command(top, list(words))
    _refuse_elsewhere(_given(top, name, args))
    top.meta[CHOSEN] = uuid, root.resolve()
    top.meta[ONCE] = dict(v.split("=", 1) for v in once)
    _, cmd, rest = main.resolve_command(top, list(words))
    assert cmd is not None
    with cmd.make_context(words[0], rest, parent=top) as sub:
        cmd.invoke(sub)


@main.group()
def skill() -> None:
    """Manage the cl9 agent skill (~/.agents/skills/cl9, linked from ~/.claude/skills)."""


@skill.command("install")
def skill_install() -> None:
    """Install or update the skill for this cl9 version."""
    for line in skills.install():
        click.echo(f"  {line}")


@skill.command("status")
def skill_status() -> None:
    """Show whether the installed skill matches this cl9 version."""
    sev, msg = skills.status()
    click.echo(f"  {click.style(sev.ljust(5), fg=COLORS[sev])} {msg}")
    sys.exit(0 if sev == "ok" else 1)


def _typed(name: str) -> str:
    """One line from the terminal, not shown, with its line end; empty for an empty one. More than one line, as when several are
    pasted, is refused and read away, so that the shell does not get it either. The terminal is not left to collect the line:
    it keeps only so much of one (macOS: 1024 bytes, and then not even its end), so erasing is done here. Only Enter ends a value,
    and a control character (an arrow key sends one) is refused rather than stored unseen."""
    fd = sys.stdin.fileno()
    before = termios.tcgetattr(fd)
    quiet = termios.tcgetattr(fd)
    quiet[3] &= ~(termios.ECHO | termios.ICANON | termios.IEXTEN)  # the local modes; IEXTEN would take Ctrl-V
    quiet[6][termios.VMIN], quiet[6][termios.VTIME] = 1, 0
    erase, kill, end = (before[6][key] for key in (termios.VERASE, termios.VKILL, termios.VEOF))
    try:
        termios.tcsetattr(fd, termios.TCSAFLUSH, quiet)
        click.echo(f"{name} (one line, not shown; for several: cl9 secrets set {name} < FILE): ", nl=False, err=True)
        line, rest, ended, entered, control = bytearray(), b"", False, False, False
        while not ended and (chunk := os.read(fd, 65536)):
            for i in range(len(chunk)):
                key = chunk[i:i + 1]
                if key in (b"\n", end):
                    entered = key == b"\n"
                    rest, ended = chunk[i + 1:], True
                    break
                if key in (erase, b"\x7f", b"\x08"):  # terminals differ in what Backspace sends
                    while line and line[-1] & 0xC0 == 0x80:  # the bytes that continue a UTF-8 character
                        line.pop()
                    del line[-1:]
                elif key == kill:
                    line.clear()
                elif key < b" " or key == b"\x7f":
                    control = True  # read on to the line's end, so that the shell does not get the rest
                else:
                    line += key
        more = bool(rest)
        while select.select([fd], [], [], 0.3)[0] and os.read(fd, 65536):
            more = True
    finally:
        termios.tcsetattr(fd, termios.TCSAFLUSH, before)
        click.echo(err=True)
    if control:
        raise click.ClickException("the value has a control character (arrow key or Ctrl-key?); nothing stored. "
                                   "Type it again, or pipe it in.")
    if line and not entered:
        raise click.ClickException("the input ended before Enter; nothing stored. Type it again, or pipe it in.")
    if more:
        raise click.ClickException(f"more than one line, nothing stored: `cl9 secrets set {name} < FILE`")
    return os.fsdecode(bytes(line) + b"\n") if line else ""


@main.group("global")
def global_() -> None:
    """State that belongs to no single project (the index)."""


@global_.command("doctor")
@click.option("--fix", is_flag=True, help="Convert a machine that still has numbers (backed up first)")
def global_doctor_cmd(fix: bool) -> None:
    """Check the registry and cl9d's records. Exit 1 on errors (not converted, one uuid active at two locations); warnings do not
    fail. No entry is removed here."""
    if fix and global_doctor.unconverted():
        for line in global_doctor.convert():
            click.echo(line)
    elif fix:
        click.echo("nothing to fix")
    old = global_doctor.unconverted()
    errors, warns = global_doctor.check()
    if not click.get_current_context().meta[LOCAL_ONLY]:
        warns += registry.check_elsewhere()
    hs = registry.handles()
    if old:
        click.echo(f"  {click.style('error', fg='red')} this machine still has project numbers (before standard 5): "
                   "stop cl9d, then `cl9 global doctor --fix`")
    for which, msg in errors:
        click.echo(f"  {click.style('error', fg='red')} {projects.shorten(which, hs)}  {msg}")
    for msg in warns:
        click.echo(f"  {click.style('warn ', fg='yellow')} {msg}")
    click.echo(f"result: {'error' if errors or old else 'warn' if warns else 'ok'}")
    sys.exit(1 if errors or old else 0)


def _ui_options(f):
    f = click.option("--no-open", is_flag=True, help="Do not open a browser")(f)
    f = click.option("--port", default=0, type=int, help="Port (default: a free one)")(f)
    return click.option("--host", default="127.0.0.1", show_default=True, help="Address to bind (loopback by default)")(f)


def _ui_run(srv, label: str, host: str, no_open: bool) -> None:
    import webbrowser

    shown = "127.0.0.1" if host in ("0.0.0.0", "::") else host
    url = f"http://{shown}:{srv.server_address[1]}/"
    click.echo(f"cl9 ui for {label}: {url}  (Ctrl-C to stop)")
    if not no_open:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


@main.command("ui")
@_ui_options
def ui_cmd(host: str, port: int, no_open: bool) -> None:
    """Serve a read-only, mobile-first web UI over this project's tasks, wiki and slides."""
    from . import ui

    project = here()
    _ui_run(ui.serve(project, host, port), project.spec.name, host, no_open)


@global_.command("ui")
@_ui_options
def global_ui_cmd(host: str, port: int, no_open: bool) -> None:
    """The same UI for every project of the registry, also on other machines, with a project selector."""
    from . import ui

    srv = ui.serve_global(host, port, ui.global_hub(click.get_current_context().meta[LOCAL_ONLY]))
    _ui_run(srv, "all projects", host, no_open)


# ---- cl9d: one process for all projects (ADR 0018) ------------------------------------------------

@main.group("daemon")
def daemon_() -> None:
    """cl9d: the web UI for all projects and the scheduled prompts of ~/.cl9/cron.toml."""


@daemon_.command("run")
def daemon_run() -> None:
    """Serve the UI, where ~/.cl9/daemon.toml says, and send what is due, in the foreground."""
    daemon.run(click.get_current_context().meta[LOCAL_ONLY])


def _own_path() -> str:
    """The absolute path of this `cl9`, for launchd."""
    called = Path(sys.argv[0])
    found = str(called) if called.name == "cl9" and called.is_file() else shutil.which("cl9")
    if not found:
        raise click.ClickException("cannot find the `cl9` executable")
    return str(Path(found).absolute())


@daemon_.command("install")
def daemon_install() -> None:
    """Run `cl9 daemon run` as a launchd agent (macOS): now, at every login, and again when it ends."""
    if not launchd.supported():
        raise click.ClickException("`install` needs launchd (macOS); run `cl9 daemon run` under your own supervisor")
    where = listen.load()
    try:
        busy = launchd.install(_own_path(), where, daemon.log_file())
    except PartError as e:
        raise click.ClickException(str(e)) from None
    click.echo(f"installed {launchd.agent_file()}; log: {daemon.log_file()}")
    click.echo(f"web UI: {' '.join(where.urls())}")
    for address in busy:
        click.echo(f"port {where.port} on {address} is taken: prompts are sent, the UI is served there once the port is free")


@daemon_.command("uninstall")
def daemon_uninstall() -> None:
    """Stop the launchd agent and remove it."""
    try:
        removed = launchd.supported() and launchd.uninstall()
    except PartError as e:
        raise click.ClickException(str(e)) from None
    click.echo("uninstalled" if removed else "not installed")


@daemon_.command("status")
def daemon_status() -> None:
    """Whether the launchd agent is installed, whether a daemon runs and when its last round was."""
    if launchd.supported():  # elsewhere the host's own supervisor runs it, which cl9 does not know
        there = launchd.agent_file().exists()
        click.echo(f"launchd agent: {f'installed ({launchd.agent_file()})' if there else 'not installed'}")
    running = daemon.running()
    click.echo(f"daemon: {'running' if running else 'not running'}")
    try:
        click.echo(f"web UI: {' '.join(listen.load().urls())}")
    except click.ClickException as e:
        click.echo(f"web UI: wrong configuration, {e.message}")
    try:
        state = schedule.load_state()
    except schedule.ScheduleError as e:
        click.echo(f"last round: unknown, {e.message}")
        return
    old = running and schedule.stale(state, datetime.now(schedule.local_zone()))
    click.echo(f"last round: {_local(state.last_round) if state.last_round else 'never'}" + (f" (too long ago; see {daemon.log_file()})" if old else ""))


@main.group("cron")
def cron() -> None:
    """The scheduled prompts of ~/.cl9/cron.toml, which only the owner writes."""


def _local(text: str | None) -> str:
    return f"{datetime.fromisoformat(text).astimezone(schedule.local_zone()):%Y-%m-%d %H:%M}" if text else "-"


@cron.command("list")
@click.option("--json", "as_json", is_flag=True, help="Print one JSON object")
def cron_list(as_json: bool) -> None:
    """Each entry's next time and last result per project. Changes nothing."""
    data = daemon.overview(datetime.now(schedule.local_zone()))
    if data["error"]:
        raise click.ClickException(data["error"])
    if as_json:
        click.echo(json.dumps(data))
        return
    if not data["daemon"]:
        click.echo("warning: no daemon runs, nothing will be sent (`cl9 daemon run` or `cl9 daemon install`)", err=True)
    if data["stale"]:
        click.echo(f"warning: the daemon's last round was {_local(data['last_round'])}, see {daemon.log_file()}", err=True)
    if data["daemon"] and not data["last_round"]:
        click.echo(f"warning: the daemon has not finished a round yet, see {daemon.log_file()}", err=True)
    if not data["entries"]:
        click.echo(f"no entries in {data['file']}")
    for e in data["entries"]:
        if e["problem"]:
            click.echo(f"{e['name']}: wrong, does not run: {e['problem']}")
            continue
        click.echo(f"{e['name']}: cron '{e['cron']}', to {e['to']}, next {_local(e['next'])}")
        if e["note"]:
            click.echo(f"  {e['note']}")
        for p in e["projects"]:
            line = f"  {p['short']}  {p['name']:<24} {p['result'] or '-':<12} {_local(p['time']):<17} {p['msg'] or ''}"
            notes = [p["detail"], None if p["selected"] else "no longer selected"]
            click.echo((line + "".join(f"  ({n})" for n in notes if n)).rstrip())
