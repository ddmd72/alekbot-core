"""How a programme goes, in a chat's summary (`src/domain/coaching/strands.py`, COACHING_PLATFORM_RFC §5.3.4): the
strands whole with no sitting open, what touches the line with one open, and what a type can add but never take away.
On the toy, a practice of balance drills, which gets every strand by declarations alone. Every value is invented."""
from dataclasses import replace
from datetime import timedelta

import pytest

from src.domain.coaching import summary_texts as texts
from src.domain.coaching.extension.boxes import Answer
from src.domain.coaching.extension.views import PageExtra, PageRead, PageSource, StateView, SummarySection
from src.domain.coaching.extension.vocabulary import FieldSpec
from src.domain.coaching.facts import RECENT_DAYS, Facts
from src.domain.coaching.names import (AGREED_DATES, AVAILABILITY, ENGAGEMENT, EVENTS, GOALS_ATTR, HOW_COACHED, INTERESTS, REQUESTS, SITUATIONS,
                                       UNIT,
                                       UNIT_RESULT,
                                       WEEKDAYS, EntryStatus, Outcome)
from src.domain.coaching.records import SittingLine
from src.domain.coaching.standing import Standing
from src.domain.coaching.strands import ASKED_MAX, state_reads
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
    at = lines.index(line)                      # its answers stand right under it, then the line after, then its text
    assert lines[at + 1] == "  toward finishing this line: right: left · missed: right · still to come: both → grep the id in client/gear.md"
    assert lines[at + 2] == '  then: u1:l3 "toy turn"' and "toy-session" in lines[at + 3]


def test_an_answer_no_evidence_read_shows_is_never_called_right():
    """The sitting's record says that the thing was answered, and not how."""
    text = _chat(_whole(evidence=()))
    assert "  toward finishing this line: answered, result not read: left · still to come: right, both" in text


def _swing(id_, days, minute=0):
    return replace(drill(id_, DAY - timedelta(days=days), minute, side="left"), evidence_kind="toy:swing")


@pytest.mark.parametrize("evidence, said", [
    ((drill("ev-1", DAY - timedelta(days=3)), _swing("ev-2", 1)), "missed: left"),                 # right, then missed
    ((_swing("ev-2", 3), drill("ev-3", DAY - timedelta(days=1))), "right: left"),
    ((_swing("ev-9", 1), drill("ev-10", DAY - timedelta(days=1))), "right: left"),       # one moment: the later written
])
def test_the_latest_answer_says_how_a_thing_was_answered(evidence, said):
    assert f"  toward finishing this line: {said} · still to come: right, both" in _chat(_whole(evidence=evidence))


def test_a_kind_with_no_rule_of_success_says_answered_and_no_more():
    scored = replace(toy.NAMED, answers=(Answer("toy:drill"),))
    d = replace(NAMED, boxes=(replace(NAMED.boxes[0], named=scored), *NAMED.boxes[1:]))
    text = _chat(replace(_whole(), descriptor=d))
    assert "  toward finishing this line: answered: left · still to come: right, both" in text and "right: left" not in text
    assert "answered today: right · answered on an earlier day: left" in _chat(_inside(d=d))


def test_a_thing_right_before_and_missed_today_is_missed_today():
    text = _chat(_inside(answers=(drill("ev-1", DAY - timedelta(days=3)), _swing("ev-2", 0))))
    assert "  toward finishing this line: missed today: left · still to come: right, both" in text


def test_a_line_begun_twice_on_a_day_was_begun_on_one_day():
    twice = (ONCE, replace(ONCE, envelope=replace(ONCE.envelope, id="toy-again")), replace(ONCE, performed_on=DAY))
    [line] = [x for x in _chat(_whole(begun=twice)).split("\n") if x.startswith("next line of")]
    assert line.endswith("begun on 2 days: Fri 2027-03-05, Mon 2027-03-08")


def test_a_unit_longer_than_the_look_back_says_from_which_day_its_done_lines_were_read_and_accuses_none():
    old = replace(PLAN, envelope=replace(PLAN.envelope, on=DAY - timedelta(days=200)))
    text = _chat(_whole(plan=old, versions=(old,), sittings=(ONCE,)))
    assert "passed over" not in text and "done since" not in text                      # none of those read was done
    text = _chat(_whole(plan=old, versions=(old,)))
    assert '  done since 2027-02-16: "toy stand"' in text


