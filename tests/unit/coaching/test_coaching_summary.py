"""The turn summary (COACHING_PLATFORM_RFC §5.3.4, §5.3.7): `render_summary` over what the programme reader reads of
the toy's programme in the store kit, after real writes through the write tool. The anchor lines come first and name
whether the step's text is in this generation; the steps at work are the bound-for step and the latest call's step
until its exit; the progress section counts the step's checklist after its last exit; the policies in force are the
`reader: text` switches; a reminder's and a call review's rows are short. Every value is invented."""
from dataclasses import dataclass, field, replace
from datetime import timedelta

import pytest

from src.domain.coaching import summary_texts as texts
from src.domain.coaching.names import RecordKind
from src.domain.coaching.summary import RunKind, render_summary
from src.domain.coaching.switches import TEXT, Switches
from src.services.coaching.programme_reader import ProgrammeReader
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import SLUG, USER, sitting
from tests.unit.coaching.write_world import DAY, REGISTRY, World, findings_in, item, programme_item


@dataclass(frozen=True)
class _TextSwitches(Switches):
    """The kernel's switches with one criterion a text applies (none of the kernel's own is `reader: text` yet)."""

    toy_bar: str = field(default="toy criterion text", metadata={"id": "toy.bar", "reader": TEXT})


@pytest.fixture
async def world(kit_db):
    w = World(kit_db)
    await w.root()
    return w


async def _input(world: World, day=DAY, **over):
    reader = ProgrammeReader(world.store, REGISTRY, {toy.PACKAGE: world.services})
    inp = await reader.read(USER, SLUG, toy.PACKAGE, day, DAY)
    return replace(inp, **over) if over else inp


async def _bound_to_intake(world: World) -> None:
    answer = await world.write("intake", item("set", attribute="bound_for", value="intake"))
    assert not answer.failed


async def test_the_anchor_line_opens_the_summary_and_says_whether_the_steps_text_is_shown(world):
    await _bound_to_intake(world)
    shown = render_summary(await _input(world, skill_names=("toy-intake",)), RunKind.CHAT)
    missing = render_summary(await _input(world), RunKind.CHAT)
    assert shown.text.split("\n")[0] == texts.anchor_line("intake", "toy-intake", True)
    assert missing.text.split("\n")[0] == texts.anchor_line("intake", "toy-intake", False)
    assert "use_skill toy-intake" in missing.text and "use_skill" not in shown.text.split("\n")[0]
    assert [(a.name, a.skill, a.shown) for a in shown.anchors] == [("intake", "toy-intake", True)]
    assert shown.text.split("\n")[1] == texts.SUMMARY_HEADER and shown.steps == ("intake",)


async def test_before_the_first_write_the_start_is_at_work_and_its_text_and_checklist_are_named(world):
    from src.domain.coaching.extension.steps import ChecklistItem, ChecklistKind, StepUse
    inp = await _input(world)
    start = StepUse("start", "toy-start", checklist=(ChecklistItem(ChecklistKind.ATTRIBUTE, "rhythm"),))
    uses = tuple(start if u.step == "start" else u for u in inp.descriptor.steps.uses)
    own = replace(inp, descriptor=replace(inp.descriptor, steps=replace(inp.descriptor.steps, uses=uses)))
    first = render_summary(own, RunKind.CHAT)
    assert first.steps == ("start",) and first.text.split("\n")[0] == texts.anchor_line("start", "toy-start", False)
    assert texts.progress_header("start", False) in first.text and texts.progress_open("rhythm", "") in first.text
    await _bound_to_intake(world)
    assert render_summary(await _input(world), RunKind.CHAT).steps == ("intake",)


@pytest.mark.parametrize("span_kind, contact, resumes_on, days, said", [
    ("pause", "unsaid", None, 0, ("paused since 2027-03-08", "no day is set", "of `brk-1` to 2027-03-09")),
    ("pause", "unsaid", None, 3, ("paused since 2027-03-08", "no day is set", "of `brk-1` to 2027-03-11")),
    ("pause", "unsaid", "2027-03-20", 3, ("it ends by itself on 2027-03-20", "of `brk-1` to 2027-03-11")),
    ("end", "do_not_write", None, 3, ("stopped since 2027-03-08", "no day is set", "of `brk-1` to 2027-03-11")),
])
async def test_while_a_span_covers_the_day_the_steps_wait_and_the_line_names_the_write_that_ends_it(
        world, span_kind, contact, resumes_on, days, said):
    await _bound_to_intake(world)
    fields = {"start": "2027-03-08", "break_kind": "ordinary", "practice": "none", "contact": contact,
              "span_kind": span_kind, **({"resumes_on": resumes_on} if resumes_on else {})}
    assert not (await world.write("pause", item("add", attribute="pauses", fields=fields))).failed
    day = DAY + timedelta(days=days)
    waiting = render_summary(await _input(world, day=day, unit_in_progress=True), RunKind.CHAT)
    line = waiting.text.split("\n")[0]
    assert all(words in line for words in said) and "its steps wait" in line
    assert waiting.steps == () and waiting.anchors == ()
    assert "step at work:" not in waiting.text and "progress of" not in waiting.text and "use_skill" not in waiting.text
    assert texts.NO_NEXT_LINE in waiting.text and "the unit's end comes next" not in waiting.text
    whole = render_summary(await _input(world, day=day), RunKind.CHAT, uncut=True).text
    assert whole.startswith(texts.SUMMARY_HEADER)                   # the page carries no line of the conversation's
    named = line.split(" to ")[-1][:10]                             # the write it names, on the day it names
    back = await world.write("return_entry", item("set", "Correction: they are back", attribute="pauses", key="brk-1",
                                                  fields={"resumes_on": named}), run=world.run("t-2", days=days))
    assert not back.failed, back.text
    again = render_summary(await _input(world, day=max(day, DAY + timedelta(days=1))), RunKind.CHAT)
    assert "its steps wait" not in again.text and again.text.split("\n")[0].startswith("step at work:")


