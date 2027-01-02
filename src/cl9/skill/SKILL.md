---
name: cl9
description: Work inside a cl9 project (a folder with cl9.toml) - where tasks, wiki, brief and scratch live, what you may touch in parent and child projects, and how to check compliance with `cl9 doctor`. Use when starting work in a project, when creating a new project (`cl9 init`), when asked whether a project meets the standard, or when the user says "cl9".
allowed-tools: Bash(cl9:*)
license: MIT
compatibility: Requires the cl9 CLI.
metadata:
  author: cl9
  version: "{version}"
---

cl9 is a project standard for agent-run workspaces. Every project is one folder with a
`cl9.toml` manifest at its root and one master session (you, if you were told you are the master agent). The manifest is committed
(`cl9 doctor` says when it is not; cl9 does not commit for you); `.cl9/` is cl9's local state and ignored. Projects are never nested.
The CLI is the source of truth: run `cl9 --help` and `cl9 doctor` rather than relying on memory.

## Day one in a project
1. Read `AGENTS.md` (the brief; `CLAUDE.md` is a symlink to it).
2. Run `cl9 doctor` and note what is not compliant.
3. Check open work: `cl9 task list`.
4. Read `wiki/index.md`.

## Where things go
- Tasks: the repository's GitHub issues (`gh issue`), beads (`bd create`, `bd ready`, `bd close`), a Todoist project (`td`) or a Linear project (`linear`), as `.cl9/AGENTS.md` says. Not TODO files.
- Lasting knowledge: `wiki/`. Pages are `<topic>.md` or `<topic>.d/<id>/<id>.md` with a YAML header
  (`type`, `id`, `title`, `updated`, `sources`), see `wiki/schemas/page.schema.json`. Commit wiki changes.
- Website: with `pages = true` under `[spec.storage]`, `site/` is published to GitHub Pages as committed (public, also for a private repo). Build locally, commit the result; `.github/workflows/cl9-pages.yml` belongs to cl9 (`cl9 doctor --fix`).
- Scratch: `.cl9/local/` (gitignored, disposable).
- Secrets: `secrets/NAME` (git ignores the folder), never anywhere else.
- The brief (`AGENTS.md`) stays short: Purpose, Reports to, Where things live, How to work here, Rules.

