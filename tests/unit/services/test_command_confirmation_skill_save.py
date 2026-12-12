"""SkillSaveConfirmation: `$skill save CODE` and its confirm button. The skill service is the boundary (its save scripted);
the history goes to the in-memory chat session store, or through the real ProjectSessionTarget (an in-memory binding
port, the real ProjectSessionService on the evaluating Firestore fake) to a project workroom's session. Saved: the name
and version, the skill-saved pair, the button gone; not found and rejected: the button gone; over the cap and an
unexpected error: the button kept."""
from typing import Any

import pytest

from src.adapters.firestore_project_store import FirestoreProjectStore
from src.domain.confirm_command import SKILL_SAVE, ConfirmationResult
from src.domain.exceptions import SkillCapExceeded, SkillDraftNotFound, SkillNameReserved, SkillRejected
from src.domain.project import TurnKind
from src.domain.skill import skill_saved_note
from src.domain.ui_messages import UIMessage
from src.locales import en
from src.services.command_confirmation.skill_save import SkillSaveConfirmation
from src.services.project_session_service import ProjectSessionService
from src.services.project_session_target import ProjectSessionTarget
from tests.support.firestore_eval import EvalDb
from tests.unit.handlers.test_conversation_handler_project_mode import SETTING, SLUG, Bindings, project_binding
from tests.unit.services.memory_fact_fakes import InMemorySessionStore

OWNER, CHANNEL = "u1", "C0PROJ1"      # the project-mode world's owner and workroom
SESSION = f"{OWNER}:{CHANNEL}"


def strings(message: UIMessage) -> str:
    return en.UI_STRINGS[message.value]


class Skills:
    """The skill service's save, scripted: a (name, version) or an exception."""

    def __init__(self, outcome: Any) -> None:
        self.outcome = outcome

    async def save_draft(self, user_id: str, account_id: str, code: str):
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


class World:
    def __init__(self, outcome: Any = ("weekly-report", 2)) -> None:
        self.sessions = InMemorySessionStore()
        self.bindings = Bindings()
        self.projects = ProjectSessionService(FirestoreProjectStore(EvalDb(), "eval_projects"),
                                              draw_key=lambda: "amber-falcon-river")
        self.confirmation = SkillSaveConfirmation(Skills(outcome), lambda: self.sessions,  # type: ignore[arg-type]
                                                  ProjectSessionTarget(self.bindings, self.projects))

    async def bind(self) -> None:
        await self.projects.create_project(OWNER, SLUG, "demo-template", SETTING)
        await self.bindings.save(project_binding())

    async def confirm(self, channel_id=CHANNEL):
        return await self.confirmation.confirm(OWNER, "acc-1", "7f3a", SESSION, strings, channel_id=channel_id)


async def test_it_answers_the_skill_save_family():
    assert World().confirmation.families == (SKILL_SAVE,)


async def test_a_saved_skill_answers_its_version_and_writes_the_pair_to_the_channel_session():
    world = World()

    result = await world.confirm()

    assert result == ConfirmationResult(strings(UIMessage.SKILL_SAVED).format(name="weekly-report", version=2))
    user, model = world.sessions.sessions[SESSION]
    assert (user.role, user.parts[0].text) == ("user", skill_saved_note("weekly-report", 2))
    assert (model.role, model.parts[0].text) == ("model", "Saved skill weekly-report v2.")


async def test_in_the_owners_workroom_the_pair_goes_to_the_project_session_not_the_channel():
    world = World()
    await world.bind()

    await world.confirm()

    session = await world.projects.load_session(OWNER, SLUG)
    [turn] = session.turns
    assert turn.kind is TurnKind.BACKGROUND and turn.answer == "Saved skill weekly-report v2."
    assert turn.text == skill_saved_note("weekly-report", 2)
    assert world.sessions.sessions == {}


async def test_without_a_channel_the_pair_goes_to_the_chat_session():
    world = World()
    await world.bind()

    await world.confirm(channel_id=None)

    assert len(world.sessions.sessions[SESSION]) == 2


async def test_a_failed_history_append_still_answers_saved():
    world = World()

    async def failing(*a, **kw):
        raise RuntimeError("firestore down")
    world.sessions.append_messages_batch = failing  # type: ignore[method-assign]

    result = await world.confirm()

    assert result.text == strings(UIMessage.SKILL_SAVED).format(name="weekly-report", version=2)


async def test_no_such_draft_is_not_found_and_drops_the_button():
    world = World(SkillDraftNotFound("no draft"))

    result = await world.confirm()

    assert result == ConfirmationResult(strings(UIMessage.SKILL_DRAFT_NOT_FOUND).format(code="7f3a"))
    assert world.sessions.sessions == {}


@pytest.mark.parametrize("refusal, keep", [
    (SkillRejected("draft files corrupted"), False),
    (SkillNameReserved("'weekly-report' is a system skill"), False),
    (SkillCapExceeded("at most 20 custom skills"), True),   # the draft stays: once a skill is deleted the code saves
])
async def test_a_refusal_answers_why_and_keeps_the_button_only_when_a_later_press_can_pass(refusal, keep):
    world = World(refusal)

    result = await world.confirm()

    assert result == ConfirmationResult(strings(UIMessage.SKILL_NOT_SAVED).format(reason=str(refusal)),
                                        keep_button=keep)


async def test_an_unexpected_error_is_unavailable_and_keeps_the_button():
    world = World(RuntimeError("firestore down"))

    result = await world.confirm()

    assert result == ConfirmationResult(strings(UIMessage.SKILL_UNAVAILABLE), keep_button=True)
