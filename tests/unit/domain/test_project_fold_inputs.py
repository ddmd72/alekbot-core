"""The fold task's pure inputs (`project_fold_inputs`) and its task keys (`project_fold_task_keys`), PROJECT_CHANNELS_RFC
§5.5. Templates are the shipped type and module packages, composed as a project would compose them."""
from datetime import date, datetime, timezone

from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
from src.domain.project import ProjectSessionState, ProjectTurn, TurnKind
from src.domain.project_archive import AUTHOR_ASSISTANT, AUTHOR_MEMBER, AUTHOR_OWNER
from src.domain.project_checks import FoldCheck, FoldViolation
from src.domain.project_fold_inputs import (
    archive_turns,
    extra_log_lines,
    lines_not_naming,
    next_free_ids,
    passport_heading,
    project_file_path,
    render_fold_rules,
    render_log_append,
    render_pre_fold_views,
    render_registry_lines,
    render_session_block,
    render_template_block,
    retired_ids_from_log,
    session_heading,
    session_seqs_for,
    violation_file,
)
from src.domain.project_fold_task_keys import (
    FOLD_DEADLINE_S,
    FoldTrigger,
    fold_dedup_key,
)
from src.domain.project_template import QUARANTINED_TAG

PACKAGES = load_project_packages(PROJECT_PACKAGES_ROOT)
GOAL = PACKAGES.compose("demo-project", "goal", [("learning", {}), ("catalogue", {"kind": "characters",
                                                                                   "fields": ("role",)})])
AREA = PACKAGES.compose("demo-project", "area", [("catalogue", {"kind": "sources"})])
NONCE = "n0nce0001"
T0 = datetime(2026, 11, 2, 9, 0, tzinfo=timezone.utc)


def _turn(seq: int, kind: TurnKind = TurnKind.OWNER, at: datetime = T0, **over) -> ProjectTurn:
    fields = dict(seq=seq, kind=kind, created_at=at, text=f"Topic alpha {seq}", turn_id=f"t{seq}")
    if kind is TurnKind.OWNER:
        fields.update(started_at=at, tool_activity="Tool call: workspace({})\n\nTool result: ok", answer="Done.",
                      prompt_text="short form")
    if kind is TurnKind.MEMBER:
        fields.update(author_user_id="u2", author_display_name="Member", prompt_text="Member: x")
    if kind is TurnKind.BACKGROUND:
        fields.update(answer="Reminder handled.", tool_activity="")
    fields.update(over)
    return ProjectTurn(**fields)


def test_project_file_path_is_under_the_project_folder():
    assert project_file_path("demo-project", "topics/a.md") == "projects/demo-project/topics/a.md"


def test_next_free_id_counts_retired_ids_and_registry_records():
    state = "## Decisions in force\nD3 the venue changed\nD7 · moved\n## Open questions\nOQ2 which day\n"
    log = "# Log\n- 2026-11-01 [retired] D12 old decision\n- 2026-11-01 [decision] D9 kept\n" \
          f"- 2026-11-01 [{QUARANTINED_TAG}] review.md: Q40 broken line\n" \
          f"- 2026-11-01 [{QUARANTINED_TAG}] characters.md: CH9 broken\n"
    registries = {"review.md": "# Q<n> heading\nQ3 · a · b · c · 1 · 2026-11-02 · - · - · 0",
                  "characters.md": "CH4 · Name one · - · - · - · active · - · - · -"}
    free = next_free_ids(GOAL, state, log, registries)
    assert free["D"] == "D13" and free["OQ"] == "OQ3" and free["MS"] == "MS1"
    assert free["Q"] == "Q41" and free["CH"] == "CH10" and free["M"] == "M1"
    # A longer prefix sharing a letter never counts for the shorter one (MS vs M).
    assert next_free_ids(GOAL, "MS5 · m · 2026-11-02 · open", "", {})["M"] == "M1"