async def test_a_first_answer_after_a_long_absence_is_the_return_step_and_its_text_is_named_where_it_is(world):
    from src.domain.coaching.extension.steps import StepUse
    await _bound_to_intake(world)
    await world.write("pause", item("add", attribute="pauses", fields={
        "start": "2027-03-08", "break_kind": "ordinary", "practice": "none", "contact": "unsaid"}))
    inp = await _input(world, day=DAY + timedelta(days=40))
    plain = render_summary(inp, RunKind.CHAT).text.split("\n")[0]
    assert "after a long absence, that first answer is step `return_entry`. Only if they want to go on" in plain
    uses = inp.descriptor.steps.uses + (StepUse("return_entry", "toy-return"),)
    own = replace(inp, descriptor=replace(inp.descriptor, steps=replace(inp.descriptor.steps, uses=uses)))
    line = render_summary(own, RunKind.CHAT).text.split("\n")[0]
    assert "`toy-return`, is NOT in this conversation: call `use_skill toy-return` before that answer" in line
    shown = render_summary(replace(own, skill_names=("toy-return",)), RunKind.CHAT).text.split("\n")[0]
    assert "`toy-return`, is shown above: act by it then." in shown and "use_skill" not in shown


async def test_the_step_the_wait_line_names_for_the_write_leaves_no_return_at_work(world):
    await _bound_to_intake(world)
    await world.write("pause", item("add", attribute="pauses", fields={
        "start": "2027-03-08", "break_kind": "ordinary", "practice": "none", "contact": "unsaid"}))
    day = DAY + timedelta(days=3)
    line = render_summary(await _input(world, day=day), RunKind.CHAT).text.split("\n")[0]
    assert "set resumes_on of `brk-1` to 2027-03-11, as step `pause`; its steps go on from that day." in line
    back = await world.write("pause", item("set", attribute="pauses", key="brk-1", fields={"resumes_on": "2027-03-11"}),
                             run=world.run("t-2", days=3))
    assert not back.failed, back.text
    assert render_summary(await _input(world, day=day), RunKind.CHAT).steps == ("intake",)


async def test_an_open_sitting_of_a_held_box_anchors_before_the_steps(world):
    await _bound_to_intake(world)
    summary = render_summary(await _input(world, open_sittings=(sitting(),)), RunKind.CHAT)
    first, second = summary.text.split("\n")[:2]
    assert first == texts.sitting_anchor_line(toy.SESSION, "toy-session", False)
    assert second == texts.anchor_line("intake", "toy-intake", False)


async def test_a_common_step_has_no_anchor_line_and_with_nothing_written_the_start_is_at_work(world):
    summary = render_summary(await _input(world), RunKind.CHAT)
    assert summary.anchors == () and summary.steps == ("start",)
    assert summary.text.split("\n")[0] == texts.SUMMARY_HEADER


async def test_the_latest_calls_step_is_at_work_until_its_exit_is_written(world):
    await _bound_to_intake(world)
    call = await world.write("toy:retest_check", item("add", attribute="toy:kit", fields={"item": "toy pad"}))
    assert not call.failed
    assert render_summary(await _input(world), RunKind.CHAT).steps == ("toy:retest_check", "intake")
    exit_ = await world.write("toy:retest_check", item("set", attribute="toy:check_result", fields={"result": "flat"}))
    assert not exit_.failed
    assert render_summary(await _input(world), RunKind.CHAT).steps == ("intake",)


