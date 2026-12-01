"""The project vocabulary (PROJECT_CHANNELS_RFC §4, §5.2): ids, the session's current generation, owner activity, turn
rules and the history a project session sends."""
from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from src.domain.project import (
    PendingFold,
    Project,
    ProjectExecutionSetting,
    ProjectSession,
    ProjectSessionState,
    ProjectTurn,
    ProjectTurnDraft,
    SessionCut,
    TurnKind,
    is_valid_slug,
    parse_project_session_id,
    project_record_id,
    project_session_id,
    turns_to_history,
)
from src.domain.user import PerformanceTier

T0 = datetime(2026, 11, 2, 9, 0, tzinfo=timezone.utc)
SETTING = ProjectExecutionSetting(provider="claude", tier=PerformanceTier.PERFORMANCE, thinking_effort="medium")


def _project(**over) -> Project:
    fields = dict(user_id="u1", slug="demo-project", template="demo-template", created_at=T0, execution=SETTING,
                  provenance_key="amber-falcon-river")
    fields.update(over)
    return Project(**fields)


def test_every_field_of_the_record_and_the_turn_round_trips():
    project = _project(
        bound_channel="C0PROJ1",
        session=ProjectSessionState(generation=3, active_from_seq=12, kept_seqs=[4, 9], next_seq=20,
                                    last_owner_turn_started_at=T0 + timedelta(hours=2),
                                    last_finished_owner_turn_started_at=T0 + timedelta(hours=1),
                                    last_owner_seq=18),
        pending_fold_id="fold-7f3a")
    assert Project(**project.model_dump()) == project
    fold = PendingFold(fold_id="fold-7f3a", generation=3, active_from_seq=16, kept_seqs=[15], output={"keep": [15]},
                       stored_at=T0 + timedelta(hours=3))
    assert PendingFold(**fold.model_dump()) == fold
    session = ProjectSession(project=project, state_snapshot="# State\n\n## Focus\ntopic alpha")
    assert ProjectSession(**session.model_dump()) == session
    turn = ProjectTurn(seq=7, turn_id="C0PROJ1:1730000001.1", kind=TurnKind.MEMBER, created_at=T0, text="the meeting moved to Friday",
                       tool_activity="Tool call: x({})", answer="noted", prompt_text="[Member] the meeting moved to Friday",
                       prompt_tokens=4100, author_user_id="u2", author_display_name="Member",
                       started_at=T0 - timedelta(seconds=5))
    assert ProjectTurn(**turn.model_dump()) == turn


def test_ids():
    assert project_record_id("u1", "demo-project") == "u1:demo-project"
    assert project_session_id("u1", "demo-project") == "project:u1:demo-project"
    assert _project().session_id == "project:u1:demo-project" and _project().record_id == "u1:demo-project"


@pytest.mark.parametrize("session_id, expected", [
    ("project:u1:demo-project", ("u1", "demo-project")),
    ("project:tg:42:garden-plan", ("tg:42", "garden-plan")),     # a user id with ":" keeps it; the slug never has one
    ("u1:C0PROJ1", None),                                        # a channel session id
    ("project:u1:Demo", None),                               # not a slug
    ("project::demo-project", None),
    ("project:demo-project", None),
    (None, None),
])
def test_parse_project_session_id(session_id, expected):
    assert parse_project_session_id(session_id) == expected


@pytest.mark.parametrize("slug, ok", [
    ("demo-project", True), ("q3", True), ("a" * 64, True), ("a" * 65, False), ("-prep", False),
    ("prep_2026", False), ("Prep", False), ("", False), ("a:b", False),
])
def test_slug_rule(slug, ok):
    assert is_valid_slug(slug) is ok
    if not ok:
        with pytest.raises(ValidationError):
            _project(slug=slug)


def test_current_generation_is_the_kept_turns_then_the_active_range():
    state = ProjectSessionState(active_from_seq=10, kept_seqs=[7, 3, 7, 12], next_seq=13)
    assert state.current_seqs() == [3, 7, 10, 11, 12]      # a kept seq at or past the start is the range's, once
    assert ProjectSessionState().current_seqs() == []


@pytest.mark.parametrize("started, finished, now, in_progress", [
    (None, None, T0, False),
    (T0, None, T0 + timedelta(minutes=5), True),
    (T0, T0, T0 + timedelta(minutes=5), False),                              # the turn that set the mark was stored
    (T0 + timedelta(minutes=1), T0, T0 + timedelta(minutes=5), True),        # a later turn started
    (T0, None, T0 + timedelta(minutes=30), False),                           # a turn that died stops counting
])
def test_owner_turn_in_progress(started, finished, now, in_progress):
    state = ProjectSessionState(last_owner_turn_started_at=started, last_finished_owner_turn_started_at=finished)
    assert state.owner_turn_in_progress(now, stale_after=timedelta(minutes=30)) is in_progress