def test_retired_ids_come_from_retired_log_lines_only():
    log = "\n".join(["# Log", "## Session 2026-11-01 – 2026-11-02 · turns 1–4", "- 2026-11-02 [retired] OQ4 gone",
                     "- 2026-11-02 [decision] D2 retired later", "retired D9 not a log line",
                     "- 2026-11-02 [retired] D1 superseded by D2"])
    assert retired_ids_from_log(log, GOAL) == ["OQ4", "D1"]


def test_template_block_lists_every_section_registry_status_and_log_format():
    block = render_template_block(GOAL, next_free_ids(GOAL, "", "", {}))
    for heading in [s.heading for s in GOAL.sections]:
        assert f"- {heading} ·" in block
    assert "type: goal" in block and "status values: active, paused, reached, dropped" in block
    assert "log.md line format: - {date} [{tag}] {text}" in block and "retired and quarantined" in block
    assert "- review.md · id prefix Q · review" in block and "- characters.md · id prefix CH · catalogue" in block
    assert "item line: MS<n> · milestone · target · status" in block
    assert "target: a date, year-month-day in digits (YYYY-MM-DD); empty is '-' or an empty string" in block
    assert "since: a date, year-month-day in digits (YYYY-MM-DD); never empty" in block
    assert "box: written by code" in block
    assert "last_result: one of the words pass, partial, fail; empty is '-' or an empty string" in block
    assert "aliases: the record's other names, separated by '; '" in block
    assert "merged→<the id it was merged into>" in block
    assert "next free id: MS1," in block
    area = render_template_block(AREA, {})
    assert ("cadence: a repeat interval: a whole number followed at once by d (days), w (weeks) or m (months); "
            "never empty") in area
    assert "notes folder: topics" in area and "next free id" not in area


def test_template_block_gives_the_decision_basis_its_pointer_form_and_names_the_note_batch_date():
    block = render_template_block(GOAL, {})
    assert "item line: D<n> · decision · since · basis" in block
    assert ("basis: what the decision rests on, which must be the owner's word: when it rests on his own words, an "
            "object {\"turn\": the number turns gives the owner turn that holds them, \"quote\": the words of that "
            "turn it rests on}, from which code copies his exact words; when it rests on his yes to a proposal of the "
            "agent's, 'accepted your proposal: ' followed by the wording of that proposal; on an update that keeps "
            "the basis, the basis as the line holds it; never empty") in block
    assert "code puts the line '### <fold date> (fold)' above each note's lines" in render_template_block(AREA, {})
    notes_goal = PACKAGES.compose("demo-project", "goal")
    assert "notes folder: notes (one file per subject, notes/<subject>.md;" in render_template_block(notes_goal, {})


def test_template_block_names_the_now_list_cap_and_the_agenda_and_parked_sections():
    for template in (GOAL, AREA):
        block = render_template_block(template, {})
        assert "- Next step · regenerated: the fold writes its whole text every time · at most 3 lines" in block
        assert "- Handoff · regenerated: the fold writes its whole text every time\n" in block + "\n"
        assert "- Agenda · itemised · id prefix AG · at most 5 items" in block
        assert "item line: AG<n> · move · trigger · since" in block
    assert "- Parked · itemised · id prefix PK · at most 3 items" in render_template_block(GOAL, {})


def test_fold_rules_take_each_module_once_in_attach_order():
    text = render_fold_rules("Type rules.", [("learning", "Learning rules."), ("catalogue", ""),
                                             ("learning", "Learning rules."), ("other", "Other rules.")])
    assert text == "Type rules.\n\nLearning rules.\n\nOther rules."
    assert render_fold_rules("", [("learning", "")]) == ""


def test_session_block_dates_start_at_the_first_folded_turn():
    block = render_session_block("demo-project", "goal", 3, date(2026, 11, 4), date(2026, 11, 2), [2, 5, 6, 7])
    assert block.split("\n") == ["project: demo-project", "type: goal", "generation: 3", "fold date: 2026-11-04",
                                 "session start: 2026-11-02", "turns: 2–7 (4)"]


