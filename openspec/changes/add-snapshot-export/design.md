## Decisions
The design is ADR 0030 and ADR 0031 (`docs/adr/`), measured against `docs/principles.md`. This file records only what the ADRs leave to
the build.

- **Order**: standard 6 first, alone, so every later step works on `cl9.toml`. Snapshot next (it is the code path of export), then the node,
  then export and import, then removing `migrate location`.
- **Packing** reuses `tree.py` (walk, snapshot, pack, unpack, the link check); restic stores the packed tree. What only served the move
  protocol (move ids, both ends marked, the switch) goes with `moving.py`.
- **The conversation**: `Agent.memory()` grows into the list of the harness's files for this project (`<id>.jsonl`, `<id>/`, `memory/`,
  `file-history/<id>/`). Claude knows them; OpenCode says it cannot. Import writes them under the encoded name of the new path.
- **The isolation question** is kept in `.cl9/state.json` as `{"isolation": {"agreed": "<provider>", "default": "<node default>"}}`.
- **A plain clone**: `cl9 import DIR` on a folder that has `cl9.toml` and is not registered registers it in place, after the nesting check.
- **Nested projects** are refused everywhere (owner, 2026-12-31).
- **Placing the conversation** is the `Agent`'s `place` (ADR 0031 §4), run as the user the project runs as.
- **The harness's version** is compared only with the recorded one. Nothing cheap says what the latest release is, so `export` warns of none.
