#!/usr/bin/env bash
# Run a command in a copy of this working tree in the VM: tests/vm/run.sh make e2e-sudo
# The VM is kept for the next run; `make vm-clean` deletes it. Its user may use sudo without a password, as on a cloud host.
set -euo pipefail
cd "$(dirname "$0")/../.."
VM=cl9-test
in_vm() { limactl shell --workdir / "$VM" bash -lc "$1"; }

if ! limactl list --quiet | grep -qx "$VM"; then
  limactl create --tty=false --name "$VM" tests/vm/debian.yaml
fi
[ "$(limactl list --format '{{.Status}}' "$VM")" = Running ] || limactl start --tty=false "$VM"
in_vm 'command -v uv make tmux git setfacl >/dev/null || {
  sudo apt-get update -q && sudo apt-get install -yq acl curl git make tmux
  curl -LsSf https://astral.sh/uv/install.sh | sh
  git config --global user.name vm && git config --global user.email vm@example.invalid && git config --global init.defaultBranch main; }'
in_vm 'mkdir -p ~/cl9 && find ~/cl9 -mindepth 1 -maxdepth 1 ! -name .venv -exec rm -rf {} +'
git ls-files -co --exclude-standard -z | COPYFILE_DISABLE=1 tar --null --no-xattrs -T - -cf - | in_vm 'tar -xf - -C ~/cl9'
in_vm "cd ~/cl9 && uv sync -q && $(printf '%q ' "$@")"
