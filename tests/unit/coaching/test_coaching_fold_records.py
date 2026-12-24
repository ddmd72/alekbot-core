"""What a programme gives the fold of its project's conversation, and the day code puts on what the fold leaves
(`services/coaching/fold_records.py`, `domain/coaching/fold_view.py`; COACHING_PLATFORM_RFC §5.7 hook 8): the hook as
composition builds it over the store kit, on the toy whose sittings, called practices, open with a plan. Every value is
invented."""
import logging
import time
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

import pytest

from src.composition.coaching_setup import coaching_fold_records
from src.domain.coaching.extension.dues import CardKind, RankedCard
from src.domain.coaching.fold_view import handoff
from src.domain.coaching.names import KernelCloser, Outcome, SittingStatus
from src.domain.coaching.registry import CoachingRegistry, TypeRegistration
from src.domain.coaching.run_kind import RunKind
from src.domain.coaching.store_calls import SittingChange
from src.domain.coaching.validation import TypeAssets
from src.domain.coaching_hooks import FoldMoment, FoldRecords, no_fold_records
from src.services.coaching import fold_records as service
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import SLUG, USER
from tests.unit.coaching.test_coaching_sitting_plan_service import KEY, PLANNED, PlannedWorld, part
from tests.unit.coaching.write_world import DAY, MORNING, ZONE

PROJECT = SimpleNamespace(slug=SLUG, template=toy.PACKAGE)
FACTS = "EVERY FACT CODE COUNTS FOR A HINT AND THAT HOLDS NOW"
MONDAY, TUESDAY, WEDNESDAY = DAY, DAY + timedelta(days=1), DAY + timedelta(days=2)


@pytest.fixture
async def world(kit_db):
    made = PlannedWorld(kit_db)
    await made.root()
    await made.unit({"what": "toy stand", "sides": ["left"]}, {"what": "toy hop", "sides": ["right"]})
    return made


async def _records(world, *, since=None, days=0, registry=PLANNED, hours=0.0, project=PROJECT):
    moment = FoldMoment(MORNING + timedelta(days=days, hours=hours), since, ZONE)
    return await coaching_fold_records(registry, world.store, world.reader)(USER, project, moment)


async def _closed_by(world, closer, at, key=KEY):
    await world.store.sitting_conditional(USER, SLUG, key, SittingStatus.OPEN, lambda stored, _: SittingChange(
        replace(stored, status=SittingStatus.CLOSED, closed_at=at, closed_by=closer, outcome=Outcome.DONE)))


def _counting(*cards):
    d = toy.planned_descriptor()
    return CoachingRegistry.build([TypeRegistration(replace(d, dues=replace(d.dues, cards=cards)),
                                                    assets=TypeAssets(toy.SKILLS, toy.TEXTS))])


# ----------------------------------------------------------------------------- the block


async def test_no_registered_type_gives_the_no_op_and_another_projects_type_costs_no_read(world):
    assert coaching_fold_records(CoachingRegistry.build([]), world.store, world.reader) is no_fold_records
    world.kit.meter.take()
    assert await _records(world, project=SimpleNamespace(slug=SLUG, template="journal")) == FoldRecords()
    assert world.kit.meter.take() == 0


async def test_a_project_with_no_programme_gives_nothing(kit_db):
    assert await _records(PlannedWorld(kit_db), project=SimpleNamespace(slug="toy-other", template=toy.PACKAGE)) == FoldRecords()


async def test_an_open_sitting_is_shown_part_by_part_as_the_records_show_it_to_the_coach(world):
    await world.begin()
    text = (await _records(world)).text
    assert text.startswith(f"What the record of this programme holds at this fold, on {DAY} (Mon), read by code a moment ago.")
    assert "The record has a practice held in this session." in text and "THE LAST PRACTICE" not in text
    assert text.count("THE PLAN OF THIS PRACTICE, u1:l1") == 1 and "p2 hop: does the hop once · right" in text
    assert text.index("What the records show") < text.index("THE PLAN OF THIS PRACTICE") < text.index(FACTS)


async def test_the_last_sitting_stands_with_its_plan_and_its_day_when_none_is_open(world):
    await world.begin()
    await _closed_by(world, "toy:close", MORNING + timedelta(minutes=30))
    text = (await _records(world, days=1)).text
    last = next(line for line in text.split("\n") if line.startswith("THE LAST PRACTICE"))
    assert KEY in last and f"Mon {DAY}" in last and "line u1:l1" in last and "closed 09:30" in last
    assert text.index("THE LAST PRACTICE") < text.index("p1 stand: does the stand once") < text.index("What the records show")


