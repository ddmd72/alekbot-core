"""How a programme goes, in a chat's summary (`src/domain/coaching/strands.py`, COACHING_PLATFORM_RFC §5.3.4): the
strands whole with no sitting open, what touches the line with one open, and what a type can add but never take away.
On the toy, a practice of balance drills, which gets every strand by declarations alone. Every value is invented."""
from dataclasses import replace
from datetime import timedelta

import pytest

from src.domain.coaching import summary_texts as texts
from src.domain.coaching.extension.views import PageExtra, PageRead, PageSource, StateView, SummarySection
from src.domain.coaching.facts import RECENT_DAYS, Facts
from src.domain.coaching.names import (AGREED_DATES, AVAILABILITY, ENGAGEMENT, EVENTS, GOALS_ATTR, HOW_COACHED, UNIT,
                                       WEEKDAYS, EntryStatus, Outcome)
from src.domain.coaching.records import SittingLine
from src.domain.coaching.standing import Standing
from src.domain.coaching.strands import state_reads
from src.domain.coaching.summary import SUMMARY_MAX, RunKind, SummaryInput, render_summary
from src.domain.coaching.switches import Switches
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import DAY, closed, drill, plan, sitting, value

NAMED = toy.named_descriptor()
AGREED = value("val-1", AVAILABILITY, {"value": tuple(WEEKDAYS)}, DAY - timedelta(days=60), key="sittings")
OPENED = value("val-2", UNIT, {"id": "u1", "attempt": 1, "kind": "block"}, DAY - timedelta(days=20))
PLAN = replace(plan("plan-1", on=DAY - timedelta(days=20)), plan_kind="unit_plan", for_="u1", outline=(
    {"what": "toy stand"}, {"what": "toy walk", "sides": ("left", "right", "both")}, {"what": "toy turn"}))
AT = SittingLine("plan-1", 1, "u1", 1, "u1:l2")
ONCE = replace(closed(sitting(1, DAY - timedelta(days=3))), line=AT, outcome=Outcome.PARTIAL,
               record={"sides": ("left",), "felt": "shaky"})
DONE = replace(closed(sitting(1, DAY - timedelta(days=9))), closed_by="day_end")          # of the first line
SWING = replace(drill("ev-2", DAY - timedelta(days=3), side="right"), evidence_kind="toy:swing")


def _standing(*evidence, sittings=(DONE, ONCE), **over):
    kinds = {k: tuple(e for e in evidence if e.evidence_kind == k) for k in ("toy:drill", "toy:swing")}
    return Standing(**{"since": DAY - timedelta(days=20), "sittings": sittings, "unit": "u1", "attempt": 1, "plan": PLAN,
                       "versions": (PLAN,), "line": AT, "begun": (ONCE,), "extra": PageExtra(evidence=kinds), **over})


def _input(*values, standing=None, d=NAMED, today=(), **over):
    held = {}
    for v in values:
        held[v.attribute] = held.get(v.attribute, ()) + (v,)
    facts = Facts(day=DAY, values=held, standing=standing, sittings=today)
    return SummaryInput(descriptor=d, switches=Switches(), facts=facts, **over)


def _chat(inp, **more):
    return render_summary(inp, RunKind.CHAT, **more).text


def _whole(*values, evidence=(drill("ev-1", DAY - timedelta(days=3)), SWING), **over):
    return _input(OPENED, AGREED, *values, standing=_standing(*evidence, **over), unit_in_progress=True,
                  next_line=("u1:l2", PLAN.outline[1]))


# ----------------------------------------------------------------------------- the programme


def test_the_programme_says_what_was_done_what_comes_next_and_what_it_still_lacks():
    text = _chat(_whole(missed=(DAY - timedelta(days=2),)))
    lines = text.split("\n")
    head = next(line for line in lines if line.startswith("PROGRAMME"))
    assert "unit u1 → client/plans/unit_plan-u1-v1.md" in head and "sittings held in it since 2027-02-16: 2" in head
    assert "attempt" not in head and head.endswith("agreed days with no sitting in 14 days: Sat 2027-03-06")
    assert '  done: "toy stand"' in lines
    [line] = [x for x in lines if x.startswith("next line of the unit plan in force: u1:l2")]
    assert 'what: "toy walk" · sides: "left, right, both"' in line and line.endswith("begun on 1 day: Fri 2027-03-05")
    assert "  answered: left · tried, not right yet: right · no answer yet: both → grep the id in client/gear.md" in lines
    assert '  then: u1:l3 "toy turn"' in lines


def test_an_answer_older_than_the_evidence_read_is_known_from_its_sittings_record():
    assert "  answered: left · no answer yet: right, both" in _chat(_whole(evidence=()))


