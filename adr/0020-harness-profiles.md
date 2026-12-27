# ADR 0020: Harness profiles

**Date**: 2026-12-27
**Status**: Accepted; not built
**Changes**: ADR 0015 (its field `args` becomes part of a profile), 0001 (`harness` and `sandbox` in the manifest)
**Related**: ADR 0006 (status hook), 0016 (providers)

## Context
A project is to cl9 what a process is to Linux: a running thing with an identity and a state, not a program
installed on a machine. How its agent runs is part of it: which program, with which arguments, inside which sandbox.
Today that cannot be said properly. The first start is always a plain `claude`; arguments can only be added by hand
to the stored `resume` line afterwards; `sandbox` is recorded and does nothing. On a dedicated remote host the
agents have to come up without approval prompts, on the first start and on every resume.

## Decision

### 1. A profile is a named way to run an agent
```toml
[profiles.claude-yolo]
harness = "claude"                            # the program; cl9 knows how to start and resume it
args = ["--dangerously-skip-permissions"]     # passed on unchanged

[profiles.claude-nono-yolo]
harness = "claude"
args = ["--dangerously-skip-permissions"]
wrap = ["nono", "run", "--profile", "nolabs-ai/claude", "--allow", ".", "--"]   # put in front of the program
```
`harness` is required, `args` and `wrap` are optional. There is nothing else in a profile, and profiles do not
inherit from each other. The harness is code in cl9 (a provider); a profile is only data.

### 2. A project names its profile
```toml
# .cl9/project.toml
[master]
profile = "claude-yolo"
session = "…"
```
cl9 builds the command from profile and session, for a fresh start and for every resume. The resume needs the
arguments too: Claude Code otherwise restores the mode the session was in. `cl9 info` shows the command and where
the profile comes from. A changed profile applies at the next start; a running session is left alone.

### 3. Three places define profiles, in the same format
| Place | For |
|---|---|
| the project: `.cl9/project.toml` | what only this project needs |
| the host: `~/.cl9/harness.toml` | what this machine's projects share |
| cl9 itself | `claude`, `opencode`, `claude-yolo`; `claude-nono-yolo` once it is tested |

Between project and host, the project's definition wins as a whole; nothing is merged. Names cl9 ships are taken (section 4). An unknown name is an error:
`start` refuses and `doctor` reports it. There is no fallback, because it could run an agent with more rights than
was asked for.

### 4. The default is `claude`, on every machine
`cl9 init` writes `profile = "claude"` into the manifest unless `--profile NAME` says otherwise. So every project
declares its profile, and the same command gives the same result everywhere. A host only defines profiles, it never
chooses one. No surprises: the names cl9 ships (`claude`, `claude-yolo`, ...) cannot be redefined by a host or a
project; doing so is an error. A profile of one's own gets a name of its own.

### 5. Existing projects
- They already declare `harness`; until `profile` is there, that is the name. `harness = "claude"` is the plain profile `claude`,
  so nothing changes for them and nobody gets yolo unasked.
- A `resume` line edited by hand keeps working as it is until the project names a profile. From then on `resume` is
  not used. `resume`, `harness` and `sandbox` leave the manifest with standard 4 (ADR 0015).
- `[screen] wrap` stays for things that are not about the agent's rights (`caffeinate`). It goes outside the
  project environment, the profile's `wrap` directly around the harness.

## Security
- **Yolo without a sandbox belongs on a host that is itself the sandbox**: its own user (Claude Code refuses the flag
  as root), few credentials, and no way into the owner's other machines. cl9 does not check this.
- cl9 answers none of the harness's own prompts (yolo warning, folder trust). Setting up the host does.
- Nobody approves what such an agent does, so text from outside is the main risk: issues from strangers are input,
  not orders (ADR 0019).
- A project that moves takes its profile's name along, or the profile itself if the project defines it. The command
  that moves projects has to show it before it starts the agent.

## Considered and rejected
- **A switch per machine, read at every start**: treats the project as a program, not as a process.
- **A default profile per host**: a project would get its rights, possibly yolo, without anyone
  having said so.
- **Only `args` in the project**: every project repeats the same list, and a sandbox needs a second mechanism.
- **Inheritance between profiles**: they are three lines long.

## Consequences
+ Fresh start and resume are the same command apart from the session, also for `--model`.
+ A sandbox is one more profile, not a feature of its own.
- Changing a host profile changes all projects that use it, at their next start.

## Open
- `claude-nono-yolo` is a sketch. To be tested: the status hook, `gh`, git over SSH and `cl9 send` inside nono, on
  macOS and Linux. The status hook has a known bug there (cl9-unc).
- On Linux a running session is not recognised at all (cl9-5ho); needed for the remote host whatever the profile.
