"""`reminder_project_slug`: the project a reminder created in this turn belongs to (PROJECT_CHANNELS_RFC §5.8). Code,
never NotesAgent's LLM, reads it from the delegate flag and the turn's history id."""
import pytest

from src.domain.agent_note import reminder_project_slug
from src.domain.project import project_session_id

OWN = project_session_id("u1", "demo-project")


@pytest.mark.parametrize("flag", [True, "true", " TRUE ", "True"])
def test_a_true_flag_in_the_users_own_project_turn_gives_the_slug(flag):
    assert reminder_project_slug(flag, OWN, "u1") == "demo-project"


@pytest.mark.parametrize("flag", [False, None, "yes", 1, "false", "", "truee"])
def test_any_other_flag_gives_none(flag):
    assert reminder_project_slug(flag, OWN, "u1") is None


@pytest.mark.parametrize("history_id", ["u1:C1", None, "", project_session_id("u2", "demo-project"), "project:u1:Bad"])
def test_a_true_flag_outside_the_users_own_project_turn_gives_none(history_id):
    assert reminder_project_slug(True, history_id, "u1") is None


def test_an_empty_user_id_gives_none():
    assert reminder_project_slug(True, OWN, "") is None
