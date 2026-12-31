"""The architecture of ADR 0016, checked on the source (AST), not on behaviour.

    commands, doctor, ui  ->  Project  ->  parts (interfaces)  <-  providers (one tool each)

Layout: `cl9/project.py` (Project), `cl9/parts.py` (interfaces), `cl9/providers/` (implementations).
The rules are about who may know what. Fix the code, not the rule; a rule changes only together with the ADR.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

SRC = Path(__file__).parents[2] / "src" / "cl9"

# interface -> (what it has besides COMMON, its providers). Exact: a method more is a decision, made here and in the ADR.
PARTS = {
    "Storage": ({"changes", "check"}, {"GitHub", "Git", "Fs"}),
    "Isolation": ({"argv", "inside", "pending", "moves", "bound", "leave", "apply", "trusts_env"}, {"NoIsolation", "UnknownIsolation", "UnixUser", "Nono"}),
    "Environment": ({"vars", "argv", "supply", "run", "has", "ready"}, {"Direnv", "Mise"}),
    "Secrets": ({"names", "argv", "get", "set"}, {"Envdir", "NoSecrets"}),
    "Wiki": ({"list", "get"}, {"WikiFolder"}),
    "Tasks": ({"list", "get", "comments", "create", "check_take", "take"}, {"GitHubIssues", "Beads", "Todoist", "Linear", "NoTasks"}),
    "Presentations": ({"list", "get"}, {"SlidesFolder"}),
    "Snapshot": ({"create", "list", "tag_exported", "untag_exported", "restore", "drop"}, {"Restic", "NoSnapshot"}),
    "Screen": ({"run", "send", "close", "terminals"}, {"Herdr", "Tmux", "NoScreen"}),
    "Agent": ({"status", "start", "stop", "outdated", "here", "memory", "place", "command"}, {"ClaudeCode", "OpenCode", "UnknownAgent"}),
}
COMMON = {"diff", "fix", "help"}  # every provider has these three
OPTIONAL = {"needs", "tools", "home", "credentials", "export"}  # with a default in Part: most parts have nothing to say to them
PROVIDERS = {p for _, ps in PARTS.values() for p in ps}
PROVIDER_VALUES = {"beads", "todoist", "linear", "github", "git", "herdr", "tmux", "claude", "opencode", "unix-user", "nono", "direnv", "mise", "envdir", "restic"}  # as written in the spec
PROVIDER_FIELDS = {"tasks_provider", "storage", "screen_manager", "harness", "isolation", "environment", "secrets", "snapshot", "provider", "manager"}
TOOLS = {"bd", "gh", "td", "linear", "hc", "launchctl", "ssh", "restic", "tmux_server", "tmux_conf", "claude_cmd", "nono", "mise"}  # cl9.env: how to call each tool


PROCESS = "providers/process.py"  # the one file that starts processes; providers go through it


# ---- reading the source -------------------------------------------------------------------------

def name_of(p: Path) -> str:
    return p.relative_to(SRC).as_posix()


def sources() -> dict[str, ast.Module]:
    """Everything but migrations: they work on raw files of old standards and share no code (ADR 0004)."""
    return {name_of(p): ast.parse(p.read_text()) for p in sorted(SRC.rglob("*.py")) if "migrations" not in p.parts}


def is_provider(name: str) -> bool:
    return name.startswith("providers/")


def classes(tree: ast.Module) -> dict[str, ast.ClassDef]:
    return {n.name: n for n in tree.body if isinstance(n, ast.ClassDef)}


def names(nodes: list[ast.expr]) -> set[str]:
    """The last part of each name: `Part`, `parts.Part` -> Part."""
    return {n.attr if isinstance(n, ast.Attribute) else n.id for n in nodes if isinstance(n, (ast.Attribute, ast.Name))}


def methods(c: ast.ClassDef) -> set[str]:
    return {n.name for n in c.body if isinstance(n, ast.FunctionDef)}


def public(c: ast.ClassDef) -> set[str]:
    return {m for m in methods(c) if not m.startswith("_")}


def abstract(c: ast.ClassDef) -> set[str]:
    return {n.name for n in c.body if isinstance(n, ast.FunctionDef) and "abstractmethod" in names(n.decorator_list)}


def imports(file: str, tree: ast.Module) -> set[str]:
    """cl9 modules a file imports, anywhere in it, as paths below cl9: `providers.beads`, `doctor`, `parts`."""
    here = file.removesuffix(".py").split("/")[:-1]
    out = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            out |= {a.name.removeprefix("cl9.") for a in n.names if a.name.startswith("cl9.")}
        elif isinstance(n, ast.ImportFrom):
            if n.level:
                base = [*here[:len(here) - n.level + 1], *(n.module or "").split(".")]
            elif (n.module or "").split(".")[0] == "cl9":
                base = (n.module or "").split(".")[1:]
            else:
                continue
            mod = ".".join(x for x in base if x)
            out |= {f"{mod}.{a.name}".strip(".") for a in n.names} | ({mod} if mod else set())
    return out


def provider_choices(tree: ast.Module) -> list[int]:
    """Lines that decide by provider: comparing or matching with a provider's name, or asking for its class."""
    lines = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Compare):
            sides = [n.left, *n.comparators]
            flat = [x for s in sides for x in (s.elts if isinstance(s, (ast.Tuple, ast.List, ast.Set)) else [s])]
            values = {c.value for c in flat if isinstance(c, ast.Constant) and isinstance(c.value, str)}
            fields = {a.attr for s in sides for a in ast.walk(s) if isinstance(a, ast.Attribute)}
            if values & PROVIDER_VALUES or (values & {"none"} and fields & PROVIDER_FIELDS):
                lines.append(n.lineno)
        elif isinstance(n, ast.MatchValue) and isinstance(n.value, ast.Constant) and n.value.value in PROVIDER_VALUES:
            lines.append(n.value.lineno)
        elif isinstance(n, ast.Call) and names([n.func]) & {"isinstance", "issubclass"}:
            asked = {x for a in n.args[1:] for e in ast.walk(a) if isinstance(e, ast.expr) for x in names([e])}
            if asked & PROVIDERS:
                lines.append(n.lineno)
    return sorted(lines)