async def test_progress_counts_the_checklist_after_the_steps_last_exit(world):
    await _bound_to_intake(world)
    before = render_summary(await _input(world), RunKind.CHAT).text
    assert texts.progress_open("toy:drill", "") in before
    for side in ("left", "right"):
        answer = await world.write("intake", item("observe", kind="toy:drill", fields={"reps": 3, "side": side},
                                                  about=["toy:level"]))
        assert not answer.failed
    after = render_summary(await _input(world), RunKind.CHAT).text
    assert texts.progress_header("intake", True) in after
    assert texts.progress_done("toy:drill", "2 of 2") in after and "- toy:intake_done: done" in after
    section = _section(after, texts.progress_header("intake", True))     # the section alone, header to next section
    assert texts.progress_done("toy:drill", "2 of 2") in section and len(section) <= 800


async def test_evidence_before_the_steps_last_exit_does_not_count_again(world):
    await world.write("intake", item("observe", kind="toy:drill", fields={"reps": 3, "side": "left"},
                                     about=["toy:level"]))
    await _bound_to_intake(world)          # intake's exit: bound_for written by intake
    text = render_summary(await _input(world), RunKind.CHAT).text
    assert "- toy:drill: done" not in text and "toy:drill: open" in text


async def test_the_same_records_render_the_same_summary(world):
    await _bound_to_intake(world)
    await world.write("intake", item("add", attribute="toy:kit", fields={"item": "toy pad"}))
    one = render_summary(await _input(world, skill_names=("toy-intake",)), RunKind.CHAT)
    two = render_summary(await _input(world, skill_names=("toy-intake",)), RunKind.CHAT)
    assert one == two


async def test_the_policies_in_force_are_the_text_read_switches_and_none_without_one(world):
    plain = render_summary(await _input(world), RunKind.CHAT).text
    assert texts.POLICIES not in plain
    text = render_summary(await _input(world, switches=_TextSwitches()), RunKind.CHAT).text
    lines = text.split("\n")
    at = lines.index(texts.POLICIES)
    assert lines[at + 1] == "- `toy.bar`: toy criterion text"
    assert "day.ladder" not in text            # a code-read switch is never shown


async def test_a_later_attempt_opens_with_what_the_earlier_ones_recorded(world):
    text = render_summary(await _input(world, recorded=("val-1", "ev-1")), RunKind.CHAT).text
    assert texts.rerun_note(("val-1", "ev-1")) in text


async def test_a_reminders_and_a_call_reviews_rows_are_short_and_carry_no_progress(world):
    await _bound_to_intake(world)
    reminder = render_summary(await _input(world), RunKind.REMINDER)
    review = render_summary(await _input(world), RunKind.CALL_REVIEW)
    for summary in (reminder, review):
        assert summary.anchors == () and "progress of" not in summary.text
        assert summary.text.split("\n")[0] == texts.SUMMARY_HEADER
    assert len(reminder.text) < len(render_summary(await _input(world), RunKind.CHAT).text)


async def test_a_call_review_carries_the_types_sections_within_their_budgets(world):
    await world.write("intake", item("add", attribute="toy:kit", fields={"item": "toy pad"}))
    review = render_summary(await _input(world), RunKind.CALL_REVIEW)
    assert review.text.split("\n")[-1].endswith("kit toy pad") and review.cut == ()
    for n in range(40):
        await world.write("intake", item("add", attribute="toy:kit", fields={"item": f"toy item {n:02d} " + "x" * 20}))
    assert render_summary(await _input(world), RunKind.CALL_REVIEW).cut == ("toy:gear",)


async def test_a_type_section_over_its_budget_is_cut_and_named(world):
    for n in range(40):
        await world.write("intake", item("add", attribute="toy:kit", fields={"item": f"toy item {n:02d} " + "x" * 20}))
    summary = render_summary(await _input(world), RunKind.CHAT)
    assert summary.cut == ("toy:gear",)
    assert texts.section_cut("toy:gear", 400) in summary.text
    uncut = render_summary(await _input(world), RunKind.CHAT, uncut=True)
    assert uncut.cut == () and "toy item 39" in uncut.text


async def test_a_filled_toy_programme_stays_under_the_summary_budget(world):
    await _bound_to_intake(world)
    writes = [item("add", attribute="goals", fields={"what": f"toy goal {n}"}) for n in range(4)]
    writes += [item("add", attribute="how_coached", value=f"toy wish {n}") for n in range(3)]
    writes += [item("observe", kind="toy:drill", fields={"reps": n, "side": "left"}, about=["toy:level"])
               for n in range(3)]
    for one in writes:
        assert not (await world.write("intake", one)).failed
    summary = render_summary(await _input(world, open_sittings=(sitting(),), recorded=("val-1",)), RunKind.CHAT)
    assert len(summary.text) <= 6000 and "toy wish 2" in summary.text


async def test_a_re_intake_starts_open_though_the_last_intake_placed_the_belief(world):
    """Review (P12, §5.3.7 item 5, §7.7): intake's window is the current epoch, so a standing belief placed in the
    earlier intake shows `open` in a re-intake, never `done`."""
    await _bound_to_intake(world)
    placed = await world.write("intake", item("set", attribute="toy:level", fields={"grade": 2}, standing="stated"))
    assert not placed.failed
    assert "- toy:level: done" in render_summary(await _input(world), RunKind.CHAT).text
    for days, step, bound in ((1, "intake", "toy:retest_check"), (2, "toy:retest_check", "intake")):
        world.clock.day(1)
        answer = await world.write(step, item("set", attribute="bound_for", value=bound), run=world.run(days=days))
        assert not answer.failed
    text = render_summary(await _input(world), RunKind.CHAT).text
    assert "- toy:level: open" in text and "- toy:level: done" not in text


