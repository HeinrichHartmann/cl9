## Decisions
See ADR 0021. In the code:
- `process.capture` decides by the owner of `cwd`: a folder of a cl9 account means that account. So no provider can forget it.
- `chown` is the last command and changes the top folder last: its owner says that the setup is complete.
- A timeout runs inside sudo (`timeout`), because the operator may not end a process of root's.

## Risks
- Between the check for links and the write an agent could place one. The operator's own files are at risk only through
  names cl9 writes; the inbox work should move these writes to the project's user.
