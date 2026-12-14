"""Dockerfile (main image): the services run as a fixed unprivileged user, and Playwright's browser is installed where
that user can read it (outside /root), before the install that writes it."""
import re
from pathlib import Path

_TEXT = (Path(__file__).resolve().parents[2] / "Dockerfile").read_text()
_INSTRUCTIONS = [ln.strip() for ln in re.sub(r"\\\n", " ", _TEXT).splitlines()
                 if ln.strip() and not ln.strip().startswith("#")]


def _index(predicate) -> int:
    return next(i for i, ins in enumerate(_INSTRUCTIONS) if predicate(ins))


def test_the_last_user_is_a_fixed_non_root_uid_set_before_cmd():
    users = [i for i, ins in enumerate(_INSTRUCTIONS) if ins.startswith("USER ")]
    assert users, "the image sets no USER: it runs as root"
    last = _INSTRUCTIONS[users[-1]].split()[1]
    uid = last.split(":")[0]
    assert uid.isdigit() and int(uid) != 0, last
    assert users[-1] < _index(lambda ins: ins.startswith("CMD "))
    assert any(re.search(rf"useradd\b.*--uid {uid}\b", ins) for ins in _INSTRUCTIONS[:users[-1]])


def test_the_browser_path_is_outside_root_and_set_before_the_install():
    env = _index(lambda ins: ins.startswith("ENV ") and "PLAYWRIGHT_BROWSERS_PATH=" in ins)
    path = re.search(r"PLAYWRIGHT_BROWSERS_PATH=(\S+)", _INSTRUCTIONS[env]).group(1)
    assert not path.startswith("/root") and not path.startswith("~"), path
    assert env < _index(lambda ins: "playwright install chromium" in ins)

