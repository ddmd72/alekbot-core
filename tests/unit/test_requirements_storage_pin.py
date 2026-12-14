"""google-cloud-storage is pinned (AGENT_WORKSPACE_RFC §5.3, §13): the workspace adapter relies on
if_generation_match / versions= / generation= semantics of the installed 3.9.0. The pin is declared in requirements.in
and the lock the image installs (requirements.txt) holds that version."""
from tests.unit.requirements_lock import ROOT, locked


def test_pinned():
    lines = [line.split("#", 1)[0].strip() for line in (ROOT / "requirements.in").read_text().splitlines()]
    assert "google-cloud-storage==3.9.0" in lines
    assert "google-cloud-storage" not in lines
    assert locked("requirements.txt")["google-cloud-storage"] == "3.9.0"