def test_a_line_not_begun_is_shown_with_where_its_ids_are_and_a_second_attempt_is_named():
    again = value("val-2", UNIT, {"id": "u1", "attempt": 2, "kind": "block"}, DAY)
    text = _chat(_input(again, standing=_standing(sittings=(), begun=(), attempt=2), unit_in_progress=True,
                        next_line=("u1:l2", PLAN.outline[1])))
    assert "unit u1, attempt 2" in text and "answer yet" not in text and "begun" not in text
    assert 'sides: "left, right, both" → grep the id in client/gear.md' in text
    assert '  passed over, not done: u1:l1 "toy stand"' in text


def test_a_failed_read_says_not_computed_and_the_rest_stands():
    text = _chat(_whole(extra=None))
    assert "  answers: not computed" in text and "the last sittings" in text


def test_a_type_that_names_nothing_gets_its_strands_with_no_word_on_the_answers():
    text = _chat(replace(_whole(), descriptor=toy.descriptor()))
    assert "answer" not in text and "PROGRAMME" in text and "begun on 1 day" in text and "the last sittings" in text


# ----------------------------------------------------------------------------- the last sittings


def test_the_last_two_sittings_stand_with_what_their_record_holds_the_latest_first():
    older = replace(DONE, performed_on=DAY - timedelta(days=12))
    rows = _chat(_whole(sittings=(older, DONE, ONCE))).split("\n")
    at = rows.index("the last sittings, the latest first: → client/sittings/2027-03.md, client/sittings/2027-02.md")
    assert rows[at + 1:at + 3] == ["  Fri 2027-03-05 · u1:l2 · partial · felt shaky · sides left",
                                   "  Sat 2027-02-27 · u1:l1 · done · closed by the day's end · drills 3 · felt steady"]


# ----------------------------------------------------------------------------- life, and how


def _entry(id_, attribute, days, status=EntryStatus.OPEN.value, **fields):
    name = "what" if attribute == GOALS_ATTR else "text"
    return value(id_, attribute, {name: f"toy {id_}", "date": DAY + timedelta(days=days), **fields}, key=id_, status=status)


def test_a_date_ahead_counts_its_days_and_agreed_sittings_and_a_past_one_nobody_closed_is_named():
    moved = value("mv-1", AGREED_DATES, {"moved_from": DAY, "moved_to": DAY + timedelta(days=2)}, key="mv-1", status="open")
    text = _chat(_input(AGREED, moved, _entry("ev-near", EVENTS, 3), _entry("ev-past", EVENTS, -4),
                        _entry("goal-met", GOALS_ATTR, 5, outcome="reached"),
                        _entry("ev-over", EVENTS, -2, status=EntryStatus.ENDED.value)))
    assert '- 2027-03-11 events ev-near (Thu, in 3 days, 2 agreed sitting days before it): "toy ev-near"' in text
    assert "- agreed sitting moved from Mon 2027-03-08 to Wed 2027-03-10" in text
    assert '- over, no outcome recorded: Thu 2027-03-04 ev-past "toy ev-past"' in text
    assert "goal-met" not in text and "ev-over" not in text


def test_today_is_a_day_left_until_its_sitting_was_held_and_with_no_agreed_days_none_are_counted():
    near = _entry("ev-near", EVENTS, 1)
    assert "in 1 day, 1 agreed sitting days before it" in _chat(_input(AGREED, near))
    assert "in 1 day, 0 agreed sitting days before it" in _chat(_input(AGREED, near, today=(closed(sitting(1, DAY)),)))
    unknown = _chat(_input(near))
    assert "(Tue, in 1 day):" in unknown and "agreed" not in unknown
    assert "(monday, an agreed day)" in _chat(_input(AGREED))


def test_how_holds_the_open_wishes_and_the_engagement():
    wish = value("wish-1", HOW_COACHED, {"text": "toy wish"}, key="wish-1", status=EntryStatus.OPEN.value)
    felt = value("val-9", ENGAGEMENT, {"text": "toy mood"})
    line = 'HOW → client/about.md · wants to be coached: wish-1 "toy wish"'
    assert f'{line} · engagement "toy mood"' in _chat(_input(wish, felt))
    review = render_summary(_input(wish, felt), RunKind.CALL_REVIEW).text      # held against the wishes alone
    assert review.endswith(line) and "HOW" not in render_summary(_input(wish), RunKind.REMINDER).text


# ----------------------------------------------------------------------------- a sitting open, and the type's sections


OPEN = replace(sitting(2, DAY), line=AT)


