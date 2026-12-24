"""What the chat handler stores of how the owner's words came (`ProjectTurnDraft.spoken`): what Smart said, and "typed" only
when the stored text is those words and nothing beside them. The world of `test_conversation_handler_project_mode.py`."""
import pytest

from src.domain.project_turn_keys import TURN_SPOKEN_METADATA_KEY
from tests.unit.handlers.test_conversation_handler_project_mode import Channel, World, turn_context


async def _stored(said, **context):
    world = World()
    await world.bind()
    if said is not None:
        world.response.metadata[TURN_SPOKEN_METADATA_KEY] = said
    given = turn_context("plan the week")
    for name, value in context.items():
        setattr(given, name, value)
    await world.handler.handle_message(given, Channel())
    [turn] = await world.turns()
    return turn


@pytest.mark.parametrize("said, stored", [(False, False), (True, True), (None, None), ("no", None), (0, None)])
async def test_the_turn_keeps_what_smart_said_of_it_and_nothing_else(said, stored):
    turn = await _stored(said)
    assert turn.text == "plan the week" and turn.spoken is stored


async def test_words_with_something_beside_them_are_not_kept_as_typed():
    """A geo note is code's text, and a file's text is somebody else's: neither was typed."""
    turn = await _stored(False, geo_mark_note="The owner's mark: a toy harbour.")
    assert "toy harbour" in turn.text and turn.spoken is None
    assert (await _stored(True, geo_mark_note="The owner's mark: a toy harbour.")).spoken is True