def _section(text: str, header: str) -> str:
    """The lines of one section: from its header to the line before the next section's opening line."""
    lines = text.split("\n")
    at = lines.index(header)
    openers = (texts.WITH_CLIENT, texts.COMING_UP, "progress of ", "today: ")
    end = next((i for i in range(at + 1, len(lines)) if lines[i].startswith(openers)), len(lines))
    return "\n".join(lines[at:end])


# ----------------------------------------------------------------------------- fix round: bounds, quoting, notes

def _long_intake(inp):
    """The toy descriptor with an intake checklist far longer than the progress budget (still one registration
    accepts), plus a free-text item."""
    from src.domain.coaching.extension.steps import ChecklistItem, ChecklistKind, StepUse
    d = inp.descriptor
    items = (ChecklistItem(ChecklistKind.ATTRIBUTE, "self_view"),
             *(ChecklistItem(ChecklistKind.EVIDENCE, "toy:drill", key=f"toy:kind_{n:02d}_with_a_long_name", count=3)
               for n in range(40)))          # a declared kind, as registration requires; long keys make long lines
    uses = tuple(StepUse("intake", "toy-intake", checklist=items) if u.step == "intake" else u for u in d.steps.uses)
    return replace(inp, descriptor=replace(d, steps=replace(d.steps, uses=uses)))


async def test_a_long_progress_section_alone_is_cut_at_1000_with_its_cut_line(world):
    await _bound_to_intake(world)
    summary = render_summary(_long_intake(await _input(world)), RunKind.CHAT)
    section = _section(summary.text, texts.progress_header("intake", True))
    assert 900 < len(section) <= 1000 and "progress of intake" in summary.cut
    assert section.split("\n")[-1].startswith("section `progress of intake` was cut")
    whole = render_summary(_long_intake(await _input(world)), RunKind.CHAT, uncut=True).text
    assert "toy:kind_39_with_a_long_name" in whole and "toy:kind_39_with_a_long_name" not in section


async def test_a_large_programme_stays_under_6000_its_lists_cut_and_now_md_whole(world):
    await _bound_to_intake(world)
    for n in range(60):
        goal = await world.write("intake", item("add", attribute="goals",
                                                fields={"what": f"toy goal {n:02d} " + "x" * 60, "date": "2027-06-01"}))
        wish = await world.write("intake", item("add", attribute="how_coached", value=f"toy wish {n:02d} " + "y" * 60))
        assert not goal.failed and not wish.failed, (goal.text, wish.text)
    sittings = tuple(sitting(seq=n) for n in range(1, 30))
    inp = _long_intake(await _input(world, open_sittings=sittings, recorded=tuple(f"val-{n}" for n in range(300))))
    summary = render_summary(inp, RunKind.CHAT)
    assert len(summary.text) < 6000
    assert {"with the client", "re-run note", "progress of intake"} <= set(summary.cut)
    assert "section `with the client` was cut" in summary.text
    [here] = [line for line in summary.text.split("\n") if line.startswith(texts.OPEN_SITTING)]     # of 29, the last
    assert sittings[-1].envelope.id in here and texts.COMING_UP not in summary.text
    assert summary.text.split("\n")[0].startswith("open sitting of")          # anchor lines are never cut
    assert sum(1 for line in summary.text.split("\n") if line.startswith(("step at work", "open sitting of"))) == 30
    assert "toy wish 00" in render_summary(inp, RunKind.CHAT, uncut=True).text and "toy wish 00" not in summary.text
    assert "toy wish 59" in summary.text                                      # the newest stands, the oldest goes
    outside = replace(inp, open_sittings=())                    # the dates ahead stand while no sitting is open
    summary = render_summary(outside, RunKind.CHAT)
    assert len(summary.text) < 6000
    assert {"with the client", "coming up", "re-run note", "progress of intake"} <= set(summary.cut)
    for section in ("with the client", "coming up"):
        assert f"section `{section}` was cut" in summary.text
    whole = render_summary(outside, RunKind.CHAT, uncut=True).text
    assert "toy wish 59" in whole and "toy goal 59" in whole
    assert "toy wish 00" not in summary.text and "toy goal 59" not in summary.text


