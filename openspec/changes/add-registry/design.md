# Design
- `providers/ssh.py`: `ask` captures; `attach` runs in the user's terminal, with `-t` only when stdin and stdout are terminals; `stream` for data. They take the ssh destination and
  port. `$CL9_SSH`, default `ssh`. `ForwardAgent=no`, `ConnectTimeout`, ControlMaster `auto` with ControlPersist and a socket in a folder of cl9's (short path), `BatchMode=yes`
  whenever nobody can answer. The command is quoted once. Exit 255 means not reached.
- The remote command line is `PATH="$HOME/.local/bin:$PATH" cl9 --local …`, which every usual shell understands. No setting for it.
- `location.py`: parse and print a location, nothing else. `ssh://server` without a path is a machine. `/~/` is the home there and is resolved by the other cl9: only absolute paths
  are stored.
- `index.py`: `[[remote]]` entries are a list of their own, `Index.remote`; `Index.projects` stays local, so that cl9d, broadcast and the web UI are not touched.
- The hidden command `cl9 --local _look [PATTERN…] --json` looks at folders by path or pattern and gives for each path uuid, name, absolute path, the agent's state, and whether the folder
  can be listed, or what is wrong with it; without a pattern, for the projects of the machine's own registry. Only `import ssh://server` asks without a pattern. The same function serves
  this machine.
- The hidden command `cl9 --local _at PATH UUID CMD…` runs a command for the project at PATH if it has that uuid, else exits with a code and a line of its own. It does not use the registry there.
- Last seen: `~/.cl9/state/seen.json`, uuid -> time and name, written atomically by whatever makes contact (`list`, `refresh`, `import`, `-p`, `init`), also for local projects. A broken
  file is an empty one. The index itself is written only when an entry changes.
- `import` of a single folder that is no project is an error; among several locations, or with a pattern, it is passed over and counted. A local project is registered as `doctor --fix`
  does it, and refused for the same reasons (a copy, a project that has moved away).
- Answers from another machine are data: known text fields only, control characters removed, paths absolute; anything else is an error of that machine only.
- `cl9 list` and `registry refresh` ask each machine once, for exactly the locations in the registry here, all at the same time. They never change a location and never mention projects
  that are not in the registry here.
- `cl9 list` without entries elsewhere prints exactly what it does today.
- `-p` works for the commands about one project (`command(BOTH, …)`) and `secrets set/get/list` (first: the commands of the gopass store, since ADR 0029 gone). With others it is refused.
