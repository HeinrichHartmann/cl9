"""Other machines for the tests of SSH: a home folder each, behind the fake ssh (bin/fake-ssh)."""

import json
import shutil
import tomllib


class Machine:
    """Another machine, reached as `name`: its home, with cl9's state and a cl9 in ~/.local/bin."""

    def __init__(self, sandbox, name):
        self.sandbox, self.name = sandbox, name
        self.home = sandbox.root / "machines" / name
        self.cl9_home = self.home / ".cl9"
        self.cl9_home.mkdir(parents=True)
        sandbox.ssh.mkdir(exist_ok=True)
        self.up()
        self.install()
        self.env = {"CL9_HOME": str(self.cl9_home)}  # for what a test does there itself

    def up(self):
        (self.sandbox.ssh / self.name).write_text(str(self.home))

    def down(self):
        (self.sandbox.ssh / self.name).unlink()

    def install(self):
        cl9 = self.home / ".local/bin/cl9"
        cl9.parent.mkdir(parents=True, exist_ok=True)
        cl9.symlink_to(self.sandbox.env["CL9_BIN"])

    def has_tmux(self):
        """This machine's tmux, there too: sshd's short PATH has it where it is in /usr/bin, not from Homebrew or Nix."""
        (self.home / ".local/bin/tmux").symlink_to(shutil.which("tmux"))

    def bare(self):
        """No cl9 there."""
        (self.home / ".local/bin/cl9").unlink()

    def mode(self, mode, text=""):
        (self.sandbox.ssh / f"{self.name}.{mode}").write_text(text)

    def project(self, name, **kw):
        return self.sandbox.project(name, env=self.env, **kw)

    def cl9(self, *args, **kw):
        return self.sandbox.cl9(*args, env={**self.env, **kw.pop("env", {})}, **kw)


def uuid(project):
    return tomllib.loads((project / "cl9.toml").read_text())["metadata"]["uuid"]


def calls(sandbox):
    f = sandbox.ssh / "calls"
    return [json.loads(ln) for ln in f.read_text().splitlines()] if f.exists() else []


def forget_calls(sandbox):
    (sandbox.ssh / "calls").unlink(missing_ok=True)