def test_a_line_not_begun_is_shown_with_where_its_ids_are_and_a_second_attempt_is_named():
    again = value("val-2", UNIT, {"id": "u1", "attempt": 2, "kind": "block"}, DAY)
    text = _chat(_input(again, standing=_standing(sittings=(), begun=(), attempt=2), unit_in_progress=True,
                        next_line=("u1:l2", PLAN.outline[1])))
    assert "unit u1, attempt 2" in text and "answer yet" not in text and "begun" not in text
    assert 'sides: "left, right, both" → grep the id in client/gear.md' in text
    assert '  passed over, not done: u1:l1 "toy stand"' in text


def test_with_no_unit_running_the_one_concluded_last_is_named_with_its_result():
    result = value("val-3", UNIT_RESULT, {"result": "not_met", "unit": "u1", "attempt": 1, "part": "toy part"}, DAY)
    held = _standing(unit="", attempt=0, line=None, begun=())
    text = _chat(_input(OPENED, result, standing=held))
    assert ('PROGRAMME · no unit is running: unit u1 was concluded on Mon 2027-03-08, not_met ("toy part") → '
            "client/plans/unit_plan-u1-v1.md") in text.split("\n")
    assert "passed over" not in text and "done:" not in text and 'u1:l2 "toy walk"' in text
    assert "PROGRAMME" not in _chat(_input())                                       # before the first unit


def test_a_failed_read_says_not_computed_and_the_rest_stands():
    for extra in (None, PageExtra(unread=("toy:swing",))):
        text = _chat(_whole(extra=extra))
        assert "  answers: not computed" in text and "the last sittings" in text


def test_a_type_that_names_nothing_gets_its_strands_with_no_word_on_the_answers():
    text = _chat(replace(_whole(), descriptor=toy.descriptor()))
    assert "answer" not in text and "PROGRAMME" in text and "begun on 1 day" in text and "the last sittings" in text


# ----------------------------------------------------------------------------- the last sittings


def test_the_last_two_sittings_stand_with_what_their_record_holds_the_latest_first():
    older = replace(DONE, performed_on=DAY - timedelta(days=12))
    rows = _chat(_whole(sittings=(older, DONE, ONCE))).split("\n")
    at = rows.index("the last sittings, the latest first: → client/sittings/2027-03.md, client/sittings/2027-02.md")
    assert rows[at + 1:at + 3] == ['  Fri 2027-03-05 · u1:l2 · partial · felt shaky · sides left',
                                   '  Sat 2027-02-27 · u1:l1 "toy stand" · done · drills 3 · felt steady']


@pytest.mark.parametrize("closer, outcome, said", [
    ("day_end", Outcome.PARTIAL, "cut off by the day's end"), ("pause", Outcome.PARTIAL, "cut off by a pause"),
    ("day_end", Outcome.UNKNOWN, "outcome unknown"), ("toy:close", Outcome.PARTIAL, "partial"),
])
def test_how_a_sitting_ended_is_said_once(closer, outcome, said):
    held = replace(ONCE, closed_by=closer, outcome=outcome, record={"ran": "cut_short", "sides": ("left",)})
    [row] = [r for r in _chat(_whole(sittings=(held,))).split("\n") if r.startswith("  Fri 2027-03-05 · u1:l2")]
    assert row == f"  Fri 2027-03-05 · u1:l2 · {said} · sides left"


def test_after_a_revision_a_sitting_keeps_its_line_by_words_with_the_id_the_line_has_now():
    """A line put first moves every id after it: the old id would name another line."""
    revised = replace(plan("plan-2", 2), plan_kind="unit_plan", for_="u1", outline=({"what": "toy warm-up"}, *PLAN.outline[1:]))
    text = _chat(_whole(plan=revised, versions=(PLAN, revised), line=replace(AT, plan="plan-2", version=2)))
    assert ' · u1:l2 · partial' in text and ' · "toy stand" (not in the plan in force) · done' in text
    moved = replace(revised, outline=({"what": "toy warm-up"}, *PLAN.outline))
    text = _chat(_whole(plan=moved, versions=(PLAN, moved), line=SittingLine("plan-2", 2, "u1", 1, "u1:l3")))
    assert ' · u1:l3 · partial' in text and ' · u1:l2 "toy stand" · done' in text      # the line at hand by its id alone


