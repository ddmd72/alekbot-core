"""The `client/` pages, pure (COACHING_PLATFORM_RFC §5.3.3): every physical line starts with its record's id and kind,
free text is wrapped under the view's line cut, and an attempt's gate pages are split by the type's `page_by` field
into windows of at most `VIEW_MAX_BYTES`, each headed "window k of m" and saying whether the attempt's conclusion
cites one of its records. Records are invented; free text is "toy …"."""
from dataclasses import replace

from src.domain.coaching import summary_texts as texts
from src.domain.coaching.names import UNIT_RESULT
from src.domain.coaching.pages import (OTHER_PAGE_VALUE, WRAP, UnitAttempt, gate_windows, months, notes_page,
                                       record_lines)
from src.domain.coaching.records import EvidenceRecord, ValueRecord
from src.domain.workspace import VIEW_MAX_BYTES, VIEW_MAX_LINE_CHARS
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import DAY, at, drill, env, note
from src.domain.coaching.names import RecordKind

D = toy.descriptor()


def _evidence(id: str, minute: int, side: object = "left", answer: str = "toy answer one") -> EvidenceRecord:
    record = drill(id, minute=minute)
    fields = {"reps": 3} if side is None else {"reps": 3, "side": side}
    return replace(record, fields=fields, answer_text=answer)


def _conclusion(*cites: str) -> ValueRecord:
    return ValueRecord(envelope=env("val-9", RecordKind.VALUE, minute=900, by="toy:retest_check"),
                       attribute=UNIT_RESULT, fields={"unit": "u1", "attempt": 1, "result": "met"}, cites=cites)


ATTEMPT = UnitAttempt("u1", 1, (DAY, at(DAY, 0)))


def test_a_long_free_text_wraps_under_the_view_cut_and_every_piece_keeps_the_id():
    long = replace(note("note-1"), text="toy " * 700)
    lines = record_lines(long, D)
    assert len(lines) > 1 and all(line.startswith("note-1 note ") for line in lines)
    assert all(len(line) < VIEW_MAX_LINE_CHARS for line in lines) and WRAP < VIEW_MAX_LINE_CHARS


def test_free_text_cannot_open_a_code_span_or_a_tag_and_stored_names_stay_greppable():
    [line] = record_lines(replace(note("note-1"), text="toy `code` <tag> toy_name"), D)
    assert "\\`code\\`" in line and "\\<tag\\>" in line and "toy_name" in line


def test_a_gate_line_shows_what_a_gate_reads_and_never_the_question():
    [line] = record_lines(_evidence("ev-1", 0), D, gate=True)
    assert line.startswith("ev-1 evidence toy:drill") and "answer: toy answer one" in line
    assert "toy question one" not in line
    assert "toy question one" in record_lines(_evidence("ev-1", 0), D)[0]


def test_gate_pages_split_by_the_page_by_field_and_an_unset_value_goes_to_other():
    evidence = [_evidence("ev-1", 1, "left"), _evidence("ev-2", 2, "right"), _evidence("ev-3", 3, None)]
    pages = gate_windows(ATTEMPT, evidence, D.views.page_by, D)
    assert sorted(pages) == [f"unit-u1-a1/{v}-1.md" for v in ("left", OTHER_PAGE_VALUE, "right")]
    assert texts.window_header(1, 1) in pages["unit-u1-a1/left-1.md"]
    assert "ev-1 " in pages["unit-u1-a1/left-1.md"] and "ev-2 " not in pages["unit-u1-a1/left-1.md"]


def test_evidence_outside_the_attempt_is_not_on_its_pages():
    attempt = UnitAttempt("u1", 2, (DAY, at(DAY, 10)), until=(DAY, at(DAY, 20)))
    evidence = [_evidence("ev-1", 5), _evidence("ev-2", 15), _evidence("ev-3", 25)]
    [page] = gate_windows(attempt, evidence, D.views.page_by, D).values()
    assert "ev-2 " in page and "ev-1 " not in page and "ev-3 " not in page


def test_a_large_group_is_paged_into_windows_under_the_view_cap_each_saying_k_of_m():
    answer = "toy " * 240
    evidence = [_evidence(f"ev-{n}", n, "left", answer) for n in range(1, 260)]
    pages = gate_windows(replace(ATTEMPT, conclusion=_conclusion("ev-3")), evidence, D.views.page_by, D)
    names = sorted(pages, key=lambda p: int(p.rsplit("-", 1)[1][:-3]))
    m = len(names)
    assert m >= 2
    for k, name in enumerate(names, start=1):
        assert len(pages[name].encode("utf-8")) <= VIEW_MAX_BYTES
        assert texts.window_header(k, m) in pages[name]
    per_window = [list(dict.fromkeys(line.split(" ")[0] for line in pages[name].split("\n")
                                     if line.startswith("ev-"))) for name in names]
    assert [i for ids in per_window for i in ids] == [f"ev-{n}" for n in range(1, 260)]   # once, in order, whole
    assert "cited by val-9: yes" in pages[names[0]] and "cited by val-9: no" in pages[names[-1]]


