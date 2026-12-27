## Why
The master's first start is always a plain `claude`, so a dedicated host cannot bring its agents up without approval
prompts, and a sandbox cannot be declared (ADR 0020). On Linux a running master is not recognised at all (cl9-5ho).

## What Changes
- Harness profiles (`harness`, `args`, `wrap`), defined by cl9, the host or the project; every project names one.
- `cl9 init --profile`, default `claude`. **BREAKING**: `--harness` and `--resume-args` are gone.
- Fresh start and resume are built from the profile; `resume` is no longer written.
- The hook command begins with `exec`, so that its parent is Claude on Linux too.

## Capabilities
### New Capabilities
- `harness-profiles`: what a profile is, where it is defined, how a project gets one
### Modified Capabilities
- `start`: the fresh start uses the profile
- `screen-config`: the launch command line is built from the profile
- `session-status`: format of the hook command

## Impact
`profiles.py` (new), `manifest.py`, `providers/claude.py`, `providers/opencode.py`, `cli.py`, `global_doctor.py`.
Existing manifests keep working unchanged; `doctor --fix` rewrites the hook entries.
