## 1. Manifest
- [x] 1.1 `editor`, `wrap` in `Manifest` (parse, defaults, `to_toml`, type checks in `problems`); unit tests
- [x] 1.2 `Manifest.launch_argv(root)` via `env.project_argv`; editor command under the same rule; unit tests for the three scenarios
- [x] 1.3 `cl9 init --editor`; `cl9 info --json` includes `screen`

## 2. Docs
- [x] 2.1 design.md §10 and skill: `[screen]` fields; spaces.toml retired

## 3. e2e
- [x] 3.1 playground project with `.envrc` and `wrap`: `cl9 info --json` shows the launch argv
- [x] 3.2 `make test`, `make e2e`, `openspec validate add-screen-config --strict`

## 4. Owner portfolio (needs the owner's go)
- [x] 4.1 throwaway import script in `.cl9/local/` editing the `[screen]` TOML text: dry run listing per project the editor/wrap it would write
- [x] 4.2 with go: apply, check `cl9 broadcast info`, archive spaces.toml
