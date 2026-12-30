# Design
- `providers/ssh.py`: `ask` captures; `attach` runs in the user's terminal, with `-t` only when stdin and stdout are terminals; `stream` for data. They take the ssh destination and
  port. `$CL9_SSH`, default `ssh`. `ForwardAgent=no`, `ConnectTimeout`, ControlMaster `auto` with ControlPersist and a socket in a folder of cl9's (short path), `BatchMode=yes`
  whenever nobody can answer. The command is quoted once. Exit 255 means not reached.
- The remote command line is `PATH="$HOME/.local/bin:$PATH" cl9 --local …`, which every usual shell understands. No setting for it.
- `location.py`: parse and print a location, nothing else. `ssh://server` without a path is a machine. `/~/` is the home there and is resolved by the other cl9: only absolute paths
  are stored.
- `index.py`: `[[remote]]` entries are a list of their own, `Index.remote`; `Index.projects` stays local, so that cl9d, broadcast and the web UI are not touched.
- The hidden command `cl9 --local _find PATTERN… --json` finds projects by path or pattern and gives uuid, name and path; without a pattern the machine's own registry. The same function
  serves patterns here.
- `import` of a single folder that is no project is an error; among several locations, or with a pattern, it is passed over and counted. A local project is registered as `doctor --fix`
  does it, and refused for the same reasons (a copy, a project that has moved away).
- Answers from another machine are data: known text fields only, control characters removed, paths absolute; anything else is an error of that machine only.
- `cl9 list` asks each machine once, all at the same time, and writes name, location and time back to the entries when they changed. Projects there that are not in the registry
  here are counted in one line: "3 more on server: `cl9 registry import ssh://server`".
- `cl9 list` without entries elsewhere prints exactly what it does today.
- `-p` works for the commands about one project (`command(BOTH, …)`) and `secret unlock/lock`. With others it is refused.