def test_a_sitting_whose_line_shares_its_words_with_another_is_told_by_the_words_alone():
    """The third line was begun; the summary must not say that the first was."""
    twice = tuple({"what": what} for what in ("Toy review", "toy walk", "Toy review"))
    before, now = replace(PLAN, outline=twice), replace(plan("plan-2", 2), plan_kind="unit_plan", for_="u1", outline=twice)
    begun = replace(ONCE, line=replace(AT, line="u1:l3"))
    text = _chat(_whole(sittings=(begun,), plan=now, versions=(before, now), begun=(),
                        line=SittingLine("plan-2", 2, "u1", 1, "u1:l1")))
    assert ' · "Toy review" (more than one line has these words) · partial' in text


def test_a_records_text_keeps_two_hundred_and_forty_characters():
    said = " ".join(f"toy{n}" for n in range(60))
    noted = replace(NAMED.boxes[0], record_fields=(FieldSpec("task"),))
    d = replace(NAMED, boxes=(noted, *NAMED.boxes[1:]))
    text = _chat(replace(_whole(sittings=(replace(ONCE, record={"task": said}),)), descriptor=d))
    assert said[:230] in text and said not in text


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
    for kind in (RunKind.CALL_REVIEW, RunKind.REMINDER):                       # these two read the wishes alone
        assert render_summary(_input(wish, felt), kind).text.endswith(line)


@pytest.mark.parametrize("today", [(), (replace(sitting(2, DAY), line=AT),)])      # no sitting, and one left open
def test_how_they_want_to_be_coached_stands_in_the_days_message_too_and_an_ended_wish_does_not(today):
    wishes = [value(key, HOW_COACHED, {"text": f"toy {key}"}, key=key, status=status.value)
              for key, status in (("wish-1", EntryStatus.OPEN), ("wish-2", EntryStatus.ENDED))]
    text = render_summary(_input(*wishes, today=today), RunKind.DAY_MESSAGE).text
    assert 'wants to be coached: wish-1 "toy wish-1"' in text and "wish-2" not in text


# ----------------------------------------------------------------------------- a sitting open, and the type's sections


OPEN = replace(sitting(2, DAY), line=AT)


TWO = (drill("ev-1", DAY - timedelta(days=3)), drill("ev-3", DAY, side="right"))


def _inside(*values, d=NAMED, line=AT, answers=TWO, **over):
    now = replace(OPEN, line=line)
    given = _standing(*answers, sittings=(DONE, ONCE, now), **over)
    return _input(OPENED, AGREED, *values, standing=given, unit_in_progress=True, next_line=("u1:l2", PLAN.outline[1]),
                  open_sittings=(now,), today=(now,), d=d)