def _inside(*values, d=NAMED, line=AT, **over):
    now = replace(OPEN, line=line)
    given = _standing(drill("ev-1", DAY - timedelta(days=3)), drill("ev-3", DAY, side="right"),
                      sittings=(DONE, ONCE, now), **over)
    return _input(OPENED, AGREED, *values, standing=given, unit_in_progress=True, next_line=("u1:l2", PLAN.outline[1]),
                  open_sittings=(now,), today=(now,), d=d)


def test_an_open_sitting_shows_its_line_and_what_was_answered_today_and_leaves_the_other_strands_out():
    text = _chat(_inside(_entry("ev-near", EVENTS, 3)))
    assert f'THIS SITTING {OPEN.envelope.id} · line u1:l2 · opened ' in text and 'what: "toy walk"' in text
    assert ("  right today: right · answered on an earlier day: left · no answer yet: both → "
            "client/evidence/2027-03.md; grep the id in client/gear.md") in text
    for gone in ("PROGRAMME", "the last sittings", "LIFE", "next line of"):
        assert gone not in text


def test_a_trial_has_no_line_to_answer():
    text = _chat(_inside(line="trial", begun=()))
    assert " · line trial · " in text and "answered" not in text and "answers" not in text


def _loud(facts, run_kind):
    return "TOY SECTION"


@pytest.mark.parametrize("outside, inside", [(True, False), (False, True), (True, True), (False, False)])
def test_a_types_section_stands_where_it_asks_and_no_kernel_strand_gives_way(outside, inside):
    section = SummarySection("toy:loud", 400, _loud, outside=outside, inside=inside)
    d = replace(NAMED, views=replace(NAMED.views, sections=(section,)))
    wish = value("wish-1", HOW_COACHED, {"text": "toy wish"}, key="wish-1", status=EntryStatus.OPEN.value)
    whole = _chat(replace(_whole(_entry("ev-near", EVENTS, 3), wish), descriptor=d))
    narrow = _chat(_inside(wish, d=d))
    assert ("TOY SECTION" in whole, "TOY SECTION" in narrow) == (outside, inside)
    places = [whole.index(t) for t in ("PROGRAMME", "next line of", "the last sittings", "LIFE", "HOW")]
    assert places == sorted(places) and (not outside or places[2] < whole.index("TOY SECTION") < places[3])
    assert "THIS SITTING" in narrow and "HOW" in narrow


def test_the_fullest_programme_keeps_its_line_whole_and_under_the_bound():
    long = {"what": "toy " * 90, "sides": ("left",)}
    events = [_entry(f"ev-{n}", EVENTS, n) for n in range(1, 60)]
    inp = replace(_whole(*events), next_line=("u1:l2", long))
    summary = render_summary(inp, RunKind.CHAT)
    assert ("toy " * 90).strip() in summary.text and len(summary.text) < SUMMARY_MAX and "coming up" in summary.cut
    assert "ev-59" in _chat(inp, uncut=True)


# ----------------------------------------------------------------------------- what a chat reads for them


def test_a_chat_reads_the_evidence_that_answers_and_each_kind_once():
    assert [(r.name, r.days) for r in state_reads(NAMED)] == [("toy:drill", RECENT_DAYS), ("toy:swing", RECENT_DAYS)]
    own = PageRead(PageSource.EVIDENCE, "toy:drill", days=30)
    asked = replace(NAMED, views=replace(NAMED.views, state=StateView(reads=(own,))))
    assert [(r.name, r.days) for r in state_reads(asked)] == [("toy:drill", 30), ("toy:swing", RECENT_DAYS)]
    assert state_reads(toy.descriptor()) == ()


# ----------------------------------------------------------------------------- the fixed lines under them


def test_the_direction_and_the_ids_stand_only_for_a_step_that_writes_by_them_or_a_plan_not_yet_checked():
    aim = value("val-5", "direction", {"value": "toy aim"})
    bound = value("val-6", "bound_for", {"value": "unit_plan"})
    in_force = value("val-7", "unit_plan", {"plan": "plan-1", "version": 1})
    calm = _chat(_whole(aim, in_force))
    assert "direction" not in calm and texts.IDS not in calm
    planning = _chat(_whole(aim, in_force, bound))
    assert '\ndirection: "toy aim"' in planning and f"{texts.IDS} unit_plan plan-1 v1 · unit u1" in planning
    waits = value("val-7", "unit_plan", {"plan": "plan-1", "version": 1, "under_check": 2})
    assert "plan-1 v1 under_check v2" in _chat(_whole(aim, waits)) and "direction" not in _chat(_whole(aim, waits))