## Turf: other projects
- Your own project: yours to change.
- Child projects (their manifest's `metadata.labels.parent` names you): read freely; ask their master agent before changing anything.
- Parent (your manifest's `metadata.labels.parent`): that is who you report to. Do not edit it.
- Siblings and unrelated projects: do not touch.
- You need something from another project: leave a task there, `cl9 task create "TITLE" -d "TEXT" --to PROJECT` (its name or the beginning of its uuid, see `cl9 list`). Its agent decides what becomes of it; it is not told, so for something urgent ask the owner about `cl9 send`. Say what you need and why, and how one sees that it is done. Nothing private from your project.
- In a sandbox (`CL9_SANDBOX` is set) you cannot write other projects: use `cl9-gate send PROJECT "TEXT"`, `cl9-gate task PROJECT "TITLE" [-d TEXT | -f -]` and `cl9-gate reply ID [--status done|partial|declined]` (answer on stdin); `cl9-gate list [--all] [--json]` is `cl9 list`, to see whom there is to message; bare `cl9-gate` lists them. They are the `cl9` commands under a second name, and the same rules apply. There is no `--force` and no `--public` there; do not look for another way. The sandbox guards against accidents, not against you: when your work needs more access (installing a tool here, tending other projects), add the narrowest grant to `.cl9/nono.json`, tell the owner what and why, and ask for `cl9 doctor --fix --yes` and a restart.

## Which project
A project has a uuid and a name, and no number. Where a command takes a project, give its name or at least 4 characters of the
beginning of its uuid; it must fit exactly one, else cl9 lists what fits and does nothing. `cl9 list --json` has whole uuids.

## Commands
- `cl9 init PATH -t TYPE [--parent P] [--agent-args ARGS] [--tasks github|beads|todoist|linear|none] [--storage git|github|none]`: create what is missing and register the project (`github`: also a private GitHub repo as origin; visibility and Pages are set under `[spec.storage]` in the manifest and applied by `cl9 doctor --fix`); `--agent-args`: flags for the agent; `--dangerously-skip-permissions` is the owner's decision; refuses on an existing cl9 project (use `cl9 doctor --fix`). Use `--dry-run` first.
- `cl9 doctor [PATH] [--fix]` (alias `lint`): what differs from the standard and the manifest; `-v` also lists the parts that are fine. `--fix` upgrades and repairs at once, without asking, and prints what is left: run it without `--fix` first. It registers nothing: that is `init` and `import`.
- `cl9 migrate isolation unix-user | none --to PATH`: give this project a Linux user of its own, or bring it back; it moves the folder and ends the agent, so only the owner runs it, on a terminal. `cl9 doctor` never does this.
- `cl9 migrate tasks github [--public]`: carry all tickets from beads to GitHub issues; the old ones stay. In a public repository everybody can read them: only with the owner's go.
- `cl9 info [--json]`: this project (uuid, name, type, labels, standard, path, master state (`master idle|working|blocked|stopped|-`, from `.cl9/master.pid` written by the status hook); `--json` adds `master` {session, state, since, pid, terminal} and `screen`: manager, space and the master's `launch` argv). `[spec.screen]` in the manifest replaces spaces.toml.
- `cl9 run -- CMD`: run CMD in this project's folder and environment.
- `cl9 secrets list | get NAME | set NAME`: this project's secrets, one file each in `secrets/` (with `[spec.secrets] provider = "envdir"`), the name is the variable; `agent start` and `run` set them. `set` reads stdin or asks; `set NAME=VALUE` puts the value into a command line, so not for a real secret. `get` prints the value: never put one into a file, a message or a command line.
- `cl9 snapshot create | list` (with `[spec.snapshot] provider = "restic"` and `location` in the manifest): copy the whole project, with its secrets and conversation, to restic. `restore [ID]` replaces the project's folder in place (the folder from before is kept beside it; refused while the agent runs): only with the owner's go. The password and bucket key are the owner's and come from the environment of whoever runs the command (`RESTIC_PASSWORD_COMMAND` / `_FILE`, `AWS_…`); a project has `SNAPSHOT_…` secrets only if the owner granted it that. Never make one up or go looking for one: when they are missing, leave the snapshot to the owner. The first snapshot needs the owner's yes: on a terminal, or `create --yes`, only with the owner's go. `drop SNAPSHOT-ID` and whatever else deletes snapshots (`restic forget`) is the owner's. Left out: what `.resticignore` says (the one list; commit it). Each `.venv`, `node_modules`, `__pycache__`, `.terraform`, `.cache`, `build` and `dist` has to be decided about there: excluded, or kept with a `!` line (`!web/dist`) when it holds what cannot be built again (only asked of projects that have restic snapshots). Exclude with `build/*`: a plain `build` also leaves out files called so; never write a pattern that begins with `/` or `./`. Look before you run `cl9 doctor --fix`, which excludes the undecided ones; `create` stops on them, and `--force` is the owner's choice.
- `cl9 export [--to STORE] [--delete]` / `cl9 import STORE/UUID [ssh://NODE] [--to DIR]`: move a project: export takes it off a machine as a snapshot, import of STORE/UUID on the other opens it there with its conversation, and nothing is copied by hand; `cl9 import DIR` registers a folder with `cl9.toml`. An import claims the export (one export is imported once; it needs write access to the store), places the project by that machine's `node.toml` and starts no agent: `cl9 agent start` does. `--delete` removes the folder after the snapshot; `--yes` answers its questions, `--force` passes a refusal (a busy agent, undecided cache folders, a newest snapshot that is no export): both only with the owner's go. All of this is the owner's: never export your own project, and do not import without the owner's go. An exported folder (`.cl9/exported.json`) is not the project any more: do not work in it.
- `cl9 activate` / `cl9 deactivate`: set this project's label `status` to `active` / `inactive` (other labels and manifest content stay).
- `cl9 agent start | stop | restart [--force] [--outdated]`: start or end this project's agent; the conversation goes on. `start` takes the environment and isolation the project declares, or fails; without `[spec.isolation]` in `cl9.toml` the default of the owner's `~/.cl9/node.toml` applies (never create or edit that file), and a project that differs from it is started only after a yes (`--yes`: the owner's go); it only sets the project active (label `status`) and fixes nothing, that is `cl9 doctor --fix`. `stop` and `restart` refuse while it is working; with `--wait [SECONDS]` they wait for the turn to end instead. `cl9 list` marks a session as outdated when it would be started differently now. Only for the owner or the agent that looks after the machine: never end your own session.
- `cl9 send [--force] "TEXT"`: type TEXT into this project's master session with `(reply with `cl9-gate reply <id>`)` appended (run inside a project, it names that project as the sender, which gets the reply); refused while the master is working or blocked (`--force` overrides); needs the owner's go. When you are asked to reply to such a message, run `cl9-gate reply <id> [--status done|partial|declined]` (in the sandbox or not) with the answer on stdin; `cl9 msg reply <id>` also takes `-f FILE`. A reply to another project's message also lands in that project (`cl9 msg show <id>` there) and its master is told. `cl9 msg ls` / `cl9 msg show <id>` (`--json`) read what was sent and answered; `cl9 broadcast --yes send "TEXT"` fans out under one shared id, `cl9 broadcast msg show <id>` collects.
- Scheduled prompts: the owner's `~/.cl9/cron.toml` (`[name]` with `cron`, `to`, `text`) says what `cl9 daemon run` sends to which projects and when. NEVER create or edit that file, in any project: ask the owner for an entry, with the lines you propose. `cl9 cron list [--json]` shows next times and results (changes nothing). The web UI can stop, start and restart agents when the daemon has a PIN (`--pin`, the owner's to choose and give: never set, read or use one yourself). `cl9 daemon run | install | uninstall | status` is the process (with the web UI for all projects, at the addresses in the owner's `~/.cl9/daemon.toml`: never edit that either); installing it needs the owner's go. A scheduled prompt asks for a reply like any `cl9 send`.
- `cl9 broadcast [-p PROJECTS] [-l key=value]... [--local] [--yes] CMD [ARGS]` (options before CMD; `-p a,b`: only these, by name or beginning of the uuid): run `cl9 CMD` in each selected project, also on other machines (`broadcast info` lists the portfolio, `broadcast doctor` checks it). Several `-l` have to match all; `node` is the machine. `secrets set`, `secrets list`, `snapshot create | list` work too. Changing commands ask first, and run nowhere when a selected machine is not reached (`--keep-going`: on the others); do not use `--yes` without the owner's go.
- `cl9 task create TITLE [-d TEXT | -f FILE] [--to PROJECT] [--public]`: add a task to this project, or leave one for another; prints its URL or id. Works for GitHub issues and beads. It refuses for a public repository without `--public`: that is publishing, so only with the owner's go.
- `cl9 -p PROJECT COMMAND`: run a command about one project for that one, also when it is on another machine. The rules for other projects stay the same.
- `cl9 registry import LOCATION... | list | refresh | retire ssh://NODE | forget UUID`: which projects this machine knows, here and on other machines (`ssh://[user@]server/path`). Only `init`, `import` and `registry import` add one; a command that says `not registered here` is for the owner to act on. `refresh` only notes what is there. Importing, retiring a machine and forgetting are the owner's decisions. Registries are never synchronized: do not copy `~/.cl9/index.toml` between machines.
- `cl9 list`: the active and unknown projects (`--all`: stopped ones too), also those on other machines, what each agent is doing, and the folder. `cl9 --local list` asks no other machine. `cl9 task list`, `cl9 wiki list`, `cl9 presentation list`: this project's tasks, pages and decks. All take `--json`.
- `cl9 global doctor [--fix]`: registry health; it removes nothing. On a machine that still has project numbers, `--fix` converts it: only with the owner's go, and with cl9d stopped.

## Before you finish
Run `cl9 doctor` again, close or update tasks, and commit wiki changes. Do not push, post or send
anything without the owner's go.
