## 1. Hook
- [x] 1.1 `src/cl9/hooks/status.sh` (event map, sed extraction, write-on-change, atomic); package data
- [x] 1.2 unit tests: each event, unknown event, unchanged state writes nothing

## 2. Install
- [x] 2.1 step: install script, merge `settings.local.json` (keep other entries; refuse malformed); used by `init` and `doctor --fix`
- [x] 2.2 doctor check: script differs / missing, entries missing

## 3. info
- [x] 3.1 read the master's status file; `info` text and `--json` `master`

## 4. e2e and docs
- [x] 4.1 e2e: `init --session S`, fake Claude `--resume S` runs a prompt, `cl9 info --json` shows idle; blocked/released with `FAKE_CLAUDE_BLOCK=1`; settings kept; moved project re-registered once
- [x] 4.2 ADR 0006 implementation status (cleanup of ended status files: not built), design.md, skill text; `make test`; `openspec validate add-status-hook --strict`
