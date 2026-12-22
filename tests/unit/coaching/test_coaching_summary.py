"""The turn summary (COACHING_PLATFORM_RFC §5.3.4, §5.3.7): `render_summary` over what the programme reader reads of
the toy's programme in the store kit, after real writes through the write tool. The anchor lines come first and name
whether the step's text is in this generation; the steps at work are the bound-for step and the latest call's step
until its exit; the progress section counts the step's checklist after its last exit; the policies in force are the
`reader: text` switches; a reminder's and a call review's rows are short. Every value is invented."""
from dataclasses import dataclass, field, replace

import pytest

from src.domain.coaching import summary_texts as texts
from src.domain.coaching.summary import RunKind, render_summary
from src.domain.coaching.switches import TEXT, Switches
from src.services.coaching.programme_reader import ProgrammeReader
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import SLUG, USER, sitting
from tests.unit.coaching.write_world import DAY, REGISTRY, World, item


@dataclass(frozen=True)
class _TextSwitches(Switches):
    """The kernel's switches with one criterion a text applies (none of the kernel's own is `reader: text` yet)."""

    toy_bar: str = field(default="toy criterion text", metadata={"id": "toy.bar", "reader": TEXT})


@pytest.fixture
async def world(kit_db):
    w = World(kit_db)
    await w.root()
    return w


async def _input(world: World, **over):
    reader = ProgrammeReader(world.store, REGISTRY, {toy.PACKAGE: world.services})
    inp = await reader.read(USER, SLUG, toy.PACKAGE, DAY, DAY)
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


async def test_an_open_sitting_of_a_held_box_anchors_before_the_steps(world):
    await _bound_to_intake(world)
    summary = render_summary(await _input(world, open_sittings=(sitting(),)), RunKind.CHAT)
    first, second = summary.text.split("\n")[:2]
    assert first == texts.sitting_anchor_line(toy.SESSION, "toy-session", False)
    assert second == texts.anchor_line("intake", "toy-intake", False)


async def test_a_common_step_has_no_anchor_line_and_no_programme_binding_means_no_step_at_work(world):
    summary = render_summary(await _input(world), RunKind.CHAT)
    assert summary.anchors == () and summary.steps == ()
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
