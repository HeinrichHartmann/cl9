## ADDED Requirements

### Requirement: Leaving a task through the gate
`cl9-gate task PROJECT TITLE` SHALL do what `cl9 task create TITLE --to PROJECT` does for the calling project, with the description from
`-d` or stdin (`-f -`). It SHALL NOT publish: there is no `--public`, and no file is read.

#### Scenario: From the sandbox
- **WHEN** an agent in nono runs `cl9-gate task two "Fix it"`
- **THEN** the task is in two, names the calling project, and its id is printed
