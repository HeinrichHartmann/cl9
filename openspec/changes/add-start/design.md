## Decisions
- **Adapters are CLI wrappers**, built as argv and run with subprocess; unit tests assert the argv,
  e2e runs tmux for real on the harness's private server (`CL9_TMUX`). No fake adapter: tmux on a
  private socket with the fake Claude is cheap and real.
- **Identity in the screen manager**: herdr label `cl9.project=<uuid>` (uuid survives renames and
  moves); tmux session `cl9-<id>` (tmux has no labels; ids are never reused). A project
  re-registered under a new id gets a new session name; an old `cl9-<old>` session is not touched.
- **Pointer, first wins**: children inherit `CL9_MASTER=1`, so the hook writes the pointer only when
  missing and `start` clears it before launching. `start` launches from the manifest only.
- **cl9's tmux calls** use `-L $CL9_TMUX` only; the harness's `-f /dev/null` stays a test concern.
- **Master pointer file instead of editing TOML from sh**: the hook stays POSIX sh; the manifest
  stays cl9-written; `doctor --fix` reconciles (ADR 0008).
- **Placement later**: `hc run` has no space/tab options; restoring into named spaces waits for a
  Herdr API. `[screen] space` and `editor` stay recorded.
- **`CL9_TMUX` default = user's default server**: matches "screen manager = tmux" for the owner;
  tests always set it (the harness forbids the default server).

## Risks
- `hc` output format: `running` uses `hc ls --json --label`; only the presence of a live terminal
  is read, so format drift breaks little.
- Trust prompts: a fresh folder blocks at Claude's trust prompt; `start` reports success and the
  owner answers it (never cl9).