def tool_uses(tree: ast.Module) -> list[int]:
    """Lines that take a tool's command line from cl9.env."""
    out = [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Attribute) and n.attr in TOOLS
           and isinstance(n.value, ast.Name) and n.value.id == "env"]
    out += [n.lineno for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and (n.module or "").split(".")[-1] == "env"
            and {a.name for a in n.names} & TOOLS]
    return sorted(out)


def process_starts(tree: ast.Module) -> list[int]:
    """Lines that can start a process: any use of `subprocess`, and the functions of `os` that do."""
    out = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Import) and any(a.name.split(".")[0] in ("subprocess", "pty") for a in n.names) or isinstance(n, ast.ImportFrom) and not n.level and (n.module or "").split(".")[0] in ("subprocess", "pty") or isinstance(n, ast.Attribute) and names([n.value]) & {"os", "asyncio"} \
                and n.attr.startswith(("exec", "spawn", "posix_spawn", "popen", "system", "fork", "create_subprocess")):
            out.append(n.lineno)
    return sorted(out)


def side_by_side(tree: ast.Module) -> list[str]:
    """Functions that take a project's folder and its manifest as two arguments."""
    out = []
    for n in ast.walk(tree):
        if isinstance(n, ast.FunctionDef):
            kinds = [{x.id for x in ast.walk(a.annotation) if isinstance(x, ast.Name)} if a.annotation else set()
                     for a in [*n.args.posonlyargs, *n.args.args, *n.args.kwonlyargs]]
            if any("Path" in k for k in kinds) and any(k & {"Manifest", "Spec"} for k in kinds):
                out.append(f"{n.name}:{n.lineno}")
    return out


def tree_of(file: str) -> ast.Module:
    p = SRC / file
    assert p.is_file(), f"cl9/{file} does not exist"
    return ast.parse(p.read_text())


def provider_files() -> dict[str, ast.Module]:
    out = {f: t for f, t in sources().items() if is_provider(f)}
    assert out, "cl9/providers/ does not exist"
    return out


def report(found: dict[str, list]) -> str:
    return "\n".join(f"  cl9/{f}: {', '.join(map(str, where))}" for f, where in found.items() if where)


# ---- Project and the interfaces -----------------------------------------------------------------

def test_project_holds_the_spec_and_every_part():
    project = classes(tree_of("project.py")).get("Project")
    assert project, "no class Project"
    declared = {n.target.id for n in project.body if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name)} | methods(project)
    declared |= {n.attr for n in ast.walk(project) if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store)}
    assert {"path", "spec"} | {p.lower() for p in PARTS} <= declared
    assert {"diff", "fix"} <= methods(project)


