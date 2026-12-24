"""How the owner's words of a turn came, a voice note or the keyboard, is said by Smart for the stored turn in a project whose
type writes to its records at the fold (`TURN_SPOKEN_METADATA_KEY`), and for no other. The world of
`test_smart_hints_in_talk.py`."""
import pytest

from src.domain.coaching_hooks import ProjectRunHooks, joined_run_hooks
from src.domain.project_inbox import OWNER_TEXT_KEY
from src.domain.project_turn_keys import SPOKEN_TURN_KEY, TURN_SPOKEN_METADATA_KEY
from tests.unit.agents.core.test_smart_hints_in_talk import GOAL, LEARNING, _World


class _Writing(_World):
    """`_World` whose learning type writes at the fold; `said` is what the chat handler puts into the context."""

    said: dict = {}

    async def route_message(self, message, process=None):
        message.context.update(self.said)
        smart = self.process.smart

        def with_writes(llm):
            agent = smart(llm)
            agent._project_run_hooks = joined_run_hooks(
                agent._project_run_hooks, ProjectRunHooks(writes_at_fold=frozenset({LEARNING})))
            return agent
        self.process.smart = with_writes
        try:
            return await super().route_message(message, process)
        finally:
            del self.process.smart


@pytest.mark.parametrize("template, said, stored", [
    (LEARNING, {OWNER_TEXT_KEY: "words"}, False),
    (LEARNING, {OWNER_TEXT_KEY: "words", SPOKEN_TURN_KEY: True}, True),
    (LEARNING, {OWNER_TEXT_KEY: " "}, None), (LEARNING, {}, None),            # a turn with no words of the owner's
    (GOAL, {OWNER_TEXT_KEY: "words"}, None), (GOAL, {OWNER_TEXT_KEY: "words", SPOKEN_TURN_KEY: True}, None)])
async def test_only_a_type_that_writes_at_the_fold_is_told_how_the_words_came(template, said, stored):
    world = await _Writing().create(template)
    world.said = said
    await world.owner_turn("words")
    assert world.last.metadata.get(TURN_SPOKEN_METADATA_KEY) is stored