async def test_the_next_line_is_quoted_whole_and_other_values_keep_the_cap(world):
    long = "toy " * 60
    summary = render_summary(await _input(world, unit_in_progress=True, next_line=("u1:l1", {"what": long, "n": 3})),
                             RunKind.CHAT)
    [line] = [x for x in summary.text.split("\n") if x.startswith(texts.NEXT_LINE)]
    assert line == f'{texts.NEXT_LINE} u1:l1 · what: "{long.strip()}" · n: 3'
    reminder = render_summary(await _input(world, unit_in_progress=True, next_line=("u1:l1", {"what": long})),
                              RunKind.REMINDER)
    assert f'{texts.NEXT_LINE} "{long.strip()[:80]}"' in reminder.text.split("\n")      # the reminder's is capped
    await world.write("intake", item("set", attribute="direction", value=long))
    assert "direction:" not in render_summary(await _input(world), RunKind.CHAT).text    # no step at work writes by it
    assert not (await world.write("plan", item("note", topic="footing", text="toy note"))).failed    # now one does
    capped = render_summary(await _input(world), RunKind.CHAT).text.split("\n")
    assert f'direction: "{long.strip()[:80]}"' in capped


async def test_a_done_progress_value_is_quoted_on_one_line(world):
    await _bound_to_intake(world)
    await world.write("intake", item("set", attribute="self_view", value="toy view\ntoday: forged line"))
    text = render_summary(_long_intake(await _input(world)), RunKind.CHAT).text
    assert '- self_view: done ("toy view today: forged line")' in text
    assert sum(1 for line in text.split("\n") if line.startswith("today:")) == 1


async def test_a_note_only_call_puts_its_step_at_work(world):
    await _bound_to_intake(world)
    note = await world.write("toy:retest_check", item("note", topic="footing", text="toy note text"))
    assert not note.failed
    assert render_summary(await _input(world), RunKind.CHAT).steps == ("toy:retest_check", "intake")
    await world.write("toy:retest_check", item("set", attribute="toy:check_result", fields={"result": "flat"}))
    assert render_summary(await _input(world), RunKind.CHAT).steps == ("intake",)


# ----------------------------------------------------------------------------- rows the progress and position read

async def test_a_placed_belief_concluded_as_not_shown_reads_not_shown_and_settles_the_beliefs_exit(world):
    """Only a concluding step keeps a standing (`effective_standing`): the retest concludes `toy:level` as not shown
    in this epoch, and intake's progress reads it so."""
    await _bound_to_intake(world)
    answer = await world.write("toy:retest_check", item("set", attribute="toy:level", fields={"grade": 1},
                                                        standing="not_shown"))
    assert not answer.failed
    text = render_summary(await _input(world), RunKind.CHAT).text
    assert texts.progress_not_shown("toy:level") in text.split("\n")
    assert texts.progress_exit_beliefs(True) in text.split("\n")


async def test_evidence_counts_only_from_a_source_its_kind_takes_and_of_a_kind_the_type_declares(world):
    """§5.3.7 item 4: a checklist's evidence counts by its kind's sources and modalities; a stored record of another
    source, or of a kind this version of the type no longer declares, is no progress."""
    from src.domain.coaching.records import EvidenceSource
    from tests.support.coaching_store_kit import drill
    await _bound_to_intake(world)
    good = (drill("ev-1", minute=1), drill("ev-2", minute=2))
    quoted = tuple(replace(d, source=EvidenceSource(kind="turn_quote", turn_ids=("t-1",), span=(0, 9))) for d in good)
    gone = tuple(replace(d, evidence_kind="toy:gone") for d in good)
    done = texts.progress_done("toy:drill", "2 of 2")
    assert done in render_summary(await _input(world, evidence=good), RunKind.CHAT).text.split("\n")
    for evidence in (quoted, gone):
        lines = render_summary(await _input(world, evidence=evidence), RunKind.CHAT).text.split("\n")
        assert done not in lines and any(line.startswith("- toy:drill: open") for line in lines)


async def test_without_an_intake_fact_the_intake_exit_is_the_placed_beliefs_alone(world):
    from src.domain.coaching.step_at_work import progress
    inp = await _input(world)
    bare = replace(inp.descriptor, steps=replace(inp.descriptor.steps, intake_complete=None))
    exits = [i.name for i in progress("intake", bare, inp.facts, inp.epoch, (), None) if i.exit]
    assert exits == ["placed beliefs"]
    assert [i.name for i in progress("intake", inp.descriptor, inp.facts, inp.epoch, (), None) if i.exit] == \
        ["placed beliefs", "toy:intake_done"]


async def test_a_box_not_held_has_no_anchor_and_a_held_box_whose_text_is_loaded_says_so(world):
    from tests.support.coaching_store_kit import sitting as open_sitting
    checkin = render_summary(await _input(world, open_sittings=(open_sitting(box=toy.CHECKIN),)), RunKind.CHAT)
    assert checkin.anchors == () and checkin.text.split("\n")[0] == texts.SUMMARY_HEADER
    loaded = render_summary(await _input(world, open_sittings=(open_sitting(),), skill_names=("toy-session",)),
                            RunKind.CHAT)
    assert loaded.text.split("\n")[0] == texts.sitting_anchor_line(toy.SESSION, "toy-session", True)


