"""The ranked-picks header above the pointer lines (`domain/moment_pointer.py`): once above ranked picks at run start and
in-run, never above fixed event pointers; and a placed moment entry keeps its When line first."""
from src.domain.chain_selection import ChainSelection
from src.domain.moment_pointer import RANKED_PICKS_HEADER
from src.domain.playbook import PLACED_ENTRIES_HEADER, POINTER_LINE, WORKER_RESULT_RUN_ORIGIN, render_pointer_block
from tests.unit.infrastructure.test_playbook_pilot import (
    MOMENT_TREE, OWNER_MESSAGE, Ranker, _begin_ranked, _chains, _delegate_call, _delegate_result, _handler,
    _result_pilot,
)


async def test_the_header_stands_once_above_the_ranked_picks_at_run_start():
    ranker = Ranker()
    pilot = _result_pilot(ranker)
    trace = await _begin_ranked(pilot)
    await pilot.select(trace, OWNER_MESSAGE, account_id="acc-1")
    block = trace.note_block
    assert block.count(RANKED_PICKS_HEADER) == 1
    assert block.index(RANKED_PICKS_HEADER) < block.index("Before answering, read the instructions from <")


async def test_the_header_stands_once_in_run_above_the_ranked_picks_and_after_the_fixed_one():
    pilot = _result_pilot(result=Ranker())
    trace = await _begin_ranked(pilot)
    guidance, _ = await pilot.result_guidance(trace, _handler(MOMENT_TREE), _delegate_call(), _delegate_result())
    fixed = render_pointer_block([pilot.playbook.get(p) for p in trace.guidance[0][1][:1]]).split("\n")[0]
    assert guidance.count(RANKED_PICKS_HEADER) == 1
    assert guidance.index(fixed) < guidance.index(RANKED_PICKS_HEADER)


async def test_fixed_pointers_alone_carry_no_header():
    pilot = _result_pilot(result=Ranker(ChainSelection()))
    trace = await _begin_ranked(pilot)
    guidance, _ = await pilot.result_guidance(trace, _handler(MOMENT_TREE), _delegate_call(), _delegate_result())
    assert guidance and RANKED_PICKS_HEADER not in guidance and "ranking model" not in guidance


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
