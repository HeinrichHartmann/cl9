# Design
- **`cl9 --local _watch PATH UUID`** checks the uuid, then works like a `Live` whose only client is its stdout: one JSON object on each line. First `tasks`, `wiki` and `slides`, then the
  same events the browser gets today. On stdin it takes requests with a number (`comments`, `deck`, `file`) and answers with that number. It ends when stdin closes.
- **`Live` becomes an interface with two makers**: the one there is, and one that holds what `_watch` sent. The HTTP handler does not know which it has: files are asked from it too, not
  read from `project.path`.
- One `_watch` for each opened project, over the shared SSH connection; started when a browser first asks, ended some minutes after the last one left. When it breaks off, the last content
  stays with a note, and it is tried again with growing pauses while somebody looks.
- **The selector never waits for a machine.** It shows the last known state at once and asks `_look` in the background, at most every 15 s and only while somebody has the UI open.
- What arrives is data: known types and fields, a limit for a line and for an image, images only with the suffixes allowed today, served with the same content security policy.
- cl9d gets the hub of local projects, `cl9 global ui` the one of the registry.
- The frontend shows the machine and "not reached, last seen …" in the selector, and a line above the content while it is not up to date.
