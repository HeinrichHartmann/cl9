"""cl9 command line: init, doctor (lint), info, run, broadcast, global, skill."""

from __future__ import annotations

import json
import subprocess
import sys
import uuid
from dataclasses import asdict
from pathlib import Path

import click

from . import (
    __version__,
    doctor,
    env,
    global_doctor,
    index,
    migrations,
    msgs,
    projects,
    screen,
    skills,
    status,
    steps,
)
from . import init as init_mod
from .actions import Action, execute
from .broadcast import broadcast
from .manifest import (
    HARNESSES,
    MANIFEST,
    SCREEN_MANAGERS,
    STANDARD,
    STORAGE_PROVIDERS,
    TASK_PROVIDERS,
    TYPES,
    Manifest,
    ManifestError,
    default_resume,
    find_root,
)

COLORS = {"error": "red", "warn": "yellow", "info": "cyan", "ok": "green"}


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(__version__, prog_name="cl9")
def main() -> None:
    """cl9: scaffold and lint projects to a common standard."""


def _print_plan(acts: list[Action]) -> None:
    for a in acts:
        color = {"skip": "white", "run": "magenta", "git-config": "yellow", "move": "yellow",
                 "rewrite": "yellow", "delete": "red", "append": "cyan"}.get(a.kind, "green")
        risk = click.style(f"  [{a.risk}]", dim=True) if a.risk and a.kind not in ("create", "link") else ""
        click.echo(f"  {click.style(a.kind.ljust(10), fg=color)} {a.path}" + (f"  ({a.note})" if a.note else "") + risk)


def _apply(root: Path, acts: list[Action]) -> None:
    try:
        bdir = execute(root, acts)
    except (OSError, RuntimeError) as e:  # report and stop; earlier actions stay applied, backups kept
        click.echo(click.style(f"failed: {e}", fg="red"))
        sys.exit(1)
    if bdir:
        click.echo(f"backups: {bdir}")


@main.command()
@click.argument("path", default=".", type=click.Path(file_okay=False, path_type=Path))
@click.option("-n", "--name", help="Project name (default: folder name)")
@click.option("-t", "--type", "ptype", type=click.Choice(TYPES), required=True, help="Project type")
@click.option("--parent", default="", help="Advisory parent project")
@click.option("--harness", type=click.Choice(HARNESSES), default="claude", show_default=True)
@click.option("--session", default="", help="Main session id (resume command is derived)")
@click.option("--resume-args", default="", help="Extra args for the resume command, e.g. '--model Sonnet'")
@click.option("--tasks", type=click.Choice(TASK_PROVIDERS), default="beads", show_default=True,
              help="todoist: a Todoist project of the same name, created with `td`")
@click.option("--storage", type=click.Choice(STORAGE_PROVIDERS), default="git", show_default=True,
              help="github: git, plus a private GitHub repo as origin, created if there is none")
@click.option("--screen-manager", type=click.Choice(SCREEN_MANAGERS), default="herdr", show_default=True)
@click.option("--editor", default="", help="Command line for the editor pane (empty = no editor pane)")
@click.option("--dry-run", is_flag=True, help="Show the plan, write nothing")
def init(path: Path, name: str | None, ptype: str, parent: str, harness: str, session: str,
         resume_args: str, tasks: str, storage: str, screen_manager: str, editor: str, dry_run: bool) -> None:
    """Make PATH a cl9 project: create what is missing and register it. Refuses on a cl9 project."""
    if not path.is_dir():
        raise click.UsageError(f"{path} is not a directory")
    root = path.resolve()
    try:
        _, acts = init_mod.plan(root, name=name or path.name, type=ptype, parent=parent, harness=harness,
                                session=session, resume_args=resume_args, tasks=tasks,
                                screen_manager=screen_manager, editor=editor, storage=storage)
    except (init_mod.AlreadyInitialised, status.SettingsError) as e:
        raise click.ClickException(str(e)) from None
    click.echo(str(root))
    _print_plan(acts)
    if dry_run:
        click.echo("dry run: nothing written")
        return
    _apply(root, acts)
    click.echo("next: `cl9 doctor`")