def test_registry_lines_carry_only_ids_named_in_the_session_and_are_wrapped():
    texts = {"characters.md": "CH1 · Name one · - · - · - · active · - · - · -\n"
                              "CH2 · Name two · - · - · - · active · - · - · -\n"
                              "CH12 · Name twelve · - · - · - · active · - · - · -\n"
                              "loose line",
             "review.md": "Q1 · item · idea · topic · 1 · 2026-11-02 · - · - · 0"}
    flagged = [FoldViolation(FoldCheck.REGISTRY_LINE_NOT_RECORD, "characters.md: line 'loose line' is led by no CH id")]
    body = render_registry_lines(GOAL, "demo-project", texts, "we talked about CH1 and CH120", flagged, NONCE)
    assert "CH1 · Name one" in body and "loose line" in body
    assert "CH2 ·" not in body and "CH12 ·" not in body and "Q1 ·" not in body
    assert body.count(f'nonce="{NONCE}"') == 2 and 'ref="workspace:projects/demo-project/characters.md"' in body
    assert render_registry_lines(GOAL, "demo-project", texts, "nothing named", [], NONCE) == ""


def test_pre_fold_views_show_defects_of_rows_written_since_the_last_fold():
    views = {"Passport": "Name: demo-project", "Due": "Nothing due.", "Recurring mistakes": ""}
    defects = [FoldViolation(FoldCheck.REGISTRY_ID_DUPLICATE, "review.md: Q3 leads 2 lines; update it to write one")]
    body = render_pre_fold_views(views, defects, "demo-project", NONCE, passport=passport_heading(GOAL))
    assert "Due:\nNothing due." in body and "Passport" not in body and "Recurring mistakes" not in body
    assert "defects found now:\n- registry_id_duplicate: review.md: Q3 leads 2 lines" in body
    assert body.startswith("<") and f'nonce="{NONCE}"' in body
    assert render_pre_fold_views({"Passport": "x"}, [], "demo-project", NONCE, passport="Passport") == ""


def test_archive_turns_map_kinds_and_use_full_tool_activity():
    turns = [_turn(1), _turn(2, unanswered="fallback", tool_activity="", answer="", prompt_text=""),
             _turn(3, TurnKind.MEMBER), _turn(4, TurnKind.BACKGROUND)]
    out = archive_turns(turns)
    assert [(a.seq, a.author_kind, a.author_name) for a in out] == [
        (1, AUTHOR_OWNER, "owner"), (1, AUTHOR_ASSISTANT, "assistant"), (2, AUTHOR_OWNER, "owner"),
        (3, AUTHOR_MEMBER, "Member"), (4, AUTHOR_ASSISTANT, "system note"), (4, AUTHOR_ASSISTANT, "assistant")]
    assert out[1].text == "Tool call: workspace({})\n\nTool result: ok\n\nDone." and "short form" not in out[1].text
    assert out[5].text == "Reminder handled."


def test_archive_turns_follow_the_history_order_not_the_seq_order():
    """An owner turn stored after a background turn that landed while it ran (its history mark is below that
    turn's seq) comes before it in the history, and the archive shows the session in that order."""
    turns = [_turn(1), _turn(2, TurnKind.BACKGROUND), _turn(3, history_mark=2)]
    assert [a.seq for a in archive_turns(turns)] == [1, 1, 3, 3, 2, 2]


def test_session_seqs_are_kept_turns_then_the_active_range():
    state = ProjectSessionState(generation=2, active_from_seq=6, kept_seqs=[2, 4], next_seq=12)
    assert session_seqs_for(state, 10) == [2, 4, 6, 7, 8, 9]


def test_extra_log_lines_are_the_recomputed_lines_not_in_the_base():
    assert extra_log_lines(["a", "b"], ["a", "c", "b", "d"]) == ["c", "d"]


def test_log_append_is_a_heading_then_one_line_each():
    heading = session_heading(date(2026, 11, 2), date(2026, 11, 4), [3, 4, 9])
    assert heading == "## Session 2026-11-02 – 2026-11-04 · turns 3–9"
    assert render_log_append(heading, ["- x", "- y"]) == f"\n{heading}\n\n- x\n- y\n"
    assert GOAL.log_line_format.match(heading) is None