async def test_a_step_on_the_common_text_has_no_anchor_line(world):
    placed = await world.write("intake", item("set", attribute="toy:level", fields={"grade": 1}, standing="stated"))
    assert not placed.failed
    assert not (await world.write("intake", item("set", attribute="bound_for", value="start"))).failed
    summary = render_summary(await _input(world), RunKind.CHAT)
    assert summary.steps == ("start",) and summary.anchors == ()


async def test_a_trial_sitting_names_its_line_as_written(world):
    from src.domain.coaching.names import TRIAL_LINE
    trial = replace(sitting(), line=TRIAL_LINE)
    [line] = [x for x in render_summary(await _input(world, open_sittings=(trial,)), RunKind.CHAT).text.split("\n")
              if x.startswith(texts.OPEN_SITTING)]
    assert f" · line {TRIAL_LINE} · " in line


async def test_coming_up_holds_open_dated_entries_from_today_and_no_ended_reached_or_past_one(world):
    from datetime import date
    from src.domain.coaching.names import EVENTS, GOALS_ATTR, SITUATIONS
    from tests.support.coaching_store_kit import value
    later = date(2027, 4, 2)
    values = {GOALS_ATTR: (value("val-1", GOALS_ATTR, {"what": "toy goal open", "date": later}, key="goal-1"),
                           value("val-2", GOALS_ATTR, {"what": "toy goal met", "date": later, "outcome": "reached"},
                                 key="goal-2")),
              SITUATIONS: (value("val-3", SITUATIONS, {"value": "toy move", "date": later}, key="sit-1",
                                 status="ended"),),
              EVENTS: (value("val-4", EVENTS, {"value": "toy fair", "date": date(2027, 3, 1)}, key="ev-1"),
                       value("val-5", EVENTS, {"value": "toy show", "date": DAY}, key="ev-2"))}
    inp = await _input(world)
    text = render_summary(replace(inp, facts=replace(inp.facts, values=values)), RunKind.CHAT).text.split("\n")
    at = text.index(texts.COMING_UP)
    rows = [line for line in text[at + 1:] if line.startswith("- 2027")]
    assert [r.split(" ")[1:4] for r in rows] == [["2027-03-08", EVENTS, "ev-2"], ["2027-04-02", GOALS_ATTR, "goal-1"]]


async def test_the_ids_line_names_the_plans_in_force_the_version_under_check_and_the_unit(world):
    from src.domain.coaching.names import PROGRAMME_PLAN, UNIT, UNIT_PLAN_ATTR
    from tests.support.coaching_store_kit import value
    values = {PROGRAMME_PLAN: (value("val-1", PROGRAMME_PLAN, {"plan": "plan-1", "version": 2}),),
              UNIT_PLAN_ATTR: (value("val-2", UNIT_PLAN_ATTR, {"plan": "plan-2", "version": 1, "under_check": 2}),),
              UNIT: (value("val-3", UNIT, {"id": "u1", "attempt": 1, "kind": "block"}),)}
    inp = await _input(world, epoch="epoch-1")
    text = render_summary(replace(inp, facts=replace(inp.facts, values=values)), RunKind.CHAT).text.split("\n")
    assert (f"{texts.IDS} {PROGRAMME_PLAN} plan-1 v2 · {UNIT_PLAN_ATTR} plan-2 v1 under_check v2 · unit u1 · "
            f"epoch {inp.epoch}") in text


async def test_a_unit_in_progress_with_no_line_left_says_so_and_skipped_records_are_counted(world):
    text = render_summary(await _input(world, unit_in_progress=True, skipped=3), RunKind.CHAT).text.split("\n")
    assert texts.NO_NEXT_LINE in text and texts.skipped_line(3) in text


async def test_after_the_last_line_the_units_end_comes_next_with_its_text(world):
    from src.domain.coaching.extension.steps import StepUse
    inp = await _input(world, unit_in_progress=True)
    lines = render_summary(inp, RunKind.CHAT).text.split("\n")
    assert lines[lines.index(texts.NO_NEXT_LINE) + 1] == "the unit's end comes next, written by step `unit_end`."
    steps = replace(inp.descriptor.steps, uses=inp.descriptor.steps.uses + (StepUse("unit_end", "toy-unit-end"),))
    own = replace(inp, descriptor=replace(inp.descriptor, steps=steps))
    assert "call `use_skill toy-unit-end`" in render_summary(own, RunKind.CHAT).text
    shown = render_summary(replace(own, skill_names=("toy-unit-end",)), RunKind.CHAT).text
    assert "`toy-unit-end`, is shown above" in shown and "use_skill toy-unit-end" not in shown
    page = render_summary(own, RunKind.CHAT, uncut=True).text
    assert "the unit's end comes next" in page and "toy-unit-end" not in page


