"""The tracked pre-commit hook's phone check (`scripts/git-hooks/pre-commit`), run for real in a throwaway repo.

The number that must be refused is assembled at run time so no phone-shaped literal sits in this file.
"""
import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.slow  # each case runs the whole hook in a fresh git repo

HOOKS = Path(__file__).resolve().parents[3] / "scripts" / "git-hooks"
# Real-looking: "+" then a country code and nine more digits; built from parts so this file holds no literal.
_REAL_LOOKING = "+" + "33" + "6" + "12" + "34" + "56" + "78"


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=False)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    if shutil.which("git") is None or shutil.which("bash") is None:
        pytest.skip("git and bash are needed to run the hook")
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "user.email", "dev@example.com")
    _git(tmp_path, "config", "user.name", "Dev")
    (tmp_path / "seed.txt").write_text("seed\n")
    _git(tmp_path, "add", "seed.txt")
    _git(tmp_path, "-c", "core.hooksPath=/dev/null", "commit", "-q", "-m", "chore: seed")
    shutil.copytree(HOOKS, tmp_path / "hooks")
    return tmp_path


def _run_hook_on(repo: Path, content: str) -> subprocess.CompletedProcess:
    (repo / "ledger.txt").write_text(content)
    _git(repo, "add", "ledger.txt")
    return subprocess.run(["bash", str(repo / "hooks" / "pre-commit")], cwd=repo, capture_output=True, text=True,
                          check=False)


def test_an_added_line_starting_with_digits_is_not_a_phone_number(repo: Path):
    result = _run_hook_on(repo, "12345678 mutant survived in parse_card\n")
    assert "phone number" not in result.stdout + result.stderr
    assert result.returncode == 0


def test_a_real_looking_number_in_an_added_line_is_refused(repo: Path):
    result = _run_hook_on(repo, f"call {_REAL_LOOKING} tomorrow\n")
    assert "Possible real phone number" in result.stdout + result.stderr
    assert result.returncode != 0


def test_an_added_line_that_starts_with_the_number_is_refused(repo: Path):
    result = _run_hook_on(repo, f"{_REAL_LOOKING}\n")
    assert "Possible real phone number" in result.stdout + result.stderr
    assert result.returncode != 0


def test_a_reserved_fictional_number_passes(repo: Path):
    result = _run_hook_on(repo, "call +14155550123 or +447700900123\n")
    assert "phone number" not in result.stdout + result.stderr
    assert result.returncode == 0
