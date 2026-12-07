"""The ranked-picks header above the pointer lines (`domain/moment_pointer.py`): once above ranked picks at run start and
in-run, never above fixed event pointers; and a placed moment entry keeps its When line first."""
from src.domain.chain_selection import ChainSelection
from src.domain.playbook import PLACED_ENTRIES_HEADER, POINTER_LINE, WORKER_RESULT_RUN_ORIGIN
from tests.unit.infrastructure.test_playbook_pilot import (
    MOMENT_TREE, Ranker, _begin_ranked, _chains, _handler, _result_pilot,
)


def test_the_pointer_line_text():
    assert POINTER_LINE.format(tag="step-reported", path="playbook/moments/step-reported.md") == (
        "Before answering, read the instructions from <step-reported> and apply them where their When line fits this "
        "situation. If the instructions are not yet in the context, read them from "
        "playbook/moments/step-reported.md.")


async def test_a_placed_moment_entry_starts_with_its_when_line():
    pilot = _result_pilot()
    trace = await _begin_ranked(pilot)
    path = _chains()[0].moment.path
    placement = await pilot.place(_handler(MOMENT_TREE), [path], trace)
    header, body = placement.text.split("\n\n", 1)    # the placed note: its header, a blank line, then the entry
    assert header == PLACED_ENTRIES_HEADER
    tag = _chains()[0].moment.tag
    first, second = body.split("\n")[:2]       # the view wraps the file in `<tag>…</tag>`; the When line opens inside it
    assert (first, second.startswith("When:")) == (f"<{tag}>", True)
    assert body.endswith(f"</{tag}>")


async def test_the_selector_path_keeps_the_old_pointer_line_and_the_ranked_pilot_uses_the_when_line():
    from src.domain.playbook import SELECTOR_POINTER_LINE
    from tests.unit.infrastructure.test_playbook_pilot import _begin, _pilot
    selector_pilot = _pilot()
    trace = await _begin(selector_pilot, origin=WORKER_RESULT_RUN_ORIGIN, owner=False)
    block = selector_pilot.event_pointer_block(trace)
    first = block.split("\n")[0]
    assert first.startswith("Before answering, read and additionally apply the instructions from <")
    assert SELECTOR_POINTER_LINE.format(tag="x", path="y").split("<")[0] == first.split("<")[0]
    ranked = _result_pilot(result=Ranker(ChainSelection()))
    ranked_trace = await _begin_ranked(ranked, origin=WORKER_RESULT_RUN_ORIGIN, owner=False)
    assert "where their When line fits" in ranked.event_pointer_block(ranked_trace)


def test_the_guidance_field_sentence_says_bear_on_and_no_read_through():
    from src.domain.playbook import GUIDANCE_FIELD_SENTENCE
    assert "that bear on reading this result" in GUIDANCE_FIELD_SENTENCE
    assert "read the result through them" not in GUIDANCE_FIELD_SENTENCE