def test_an_open_sitting_shows_its_line_and_what_was_answered_today_and_leaves_the_other_strands_out():
    text = _chat(_inside(_entry("ev-near", EVENTS, 3)))
    assert f'THIS SITTING {OPEN.envelope.id} · line u1:l2 · opened ' in text and 'what: "toy walk"' in text
    assert ("  toward finishing this line: right today: right · right on an earlier day: left · still to come: both → "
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


def test_the_evidence_that_answers_is_read_back_to_the_day_the_line_was_begun():
    shown = PageRead(PageSource.EVIDENCE, "toy:remark", days=3)
    asked = replace(NAMED, views=replace(NAMED.views, state=StateView(reads=(shown,))))
    assert {r.name: r.days for r in state_reads(asked, 30)} == {"toy:remark": 3, "toy:drill": 30, "toy:swing": 30}
    assert {r.days for r in state_reads(NAMED, 3)} == {RECENT_DAYS}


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


# ----------------------------------------------------------------------------- what the client asked to work on


def _wish(id_, attribute, days_ago=0, key=None, **over):
    fields = {"text": f"toy {id_}", **over.pop("fields", {})}
    return value(id_, attribute, fields, DAY - timedelta(days=days_ago), key=key, **over)


def test_with_no_sitting_open_a_chat_names_what_was_asked_for_the_newest_first_and_nothing_when_nothing_was():
    """And, of the other runs, the one that makes the next plan alone: a plan is where a wish is taken up (§5.4.8)."""
    asked = (_wish("req-1", REQUESTS, key="req-1", status="open"), _wish("situ-1", SITUATIONS, 3, "situ-1", status="open"),
             _wish("situ-2", SITUATIONS, 1, "situ-2", status="open"),
             _wish("like-1", INTERESTS, key="like-1", status="open"))
    line = ('ASKED FOR → client/about.md · requests: req-1 "toy req-1"; situations with no day: situ-2 "toy situ-2" · '
            'situ-1 "toy situ-1"; interests: like-1 "toy like-1"')
    assert _chat(_input(*asked)).split("\n")[-2] == line
    assert "ASKED FOR" not in _chat(_input()) and "ASKED FOR" not in _chat(_inside(*asked))
    shown = {kind for kind in RunKind if line in render_summary(_input(*asked), kind).text.split("\n")}
    named = {kind for kind in RunKind if "ASKED FOR" in render_summary(_input(*asked), kind).text}
    assert shown == named == {RunKind.CHAT, RunKind.PLANNING}


def test_what_ended_was_answered_or_has_its_day_is_not_asked_for():
    ended = _wish("situ-1", SITUATIONS, 1, "situ-1", status=EntryStatus.ENDED.value)
    answered = _wish("situ-2", SITUATIONS, 1, "situ-2", status="open", fields={"outcome": "toy end"})
    dated = _entry("situ-3", SITUATIONS, 4)
    text = _chat(_input(ended, answered, dated))
    assert "ASKED FOR" not in text and "situ-3" in text


def test_what_was_asked_for_stays_within_its_budget_and_says_how_much_is_left_out():
    many = [_wish(f"situ-{n}", SITUATIONS, n, f"situ-{n}", status="open", fields={"text": "toy " * 200}) for n in range(1, 9)]
    [line] = [x for x in _chat(_input(*many)).split("\n") if x.startswith("ASKED FOR")]
    assert len(line) <= ASKED_MAX and "situ-1 " in line and "situ-8" not in line and "more" in line


# ----------------------------------------------------------------------------- the day's message


def _day(inp):
    return render_summary(inp, RunKind.DAY_MESSAGE).text


def test_the_days_message_reads_how_the_programme_goes_and_no_line_of_a_reply():
    felt = value("val-9", ENGAGEMENT, {"text": "toy mood"})
    inp = _whole(_entry("ev-near", EVENTS, 3), felt, _wish("val-7", REQUESTS))
    lines, chat = _day(inp).split("\n"), _chat(inp)
    assert lines[0] == texts.SUMMARY_HEADER and lines[-1].startswith("today: 2027-03-08 (monday, an agreed day)")
    for start in ("PROGRAMME", "next line of the unit plan in force: u1:l2", "the last sittings", "LIFE", "HOW"):
        [line] = [x for x in lines if x.startswith(start)]
        assert line in chat
    assert "step at work" not in "\n".join(lines) and "use_skill" not in "\n".join(lines)


def test_the_days_message_of_a_unit_with_no_line_left_says_so():
    assert texts.NO_NEXT_LINE in _day(replace(_whole(), next_line=None))


def test_with_a_sitting_still_open_the_days_message_names_it_and_none_of_its_working_memory():
    text = _day(_inside())
    assert "THIS SITTING" in text and "PROGRAMME" not in text and "ASKED FOR" not in text


@pytest.mark.parametrize("origin, left", [("fallback", 1), ("chat", 0)])
def test_a_sitting_code_alone_opened_leaves_today_among_the_agreed_days_before_a_date(origin, left):
    today = WEEKDAYS[DAY.weekday()]
    held = replace(sitting(1, DAY), origin=origin)
    note = _chat(replace(_input(value("val-1", AVAILABILITY, {"value": (today,)}, key="sittings"),
                                value("evt-1", EVENTS, {"text": "toy day", "date": DAY + timedelta(days=3)}, key="evt-1", status="open"),
                                today=(held,)), open_sittings=()))
    assert f"in 3 days, {left} agreed sitting days before it" in note