def test_without_a_conclusion_a_window_names_none():
    [page] = gate_windows(ATTEMPT, [_evidence("ev-1", 1)], D.views.page_by, D).values()
    assert "cited by" not in page


def test_notes_are_newest_last_under_a_heading_per_month():
    later = replace(note("note-2"), envelope=env("note-2", RecordKind.NOTE, on=DAY.replace(month=4)))
    text = notes_page([later, note("note-1")], D)
    assert text.index("## 2027-03") < text.index("note-1 ") < text.index("## 2027-04") < text.index("note-2 ")


def test_months_run_from_the_first_days_month_to_the_lasts():
    assert months(DAY, DAY.replace(year=2028, month=1, day=2)) == tuple(
        [f"2027-{m:02d}" for m in range(3, 13)] + ["2028-01"])
    assert months(DAY, DAY.replace(month=1)) == ()


def test_the_three_year_fixtures_evidence_as_one_attempt_pages_under_the_cap():
    """The three-year fixture (§5.2.5) holds no unit; its eight drills a day for three years, as one attempt (larger
    than any unit of it), page into windows under the cap with every record on exactly one page."""
    from datetime import timedelta
    first = DAY.replace(year=2024, month=3, day=4)
    evidence = [drill(f"ev-{d * 8 + m + 1}", first + timedelta(days=d), 30 + m, reps=m + 1)
                for d in range(3 * 365) for m in range(8)]
    attempt = UnitAttempt("u1", 1, (first, at(first, 0)))
    pages = gate_windows(attempt, evidence, D.views.page_by, D)
    assert all(len(text.encode("utf-8")) <= VIEW_MAX_BYTES for text in pages.values())
    ids = [line.split(" ")[0] for text in pages.values() for line in text.split("\n") if line.startswith("ev-")]
    assert sorted(ids) == sorted(e.envelope.id for e in evidence) and len(pages) > 1


def test_a_sitting_line_names_its_line_outcome_record_and_each_amendment():
    from datetime import date
    from src.domain.coaching.names import TRIAL_LINE, Actor
    from src.domain.coaching.pages import sittings_page
    from src.domain.coaching.records import Amendment
    from tests.support.coaching_store_kit import closed, sitting
    done = replace(closed(sitting(1)), record={"drills": 3},
                   amendments=(Amendment(on=date(2027, 3, 9), at=at(date(2027, 3, 9), 5), actor=Actor.COACH_TURN,
                                         record={"drills": 4}, why="toy late count"),))
    trial = replace(sitting(2), line=TRIAL_LINE)
    page = sittings_page("2027-03", [done, trial], D).split("\n")
    [first] = [line for line in page if line.startswith(done.envelope.id)]
    assert "line u1:l1 (unit u1 attempt 1)" in first and "outcome done" in first and "closed by toy:close" in first
    assert "record: drills: 3" in first and "amended 2027-03-09: drills: 4" in first
    [second] = [line for line in page if line.startswith(trial.envelope.id)]
    assert f"line {TRIAL_LINE}" in second and "status open" in second and "outcome" not in second


def test_programme_md_ends_with_the_return_marks_and_a_flag_is_shown_on_its_records_line():
    from src.domain.coaching.pages import programme_page
    from src.domain.coaching.records import ReturnMark
    mark = ReturnMark(envelope=env("ret-1", RecordKind.RETURN_MARK, by="return", why=""), entry="toy:entry",
                      days_away=12, band="toy band")
    page = programme_page({}, D, [mark]).split("\n")
    assert "ret-1 return_mark entry toy:entry · days away 12 · band toy band" in page
    flagged = replace(note("note-1"), envelope=replace(note("note-1").envelope, flags=("uncited_conclusion",)))
    assert record_lines(flagged, D)[0].endswith("flags uncited_conclusion")


def test_index_md_names_every_page_and_each_attributes_page_and_grep_form():
    from src.domain.coaching.names import AVAILABILITY
    from src.domain.coaching.pages import index_page
    page = index_page(D, ("gear.md",)).split("\n")
    for name in ("index.md", "now.md", "for-client.md", "about.md", "programme.md", "notes.md"):
        assert f"- {name}: {texts.PAGE_WHAT[name]}" in page
    assert f"- gear.md: {texts.PAGE_WHAT['type']}" in page
    assert texts.index_attribute("toy:kit", "gear.md", "list, entries kit-<n>") in page
    assert any(line.startswith(f"- {AVAILABILITY} · on ") for line in page)


