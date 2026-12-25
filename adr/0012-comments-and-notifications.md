# ADR 0012: Comments are messages with a file anchor; notifications are a file

**Date**: 2026-12-24
**Status**: Accepted; not built, 2026-12-24
**Related**: ADR 0005 §5 (messages), 0006 (status hook), 0011 (`cl9 ui`)

## Context
In `cl9 ui` the owner wants to leave feedback in context: long-press on what they are looking at,
type or dictate a note, and have the master agent act on it. Agent Canvas (docs/004) built
anchored comment threads with their own store and CLI. cl9 already has the transport: `cl9 send`
delivers into the master session with guards, `.cl9/msgs/` records sent text and replies, and
`cl9 msg reply` closes the loop.

## Decision

### 1. A comment is a message with an anchor header
- No new primitive. The UI writes an ordinary message, `.cl9/msgs/<id>.sent`, whose header carries
  the context:
  ```yaml
  from: user
  anchor:
    file: wiki/doctor.md        # path relative to the project root
    line: 42                    # 1-based
    offset: 7                   # optional, column in that line
    around: |                   # 2-3 surrounding lines, each cut to ~200 chars
      ...
  ```
- The anchor is just a file and a position. cl9 does not know tasks, wiki pages or slides here;
  the UI maps what was pressed to a file and line. Wiki pages and slide decks use file + line.
  Tasks are not files: a task comment's anchor is `task: <bead-id>` instead of `file`/`line`. `around` lets the agent find the spot when the file has changed and
  shows the UI the original context when the anchor is stale. cl9 never re-attaches by guessing.

### 2. Delivery: the agent sees a short XML envelope
- Pasted into the master session through the existing `cl9 send` path:
  `<cl9-comment id="…" file="wiki/doctor.md" line="42">note</cl9-comment>` plus
  "act on it, then reply with `cl9 msg reply <id>`". The surrounding lines go in the envelope.
- If the master is working or blocked (status hook, ADR 0006), the message waits as queued and the
  UI server delivers it when the master turns idle. No running master: the UI says so.

### 3. The agent always replies, and the reply carries state
- After acting (edit a file, add a task, or nothing), the agent runs `cl9 msg reply <id>` with a
  short "what I did". The existing `status: done|partial|declined` header is the thread state the
  UI understands: `done` and `declined` close the comment, `partial` keeps it open.
- The user can reply again (a new message with `re: <id>`) or resolve it from the UI
  (`resolved: true` written into the reply file). A thread is the chain of messages and replies.
- Mutations by the UI are only these message files; all content changes go through the agent.

### 4. Notifications are an append-only file
- `cl9 notify "text"` appends one line (JSON: time, text, optional msg id) to
  `.cl9/notifications.jsonl`. `cl9 msg reply` also appends one.
- The UI server watches the file, pushes new lines to connected clients, and truncates the file
  once delivered. Phone push comes later, from the same file.

### 5. No MCP, no transcript
Files plus `cl9 msg reply` and `cl9 notify` are the whole interface. The Claude transcript is not
shown; the content change and the reply are the answer.

## Consequences
- One primitive for agent mail, broadcast collect and UI comments.
- Comments only reach projects whose master runs under a screen adapter.
- The UI server binds all interfaces without auth; writes are guarded by a same-origin check.