def test_a_member_turn_names_its_author_and_an_owner_turn_carries_its_start():
    with pytest.raises(ValidationError):
        ProjectTurn(seq=1, kind=TurnKind.MEMBER, created_at=T0, text="hi", author_user_id="u2")
    with pytest.raises(ValidationError):
        ProjectTurn(seq=1, kind=TurnKind.OWNER, created_at=T0, text="hi")
    ProjectTurn(seq=1, kind=TurnKind.BACKGROUND, created_at=T0, text="reminder: weekly check")


def test_history_is_a_pair_per_answered_turn_and_one_user_message_per_member_turn():
    turns = [
        ProjectTurn(seq=1, kind=TurnKind.OWNER, created_at=T0, started_at=T0, text="plan the week",
                    tool_activity="Tool call: workspace({})", answer="Monday: topic alpha",
                    prompt_text="Tool call: workspace({})\n\nMonday: topic alpha"),
        ProjectTurn(seq=2, kind=TurnKind.MEMBER, created_at=T0 + timedelta(minutes=1), text="add a check",
                    prompt_text="[Member] add a check", author_user_id="u2",
                    author_display_name="Member"),
        ProjectTurn(seq=3, kind=TurnKind.BACKGROUND, created_at=T0 + timedelta(minutes=2), text="reminder: weekly check",
                    answer="Topic beta starts now", prompt_text="Topic beta starts now"),
    ]
    history = turns_to_history(turns)
    assert [(m.role, [p.text for p in m.parts]) for m in history] == [
        ("user", ["plan the week"]),
        ("model", ["Tool call: workspace({})\n\nMonday: topic alpha"]),
        ("user", ["[Member] add a check"]),
        ("user", ["reminder: weekly check"]),
        ("model", ["Topic beta starts now"]),
    ]
    assert history[2].created_at == (T0 + timedelta(minutes=1)).timestamp()



@pytest.mark.parametrize("model, fields", [
    (Project, dict(user_id="u1", slug="demo-project", template="demo-template", created_at=T0, execution=SETTING,
                   provenance_key="amber-falcon-river")),
    (ProjectSessionState, {}),
    (PendingFold, dict(fold_id="fold-a", generation=0, active_from_seq=3, kept_seqs=[], output={}, stored_at=T0)),
    (SessionCut, dict(fold_id="fold-a", expected_generation=0, active_from_seq=3)),
    (ProjectTurnDraft, dict(kind=TurnKind.BACKGROUND, created_at=T0)),
    (ProjectTurn, dict(seq=1, kind=TurnKind.BACKGROUND, created_at=T0)),
])
def test_a_stored_record_with_an_unknown_field_is_refused(model, fields):
    """A field the model does not know (a renamed or retired one read back from storage) fails loudly instead of
    being dropped."""
    model(**fields)
    with pytest.raises(ValidationError):
        model(**fields, retired_field="stale")


def test_only_an_owner_turn_may_be_unanswered_for_a_known_reason():
    from src.domain.project import UNANSWERED_FALLBACK

    owner = ProjectTurnDraft(kind=TurnKind.OWNER, created_at=T0, started_at=T0, text="plan the week",
                             unanswered=UNANSWERED_FALLBACK)
    assert owner.unanswered == "fallback" and ProjectTurnDraft(
        kind=TurnKind.OWNER, created_at=T0, started_at=T0, text="hi").unanswered is None
    with pytest.raises(ValidationError):
        ProjectTurnDraft(kind=TurnKind.OWNER, created_at=T0, started_at=T0, text="hi", unanswered="because")
    with pytest.raises(ValidationError):
        ProjectTurnDraft(kind=TurnKind.BACKGROUND, created_at=T0, text="hi", unanswered=UNANSWERED_FALLBACK)
    with pytest.raises(ValidationError):
        ProjectTurnDraft(kind=TurnKind.MEMBER, created_at=T0, text="hi", author_user_id="u2",
                         author_display_name="Member", prompt_text="Member: hi", unanswered=UNANSWERED_FALLBACK)


def test_history_shows_an_unanswered_owner_turn_as_the_owners_message_alone():
    turns = [
        ProjectTurn(seq=1, kind=TurnKind.OWNER, created_at=T0, started_at=T0, text="plan the week",
                    unanswered="fallback"),
        ProjectTurn(seq=2, kind=TurnKind.OWNER, created_at=T0 + timedelta(minutes=1), started_at=T0, text="again",
                    answer="Monday: topic alpha", prompt_text="Monday: topic alpha"),
    ]
    assert [(m.role, m.parts[0].text) for m in turns_to_history(turns)] == [
        ("user", "plan the week"), ("user", "again"), ("model", "Monday: topic alpha")]