def test_notes_of_one_month_share_its_heading():
    second = replace(note("note-2"), envelope=env("note-2", RecordKind.NOTE, minute=5))
    text = notes_page([note("note-1"), second], D)
    assert text.count("## 2027-03") == 1 and text.index("note-1 ") < text.index("note-2 ")


def test_a_list_valued_field_shows_its_entries_and_an_unset_field_is_left_out():
    from tests.support.coaching_store_kit import kernel_values, value
    days = next(v for v in kernel_values() if v.key == "sittings")
    assert "monday, thursday" in record_lines(days, D)[0]
    goal = value("val-7", "goals", {"what": "toy goal", "date": None}, key="goal-1")
    [line] = record_lines(goal, D)
    assert "what: toy goal" in line and "date" not in line          # a page shows free text whole, unquoted


def test_unit_attempts_open_at_a_units_first_value_and_a_rewrite_within_an_attempt_opens_none():
    from src.domain.coaching.pages import unit_attempts
    from tests.support.coaching_store_kit import value
    units = (value("val-1", "unit", {"id": "u1", "attempt": 1}, minute=1),
             value("val-2", "unit", {"id": "u1", "attempt": 1}, minute=5),     # the same attempt rewritten
             value("val-3", "unit", {"id": "u1", "attempt": 2}, minute=9))
    results = (value("val-4", UNIT_RESULT, {"unit": "u1", "attempt": 1, "result": "not_met"}, minute=7),)
    first, second = unit_attempts(units, results)
    assert (first.attempt, first.since, first.until) == (1, (DAY, at(DAY, 1)), (DAY, at(DAY, 9)))
    assert first.conclusion == results[0] and (second.attempt, second.until, second.conclusion) == (2, None, None)


def test_a_plan_page_names_the_check_a_unit_plan_in_force_runs_under():
    from src.domain.coaching.pages import plan_page, plan_page_name
    from src.domain.coaching.records import PlanRecord
    from tests.support.coaching_store_kit import value
    unit = PlanRecord(envelope=env("plan-2", RecordKind.PLAN, by="unit_plan"), plan_kind="unit_plan", for_="u1",
                      version=1, outline=({"drill": "toy stand"},))
    in_force = value("val-5", "unit_plan", {"plan": "plan-2", "version": 1, "under_check": 1})
    page = plan_page(unit, in_force, (), {}, D)
    assert plan_page_name(unit) == "unit_plan-u1-v1.md"
    assert "state: in force (val-5), under the check of the programme plan's version 1" in page
    assert "plan-2 plan line u1:l1 · drill: toy stand" in page


def test_a_plan_page_says_when_the_unit_plan_in_force_went_on_unchecked():
    from src.domain.coaching.pages import plan_page
    from src.domain.coaching.records import PlanRecord
    from tests.support.coaching_store_kit import value
    unit = PlanRecord(envelope=env("plan-2", RecordKind.PLAN, by="unit_plan"), plan_kind="unit_plan", for_="u1",
                      version=1, outline=({"drill": "toy stand"},))
    in_force = value("val-5", "unit_plan", {"plan": "plan-2", "version": 1, "unchecked": True})
    assert ("state: in force (val-5), unchecked: its plan check failed and is still owed"
            in plan_page(unit, in_force, (), {}, D))


def test_an_attempts_conclusion_is_a_result_written_while_it_ran():
    from src.domain.coaching.pages import unit_attempts
    from tests.support.coaching_store_kit import value
    units = (value("val-1", "unit", {"id": "u1", "attempt": 1}, minute=1),
             value("val-3", "unit", {"id": "u2", "attempt": 1}, minute=5),
             value("val-5", "unit", {"id": "u1", "attempt": 2}, minute=9))
    results = tuple(value(f"val-{n}", UNIT_RESULT, {"unit": u, "attempt": a, "result": r}, minute=m) for n, u, a, r, m in (
        (2, "u1", 1, "not_met", 3), (4, "u2", 1, "met", 7), (6, "u1", 1, "met", 11), (7, "u1", 2, "unscored", 12)))
    attempts = unit_attempts(units, results)
    assert [(a.unit, a.attempt, a.conclusion.envelope.id) for a in attempts] == [
        ("u1", 1, "val-2"), ("u2", 1, "val-4"), ("u1", 2, "val-7")]
