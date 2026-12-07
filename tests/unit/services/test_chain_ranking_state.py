"""PROJECT STATE in the ranker request, and the per-piece moment-file cap (`services/chain_ranking_service.py`).

Own file: the subject is the state section (another request shape), apart from the run-service file's calibration rows.
"""
import logging
from datetime import date

from src.domain.chain_ranking_texts import ROLE_TEXT, ContourState, project_state, role_text
from src.domain.chain_selection import Cutoff
from src.domain.moment_cut import Contour
from src.domain.moment_playbook import load_moment_playbook
from src.domain.moment_vocabulary import ContourType
from src.domain.ranking import ConversationTurn, Judgement
from src.domain.ranking_texts import render_ranking_input
from src.domain.run_inputs import InputShape, owner_text_input, tool_result_input
from src.services.chain_ranking_service import ChainRankingService
from tests.support.fake_ranker import FakeRanker

SHED = Contour(path=("Garden shed",), type=ContourType.GOAL)
CAR = Contour(path=("Car",), type=ContourType.AREA)
HISTORY = (ConversationTurn("Price the roofing felt for the shed roof.", "The roofing felt for 10 m² is priced."),)
FILES = {
    "moments/step-reported_for_goal.md": "When: a step of the goal is reported\n\nStep text.",
    "moments/new-work.md": "When: new work comes up\n\nNew work text.",
}
OWNER = owner_text_input("The roofing felt is ordered, 10 m².")
HIGH = Judgement((0.0, 0.0, 0.0, 1.0))
STATE_TEXT = "## Plan\n- Roofing felt ordered, 10 m².\n- Door to hang next."
STATES = {SHED.path: ContourState(STATE_TEXT, date(2026, 12, 3))}
STATE_SENTENCE = (" `PROJECT STATE` holds each part's state as of the last fold; `CONVERSATION HISTORY` carries what "
                  "came after it, so where they differ the conversation is newer.")


def _service(ranker, cutoff=Cutoff(2, 0.5, 5)):
    return ChainRankingService(ranker, load_moment_playbook(FILES), cutoff, None)


async def _start(service, contours=(SHED,), **kw):
    return await service.rank_run_start(
        user_id="user-12345678", account_id="acc", contours=contours, purposes={}, history=HISTORY,
        pieces=[OWNER], **kw)


async def test_the_state_section_follows_the_tree_with_the_role_sentence_and_its_length_is_logged(caplog):
    ranker = FakeRanker()
    caplog.set_level(logging.INFO)
    await _start(_service(ranker), states=STATES)
    request = ranker.calls[0][2]
    assert [s.title for s in request.context] == ["ROLE", "PROJECT TREE", "PROJECT STATE"]
    assert request.context[0].text == role_text(InputShape.OWNER_TEXT, open_turn=False, alongside=False,
                                                with_state=True)
    assert request.context[0].text.endswith(STATE_SENTENCE)
    assert request.context[2].text == f"State of `Garden shed` as of the last fold (2026-12-03):\n{STATE_TEXT}"
    rendered = render_ranking_input(request)
    assert rendered.index("PROJECT TREE\n") < rendered.index("PROJECT STATE\n") < rendered.index("ITEMS\n")
    assert f"state_chars={len(request.context[2].text)}" in caplog.text


async def test_without_a_state_there_is_no_section_and_no_role_sentence():
    for states in (None, {}, {SHED.path: ContourState("  \n", date(2026, 12, 3))}):
        ranker = FakeRanker()
        await _start(_service(ranker), states=states)
        request = ranker.calls[0][2]
        assert [s.title for s in request.context] == ["ROLE", "PROJECT TREE"]
        assert request.context[0].text == ROLE_TEXT


def test_blocks_of_two_contours_are_separated_by_a_blank_line():
    both = {SHED.path: ContourState(STATE_TEXT, date(2026, 12, 3)), CAR.path: ContourState("Insurance renews 2027-04-01.\n",
                                                                                           date(2026, 12, 3))}
    assert project_state((SHED, CAR), both) == (
        f"State of `Garden shed` as of the last fold (2026-12-03):\n{STATE_TEXT}\n\n"
        "State of `Car` as of the last fold (2026-12-03):\nInsurance renews 2027-04-01.")


async def test_the_in_run_request_carries_the_state_too():
    ranker = FakeRanker()
    await _service(ranker).rank_in_run(
        user_id="user-12345678", account_id="acc", contours=(SHED,), purposes={}, history=HISTORY,
        piece=tool_result_input("file-read", "The felt is 10 m²."), open_turn="", alongside=(),
        exclude=frozenset(), states=STATES)
    request = ranker.calls[0][2]
    assert request.context[-1].title == "PROJECT STATE"
    assert request.context[0].text.endswith(STATE_SENTENCE)


async def test_the_per_piece_cap_counts_moment_files_not_chains():
    ranker = FakeRanker({("moments", f"c{n}:{tag}"): HIGH for n in (0, 1)
                         for tag in ("new-work", "step-reported_for_goal")})
    selection = await _start(_service(ranker, Cutoff(2, 0.5, 1)), contours=(SHED, Contour(("Garage",), ContourType.GOAL)))
    assert len({c.moment.path for c in selection.chains}) == 1 and len(selection.chains) == 2


def test_a_state_without_a_fold_day_has_a_dateless_header():
    assert project_state((SHED,), {SHED.path: ContourState(STATE_TEXT)}) == (
        f"State of `Garden shed` as of the last fold:\n{STATE_TEXT}")


KEPT_SENTENCE = (" `PROJECT STATE` holds each part's state as of the last fold; `CONVERSATION HISTORY` opens with the "
                 "last turns that fold read, then carries what came after it, so where they differ the conversation "
                 "is newer.")


def test_the_state_sentence_has_one_text_per_value_of_kept_turns():
    plain = role_text(InputShape.OWNER_TEXT, open_turn=False, alongside=False, with_state=True)
    kept = role_text(InputShape.OWNER_TEXT, open_turn=False, alongside=False, with_state=True, kept_lead=True)
    assert plain.endswith(STATE_SENTENCE) and kept.endswith(KEPT_SENTENCE)
    assert plain[:-len(STATE_SENTENCE)] == kept[:-len(KEPT_SENTENCE)]
    assert role_text(InputShape.OWNER_TEXT, open_turn=False, alongside=False, kept_lead=True) == ROLE_TEXT


def test_the_state_is_named_among_the_sections_the_input_is_read_in_only_when_present():
    for shape in (InputShape.OWNER_TEXT, InputShape.CHECKPOINT):
        without = role_text(shape, open_turn=False, alongside=False)
        with_state = role_text(shape, open_turn=False, alongside=False, with_state=True)
        assert "`PROJECT TREE`" in without and "PROJECT STATE" not in without
        assert "`PROJECT TREE`, and `PROJECT STATE`" in with_state or "`PROJECT TREE` and `PROJECT STATE`" in with_state


async def test_the_kept_flag_reaches_the_request_role():
    ranker = FakeRanker()
    await _start(_service(ranker), states=STATES, kept_lead=True)
    assert ranker.calls[0][2].context[0].text.endswith(KEPT_SENTENCE)
