"""The correction's sentences stay true under every fault and when corrections stack (decisions/project_fold_cached_retry.md):
it answers the LATEST reply; it promises nothing of the files beyond what the fold request shows; a fault that replays
the fold text says it is what code took out of full_response; a reply with no fold text is told where code looked,
with no data block; the closing points at this note's problems and reads nothing of the earlier replies."""
import pytest

from src.domain.project_fold_request import FoldAnswerFault, render_fold_correction
from tests.unit.agents.core.turn_key_world import KEY

WRAPPER = "<external_content "
REPLAYED = "what code took out of your latest reply's full_response"


def _text(fault: FoldAnswerFault, problems=("heading_missing: Next step",)) -> str:
    return render_fold_correction(fault, list(problems), KEY, "n0nce0001")


@pytest.mark.parametrize("fault", list(FoldAnswerFault))
def test_every_fault_answers_the_latest_reply_and_promises_only_what_the_request_shows(fault):
    body = _text(fault)
    assert "This note answers your latest reply to the fold request above." in body
    assert "the files, the log and the turns the fold request shows, and the checks ran against them" in body
    assert "exactly as they were" not in body
    assert "nothing elsewhere in a reply counts as the fold" in body
    assert "Code reads only this new reply, nothing of the earlier ones" in body


@pytest.mark.parametrize("fault, replays", [(FoldAnswerFault.UNREADABLE, True), (FoldAnswerFault.CHECKS, True),
                                            (FoldAnswerFault.TOOL_CALL, False), (FoldAnswerFault.EMPTY, False)])
def test_only_a_fault_that_replays_the_fold_text_says_what_it_is(fault, replays):
    assert (REPLAYED in _text(fault)) is replays


@pytest.mark.parametrize("fault", [FoldAnswerFault.UNREADABLE, FoldAnswerFault.CHECKS])
def test_a_correctable_fold_is_corrected_where_this_notes_data_block_points(fault):
    assert "corrected where a problem in this note's data block points" in _text(fault)


def test_no_fold_text_names_full_response_and_carries_no_data_block():
    body = _text(FoldAnswerFault.EMPTY, problems=("no fold text in full_response",))
    assert "Code found no fold text in your latest reply" in body and "full_response" in body
    assert WRAPPER not in body and "empty" not in body