async def test_the_next_line_names_the_text_a_sitting_is_run_by_until_one_opens(world):
    """The open sitting's own line names it from then on; in a pause none opens, and a page has no conversation."""
    from src.domain.coaching.breaks import Contact, PauseSpan, Practice
    span = PauseSpan("brk-1", DAY, "ordinary", Practice.NONE, Contact.UNSAID)
    inp = await _input(world, unit_in_progress=True, next_line=("u1:l1", {"what": "toy line"}))
    lines = render_summary(inp, RunKind.CHAT).text.split("\n")
    assert lines[lines.index(f'{texts.NEXT_LINE} u1:l1 · what: "toy line"') + 1] == texts.sitting_text_line(
        "toy-session", False)
    shown = render_summary(replace(inp, skill_names=("toy-session",)), RunKind.CHAT).text
    assert texts.sitting_text_line("toy-session", True) in shown and "use_skill toy-session" not in shown
    opened = render_summary(replace(inp, open_sittings=(sitting(),)), RunKind.CHAT).text
    assert "The text to run it by" not in opened
    paused = replace(inp, facts=replace(inp.facts, spans=(span,)))
    for text in (render_summary(paused, RunKind.CHAT).text, render_summary(inp, RunKind.CHAT, uncut=True).text,
                 render_summary(replace(inp, next_line=None), RunKind.CHAT).text,
                 render_summary(inp, RunKind.REMINDER).text, render_summary(inp, RunKind.DAY_MESSAGE).text):
        assert "toy-session" not in text


async def test_a_type_whose_boxes_make_no_sitting_with_a_text_names_none(world):
    inp = await _input(world, unit_in_progress=True, next_line=("u1:l1", {"what": "toy line"}))
    bare = replace(inp, descriptor=replace(inp.descriptor, boxes=tuple(replace(b, texts=()) for b in inp.descriptor.boxes)))
    assert "The text to run it by" not in render_summary(bare, RunKind.CHAT).text


async def test_a_list_in_the_next_line_reads_as_its_entries(world):
    line = {"items": ("G001", "G002"), "roles": ["new", "review"]}
    inp = await _input(world, unit_in_progress=True, next_line=("u1:l1", line))
    assert f'{texts.NEXT_LINE} u1:l1 · items: "G001, G002" · roles: "new, review"' in render_summary(
        inp, RunKind.CHAT).text.split("\n")
    assert "items: G001, G002 · roles: new, review" in render_summary(inp, RunKind.CHAT, uncut=True).text


async def test_the_open_re_plan_triggers_are_shown_whole_until_taken_and_cut_at_their_budget(world):
    long = "toy reason of the plan " + "x" * 90
    for text in (long, "toy second reason"):
        assert not (await world.write("review", item("add", attribute="replan_trigger", value=text))).failed
    lines = render_summary(await _input(world), RunKind.CHAT).text.split("\n")
    at = lines.index(texts.open_triggers(["trig-1", "trig-2"]))
    assert lines[at + 1:at + 3] == [f'- trig-1: "{long}"', '- trig-2: "toy second reason"']
    took = await world.write("review", item("set", attribute="last_replan", fields={"mode": "review", "triggers": ["trig-1"]}))
    assert not took.failed, took.text
    text = render_summary(await _input(world), RunKind.CHAT).text
    assert texts.open_triggers(["trig-2"]) in text and "toy reason of the plan" not in text
    for n in range(6):
        await world.write("review", item("add", attribute="replan_trigger", value=f"toy reason {n} " + "y" * 90))
    many = render_summary(await _input(world), RunKind.CHAT)
    assert "open re-plan triggers" in many.cut
    assert texts.section_cut("open re-plan triggers", 600, "characters") in many.text
    assert "trig-8" in many.text and "toy reason 5" not in many.text        # every id stands, a cut text is told of
    assert "toy reason 5" in render_summary(await _input(world), RunKind.CHAT, uncut=True).text


async def test_a_re_plan_trigger_called_off_is_no_longer_open(world):
    assert not (await world.write("review", item("add", attribute="replan_trigger", value="toy reason"))).failed
    off = await world.write("client_message", item("set", attribute="replan_trigger", key="trig-1",
                                                   fields={"status": "ended"}))
    assert not off.failed, off.text
    assert "re-plan trigger" not in render_summary(await _input(world), RunKind.CHAT).text


async def test_an_empty_section_is_never_cut_when_the_fixed_lines_fill_the_room(world):
    """A next line is shown whole (§5.3.4), so it can take the room; a list section with lines is then cut to its
    one line, and a section with nothing to show adds no cut line."""
    await _bound_to_intake(world)
    assert not (await world.write("intake", item("add", attribute="goals", fields={
        "what": "toy goal", "date": "2027-06-01"}))).failed
    huge = {"what": "toy " * 1500}
    summary = render_summary(await _input(world, unit_in_progress=True, next_line=("u1:l1", huge)), RunKind.CHAT)
    assert huge["what"].strip() in summary.text
    assert "coming up" in summary.cut and "section `coming up` was cut" in summary.text and "toy goal" not in summary.text
    for empty in ("with the client", "the last sittings", "the next line"):
        assert empty not in summary.cut and f"section `{empty}`" not in summary.text


