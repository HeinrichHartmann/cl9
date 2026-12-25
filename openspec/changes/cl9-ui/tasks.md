## 1. Server and frontend
- [x] 1.1 Views over tasks, wiki and slides; live updates (from the prototype)
- [x] 1.2 `cl9 global ui`: selector follows the index and shows master state (cl9-bc6)
- [x] 1.3 A failed `bd` call is retried
- [x] 1.4 Links only for safe schemes
- [x] 1.6 Review fixes: watch the task database by content and drop `bd show`; no script from project
  content (stashed tags, images only, CSP); refetch after a reconnect; one bad file stays local; an
  opened project follows its index entry; dead connections time out; list indents
- [x] 1.5 Remove unused wiki functions and route

## 2. Build
- [x] 2.1 `make ui-check` and the CI step
- [x] 2.2 The wheel contains the built frontend

## 3. Finish
- [ ] 3.1 Review; must-fix findings fixed and re-verified
- [ ] 3.2 Merge, install, restart the owner's server from the installed cl9