async def test_every_fact_that_holds_is_given_of_every_kind_of_run_and_beyond_what_a_run_is_handed(world):
    def kind(n):
        return CardKind(f"toy:k{n}", lambda facts: RankedCard(f"toy:k{n}", f"cards/k{n}.md"), f"cards/k{n}.md", f"toy fact {n}",
                        (RunKind.DAY_MESSAGE,) if n % 2 else (RunKind.CHAT,))
    text = (await _records(world, registry=_counting(*(kind(n) for n in range(9))))).text
    assert text.split(FACTS)[1].split("\n")[1:] == [f"- toy:k{n}: toy fact {n}" for n in range(9)]


async def test_with_no_fact_the_block_says_so(world):
    assert (await _records(world, registry=_counting())).text.endswith("\nnone")


async def test_a_kind_that_fails_or_is_late_is_logged_and_the_others_are_given(world, monkeypatch, caplog):
    monkeypatch.setattr(service, "CARD_SECONDS", 0.05)

    def broken(facts):
        raise RuntimeError("toy failure")

    def late(facts):
        time.sleep(0.2)

    cards = [CardKind(f"toy:{name}", found, f"cards/{name}.md", "toy fact", (RunKind.CHAT,)) for name, found in (
        ("broken", broken), ("late", late), ("good", lambda facts: RankedCard("toy:good", "cards/good.md")))]
    with caplog.at_level(logging.ERROR):
        text = (await _records(world, registry=_counting(*cards))).text
    assert text.split(FACTS)[1].split("\n")[1:] == ["- toy:good: toy fact"]
    assert [name for name in ("toy:broken", "toy:late") if name in caplog.text] == ["toy:broken", "toy:late"]


async def test_records_that_cannot_be_read_are_said_so_and_a_status_that_stands_is_kept(world, monkeypatch, caplog):
    await world.begin()
    kept = handoff(MONDAY, True, "practice")("", "Toy status.")

    async def down(*args, **kwargs):
        raise RuntimeError("toy store down")
    monkeypatch.setattr(world.store, "read_projection", down)
    with caplog.at_level(logging.ERROR):
        found = await _records(world, days=1)
    assert "could not be read at this fold" in found.text and "THE PLAN" not in found.text and FACTS not in found.text
    assert found.handoff(kept, "Toy words of the day.").startswith(kept + "\n\n")
    assert "toy store down" in caplog.text


async def test_a_record_that_does_not_render_is_told_as_unread_and_the_status_is_kept(world, monkeypatch, caplog):
    def broken(*args, **kwargs):
        raise ValueError("toy rendering")
    monkeypatch.setattr(service, "fold_text", broken)
    with caplog.at_level(logging.ERROR):
        found = await _records(world)
    assert "could not be read at this fold" in found.text and "toy rendering" in caplog.text
    assert found.handoff(MONDAYS, "Toy words.").startswith(MONDAYS + "\n\n")


async def test_the_kinds_that_were_not_counted_are_named_above_the_facts(world, caplog):
    def broken(facts):
        raise RuntimeError("toy failure")
    text = (await _records(world, registry=_counting(CardKind("toy:broken", broken, "cards/broken.md", "toy fact",
                                                              (RunKind.CHAT,))))).text
    named = "These could not be counted at this fold, so the list below says nothing of them: toy:broken"
    assert text.index(named) < text.index(FACTS)
    assert "could not be counted" not in (await _records(world, registry=_counting())).text


# ----------------------------------------------------------------------------- held in the session or not


def _day_of(records):
    return records.handoff("", "Toy words.").split("\n")[0]


async def test_a_sitting_counts_as_held_in_the_session_its_opening_a_change_or_its_close_fell_in(world):
    await world.begin()
    opened = (await world.store.open_sittings(USER, SLUG)).records[0].opened_at
    assert "Status of the practice" in _day_of(await _records(world))                    # the project's first session
    assert "Status of the practice" in _day_of(await _records(world, since=opened - timedelta(minutes=1)))
    after = opened + timedelta(minutes=1)
    assert "Status" not in _day_of(await _records(world, since=after))
    changed = await world.change(why="toy reason", parts=[part("lean", "left")])
    assert not isinstance(changed, str), changed
    assert "Status of the practice" in _day_of(await _records(world, since=after))


