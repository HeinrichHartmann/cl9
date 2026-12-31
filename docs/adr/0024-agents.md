# ADR 0024: The project's agent: its settings, its conversation, and what the hook does

**Date**: 2026-12-30
**Status**: Accepted; built
**Replaces**: 0020 (harness profiles)
**Changes**: 0015 (commands for the agent; `.cl9/state.json` instead of `state.toml`, so far with the session only), 0006 (where the hook finds the
session; it now also speaks to other conversations), 0001 (`[master]` is `[agent]`)
**Builds on**: 0005 (messages), 0016 (parts and providers), 0018 (scheduled prompts), 0021 (isolation), 0022 and 0023 (environment, credentials)
**Related**: issues #58 (what start means), #63 (isolation and approval are independent)

## Context
A project has one agent. Three different things had got mixed up in the manifest: what the owner wants (which agent, which flags), what cl9 had made (the id
of the conversation), and lines edited by hand (`resume`). `cl9 start` said "started" as soon as a terminal was open, and a conversation started by hand, or
a new one after `/clear`, was lost to cl9 without a word: it kept looking for the old one.

## The idea
**The agent is a conversation, not a process.** A conversation is a file its program appends to; it costs nothing while nobody needs it. A process is brought up to
work on it and ended again. A project can lie around for months and go on where it was, and there can be thousands.

| | Where | Written by | Lives |
|---|---|---|---|
| **What the owner wants** | `.cl9/project.toml`, `[agent]` | the owner | as long as the project |
| **Which conversation** | `.cl9/state.json` | cl9 only: `agent start`, `pin`, `reset` | until it is changed; survives stop and reboot |
| **What is running now** | `.cl9/master.pid` | the hook | as long as the process; afterwards it is worthless |

## Decision

### 1. Settings: a provider and its flags
```toml
[agent]
provider = "claude"                              # claude | opencode
args = ["--dangerously-skip-permissions"]        # its own flags, passed on unchanged at every start
```
No profiles and no presets: a flag or two needs no name. Whether an agent asks for approval is one of these flags, and independent of the isolation (#63). A
preset can come when something needs more than that.

### 2. State: the conversation
```json
{ "agent": { "session": "0792f069-..." } }
```
JSON, because nobody is meant to edit it. Losing it loses no setting: `pin` names a conversation again, or the next start begins a new one.

### 3. Start starts
`cl9 agent start` brings the agent up in the environment and isolation the project declares, **or fails**. It repairs and configures nothing, that is `cl9 doctor`'s; it
writes no setting, and types nothing into the session.

1. The project is active, of the current standard, and the agent is not running already.
2. The isolation is in place (0021), or it refuses.
3. The environment is made real (0022, 0023): declared tools are installed, the programs the parts need are there, the credentials can be read. Installing here is
   filling a cache of what is declared.
4. **A conversation is registered: resume it. None is: begin one and register it.** cl9 chooses the id itself (`claude --session-id ID`) and writes it down before
   the launch, so there is nothing to find out afterwards and no state in between.
5. Launch in the terminal manager, and wait until the agent reports through the hook. If it does not within 45 s, or comes up with a question, that is a failure
   and says where to look. (OpenCode has no hook; there cl9 cannot tell.)

| Command | |
|---|---|
| `cl9 agent start` | as above |
| `cl9 agent stop` | ends the process; the conversation stays. Refuses while the agent works or waits for an answer, unless `--force` |
| `cl9 agent restart` | both. `--outdated`: only if it runs with other flags than declared, which `cl9 list` shows too |
| `cl9 agent pin` | inside a session: this conversation is the project's agent from now on |
| `cl9 agent reset` | forgets the conversation; the next start begins a new one. Nothing is deleted |

`cl9 start` is gone: it is the agent that starts, not the project.

### 4. Which conversation: start and pin, nothing else
- **The normal way is `cl9 agent start`.** Then cl9 knows the id because it chose it.
- **A session started by hand** becomes the agent with `cl9 agent pin`, run in it (`! cl9 agent pin`, or the agent does it when asked). Claude Code tells every program
  it runs which conversation it belongs to (`CLAUDE_CODE_SESSION_ID`), so no search is needed. It refuses while another one is running as the agent.
- **cl9 never picks one itself**: not the only one, not the oldest, not the latest. A quick second session would take over the role unnoticed. It does not list or offer
  conversations either.
- **`/clear` begins a new conversation** in the same process. cl9 does not follow it; the old one stays registered. The hook says so, and `pin` makes the new one the
  agent. To begin afresh on purpose: `cl9 agent stop`, `reset`, `start`.

### 5. What the hook does
Claude Code runs `.cl9/hooks/status.sh` at certain moments and hands it the conversation's id and the event. It is a small shell script, registered in
`.claude/settings.local.json` by `cl9 doctor --fix` (0006). It starts and stops nothing.

**For the registered conversation it notes what is going on**, in `.cl9/master.pid`:

| Line | Says | Needed for |
|---|---|---|
| `session` | whose note this is | |
| `pid`, `started` | which process; the start time tells it from a later one with the same number | is it still true? After a crash the note stays, the process does not |
| `terminal` | where it is: `herdr:ID` or `tmux:PANE` | **delivering messages**: `cl9 send` types there |
| `state`, `since` | started, working, idle, blocked, ended. cl9 shows `started` as idle: the agent came up and has nothing to do | `send` and scheduled prompts (0018) deliver only when it is free |

So "running" means: the note is about the registered conversation, does not say `ended`, and its process is alive. `start`, `stop`, `send`, `list`, the web UI and cl9d all ask
this one question. A second process that resumes the same conversation is told that it is a duplicate.

**For any other conversation it writes nothing.** Once, at its start, it tells the agent that this project is managed by cl9, that messages go elsewhere, and that
`cl9 agent pin` would change that, if the owner wants it. What a hook prints at a start, the agent reads.

### 6. What a provider has to be able to do
Resume a conversation by its id; begin one with a given id; say from inside which conversation it is; report its state. Claude Code does all four. OpenCode takes no id and has no
hook for cl9, so its conversations are not registered by themselves and its state is unknown.

### Moving existing projects
Standard 4. `cl9 doctor --fix` turns `[master]`, profiles and flags in a `resume` line into `[agent]`, and moves the session to `state.json`. Every agent starts with the same
flags as before. A profile with `wrap` has to be replaced by hand, with `[isolation]` or `[screen] wrap`.

## Considered and rejected
- **The agent is the process, and cl9 follows it through `/clear`**: ties the agent to a process that is meant to come and go.
- **Taking a session as the agent by itself** when it is the only one: see section 4.
- **A command that lists conversations to choose from**: whoever wants another one is sitting in it.
- **Writing down what a session was started with**: its command line says it.

## Consequences
+ `project.toml` holds only decisions. cl9 changes it only on the owner's command or in a migration.
+ "Started" means that the agent is there.
- `cl9 agent start` takes as long as the agent does to come up, and the first one as long as the downloads.
- After `/clear`, messages do not reach the new conversation until it is pinned.

## Open
- The other state still in `project.toml`: uuid, id, the Todoist or Linear project (0015).
- Updating cl9 for all project users of a host in one step, and restarting what is outdated.
- OpenCode: a hook, and learning the id of a new conversation.
