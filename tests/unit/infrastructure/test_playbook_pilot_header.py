"""The pointer lines' texts (`domain/playbook.py`): the selector pilot's pointer line in the term "behaviour hint", the
guidance field sentence. The ranked pilot points nothing: its cards ride the behaviour hints block
(`domain/moment_pointer.py`, tested in `test_playbook_pilot.py`)."""
from src.domain.playbook import POINTER_LINE, WORKER_RESULT_RUN_ORIGIN


def test_the_pointer_line_text():
    assert POINTER_LINE.format(tag="step-reported", path="playbook/moments/step-reported.md") == (
        "Before answering, read the instructions from <step-reported> and apply them where their When line fits this "
        "situation. If the instructions are not yet in the context, read them from "
        "playbook/moments/step-reported.md.")


async def test_the_selector_path_keeps_its_pointer_line_in_the_term_behaviour_hint():
    from src.domain.playbook import SELECTOR_POINTER_LINE
    from tests.unit.infrastructure.test_playbook_pilot import _begin, _pilot
    selector_pilot = _pilot()
    trace = await _begin(selector_pilot, origin=WORKER_RESULT_RUN_ORIGIN, owner=False)
    block = selector_pilot.event_pointer_block(trace)
    first = block.split("\n")[0]
    assert first.startswith("Before answering, read and additionally apply the behaviour hint <")
    assert SELECTOR_POINTER_LINE.format(tag="x", path="y").split("<")[0] == first.split("<")[0]


def test_the_guidance_field_sentence_says_bear_on_and_no_read_through():
    from src.domain.playbook import GUIDANCE_FIELD_SENTENCE
    assert "that bear on reading this result" in GUIDANCE_FIELD_SENTENCE
    assert "read the result through them" not in GUIDANCE_FIELD_SENTENCE
