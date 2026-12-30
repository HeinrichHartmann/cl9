# Design
- `providers/ssh.py`: `ask(remote, args, input=None, timeout=…)` captures; `attach(remote, args)` runs in the user's terminal and returns the exit code, with `-t` only when stdin
  and stdout are terminals; `stream(remote, args, stdin, stdout)` for data. `$CL9_SSH`, default `ssh`. Options: `ForwardAgent=no`, `ConnectTimeout`, ControlMaster `auto` with
  ControlPersist and a socket in a folder of cl9's (short path), `BatchMode=yes` whenever nobody can answer. The command is quoted once, with `shlex.join`.
- The remote command is `<cl9> --local …`. Exit 255 means not reached.
- `remotes.py`: `remotes.toml`, and the last answers in `~/.cl9/state/remotes.json` with their time. A broken cache is an empty one.
- Which project: the local index and the cache together, by the rules of ADR 0026. Only if none fits are the remotes asked. The whole uuid is what is sent.
- `list --json` from a remote is data: a list of objects with known text fields; control characters are removed; anything else is an error of that remote only.
- `cl9 list` without remotes prints exactly what it does today.
- `-p` works for the commands about one project (`command(BOTH, …)`), `ui`, `secret unlock/lock`. With others it is refused.