def _require_root() -> tuple[Path, Manifest]:
    root = find_root(Path.cwd())
    if root is None:
        raise click.ClickException("not in a cl9 project (no .cl9/project.toml above here)")
    try:
        return root, Manifest.load(root)
    except ManifestError as e:
        raise click.ClickException(str(e)) from None


def _print_findings(findings: list[doctor.Finding], verbose: bool) -> None:
    for f in sorted(findings, key=lambda f: doctor.RANK[f.severity]):
        if f.severity == "ok" and not verbose:
            continue
        line = f"  {click.style(f.severity.ljust(5), fg=COLORS[f.severity])} {f.check:<9} {f.message}"
        click.echo(line + (click.style(f"  → {f.fix}", dim=True) if f.fix else ""))


@main.command("doctor")
@click.argument("path", default=".", type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("-v", "--verbose", is_flag=True, help="Also show passing checks")
@click.option("--strict", is_flag=True, help="Fail on warnings too")
@click.option("--fix", is_flag=True, help="Show the plan of safe repairs")
@click.option("--yes", is_flag=True, help="With --fix: apply the plan")
@click.option("--json", "as_json", is_flag=True, help="Print result and findings as JSON")
def doctor_cmd(path: Path, verbose: bool, strict: bool, fix: bool, yes: bool, as_json: bool) -> None:
    """Check a project against the standard. Exit 1 on errors (or warnings with --strict)."""
    root = find_root(path) or path.resolve()
    if not as_json:
        click.echo(f"{root}")
    if fix:
        try:
            m = Manifest.load(root)
        except ManifestError as e:
            raise click.ClickException(f"{e}; run `cl9 init` first") from None
        if m.standard < STANDARD:
            acts = migrations.plan(root, m.standard)
            _print_plan(acts)
            if not yes:
                click.echo("plan only: re-run with --fix --yes to migrate; further repairs are planned after that")
                return
            _apply(root, acts)
            m = Manifest.load(root)
        try:
            acts = steps.plan(root, m, steps.FIX_STEPS)
        except status.SettingsError as e:
            click.echo(click.style(f"failed: {e}", fg="red"))
            sys.exit(1)
        if not acts:
            click.echo("nothing to fix")
        else:
            _print_plan(acts)
            if not yes:
                click.echo("plan only: re-run with --fix --yes to apply")
                return
            _apply(root, acts)
        click.echo("")
    findings = doctor.run(root) + doctor.check_skill()
    w = doctor.worst(findings)
    if as_json:
        click.echo(json.dumps({"result": w, "findings": [asdict(f) for f in findings]}, indent=2))
    else:
        _print_findings(findings, verbose)
        click.echo(f"result: {click.style(w, fg=COLORS[w])}")
    sys.exit(1 if w == "error" or (strict and w == "warn") else 0)


main.add_command(doctor_cmd, "lint")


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


@main.command()
@click.option("--json", "as_json", is_flag=True, help="Print one JSON object")
def info(as_json: bool) -> None:
    """Show this project: id, name, type, labels, standard, path; --json adds the screen config and launch argv."""
    root, m = _require_root()
    rec = status.master_pid(root, m)
    sid = m.main.session
    state = rec.state if rec else "stopped" if sid else None
    if as_json:
        click.echo(json.dumps({"id": m.id, "name": m.name, "type": m.type, "labels": m.selector_labels(),
                               "standard": m.standard, "path": str(root),
                               "screen": {"manager": m.screen_manager, "space": m.screen_space,
                                          "editor": m.screen_editor, "wrap": m.screen_wrap,
                                          "launch": m.launch_argv(root)},
                               "master": {"session": sid or None, "state": state, "since": rec.since if rec else None,
                                          "pid": rec.pid if rec else None, "terminal": rec.terminal if rec else None}}))
        return
    labels = ",".join(f"{k}={v}" for k, v in m.labels.items()) or "-"
    click.echo(f"{m.id:<4} {m.name:<24} {m.type:<12} {labels}  standard {m.standard}  master {state or '-'}  {root}")


def _set_status(value: str) -> None:
    root, m = _require_root()
    if m.standard < STANDARD:
        raise click.ClickException("needs `cl9 doctor --fix`")
    m.labels["status"] = value
    execute(root, [Action("rewrite", str(MANIFEST), f"status={value}", lambda: m.save(root), [root / MANIFEST])])
    click.echo(f"{m.name}: status={value}")


@main.command()
def activate() -> None:
    """Mark this project active (label status=active): it is restored after a reboot."""
    _set_status("active")


@main.command()
def deactivate() -> None:
    """Mark this project inactive (label status=inactive)."""
    _set_status("inactive")


@main.command()
def start() -> None:
    """Start this project's master session in its screen manager, if active and not running. Never sends input."""
    root, m = _require_root()
    if m.labels.get("status") != "active":
        click.echo(f"{m.name}: not active, nothing started")
        return
    if rec := status.master_pid(root, m):
        click.echo(f"{m.name}: already running in {rec.terminal}")
        return
    ad = screen.adapter(m)
    if ad is None:
        raise click.ClickException("no screen manager configured")
    original = (root / MANIFEST).read_bytes()
    fresh = not m.main.session and m.main.harness == "claude"
    if fresh:
        sid = str(uuid.uuid4())  # recorded once, before launch: the master comes up under this id
        m.main.session, m.main.resume = sid, default_resume("claude", sid)
        execute(root, [Action("rewrite", str(MANIFEST), f"[master] session {sid}", lambda: m.save(root), [root / MANIFEST])])
        argv = m.fresh_argv(root, sid)
    else:
        argv = m.launch_argv(root)
    (root / status.MASTER_PID).unlink(missing_ok=True)  # nobody runs: a leftover record must not outlive this launch
    try:
        ad.start(m, root, argv)
    except Exception as e:
        if fresh:  # the launch failed: forget the id, the next start is a fresh start again
            (root / MANIFEST).write_bytes(original)
        if isinstance(e, screen.ScreenError):
            raise click.ClickException(str(e)) from None
        raise
    click.echo(f"{m.name}: started in {m.screen_manager}")


@main.command()
@click.argument("text")
@click.option("--force", is_flag=True, help="Send even when the master is working or blocked")
def send(text: str, force: bool) -> None:
    """Send TEXT to this project's master session, plus a reply instruction; prints the msg id."""
    root, m = _require_root()
    text = text.rstrip()
    if not text:
        raise click.ClickException("empty text")
    mid = msgs.new_id()
    if msgs.sent_path(root, mid).exists():
        raise click.ClickException(f"message {mid} was already sent; nothing sent")
    rec = status.master_pid(root, m)
    if rec is None:
        raise click.ClickException("master not running; `cl9 start`")
    target = screen.for_terminal(rec.terminal)
    if target is None:
        raise click.ClickException("master not in a screen manager")
    ad, terminal = target
    if rec.state in ("working", "blocked") and not force:
        raise click.ClickException(f"master is {rec.state}; wait, or use --force")
    try:
        msgs.write(msgs.sent_path(root, mid), {"msg": mid, "date": msgs.now()}, text)  # before sending: the reply needs it
        try:
            ad.send(terminal, f"{text} (reply with `cl9 msg reply {mid}`)")
        except screen.ScreenError as e:
            if not e.reached:
                msgs.sent_path(root, mid).unlink(missing_ok=True)
                raise
            raise click.ClickException(f"delivery uncertain (message {mid} kept): {e}") from None
    except screen.ScreenError as e:
        raise click.ClickException(str(e)) from None
    click.echo(mid)


@main.group()
def msg() -> None:
    """Messages sent to this project's master and the replies (.cl9/msgs/)."""


@msg.command("reply")
@click.argument("msg_id")
@click.option("-f", "--file", "file", type=click.Path(dir_okay=False, path_type=Path), help="Reply text file (default: stdin)")
@click.option("--status", "state", type=click.Choice(msgs.STATUSES), default="done", show_default=True)
def msg_reply(msg_id: str, file: Path | None, state: str) -> None:
    """Write the reply to message MSG_ID (text from FILE or stdin)."""
    root, m = _require_root()
    if not msgs.sent_path(root, msg_id).exists():
        raise click.ClickException(f"no message {msg_id} was sent to this project")
    try:
        body = file.read_text() if file else sys.stdin.read()
    except OSError as e:
        raise click.ClickException(str(e)) from None
    msgs.write(msgs.reply_path(root, msg_id), {"project": m.name, "msg": msg_id, "date": msgs.now(), "status": state}, body)
    click.echo(f"replied to {msg_id} ({state})")


@msg.command("ls")
@click.option("--json", "as_json", is_flag=True, help="Print a JSON array")
def msg_ls(as_json: bool) -> None:
    """List the messages sent to this project: id, date, replied, reply status."""
    root, _ = _require_root()
    rows = msgs.listing(root)
    if as_json:
        click.echo(json.dumps(rows))
        return
    for r in rows:
        click.echo(f"{r['msg']:<24} {r['date'] or '-':<22} {'replied' if r['replied'] else 'open':<8} {r['status'] or '-'}")


@msg.command("show")
@click.argument("msg_id")
@click.option("--json", "as_json", is_flag=True, help="Print one JSON object")
def msg_show(msg_id: str, as_json: bool) -> None:
    """Show message MSG_ID: sent, replied and the reply."""
    root, _ = _require_root()
    s = msgs.summary(root, msg_id)
    if as_json:
        click.echo(json.dumps(s))
        return
    click.echo(f"{msg_id}: {'sent' if s['sent'] else 'not sent'}, "
               + (f"replied ({s['status'] or '-'})" if s["replied"] else "not replied"))
    if s["reply"]:
        click.echo(s["reply"])


@main.command(context_settings={"ignore_unknown_options": True})
@click.argument("argv", nargs=-1, required=True, type=click.UNPROCESSED)
def run(argv: tuple[str, ...]) -> None:
    """Run ARGV in this project's folder and environment (use `--` before it). Exit code passes through."""
    root, _ = _require_root()
    try:
        sys.exit(subprocess.run(env.project_argv(root, list(argv)), cwd=root, check=False).returncode)
    except OSError as e:
        raise click.ClickException(str(e)) from None


main.add_command(broadcast)


@main.group("global")
def global_() -> None:
    """State that belongs to no single project (the index)."""


@global_.command("ls")
def global_ls() -> None:
    """List the index as stored (removed entries marked); nothing runs in the projects."""
    live = {e.id: m for e, m in projects.registered()}
    for e in sorted(index.load().projects, key=lambda e: e.id):
        m = live.get(e.id)
        name = m.name if m else "-"
        click.echo(f"{e.id:<4} {'removed' if e.removed else 'live':<8} {name:<24} {e.path}")


@global_.command("doctor")
@click.option("--fix", is_flag=True, help="Show the plan: tombstone stale entries")
@click.option("--yes", is_flag=True, help="With --fix: apply the plan (index backed up first)")
def global_doctor_cmd(fix: bool, yes: bool) -> None:
    """Check the index. Exit 1 on errors (stale entries); warnings do not fail."""
    errors, warns = global_doctor.check()
    for e, msg in errors:
        click.echo(f"  {click.style('error', fg='red')} {e.id:<4} {msg}")
    for msg in warns:
        click.echo(f"  {click.style('warn ', fg='yellow')} {msg}")
    if fix and errors:
        click.echo("plan:")
        for e, _ in errors:
            click.echo(f"  tombstone  {e.id}  {e.path}")
        if not yes:
            click.echo("plan only: re-run with --fix --yes to apply")
            click.echo("result: error (plan not applied)")
            sys.exit(1)
        else:
            click.echo(f"backup: {global_doctor.tombstone(index.load(), [e.id for e, _ in errors])}")
            errors = []
    elif fix:
        click.echo("nothing to fix")
    click.echo(f"result: {'error' if errors else 'warn' if warns else 'ok'}")
    sys.exit(1 if errors else 0)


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

    root, m = _require_root()
    _ui_run(ui.serve(root, m.name, host, port, m.tasks_provider, m.tasks_project), m.name, host, no_open)


@global_.command("ui")
@_ui_options
def global_ui_cmd(host: str, port: int, no_open: bool) -> None:
    """The same UI for every project in the index, with a project selector."""
    from . import ui

    srv = ui.serve_global(host, port)
    _ui_run(srv, "all indexed projects", host, no_open)
