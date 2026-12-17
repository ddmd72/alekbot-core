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
    children_digest,
    is_valid_slug,
    parse_project_session_id,
    project_record_id,
    project_session_id,
    turns_to_history,
)
from src.domain.project_mode import ProjectModeEntry
from src.domain.subproject import (
    StructureEvent,
    StructureEventKind,
    Subproject,
    SubprojectClose,
    SubprojectSummary,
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


def test_history_stamps_a_user_message_with_the_instant_its_live_message_carried():
    """The live message is stamped just before a minute ends and the turn is stored after it: the history renders the
    live minute; a turn stored before the field (or with no known instant) keeps its `created_at`."""
    from src.domain.local_time import local_stamp
    from src.domain.project import message_instant

    live = datetime(2026, 11, 2, 9, 59, 59, 600000, tzinfo=timezone.utc).timestamp()
    stored_at = datetime(2026, 11, 2, 10, 0, 4, tzinfo=timezone.utc)
    turns = [
        ProjectTurn(seq=1, kind=TurnKind.OWNER, created_at=stored_at, started_at=T0, text="Alex wants the shed roof "
                    "fixed before the rain", answer="Roof first.", prompt_text="Roof first.",
                    message_at=message_instant(live)),
        ProjectTurn(seq=2, kind=TurnKind.OWNER, created_at=stored_at, started_at=T0, text="the felt?",
                    answer="Ordered.", prompt_text="Ordered."),
    ]
    history = turns_to_history(turns)

    zone = "Europe/Lisbon"
    assert local_stamp(history[0].created_at, zone) == local_stamp(live, zone) == "2026-11-02 Mon 09:59 WET"
    assert history[1].created_at == history[2].created_at == stored_at.timestamp()   # the model message: stored time
    assert history[2].role == "user" and local_stamp(history[2].created_at, zone) == "2026-11-02 Mon 10:00 WET"


@pytest.mark.parametrize("seconds", [0.0, 30.5, 59.999999, 59.9999996, 59.9999994])
def test_the_stored_instant_renders_the_minute_the_live_message_showed(seconds):
    """Round trip: the live float, the instant stored, the float the history reads back: one rendered stamp, also a
    fraction of a microsecond before a minute ends (the renderer rounds to the microsecond)."""
    from src.domain.local_time import local_stamp
    from src.domain.project import message_instant

    live = datetime(2026, 11, 2, 9, 59, tzinfo=timezone.utc).timestamp() + seconds
    instant = message_instant(live)
    assert instant.tzinfo is not None and abs(instant.timestamp() - live) <= 1e-6
    for zone in ("Europe/Lisbon", "Europe/Berlin", "America/New_York"):
        assert local_stamp(instant.timestamp(), zone) == local_stamp(live, zone)


SHED_PARTS = ["Alex wants the shed roof fixed before the rain", '[File: "shed-plan.pdf" (12.0 KB)]',
              '[File: "roof-photo.jpg" (840.0 KB)]']


def test_the_owners_words_keep_their_parts_only_when_there_are_several():
    from src.domain.project import owner_words

    assert owner_words(SHED_PARTS) == ("\n\n".join(SHED_PARTS), SHED_PARTS)
    assert owner_words([SHED_PARTS[0], "", SHED_PARTS[1]]) == ("\n\n".join(SHED_PARTS[:2]), SHED_PARTS[:2])
    assert owner_words([SHED_PARTS[0]]) == (SHED_PARTS[0], [])
    assert owner_words([]) == ("", [])


@pytest.mark.parametrize("text, parts", [
    ("\n\n".join(SHED_PARTS), SHED_PARTS[:2]),                      # the text is not the parts joined
    (SHED_PARTS[0], [SHED_PARTS[0]]),                               # one part is kept as the text alone
    ("\n\n".join([SHED_PARTS[0], ""]), [SHED_PARTS[0], ""]),        # an empty part is never kept
])
def test_a_turn_refuses_parts_that_are_not_its_text(text, parts):
    with pytest.raises(ValidationError):
        ProjectTurnDraft(kind=TurnKind.OWNER, created_at=T0, started_at=T0, text=text, text_parts=parts)


def test_history_resends_a_multi_part_message_as_its_parts_and_a_one_part_message_as_its_text():
    from src.domain.project import owner_words

    text, parts = owner_words(SHED_PARTS)
    turns = [
        ProjectTurn(seq=1, kind=TurnKind.OWNER, created_at=T0, started_at=T0, text=text, text_parts=parts,
                    answer="Roof first.", prompt_text="Roof first."),
        ProjectTurn(seq=2, kind=TurnKind.OWNER, created_at=T0, started_at=T0, text=text, text_parts=parts,
                    unanswered="fallback"),
        ProjectTurn(seq=3, kind=TurnKind.OWNER, created_at=T0, started_at=T0, text="the felt?",
                    answer="Ordered.", prompt_text="Ordered."),
    ]
    history = turns_to_history(turns)
    assert [[p.text for p in m.parts] for m in history] == [
        SHED_PARTS, ["Roof first."], SHED_PARTS, ["the felt?"], ["Ordered."]]
    stored = ProjectTurn(**turns[0].model_dump())
    assert stored.text_parts == SHED_PARTS


# --- one prefix per generation (§5.3; decisions/project_prefix_frozen_per_generation.md) ------------------------------

def _owner_turn(seq: int, text: str, mark=None) -> ProjectTurn:
    return ProjectTurn(seq=seq, kind=TurnKind.OWNER, created_at=T0, started_at=T0, text=text, answer="ok",
                       prompt_text="ok", history_mark=mark)


def _background_turn(seq: int, text: str, sent: str = "", at=None) -> ProjectTurn:
    return ProjectTurn(seq=seq, kind=TurnKind.BACKGROUND, created_at=T0, text=text, answer="noted",
                       prompt_text="noted", sent_text=sent, message_at=at)


def test_an_owner_turn_goes_before_every_turn_stored_while_it_ran():
    """Turn 3 read its history at next seq 2 (turn 1 only); a reminder was stored as 2 while it ran. The history
    places 3 right after 1, so the next request re-sends turn 3's request up to its own words."""
    from src.domain.project import generation_history, history_order
    turns = [_owner_turn(1, "plan the shed", mark=1), _background_turn(2, "the reminder is due"),
             _owner_turn(3, "fix the roof first", mark=2), _owner_turn(4, "order the felt", mark=4)]
    assert [t.seq for t in history_order(turns)] == [1, 3, 2, 4]
    assert [m.parts[0].text for m in generation_history("", turns) if m.role == "user"] == [
        "plan the shed", "fix the roof first", "the reminder is due", "order the felt"]
    # No mark (an unanswered turn, a turn stored before the field) and every other kind keep their seq's place.
    plain = [_owner_turn(1, "a"), _background_turn(2, "b"), _owner_turn(3, "c")]
    assert [t.seq for t in history_order(plain)] == [1, 2, 3]


def test_an_answered_owner_turn_carries_its_native_items_on_its_model_message_and_only_it_keeps_them():
    from src.domain.llm import NativeItems
    from src.domain.project import UNANSWERED_FALLBACK
    native = NativeItems(provider="openai", model="gpt-6.2-sol", items=[{"type": "message", "id": "msg_1"}])
    owner = _owner_turn(1, "order the felt").model_copy(update={"native": native})
    user, model = turns_to_history([owner])
    assert model.native == native and [p.text for p in model.parts] == ["ok"]
    assert user.native is None
    assert turns_to_history([_owner_turn(1, "order the felt")])[1].native is None
    for draft in (dict(kind=TurnKind.BACKGROUND, created_at=T0, text="reminder"),
                  dict(kind=TurnKind.OWNER, created_at=T0, started_at=T0, text="hi", unanswered=UNANSWERED_FALLBACK),
                  dict(kind=TurnKind.MEMBER, created_at=T0, text="hi", author_user_id="u2", author_display_name="M")):
        with pytest.raises(ValidationError):
            ProjectTurnDraft(**draft, native=native)


def test_a_background_turn_is_resent_as_its_run_sent_it_and_only_it_keeps_a_sent_text():
    sent = "[System: the reminder is due. Your response to this message will be read by the user.]"
    said = T0 + timedelta(minutes=3)
    [user, _] = turns_to_history([_background_turn(1, "the reminder is due", sent=sent, at=said)])
    assert [p.text for p in user.parts] == [sent] and user.created_at == said.timestamp()
    with pytest.raises(ValidationError):
        ProjectTurnDraft(kind=TurnKind.OWNER, created_at=T0, started_at=T0, text="hi", sent_text=sent)
    with pytest.raises(ValidationError):
        ProjectTurnDraft(kind=TurnKind.BACKGROUND, created_at=T0, text="hi", history_mark=3)


def test_the_prefix_key_names_what_the_prefix_was_built_from_and_no_secret():
    from src.domain.project import RequestFrame, prefix_key
    frame = RequestFrame(owner_seq=0, provider="claude", model="claude-opus-5-5", thinking_effort="high",
                         system_prompt="SYSTEM", saved_at=T0, generation=2, generation_key="amber-falcon-river",
                         block_stamp="[2, 0, 0]", prefix_version=1)
    key = prefix_key(frame)
    assert "amber-falcon-river" not in key and "SYSTEM" not in key
    assert key == prefix_key(frame.model_copy(update={"system_prompt": "other", "owner_seq": 7}))
    for change in ({"generation": 3}, {"block_stamp": "[2, 1, 0]"}, {"provider": "openai"},
                   {"model": "claude-sonnet-5-5"}, {"thinking_effort": "low"}, {"prefix_version": 2}):
        assert prefix_key(frame.model_copy(update=change)) != key, change


def test_the_prefix_key_holds_the_tokens_tools_and_schema_but_not_the_account_text():
    """A token upload, a tool or schema change change the key; the system prompt's text (where the frozen facts are,
    the owner's own removals included: they reach a project at its fold) does not. A failed account read compares the
    base key alone."""
    from src.domain.project import RequestFrame, prefix_base_key, prefix_key, text_digest
    frame = RequestFrame(owner_seq=0, provider="claude", model="claude-opus-5-5", thinking_effort="high",
                         system_prompt="SYSTEM facts: Alex lives at 12 Oak Street", saved_at=T0, generation=2,
                         block_stamp="[2, 0, 0]", prefix_version=1, template_digest=text_digest("SYSTEM"),
                         tools=[{"name": "delegate_to_specialist"}], response_schema={"type": "object"})
    key = prefix_key(frame)
    assert key == prefix_key(frame.model_copy(update={"system_prompt": "SYSTEM facts: Alex keeps bees"}))
    for change in ({"template_digest": text_digest("SYSTEM v2")}, {"tools": []},
                   {"response_schema": {"type": "object", "required": ["x"]}}):
        changed = frame.model_copy(update=change)
        assert prefix_key(changed) != key and prefix_base_key(changed) == prefix_base_key(frame), change
    assert len(text_digest("SYSTEM")) == 32 and text_digest("SYSTEM") != text_digest("SYSTEM v2")


def test_the_mode_history_round_trips_and_the_last_entry_is_the_mode():
    first = ProjectModeEntry(mode="goal-shaping", since=T0, generation=0, proposal="K7")
    second = ProjectModeEntry(mode="goal-engineer", since=T0 + timedelta(days=1), generation=2)
    project = _project(template="goal", modes=[first, second])
    assert Project(**project.model_dump()) == project
    assert project.mode == "goal-engineer"
    unmigrated = _project(template="goal")
    assert unmigrated.modes == [] and unmigrated.mode is None


def _shed_and_kitchen_garden():
    shed = Subproject(id="S1", title="Garden shed", aliases=["shed"], description="A dry garden shed with a lock",
                      template="goal", modes=[ProjectModeEntry(mode="goal-dispatcher", since=T0, generation=1)],
                      created_at=T0, generation=1, proposal="K7")
    garden = Subproject(id="S2", title="Kitchen garden", description="Beds on the lawn for radishes, lettuce and peas",
                        template="goal", modes=[ProjectModeEntry(mode="goal-shaping", since=T0, generation=1)],
                        created_at=T0, generation=1, proposal="K7",
                        closed=SubprojectClose(outcome="dropped", generation=3, proposal=None, folded=True,
                                               closed_at=T0 + timedelta(days=30),
                                               summary=SubprojectSummary(done="Three options weighed",
                                                                         result="The family vote split",
                                                                         ending="Dropped for this season")))
    return shed, garden


def test_a_family_with_two_children_and_three_events_round_trips():
    shed, garden = _shed_and_kitchen_garden()
    events = [StructureEvent(kind=StructureEventKind.OPENED, subproject="S1", at=T0, proposal="K7",
                             value="goal-dispatcher"),
              StructureEvent(kind=StructureEventKind.OPENED, subproject="S2", at=T0, proposal="K7",
                             value="goal-shaping"),
              StructureEvent(kind=StructureEventKind.MOVED, subproject="S1", at=T0, proposal="K7", item="T3",
                             source="")]
    project = _project(slug="oak-street", template="area",
                       modes=[ProjectModeEntry(mode="area-standard", since=T0, generation=0)],
                       subprojects=[shed, garden], structure=events,
                       session=ProjectSessionState(generation=3, structure_logged=2))
    assert Project(**project.model_dump()) == project
    assert Project.model_validate_json(project.model_dump_json()) == project
    assert project.open_subprojects == [shed]
    assert project.subproject("S2") == garden and project.subproject("S3") is None
    fold = PendingFold(fold_id="fold-7f3a", generation=3, active_from_seq=16, kept_seqs=[], output={},
                       stored_at=T0, structure_through=3, subprojects_folded={"S1": False, "S2": True})
    assert PendingFold(**fold.model_dump()) == fold
    cut = SessionCut(fold_id="fold-7f3a", expected_generation=3, active_from_seq=16, structure_logged=3,
                     subproject_snapshots={"S1": "# Garden shed"}, closed_folded=["S2"])
    assert SessionCut(**cut.model_dump()) == cut
    session = ProjectSession(project=project, subproject_snapshots={"S1": "# Garden shed"})
    assert ProjectSession(**session.model_dump()) == session


def test_the_record_refuses_a_children_list_the_family_rules_refuse():
    shed, _ = _shed_and_kitchen_garden()
    with pytest.raises(ValidationError, match="subproject ids are unique"):
        _project(template="area", subprojects=[shed, shed])


def test_the_children_digest_changes_when_a_childs_mode_is_appended():
    shed, garden = _shed_and_kitchen_garden()
    project = _project(slug="oak-street", template="area", subprojects=[shed, garden])
    before = children_digest(project)
    assert before == children_digest(Project(**project.model_dump()))       # a reread record reads the same
    moved_on = shed.model_copy(update={"modes": shed.modes + [
        ProjectModeEntry(mode="goal-engineer", since=T0 + timedelta(days=2), generation=2, proposal="K7")]})
    assert children_digest(project.model_copy(update={"subprojects": [moved_on, garden]})) != before
    assert children_digest(_project()) != before


def test_a_record_without_children_loads_and_dumps_as_before():
    """A record stored before subprojects has neither key: it loads, keeps every field it had, and dumps them as
    before with the two `[]` defaults beside them."""
    project = _project(slug="the-skoda", template="area", bound_channel="C0PROJ1",
                       modes=[ProjectModeEntry(mode="area-standard", since=T0, generation=0)])
    stored = {k: v for k, v in project.model_dump(mode="json").items() if k not in ("subprojects", "structure")}
    loaded = Project.model_validate(stored)
    assert loaded == project and loaded.subprojects == [] and loaded.structure == []
    assert loaded.open_subprojects == [] and loaded.subproject("S1") is None
    assert loaded.model_dump(mode="json") == {**stored, "subprojects": [], "structure": []}


def test_the_mode_history_refuses_a_mode_of_another_type_and_a_falling_generation():
    topic = ProjectModeEntry(mode="area-topic", since=T0, generation=0)
    with pytest.raises(ValidationError):
        _project(template="goal", modes=[topic])
    late = ProjectModeEntry(mode="goal-shaping", since=T0, generation=3)
    early = ProjectModeEntry(mode="goal-engineer", since=T0, generation=2)
    with pytest.raises(ValidationError):
        _project(template="goal", modes=[late, early])


# ------------------------------------------------------------------------------------------------ the owner's cut
# Whether the owner cut the session since their latest stored turn (`restarted_since_owner_turn`): the lesson card reads
# it, since `$new` or an unbind before a new binding ends a lesson; a cut by the prompt's size or the owner's quiet does
# not count here (the quiet is measured by the pause itself).

from src.domain.project import ProjectSessionState  # noqa: E402
from src.domain.project_fold_task_keys import FoldTrigger  # noqa: E402


def _cut(trigger, *, last_owner_seq=4, active_from_seq=6) -> ProjectSessionState:
    return ProjectSessionState(generation=2, active_from_seq=active_from_seq, next_seq=7, last_owner_seq=last_owner_seq,
                               cut_by=trigger)


@pytest.mark.parametrize("trigger, restarted", [
    (FoldTrigger.NEW, True),
    (FoldTrigger.UNBIND, True),
    (FoldTrigger.CEILING, False),
    (FoldTrigger.IDLE, False),
    (FoldTrigger.CLOSE, False),
    (None, False),                 # generation 0, or a record from before the field
])
def test_only_the_owners_own_cut_after_the_latest_owner_turn_counts(trigger, restarted):
    assert _cut(trigger).restarted_since_owner_turn() is restarted


def test_an_owner_turn_after_the_cut_ends_it():
    """The learner wrote in the new generation already: that turn is past the cut, so the next one is no restart."""
    assert _cut(FoldTrigger.NEW, last_owner_seq=6).restarted_since_owner_turn() is False


def test_no_owner_turn_ever_stored_is_no_restart():
    assert _cut(FoldTrigger.NEW, last_owner_seq=None).restarted_since_owner_turn() is False
