"""`make deploy-guard` (run by `make deploy` before anything is uploaded): the build ships the working tree, so a dirty
tree or a HEAD that is not origin/main is refused, and ALLOW_DIRTY_DEPLOY=1 overrides it with a loud warning.

Each case runs the real recipe in a throwaway git repository with a local bare repository as `origin`."""
import shutil
import subprocess
from pathlib import Path

import pytest

_MAKEFILE = Path(__file__).resolve().parents[2] / "Makefile"


def _git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    (tmp_path / "gitconfig").write_text("[user]\n\tname = Alex Doe\n\temail = alex@example.com\n")
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    work = tmp_path / "work"
    work.mkdir()
    _git(work, "init", "-q", "-b", "main")
    (work / "notes.md").write_text("Dry garden shed\n")
    shutil.copy(_MAKEFILE, work / "Makefile")
    _git(work, "add", ".")
    _git(work, "commit", "-q", "-m", "seed")
    _git(work, "remote", "add", "origin", str(origin))
    _git(work, "push", "-q", "origin", "main")
    return work


def _guard(work, *extra):
    return subprocess.run(["make", "-C", str(work), "deploy-guard", *extra], capture_output=True, text=True)


def test_a_clean_tree_on_origin_main_passes(repo):
    done = _guard(repo)
    assert done.returncode == 0, done.stdout + done.stderr


def test_an_untracked_file_is_refused(repo):
    (repo / "scratch.txt").write_text("Herb bed\n")
    done = _guard(repo)
    assert done.returncode != 0
    assert "deploy refused" in done.stdout and "ALLOW_DIRTY_DEPLOY=1" in done.stdout


def test_a_modified_tracked_file_is_refused(repo):
    (repo / "notes.md").write_text("changed\n")
    assert _guard(repo).returncode != 0


def test_a_head_ahead_of_origin_main_is_refused(repo):
    (repo / "notes.md").write_text("one more commit\n")
    _git(repo, "commit", "-q", "-am", "local only")
    done = _guard(repo)
    assert done.returncode != 0
    assert "HEAD is not origin/main" in done.stdout


def test_the_override_passes_a_dirty_tree_with_a_warning(repo):
    (repo / "scratch.txt").write_text("Herb bed\n")
    done = _guard(repo, "ALLOW_DIRTY_DEPLOY=1")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "ALLOW_DIRTY_DEPLOY=1" in done.stdout and "not reviewed" in done.stdout


def test_the_override_set_in_env_is_refused(repo):
    (repo / ".env").write_text("ALLOW_DIRTY_DEPLOY=1\n")
    done = _guard(repo)
    assert done.returncode != 0
    assert "set in a file" in done.stdout and "not reviewed" not in done.stdout


def test_make_deploy_runs_the_guard_before_the_env_backup_and_the_submit():
    done = subprocess.run(["make", "-C", str(_MAKEFILE.parent), "-n", "SERVICE_URL_DEV=https://svc.invalid",
                           "INDEXER_URL_DEV=https://idx.invalid", "DRIVE_TRANSCRIBE_ENABLED_DEV=off", "deploy"],
                          capture_output=True, text=True)
    out = done.stdout
    assert out.index("deploy-guard") < out.index("env-backup") < out.index("gcloud builds submit")