def test_project_delegates_to_the_parts():
    project = classes(tree_of("project.py"))["Project"]
    for verb in ("diff", "fix"):
        body = next(n for n in project.body if isinstance(n, ast.FunctionDef) and n.name == verb)
        called = {n.func.attr for n in ast.walk(body) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
        assert verb in called, f"Project.{verb} does not ask the parts for their {verb}"


def test_every_part_has_diff_fix_and_help():
    part = classes(tree_of("parts.py")).get("Part")
    assert part and public(part) - OPTIONAL == COMMON == abstract(part)


def test_a_difference_is_only_words():
    """`diff` tells, `fix` does: no prepared mutation is carried from one to the other."""
    found = classes(tree_of("parts.py"))
    assert "Difference" in found
    kinds = {ast.unparse(n.annotation) for n in found["Difference"].body if isinstance(n, ast.AnnAssign)}
    assert kinds == {"str"}, f"a Difference holds {sorted(kinds)}"
    left = {f: [n.lineno for n in ast.walk(t) if isinstance(n, ast.ClassDef) and n.name in ("Action", "Step", "Plan", "Finding")]
            for f, t in sources().items()}
    assert not report(left), f"still plans:\n{report(left)}"


def writes_in_diff(trees: dict[str, ast.Module]) -> dict[str, list[str]]:
    """What a provider's `diff` reaches in providers/ through `self`, `super()` and plain functions, and what of it writes.
    Commands are only text here: that those only read is tested in tests/e2e/test_mutations.py."""
    known: dict[str, list[ast.AST]] = {}
    for t in trees.values():
        for n in ast.walk(t):
            if isinstance(n, ast.FunctionDef):
                known.setdefault(n.name, []).append(n)

    def used(f: ast.AST) -> set[str]:
        out = set()
        for n in ast.walk(f):
            if isinstance(n, ast.Name):
                out.add(n.id)
            elif isinstance(n, ast.Attribute) and ast.unparse(n.value) in ("self", "super()"):
                out.add(n.attr)
        return out

    def writes(f: ast.AST) -> list[int]:
        found = []
        for n in ast.walk(f):
            if isinstance(n, ast.Call):
                name = n.func.attr if isinstance(n.func, ast.Attribute) else n.func.id if isinstance(n.func, ast.Name) else ""
                mode = [a.value for a in [*n.args, *(k.value for k in n.keywords if k.arg == "mode")] if isinstance(a, ast.Constant)]
                if name in WRITES or name == "open" and any(isinstance(m, str) and set(m) <= set("rwaxbt+") and set(m) & set("wax+") for m in mode):
                    found.append(n.lineno)
        return found

    out: dict[str, list[str]] = {}
    for file, t in trees.items():
        for c in classes(t).values():
            todo, seen = [n for n in c.body if isinstance(n, ast.FunctionDef) and n.name == "diff"], []
            while todo:
                f = todo.pop()
                if f not in seen:
                    seen.append(f)
                    todo += [g for name in used(f) - {"diff"} for g in known.get(name, [])]
            if lines := sorted({f"{f.name}:{ln}" for f in seen for ln in writes(f)}):
                out[f"{file} {c.name}"] = lines
    return out


WRITES = {"write_text", "write_bytes", "mkdir", "makedirs", "touch", "unlink", "rmdir", "rmtree", "rename", "symlink_to", "chmod",
          "copytree", "copyfile", "copy2", "move", "save", "fix"}


def test_diff_changes_nothing():
    left = writes_in_diff(provider_files())
    assert not left, "diff writes, function:line\n" + "\n".join(f"  {k}: {', '.join(v)}" for k, v in left.items())


@pytest.mark.parametrize(("code", "writes"), [
    ("class P:\n def diff(self): (self.project.path / 'x').write_text('')", True),
    ("class P:\n def diff(self): return self._look()\n def _look(self): make()\ndef make(): p.mkdir()", True),
    ("class P:\n def diff(self): self.fix()\n def fix(self): pass", True),
    ("class P:\n def diff(self): self.project.save()", True),
    ("class P:\n def diff(self): open(p, 'w')", True),
    ("class P:\n def diff(self): return open(p).read().replace('a', 'b')\n def fix(self): p.mkdir()", False),
])
def test_writes_in_diff_are_seen(code, writes):
    assert bool(writes_in_diff({"p.py": ast.parse(code)})) is writes


@pytest.mark.parametrize("part", PARTS)
def test_each_part_is_an_interface(part):
    found = classes(tree_of("parts.py"))
    assert part in found and "Part" in names(found[part].bases)
    assert public(found[part]) - COMMON == PARTS[part][0] == abstract(found[part]) - COMMON


@pytest.mark.parametrize("part", PARTS)
def test_each_part_has_its_providers_and_they_implement_it(part):
    found = {n: c for t in provider_files().values() for n, c in classes(t).items()}
    verbs, providers = PARTS[part]
    assert providers <= set(found), f"missing: {sorted(providers - set(found))}"

    def all_bases(c: ast.ClassDef) -> set[str]:
        direct = names(c.bases)
        return direct.union(*(all_bases(found[b]) for b in direct if b in found))

    for p in providers:
        bases = all_bases(found[p])
        assert part in bases, f"{p} does not implement {part}"
        has = public(found[p]).union(*(public(found[b]) for b in bases if b in found))
        assert has >= COMMON | verbs, f"{p} lacks {sorted((COMMON | verbs) - has)}"
        assert has <= COMMON | OPTIONAL | verbs, f"{p} offers more than {part}: {sorted(has - COMMON - OPTIONAL - verbs)}; is that private (_name)?"


# ---- who may know what --------------------------------------------------------------------------

def test_nobody_decides_by_provider():
    """The choice is a lookup in project.py (name -> class); after that the object knows what it is."""
    found = {f: provider_choices(t) for f, t in sources().items() if f != "env.py"}  # env: how to call each tool
    assert not report(found), f"decides by provider:\n{report(found)}"


def test_tools_are_called_only_by_their_provider():
    found = {f: tool_uses(t) for f, t in sources().items() if not is_provider(f) and f != "env.py"}
    assert not report(found), f"knows a tool:\n{report(found)}"


def test_processes_start_in_one_place():
    """No exceptions: git is the storage provider's tool, the user's command is run by the environment, and
    `broadcast` calls functions, not cl9. SSH starts there too."""
    found = {f: process_starts(t) for f, t in sources().items() if f != PROCESS}
    assert not report(found), f"starts a process:\n{report(found)}"
    assert process_starts(tree_of(PROCESS))


def test_only_providers_reach_that_place():
    tree_of(PROCESS)
    found = {f: [i for i in imports(f, t) if i.startswith("providers.process")] for f, t in sources().items() if not is_provider(f)}
    assert not report(found), f"starts processes past its provider:\n{report(found)}"


def test_cl9_does_not_call_itself():
    """One exception (ADR 0025 §3): on another machine, in one module, providers/ssh.py."""
    found = {f: [n.lineno for n in ast.walk(t) if (isinstance(n, ast.Attribute) and n.attr in ("cl9_bin", "executable"))
                 or (isinstance(n, ast.FunctionDef) and n.name == "cl9_bin")] for f, t in sources().items() if f != "providers/ssh.py"}
    assert not report(found), f"builds a cl9 command line:\n{report(found)}"


def test_direnv_is_known_only_to_its_provider():
    named = {"project.py", "manifest.py"}  # as a value of the spec
    found = {f: [n.lineno for n in ast.walk(t) if isinstance(n, ast.Constant) and n.value in ({".envrc"} if f in named else {"direnv", ".envrc"})]
             for f, t in sources().items() if not is_provider(f)}
    assert not report(found), f"knows direnv:\n{report(found)}"


# launchd keeps one daemon for all projects, so no Project has it: `cl9 daemon` calls it (ADR 0016 §4, 0018). SSH leads to
# other machines, not to a project: `registry.py` calls it (ADR 0025), and `migrate_location.py`, whose other end may be there.
BESIDE_PROJECT = {"cli.py": {"providers", "providers.launchd"}, "registry.py": {"providers", "providers.ssh"},
                  "migrate_location.py": {"providers", "providers.ssh"}}


def test_providers_are_reached_only_through_project():
    provider_files()
    found = {f: sorted(i for i in imports(f, t) if i.split(".")[0] == "providers" and i not in BESIDE_PROJECT.get(f, set()))
             for f, t in sources().items() if not is_provider(f) and f != "project.py"}
    assert not report(found), f"imports a provider:\n{report(found)}"


def test_providers_know_neither_the_commands_nor_each_other():
    part_of = {}
    files = provider_files()
    for f, t in files.items():
        part_of[f] = {part for part, (_, ps) in PARTS.items() if ps & set(classes(t))}
    found = {}
    for f, t in files.items():
        known = imports(f, t)
        bad = {i for i in known if i.split(".")[0] in ("cli", "doctor", "broadcast", "ui", "lists", "init", "global_doctor")}
        for other in files:
            mod = other.removesuffix(".py").removesuffix("/__init__").replace("/", ".")
            if other != f and mod != "providers" and mod in known and part_of[other] and part_of[other] != part_of[f]:
                bad.add(mod)  # an agent asks project.screen, not Herdr
        found[f] = sorted(bad)
    assert not report(found), f"knows too much:\n{report(found)}"


def fields(c: ast.ClassDef) -> set[str]:
    return {n.target.id for n in c.body if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name)}


