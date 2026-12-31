import subprocess

from cl9.manifest import worktree


def git(*args, cwd):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def test_a_worktree_of_a_bare_repository(tmp_path):
    git("init", "-q", "--bare", "r.git", cwd=tmp_path)
    seed = tmp_path / "seed"
    git("init", "-q", str(seed), cwd=tmp_path)
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "x", cwd=seed)
    git("push", "-q", str(tmp_path / "r.git"), "HEAD:main", cwd=seed)
    git("worktree", "add", "-q", "--detach", str(tmp_path / "w"), "main", cwd=tmp_path / "r.git")
    assert worktree(tmp_path / "w")


def test_a_worktree_with_a_relative_gitdir(tmp_path):
    main = tmp_path / "main"
    git("init", "-q", str(main), cwd=tmp_path)
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "x", cwd=main)
    git("worktree", "add", "-q", "--detach", str(main / "wt"), cwd=main)
    (main / "wt/.git").write_text("gitdir: ../.git/worktrees/wt\n")
    assert worktree(main / "wt")


def test_a_submodule_and_a_plain_folder_are_not(tmp_path):
    sub = tmp_path / "sub"
    (tmp_path / "main/.git/modules/sub").mkdir(parents=True)
    sub.mkdir()
    (sub / ".git").write_text("gitdir: ../main/.git/modules/sub\n")
    assert not worktree(sub)
    assert not worktree(tmp_path)
