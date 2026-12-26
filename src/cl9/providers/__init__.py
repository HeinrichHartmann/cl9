"""The implementations of the parts in `cl9.parts` (ADR 0016): one class for each way to do it, chosen in `cl9/project.py`.

- Only a provider knows its tool: its command line, its files, its errors. `cl9.env` says how to call each tool.
- Only providers start processes, all through `process.py`.
- A provider reaches the other parts only through `self.project`: an agent asks `project.screen` to run it and knows neither
  Herdr nor tmux. It knows no command, not `doctor` and not the UI.
- Callers never learn which provider they have. If one has to ask, a verb is missing in `cl9/parts.py`.

`tests/unit/test_architecture.py` checks these rules.
"""