@pytest.mark.parametrize(("row", "whole", "only_whole"), [
    ("TaskRow", "Task", {"description"}), ("PageRow", "Page", {"markdown"}), ("PresentationRow", "Presentation", {"slides"})])
def test_a_list_carries_no_content(row, whole, only_whole):
    """`list` returns rows, `get` the whole thing: a row with the content added."""
    found = classes(tree_of("parts.py"))
    assert {row, whole} <= set(found), f"parts.py has no {row} and {whole}"
    assert row in names(found[whole].bases)
    assert not only_whole & fields(found[row]) and only_whole <= fields(found[whole])


def test_the_views_go_through_the_parts():
    """The web UI and the list commands show what `list` and `get` return; they do not look into wiki/, slides/ or a task store."""
    looks = {"glob", "rglob", "iterdir", "walk", "scandir", "stat"}
    found = {f: [n.lineno for n in ast.walk(t) if isinstance(n, ast.Attribute) and n.attr in looks]
             for f, t in sources().items() if f.startswith("ui/") or f == "lists.py"}
    found |= {f"{f} (yaml)": [1] for f, t in sources().items() if not is_provider(f) for n in ast.walk(t)
              if isinstance(n, ast.Import) and any(a.name == "yaml" for a in n.names)}
    assert not report(found), f"goes around the parts:\n{report(found)}"


