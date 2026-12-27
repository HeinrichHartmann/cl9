## MODIFIED Requirements

### Requirement: Fresh start chooses the session id
When the manifest has no `[master] session` and the harness is `claude`, `start` SHALL generate a
uuid, record it as `[master] session`, and launch `claude --session-id <uuid>` with the `args` and `wrap` of the
project's profile. When the launch fails, `start` SHALL restore the manifest. It makes no
other manifest write. Every launch, fresh or resumed, SHALL first delete a leftover `.cl9/master.pid`.

#### Scenario: Launch fails
- **WHEN** a fresh start fails in the screen manager
- **THEN** the manifest is byte-identical to before and the next `start` is again a fresh start

#### Scenario: Yolo from the first start
- **WHEN** a project with profile `claude-yolo` is started fresh, ends, and is started again
- **THEN** both command lines have `--dangerously-skip-permissions`

#### Scenario: Fresh session recorded
- **WHEN** an active project with no `[master] session` is started and the fake Claude starts
- **THEN** the manifest has the generated session, and after the fake's first event `master.pid` names it