async def test_a_sitting_the_clients_word_closed_was_held_and_one_the_days_end_closed_was_not(world):
    await world.begin()
    later = MORNING + timedelta(hours=3)
    await _closed_by(world, KernelCloser.DAY_END.value, later)
    assert "Status" not in _day_of(await _records(world, since=later - timedelta(minutes=1)))
    await world.begin(turn="t-two", line=world.line("u1:l2"), days=1)
    [again] = (await world.store.open_sittings(USER, SLUG)).records
    late = MORNING + timedelta(days=1, hours=3)
    await _closed_by(world, "toy:close", late, key=again.envelope.id)
    assert "Status of the practice" in _day_of(await _records(world, days=1, since=late - timedelta(minutes=1)))


async def test_the_day_is_the_clients_past_midnight_until_their_day_ends(world):
    await world.begin()
    assert f"{MONDAY} (Mon)" in _day_of(await _records(world, hours=16.5))        # 01:30 on Tuesday in Berlin
    assert f"{TUESDAY} (Tue)" in _day_of(await _records(world, hours=20))         # 05:00


# ----------------------------------------------------------------------------- how the section is stored


def _section(day, held, former, written):
    return handoff(day, held, "practice")(former, written)


MONDAYS = _section(MONDAY, True, "", "He stands.\n\nHe wavers on the left.")


def test_a_status_stands_under_the_day_of_its_fold_and_replaces_all_that_stood_there():
    assert MONDAYS.split("\n", 1)[1] == "He stands.\n\nHe wavers on the left."
    assert MONDAYS.startswith(f"Status of the practice as of {MONDAY} (Mon)")
    later = _section(TUESDAY, False, MONDAYS, "He asked for Friday.")
    assert _section(WEDNESDAY, True, later, "He hops.") == _section(WEDNESDAY, True, "", "He hops.")


def test_folds_with_no_sitting_between_keep_the_status_and_its_day_and_replace_only_what_stands_beneath():
    once = _section(TUESDAY, False, MONDAYS, "He asked for Friday.")
    assert once.startswith(MONDAYS + "\n\n") and once.endswith(f"as of {TUESDAY} (Tue):\nHe asked for Friday.")
    twice = _section(WEDNESDAY, False, once, "Friday is agreed.")
    assert twice == _section(WEDNESDAY, False, MONDAYS, "Friday is agreed.")
    assert "Tue" not in twice and twice.count("Status of the practice") == 1


def test_what_the_fold_copied_of_the_section_stands_once():
    once = _section(TUESDAY, False, MONDAYS, "He asked for Friday.")
    assert _section(TUESDAY, False, MONDAYS, once) == once                               # the whole section as it would stand
    body = MONDAYS.split("\n", 1)[1]
    assert _section(TUESDAY, False, MONDAYS, f"{body}\n\nHe asked for Friday.") == once
    assert _section(TUESDAY, True, MONDAYS, MONDAYS) == _section(TUESDAY, True, "", body)
    assert _section(TUESDAY, False, MONDAYS, MONDAYS) == MONDAYS                         # it has nothing to add


def test_before_the_first_status_the_words_stand_under_the_day_of_the_fold():
    plain = _section(MONDAY, False, "Toy skeleton text.", "Toy news of the first day.")
    assert plain == f"As of {MONDAY} (Mon), when the conversation was condensed:\nToy news of the first day."
    assert _section(TUESDAY, False, plain, "Toy news of the second day.") == (
        f"As of {TUESDAY} (Tue), when the conversation was condensed:\nToy news of the second day.")


def test_a_line_that_only_looks_like_a_head_is_the_folds_own():
    own = "Status of the plan: open.\nAs of today he stands."
    assert _section(MONDAY, True, "", own).endswith(own)


def test_an_answer_that_says_nothing_gets_no_day_so_the_host_refuses_it_and_the_status_stays():
    for nothing in ("", " \n", MONDAYS.split("\n", 1)[0]):
        assert _section(TUESDAY, True, MONDAYS, nothing) == ""
        assert _section(TUESDAY, False, "Toy skeleton text.", nothing) == ""
        assert _section(TUESDAY, False, MONDAYS, nothing) == MONDAYS


def test_words_of_a_fold_with_no_record_to_read_claim_nothing_of_a_sitting_and_the_next_fold_knows_them():
    unread = _section(TUESDAY, None, MONDAYS, "He hopped.")
    assert unread.startswith(MONDAYS + "\n\n") and unread.endswith(":\nHe hopped.")
    assert "it is not known whether a practice was held" in unread and "with no practice on record" not in unread
    assert _section(WEDNESDAY, False, unread, "Friday is agreed.") == _section(WEDNESDAY, False, MONDAYS, "Friday is agreed.")
    assert _section(TUESDAY, None, MONDAYS, unread) == unread