def test_interfaces_know_no_implementation():
    known = imports("parts.py", tree_of("parts.py"))
    assert not {i for i in known if i.split(".")[0] in ("providers", "cli", "doctor", "broadcast", "ui", "lists")}


def test_a_project_is_one_argument():
    found = {f: side_by_side(t) for f, t in sources().items() if f not in ("project.py", "manifest.py")}
    assert not report(found), f"folder and manifest side by side:\n{report(found)}"


# ---- the checks themselves see what they should -------------------------------------------------

@pytest.mark.parametrize("code", ['x.tasks_provider == "beads"', 'x.storage in ("git", "github")', 'm.storage != "none"', "isinstance(x, Beads)",
                                  "isinstance(x, (int, providers.GitHub))", 'match x:\n case "todoist": pass'])
def test_provider_choices_are_seen(code):
    assert provider_choices(ast.parse(code))


@pytest.mark.parametrize("code", ['x == "none"', 'PROVIDERS = {"beads": Beads}', 'x.status == "open"', "isinstance(x, dict)",
                                  'run(["git", "x"]).returncode == 0'])
def test_harmless_code_is_not(code):
    assert not provider_choices(ast.parse(code))


def test_process_starts_are_seen():
    for code in ("import subprocess", "from subprocess import run", "os.execvp('x', [])", "os.system('x')"):
        assert process_starts(ast.parse(code)), code
    assert not process_starts(ast.parse("import os\nos.environ.get('x')\nos.replace(a, b)"))


def test_imports_are_seen():
    code = "from . import github\nfrom .providers import beads\nfrom cl9.ui import live\nimport cl9.doctor\nimport json"
    assert {"github", "providers.beads", "ui.live", "doctor"} <= imports("cli.py", ast.parse(code))
    assert "parts.Tasks" in imports("providers/beads.py", ast.parse("from ..parts import Tasks"))
    assert side_by_side(ast.parse("def f(root: Path, m: Manifest | None): ...")) and tool_uses(ast.parse("env.bd()"))
