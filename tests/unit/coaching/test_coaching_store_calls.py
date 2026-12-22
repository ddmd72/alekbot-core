"""The store's call shapes (`src/domain/coaching/store_calls.py`, COACHING_PLATFORM_RFC §5.2.4, §5.2.7, §5.4.1): what
`apply` sees, the claim's moves, a sitting's allowed changes and a record's stored names."""
from dataclasses import replace
from datetime import timedelta

import pytest

from src.domain.coaching.names import ClaimState, SittingStatus
from src.domain.coaching.projection import DocName, ProjectionDoc
from src.domain.coaching.records import Amendment
from src.domain.coaching.store_calls import CommitReads, ProjectionRead, allowed_claim_move, sitting_change_problem, \
    stored_data
from src.domain.coaching.anchors import Anchors
from tests.support.coaching_store_kit import at, closed, plan, sitting

from .kit import DAY


def test_apply_reads_only_what_the_commit_named_and_allocates_per_attempt():
    reads = CommitReads({DocName("phase"): ProjectionDoc(DocName("phase"))}, {"value": 4})
    assert reads.doc(DocName("phase")).values == ()
    with pytest.raises(ValueError, match="did not name"):
        reads.doc(DocName("frame"))
    assert (reads.allocate("value"), reads.allocate("value")) == (4, 5) and reads.counters == {"value": 6}
    with pytest.raises(ValueError, match="counter"):
        reads.allocate("goal")


@pytest.mark.parametrize("expected, state, allowed", [
    (ClaimState.CLAIMED, ClaimState.STARTED, True), (ClaimState.CLAIMED, ClaimState.RELEASED, True),
    (ClaimState.STARTED, ClaimState.SENT, True), (ClaimState.STARTED, ClaimState.CLAIMED, True),
    (ClaimState.STARTED, ClaimState.RELEASED, False), (ClaimState.SENT, ClaimState.CLAIMED, False),
    (ClaimState.RELEASED, ClaimState.CLAIMED, False), (ClaimState.CLAIMED, ClaimState.SENT, False),
])
def test_the_day_claim_moves_forward_only(expected, state, allowed):
    assert allowed_claim_move(expected, state) is allowed


def test_a_sitting_opens_open_closes_once_and_then_only_gains_amendments():
    opened = sitting(1)
    shut = closed(opened)
    note = Amendment(DAY + timedelta(days=1), at(DAY, 90), "coach_turn", {"drills": 4}, why="forgot one")
    assert sitting_change_problem(None, opened) is None
    assert "opened open" in sitting_change_problem(None, shut)
    assert sitting_change_problem(opened, shut) is None
    assert "sets outcome" in sitting_change_problem(opened, replace(shut, outcome=None))
    assert "keeps what it was opened with" in sitting_change_problem(opened, replace(opened, seq=2))
    assert "keeps its key" in sitting_change_problem(opened, sitting(2))
    assert "fed, not amended" in sitting_change_problem(opened, replace(opened, amendments=(note,)))
    assert "never reopens" in sitting_change_problem(shut, replace(shut, status=SittingStatus.OPEN))
    assert "keeps its close" in sitting_change_problem(shut, replace(shut, closed_at=at(DAY, 99), amendments=(note,)))
    assert "added amendment" in sitting_change_problem(shut, shut)
    amended = replace(shut, amendments=(note,))
    assert sitting_change_problem(shut, amended) is None
    assert "added amendment" in sitting_change_problem(amended, replace(shut, amendments=(replace(note, why="x"),)))


def test_a_record_is_given_under_its_stored_names_and_the_projection_names_its_anchors():
    data = stored_data(plan("plan-1"))
    assert data["for"] == "programme" and "for_" not in data and data["envelope"]["on"] == DAY
    assert data["outline"] == [{"drill": "one-leg stand"}, {"drill": "heel walk"}]
    read = ProjectionRead(docs={DocName("toy:skill_label", "k"): ProjectionDoc(DocName("toy:skill_label", "k"))},
                          exits={"plan": Anchors()})
    assert set(read.anchors()) == {"toy:skill_label/k", "plan"}
