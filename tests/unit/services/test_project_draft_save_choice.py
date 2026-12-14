"""`ProjectDraftSaveChoice` (decision project_owner_texts_by_draft.md): a press of the Save button is the pasted
`$project save` — the owner's press saves and the message loses its button; a member's press does nothing and shows
nothing; a refusal for good removes the button, one that may pass later keeps it. In the world of
`tests/support/project_text_world.py`, with the real localization."""
from datetime import datetime, timezone

import pytest

from src.domain.interactive_binding import InteractiveBinding
from src.domain.interactive_choice import InteractiveChoice
from src.domain.messaging import MessageRef
from src.domain.project_draft import DraftOrigin
from src.domain.project_draft_receipt import PROJECT_DRAFT_SAVE_KIND
from src.domain.project_owner_text import OwnerTextTarget
from src.locales import en
from src.services.project_draft_save_choice import ProjectDraftSaveChoice
from tests.support.project_text_world import RULES, SLUG, U, World


class Language:
    async def resolve_ui_language(self, user_id):
        return "en"


class Localization:
    def get_ui_string(self, lang, message):
        return en.UI_STRINGS[message.value]


def _choice(code: str) -> InteractiveChoice:
    return InteractiveChoice(
        binding=InteractiveBinding(kind=PROJECT_DRAFT_SAVE_KIND, id=SLUG), option_id=code, platform="slack",
        platform_user_id="U0OWNER", message_ref=MessageRef(platform="slack", channel_id="C0PROJ1", message_id="1.2"),
        at=datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc))


@pytest.fixture
async def world(kit_db):
    w = World(kit_db)
    await w.create()
    w.choice = ProjectDraftSaveChoice(w.saves, w.store, Language(), Localization())
    return w


async def _draft(world) -> str:
    return (await world.texts.draft(U, SLUG, OwnerTextTarget.RULES, "Answer in short lines.", "You asked.",
                                    origin=DraftOrigin.MODEL)).code


async def test_the_owners_press_saves_and_removes_the_button(world):
    assert world.choice.kind == PROJECT_DRAFT_SAVE_KIND
    code = await _draft(world)
    outcome = await world.choice.handle(_choice(code), U, "a1")
    assert world.live(RULES) == "Answer in short lines."
    assert not outcome.keep_options and outcome.chosen_option_id is None
    assert outcome.note == "Saved: the rules (rules.md) of project `garden-plan` is in force from your next message."
    assert outcome.message.prompt == f"`$project save {code}`"
    assert [o.label for o in outcome.message.options] == ["Save"]


async def test_a_members_press_saves_nothing_and_shows_nothing(world):
    code = await _draft(world)
    assert await world.choice.handle(_choice(code), "u2", "a2") is None
    assert world.live(RULES) is None


async def test_a_second_press_finds_no_draft_and_removes_the_button(world):
    code = await _draft(world)
    await world.choice.handle(_choice(code), U, "a1")
    outcome = await world.choice.handle(_choice(code), U, "a1")
    assert not outcome.keep_options and outcome.note == en.UI_STRINGS["project_draft_not_found"]


async def test_a_stale_draft_removes_the_button_and_names_the_project(world):
    code = await _draft(world)
    world.ws.seed(U, RULES, "Written meanwhile.")
    outcome = await world.choice.handle(_choice(code), U, "a1")
    assert not outcome.keep_options and "garden-plan" in outcome.note and "changed after" in outcome.note
    assert world.live(RULES) == "Written meanwhile."


async def test_an_unexpected_error_keeps_the_button_and_says_try_again(world):
    code = await _draft(world)

    async def broken_read(*args, **kwargs):
        raise RuntimeError("workspace down")

    world.ws.read = broken_read
    outcome = await world.choice.handle(_choice(code), U, "a1")
    assert outcome.keep_options and outcome.note == en.UI_STRINGS["project_draft_unavailable"]


def _choice_for(code: str, binding_id: str, clicker: str) -> InteractiveChoice:
    choice = _choice(code)
    return InteractiveChoice(
        binding=InteractiveBinding(kind=PROJECT_DRAFT_SAVE_KIND, id=binding_id), option_id=code,
        platform=choice.platform, platform_user_id=clicker, message_ref=choice.message_ref, at=choice.at)


async def test_a_binding_carrying_the_owner_ignores_another_clicker_even_with_the_same_project(world):
    code = await _draft(world)
    assert await world.choice.handle(_choice_for(code, f"U0OWNER:{SLUG}", "U0OTHER"), U, "a1") is None
    assert world.live(RULES) is None


async def test_a_binding_carrying_the_owner_saves_for_the_owner_and_keeps_the_owner_in_the_message(world):
    code = await _draft(world)
    outcome = await world.choice.handle(_choice_for(code, f"U0OWNER:{SLUG}", "U0OWNER"), U, "a1")
    assert world.live(RULES) == "Answer in short lines."
    assert outcome.message.binding.id == f"U0OWNER:{SLUG}"


async def test_a_binding_without_the_owner_falls_back_to_the_project_check(world):
    code = await _draft(world)
    outcome = await world.choice.handle(_choice_for(code, SLUG, "U0ANY"), U, "a1")
    assert outcome is not None and world.live(RULES) == "Answer in short lines."
