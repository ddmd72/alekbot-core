"""The deploy has the lessons of a course read once more (`COACHING_TALK_READ`, docs/07_deployment/README.md): `--set-env-vars`
replaces every variable, so a value the deploy does not name is gone with the next one."""
from pathlib import Path

import yaml

_STEPS = yaml.safe_load((Path(__file__).resolve().parents[2] / "cloudbuild-dev.yaml").read_text())["steps"]


def test_the_main_service_is_deployed_with_lessons_read():
    main = next(s for s in _STEPS if s.get("id") == "deploy-main")
    (variables,) = [a for a in main["args"] if a.startswith("--set-env-vars=")]
    assert "COACHING_TALK_READ=lessons" in variables.removeprefix("--set-env-vars=").split(",")