def test_dedup_keys_differ_by_trigger_for_one_turn():
    keys = {fold_dedup_key("u1:demo-project", 2, t, 9) for t in FoldTrigger}
    assert len(keys) == 5 and "u1:demo-project:2:idle:9" in keys and "u1:demo-project:2:close:9" in keys


def test_fold_deadline_covers_the_agent_budget():
    from src.infrastructure.agent_config import PROJECT_FOLD
    from src.services.project_fold_task import DEADLINE_RESERVE_S
    assert FOLD_DEADLINE_S == 1800
    assert PROJECT_FOLD.timeout_ms / 1000 <= FOLD_DEADLINE_S - DEADLINE_RESERVE_S


def test_a_violation_is_about_the_registry_its_detail_or_record_id_names_else_the_state():
    def about(detail: str) -> str:
        return violation_file(FoldViolation(FoldCheck.ID_VANISHED, detail), GOAL)

    assert about("review.md: Q3 leads 2 lines; update it to write one") == "review.md"
    assert about("record Q12 already exists in review.md; use update") == "review.md"
    assert about("merge CH4 into CH2: CH2 is itself merged") == "characters.md"
    assert about("record M3 (update) is not in mistakes.md") == "mistakes.md"
    assert about("record ZZ1: no registry has its prefix") == "state.md"
    assert about("section '## Focus' is missing") == "state.md"


def test_lines_about_a_skipped_file_are_left_out():
    lines = ["- 2026-11-02 [decision] D1 the venue changed",
             f"- 2026-11-02 [{QUARANTINED_TAG}] review.md: a loose line",
             f"- 2026-11-02 [{QUARANTINED_TAG}] characters.md: another"]
    assert lines_not_naming(lines, {"review.md"}) == [lines[0], lines[2]]
    assert lines_not_naming(lines, set()) == lines


def test_the_session_block_names_the_closes_outcome_only_on_a_closed_projects_last_fold():
    block = render_session_block("demo-project", "goal", 3, date(2026, 11, 20), date(2026, 11, 19), [4, 5])
    assert "closing" not in block
    assert render_session_block("demo-project", "goal", 3, date(2026, 11, 20), date(2026, 11, 19), [4, 5],
                                closing="reached") == block + "\nclosing: reached"


def test_the_awaiting_answers_block_is_one_wrapped_line_per_entry_and_empty_without_entries():
    from src.domain.project_awaiting_answers import AskEntry, Asked, entry_id
    from src.domain.project_fold_inputs import render_awaiting_answers_block

    entries = [AskEntry(user_id="u1", slug="garden-shed", entry_id=entry_id(n), number=n, asked=asked, question=q,
                        why="the order waits on it", since=date(2026, 12, 1), created_at=datetime(2026, 12, 1, tzinfo=timezone.utc))
               for n, asked, q in [(1, Asked.OWNER, "Which roofing felt to order: bitumen or rubber"),
                                   (2, Asked.ASYNC_CALL, "the shop-price lookup for 10 m² of roofing felt")]]
    body = render_awaiting_answers_block(entries, "garden-shed", NONCE)
    assert body.startswith("<") and f'nonce="{NONCE}"' in body
    assert 'ref="workspace:projects/garden-shed/awaiting-answers"' in body and 'name="awaiting-answers list"' in body
    assert "A1 · asked owner · since 2026-12-01 — Which roofing felt to order: bitumen or rubber" in body
    assert body.count(" · asked ") == 2
    assert render_awaiting_answers_block([], "garden-shed", NONCE) == ""



def test_template_block_names_the_mode_lines_as_written_by_code():
    """The fold model is told the [mode] tag is code's, beside retired and quarantined, so it never writes one."""
    assert "are mode lines, one for each mode change the owner confirmed" in render_template_block(GOAL, {})


# --- subprojects: the family's ids, the retired reading and the block (SP3) ---------------------------------------------

def _child_template():
    return PACKAGES.compose_child("garden-shed", "goal")


