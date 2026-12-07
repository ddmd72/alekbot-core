"""The behaviour hints block the main model receives (`domain/moment_pointer.py`, RFC D13): its texts pinned here once,
as a contract with a model."""
import pytest

from src.domain.moment_cut import Contour, cut
from src.domain.moment_playbook import load_moment_playbook
from src.domain.moment_pointer import (
    IN_RUN_EVENTS_NOTE, IN_RUN_NOTE, RUN_START_EVENTS_NOTE, RUN_START_NOTE, card_text, card_when, full_hint,
    hints_block, ranked_short_hints, relevance_labels, run_start_note, short_hint,
)
from src.domain.moment_vocabulary import ContourType
from src.domain.playbook import WORKER_RESULT_RUN_ORIGIN
from src.domain.run_inputs import InputShape

HOUSEHOLD = Contour(path=("Household",), type=ContourType.AREA, mode="area-standard")
SHED = Contour(path=("Household", "Garden shed"), type=ContourType.GOAL, mode="goal-dispatcher")
PLAYBOOK = load_moment_playbook({
    "moments/goal/step-reported_not-for_area.md": "When: a step of the goal was reported\n\nMark the step done.",
    "moments/item-entered.md": "When: an item was entered\n\nFile the item.",
})
ROOFING = load_moment_playbook({
    "moments/felt-ordered.md": "When: the roofing felt for the shed was ordered\n\nCheck the delivery date.",
    "moments/goal/step-reported_not-for_area.md": "When: a step of the goal was reported\n\nMark the step done.",
    "moments/item-entered.md": "When: an item was entered\n\nFile the item.",
})
_STEP = "playbook/moments/goal/step-reported_not-for_area.md"


def _shed_chains():
    return cut(ROOFING, "moments", (SHED,), "web-search")


def test_relevance_is_the_cards_rank_in_ranking_order_of_how_many_cards_the_call_kept():
    felt, step, item = _shed_chains()
    assert relevance_labels([step, felt, item]) == ["1 of 3", "2 of 3", "3 of 3"]
    assert relevance_labels([item]) == ["1 of 1"]                       # M is per call
    assert relevance_labels(()) == []


def test_chains_of_one_card_on_two_contours_share_its_relevance():
    chains = cut(PLAYBOOK, "moments", (HOUSEHOLD, SHED), "web-search")              # item, step, item
    assert relevance_labels(chains) == ["1 of 2", "2 of 2", "1 of 2"]


def test_the_notes():
    assert RUN_START_NOTE == "Picked for {what} above, sorted by relevance. Weigh the top ones first."
    assert RUN_START_EVENTS_NOTE == "Picked for {what} above."
    assert IN_RUN_NOTE == "Matched to this tool result, sorted by relevance. Weigh the top ones first."
    assert IN_RUN_EVENTS_NOTE == "Matched to this tool result."


@pytest.mark.parametrize("shapes,origin,what", [
    ([InputShape.OWNER_TEXT], "chat", "the message"),
    ([InputShape.OWNER_TEXT, InputShape.RELAYED_WORDS, InputShape.SENDER_NOTE], "chat",
     "the message and the inbox items"),
    ([InputShape.CHECKPOINT], "background:reminder", "the reminder"),
    ([InputShape.DRAFT_PRESS], "background:draft", "the pressed button"),
    ([InputShape.DRAFT_PRESS_REFUSED], "background:draft", "the pressed button"),
    ([InputShape.DRAFT_COMMAND], "background:draft", "the command"),
    ([InputShape.DRAFT_COMMAND_REFUSED], "background:draft", "the command"),
    ([InputShape.EMAIL_BATCH], "background:email", "the emails"),
    ([], WORKER_RESULT_RUN_ORIGIN, "the worker's result"),
    ([], "background:notice", "the event"),
])
def test_the_run_start_note_names_the_input_the_block_follows(shapes, origin, what):
    assert run_start_note(shapes, origin, ranked=True) == RUN_START_NOTE.format(what=what)
    assert run_start_note(shapes, origin, ranked=False) == RUN_START_EVENTS_NOTE.format(what=what)


def test_a_card_shows_its_when_line_and_body_without_its_title():
    titled = "When: the felt arrived\n\n# The felt arrives\n\nCheck the felt.\n\nThen the roof.\n"
    assert card_text(titled) == "When: the felt arrived\n\nCheck the felt.\n\nThen the roof."
    plain = "When: the felt arrived\n\nCheck the felt.\n"
    assert card_text(plain) == "When: the felt arrived\n\nCheck the felt."
    assert card_text("When: x\n\nA line with # inside.\n") == "When: x\n\nA line with # inside."
    assert card_when(titled) == "the felt arrived"


def test_a_full_hint_and_a_short_hint():
    text = "When: the felt arrived\n\n# The felt arrives\n\nCheck the felt.\n"
    assert full_hint("playbook/moments/felt-arrived.md", text, "1 of 2") == (
        '<hint file="playbook/moments/felt-arrived.md" relevance="1 of 2">\n'
        "When: the felt arrived\n\nCheck the felt.\n</hint>")
    assert full_hint("playbook/events/worker-result.md", "When: a result came\n\nRead it.\n") == (
        '<hint file="playbook/events/worker-result.md">\nWhen: a result came\n\nRead it.\n</hint>')
    assert short_hint("playbook/moments/felt-arrived.md", "the felt arrived", "2 of 2") == (
        '<hint file="playbook/moments/felt-arrived.md" relevance="2 of 2">When: the felt arrived</hint>')


def test_attribute_values_are_escaped():
    assert short_hint('playbook/moments/a"b<c>&d.md', "x", '1 "of" 2') == (
        '<hint file="playbook/moments/a&quot;b&lt;c&gt;&amp;d.md" relevance="1 &quot;of&quot; 2">When: x</hint>')
    assert hints_block('the "shed" & <roof>', ["h"]).split("\n")[0] == (
        '<behaviour_hints note="the &quot;shed&quot; &amp; &lt;roof&gt;">')


def test_the_block_wraps_its_hints_and_no_hint_gives_nothing():
    assert hints_block("Matched.", ["<hint a>", "<hint b>"]) == (
        '<behaviour_hints note="Matched.">\n<hint a>\n<hint b>\n</behaviour_hints>')
    assert hints_block("Matched.", []) == ""


def test_in_run_short_hints_one_per_card_with_relevance():
    chains = cut(PLAYBOOK, "moments", (HOUSEHOLD, SHED), "web-search")              # item, step, item
    assert ranked_short_hints(chains) == (
        short_hint("playbook/moments/item-entered.md", "an item was entered", "1 of 2"),
        short_hint(_STEP, "a step of the goal was reported", "2 of 2"))


def test_an_in_run_hint_reads_the_when_line_never_the_rank_line():
    ranked = load_moment_playbook({"moments/felt-arrived.md": "When: the felt arrived\nRank: the roofing felt for the "
                                   "garden shed was delivered, short or damaged\n\nCheck the felt.\n"})
    (hint,) = ranked_short_hints(cut(ranked, "moments", (SHED,), "web-search"))
    assert hint == short_hint("playbook/moments/felt-arrived.md", "the felt arrived", "1 of 1")
    assert "Rank" not in hint and "damaged" not in hint
