"""The deployed service reads the lessons of a course once more with no variable set (`COACHING_TALK_READ`,
docs/07_deployment/README.md): `--set-env-vars` replaces every variable, so what holds on Cloud Run holds by the default."""
import pytest

from src.infrastructure.project_flags import lessons_read_enabled, talk_read_enabled
from tests.support.prod_env import env_var_templates


@pytest.mark.parametrize("service, value, reads, lessons", [
    ("toy-service", None, True, True), ("toy-service", "", True, True), ("toy-service", "assessments", True, False),
    ("toy-service", "off", False, False), ("toy-service", "toy", True, False),
    (None, None, True, False), (None, "lessons", True, True), (None, "off", False, False)])
def test_what_is_read_by_where_the_process_runs_and_what_is_set(monkeypatch, service, value, reads, lessons):
    for name, given in (("K_SERVICE", service), ("COACHING_TALK_READ", value)):
        monkeypatch.delenv(name, raising=False)
        if given is not None:
            monkeypatch.setenv(name, given)
    assert (talk_read_enabled(), lessons_read_enabled()) == (reads, lessons)


def test_the_deploy_names_no_other_value():
    """A value in the deploy would go before the default."""
    assert env_var_templates().get("COACHING_TALK_READ", "lessons") == "lessons"
