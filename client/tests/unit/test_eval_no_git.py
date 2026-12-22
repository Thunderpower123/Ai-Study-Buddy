"""EVAL_NO_GIT=1 lets the eval run without executing any Git command."""
import subprocess

from eval import common


def test_git_state_does_not_run_git_when_disabled(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("git must not run")

    monkeypatch.setenv("EVAL_NO_GIT", "1")
    monkeypatch.setattr(subprocess, "run", forbidden)
    assert common.git_state() == {"commit": "no-git", "dirty": None}