async def test_a_day_message_with_no_unit_in_progress_is_its_header_and_today_with_the_status(world):
    await _bound_to_intake(world)
    summary = render_summary(await _input(world), RunKind.DAY_MESSAGE)
    lines = summary.text.split("\n")
    assert lines[0] == texts.SUMMARY_HEADER and len(lines) == 2
    assert lines[1].startswith("today: ") and " · status active · " in lines[1]
    assert summary.anchors == () and texts.progress_header("intake", True) not in summary.text
    assert not any(line.startswith(texts.NEXT_LINE) for line in lines)      # no unit in progress


# ----------------------------------------------------------------------------- plan_check's exit row (P14)


async def test_plan_check_is_at_work_until_every_finding_is_answered_and_its_exit_row_counts_them(world):
    await world.write("plan", programme_item())
    await findings_in(world, "find-1", "find-2")
    await world.write("plan_check", item("set", attribute="finding", key="find-1", value="accepted"))
    inp = await _input(world)
    summary = render_summary(inp, RunKind.CHAT)
    assert "plan_check" in summary.steps and texts.progress_exit_findings(1, 2) in summary.text
    await world.write("plan_check", item("set", attribute="finding", key="find-2", value="rejected",
                                         why="the toy block covers it"))
    done = await _input(world)
    assert done.check is not None and done.check.every_answered
    assert "plan_check" not in render_summary(done, RunKind.CHAT).steps     # every finding answered: its exit


async def test_plan_checks_exit_row_says_the_findings_are_not_in_while_the_check_is_pending(world):
    await world.write("plan", programme_item())
    await world.write("plan_check", item("note", topic="check", text="toy note while pending"))
    summary = render_summary(await _input(world), RunKind.CHAT)
    assert "plan_check" in summary.steps and texts.progress_exit_findings_not_in() in summary.text


async def test_once_the_cycle_closed_the_reader_reads_no_findings_and_the_version_in_force_is_the_exit(
        world, monkeypatch):
    await world.write("plan", programme_item())
    await findings_in(world)
    await world.write("plan", item("set", attribute="programme_plan", value="plan-1"))
    kinds = []
    records_on = world.store.records_on

    async def spy(user_id, slug, kind, since):
        kinds.append(kind)
        return await records_on(user_id, slug, kind, since)

    monkeypatch.setattr(world.store, "records_on", spy)
    inp = await _input(world)
    assert RecordKind.PLAN_FINDING not in kinds and inp.check is not None and inp.check.findings == ()
    in_force = await world.current("programme_plan")
    exit_ = inp.facts.anchors["finding/"].by_step["plan_check"]
    assert exit_.id == in_force.envelope.id


async def test_a_day_message_carries_the_next_line_cut_and_the_engagement(world):
    await world.write("sitting", item("set", attribute="engagement", value="toy keen"))
    summary = render_summary(await _input(world, next_line=("u1:l1", {"what": "toy stand"})), RunKind.DAY_MESSAGE)
    lines = summary.text.split("\n")
    assert any(line.startswith(texts.NEXT_LINE) and "toy stand" in line for line in lines)
    assert any(line.startswith("HOW") and 'engagement "toy keen"' in line for line in lines)


async def test_an_open_sitting_of_the_intake_is_run_by_the_intakes_text_and_the_state_names_no_other(world):
    await _bound_to_intake(world)
    trial = replace(sitting(), line="trial")
    intake = render_summary(await _input(world, open_sittings=(trial,)), RunKind.CHAT)
    assert [(a.name, a.skill) for a in intake.anchors] == [("intake", "toy-intake")]
    assert "toy-session" not in intake.text
    inp = await _input(world, open_sittings=(trial,))
    bound = replace(inp.facts.value("bound_for"), fields={"value": "sitting"})      # the step moved on, the sitting did not
    moved = render_summary(replace(inp, facts=replace(inp.facts, anchors={}, latest_evidence={}, values={
        **inp.facts.values, "bound_for": (bound,)})), RunKind.CHAT)
    assert [(a.name, a.skill) for a in moved.anchors] == [("box:toy:session", "toy-intake")]


async def test_a_sitting_of_the_intake_of_a_type_with_no_text_for_it_keeps_its_boxs(world):
    inp = await _input(world, open_sittings=(replace(sitting(), line="trial"),))
    steps = replace(inp.descriptor.steps, uses=tuple(u for u in inp.descriptor.steps.uses if u.step != "intake"))
    bare = render_summary(replace(inp, descriptor=replace(inp.descriptor, steps=steps)), RunKind.CHAT)
    assert [(a.name, a.skill) for a in bare.anchors] == [("box:toy:session", "toy-session")]