def _family_child(sid="S1", title="Garden shed", mode="goal-dispatcher", closing=None):
    from src.domain.project_mode import ProjectModeEntry
    from src.domain.subproject import Subproject
    from src.domain.subproject_fold import FoldChild
    sub = Subproject(id=sid, title=title, description="A dry garden shed, felt 10 m2", template="goal",
                     modes=[ProjectModeEntry(mode=mode, since=T0, generation=0)], created_at=T0, generation=1,
                     proposal="K7")
    return FoldChild(sub, _child_template(), closing=closing)


def test_family_next_free_ids_count_the_numbers_of_every_state():
    area = "## Topics\nT1 · gutters · topics/gutters.md\n"
    shed = "## Milestones\nMS7 · felt · 2026-12-20 · open\n## Agenda\nAG4 · x · y · 2026-12-07\n"
    assert next_free_ids(AREA, area, "", {})["AG"] == "AG1"
    own = next_free_ids(AREA, area, "", {}, other_states=[shed])
    assert own["AG"] == "AG5" and own["T"] == "T2"
    assert next_free_ids(_child_template(), shed, "", {}, other_states=["MS9 · x · 2026-12-20 · open"])["MS"] == "MS10"


def test_a_moved_items_id_counts_as_retired_and_a_child_id_does_not():
    log = "\n".join([
        "- 2026-12-07 [retired] D1 superseded by D2",
        "- 2026-12-07 [subproject] MS2 moved from the project to S1, confirmed by the owner's command",
        "- 2026-12-07 [subproject] S1 opened: Garden shed (goal), confirmed by the owner's command",
        "- 2026-12-07 [subproject] S1 closed as reached, confirmed by the owner's command",
        "- 2026-12-07 [mode] S1 something"])
    assert retired_ids_from_log(log, GOAL) == ["D1", "MS2"]


def test_the_subprojects_block_renders_each_child_with_its_live_state_and_the_familys_free_ids():
    from src.domain.project_fold_inputs import render_subprojects_block
    s1, s2 = _family_child("S1"), _family_child("S2", "Kitchen garden", "goal-shaping", closing="reached")
    free = {"MS": "MS4", "AG": "AG2", "D": "D9"}
    live = "## Milestones\nMS3 · felt · 2026-12-20 · open\n"
    block = render_subprojects_block([s2, s1], {"S1": live}, free, "oak-street", NONCE,
                                     {"S1": ({"Due": "MS3 due 2026-12-20"}, [])})
    assert block.index("S1 · Garden shed") < block.index("S2 · Kitchen garden")
    assert "S1 · Garden shed · goal, goal-dispatcher · A dry garden shed, felt 10 m2\n" in block
    assert "S2 · Kitchen garden · goal, goal-shaping · A dry garden shed, felt 10 m2 · closing as reached" in block
    assert "next free id: MS4, AG2" in block and "D9" not in block
    assert "log.md line format" not in block and "Decisions in force" not in block
    assert 'ref="workspace:projects/oak-street/subprojects/s1.md" name="s1.md"' in block and "MS3 · felt" in block
    assert "(no text yet)" in block and "MS3 due 2026-12-20" in block
    assert render_subprojects_block([], {}, free, "oak-street", NONCE, {}) == ""


def test_the_fold_rules_add_each_other_child_type_once_under_a_code_heading():
    from src.domain.project_fold_inputs import render_fold_rules
    out = render_fold_rules("Area rules.", [("catalogue", "Cat rules.")],
                            [("goal", "Goal rules."), ("goal", "Again."), ("work", "  ")])
    assert out == "Area rules.\n\nCat rules.\n\nFor subprojects of type goal:\nGoal rules."
    assert render_fold_rules("Area rules.", []) == "Area rules."


def test_a_parts_template_is_headed_by_its_own_file_name():
    from src.domain.project_fold_inputs import render_subprojects_block
    from src.domain.subproject import SUBPROJECT_STATE_MAX_CHARS
    block = render_subprojects_block([_family_child("S1")], {}, {}, "oak-street", NONCE, {})
    assert f"s1.md: at most {SUBPROJECT_STATE_MAX_CHARS} characters; its sections, in this order:" in block
    assert "state.md: at most" not in block
