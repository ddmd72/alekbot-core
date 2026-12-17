"""The learning clock's lesson offer (`services/learning_clock_service.py` over `domain/learning_lesson_offer.py`): on a
round day with no words due, one line offering the next lesson when one is owed and the clock's last message was
answered; the round's line naming the next block; the topics left waiting riding both. The world is the clock test's
own (`test_learning_clock_service.World`): the real project store over `EvalDb`, the in-memory workspace, a recording
notifier. Words are written by the record tool's own code, so their clocks and blocks are real."""
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from src.adapters.filesystem_project_template_loader import load_project_packages
from src.composition.project_setup import PROJECT_PACKAGES_ROOT
from src.domain.learner_record_write import write_learner_record
from src.domain.learning_clock_texts import comeback_line, lesson_offer_line, round_line
from src.domain.learning_lesson_offer import WaitingTopic
from src.domain.project import Project, ProjectSessionState
from src.domain.project_fold_inputs import project_file_path
from src.domain.project_template import RegistryRole
from tests.unit.services.test_learning_clock_service import (NOON, PROFILE, SETTING, SLUG, TEMPLATE, TODAY, USER, WORDS,
                                                             World)

TOPICS = TEMPLATE.ledgers_with_role(RegistryRole.BLOCKS)[0]
PHARMACY, CAFE = "At Farmácia Exemplo", "At Café Andorinha"
MAP = (f"B1 · {PHARMACY} · Asking for vitamin C · -\n"
       f"B2 · {CAFE} · Ordering a coffee · -\n")
SKELETON_PASSPORT = "## Passport\nWritten by code at the first fold."


class Learner:
    """The clock world with the learner's last owner turn, topics.md and words written with their blocks."""

    def __init__(self, owner_day: Optional[date], topics: Optional[str] = MAP, state: Optional[str] = None) -> None:
        self.world = World()
        self.owner_day, self.topics, self.state = owner_day, topics, state
        self.words = ""

    async def start(self) -> "Learner":
        day = self.owner_day
        at = datetime(day.year, day.month, day.day, 12, tzinfo=timezone.utc) if day else None
        assert await self.world.store.create_project(Project(
            user_id=USER, slug=SLUG, template="learning", execution=SETTING, provenance_key="amber-falcon-river",
            created_at=NOON - timedelta(days=60), session=ProjectSessionState(last_finished_owner_turn_started_at=at)))
        profile = write_learner_record(TEMPLATE, PROFILE, "", "", dict(op="add", language="de", window_start="08:00"),
                                       today=TODAY).text
        self.world.workspace.seed(USER, project_file_path(SLUG, PROFILE.path), profile)
        if self.topics is not None:
            self.world.workspace.seed(USER, project_file_path(SLUG, TOPICS.path), self.topics)
        if self.state is not None:
            self.world.workspace.seed(USER, project_file_path(SLUG, "state.md"), self.state)
        return self

    def phrase(self, word: str, block: str, added: date, answered: Optional[date] = TODAY) -> None:
        """A phrase of `block` added on `added`; answered (pass) on `answered`, so it is not due that day."""
        out = write_learner_record(TEMPLATE, WORDS, self.words, "", dict(op="add", word=word, block=block),
                                   today=added, blocks_text=self.topics)
        assert out.written, out.message
        self.words = out.text
        if answered is not None:
            done = write_learner_record(TEMPLATE, WORDS, self.words, "",
                                        dict(op="update", id=out.record_id, result="pass"), today=answered)
            assert done.written, done.message
            self.words = done.text
        self.world.workspace.seed(USER, project_file_path(SLUG, WORDS.path), self.words)

    async def tick(self, at: datetime = NOON) -> dict:
        return await self.world.service.tick(at)

    @property
    def lines(self):
        return [line for call in self.world.notifier.calls for line in call["turn_event"].lines]

    async def last_sent_on(self) -> Optional[date]:
        clock = (await self.world.store.get_project(USER, SLUG)).clock
        return clock.last_sent_on if clock is not None else None


async def _learner(owner_days_ago: Optional[int], **kw) -> Learner:
    return await Learner(TODAY - timedelta(days=owner_days_ago) if owner_days_ago is not None else None, **kw).start()


async def test_a_day_with_nothing_due_offers_the_next_block_when_the_learner_was_active_three_days_ago():
    learner = await _learner(3)
    learner.phrase("phrase one", "B1", date(2026, 12, 1))
    counts = await learner.tick()
    assert counts["raised"] == 1
    assert learner.lines == [lesson_offer_line("Asking for vitamin C", PHARMACY)]
    assert await learner.last_sent_on() == TODAY


async def test_four_days_of_silence_owe_no_lesson():
    learner = await _learner(4)
    learner.phrase("phrase one", "B1", date(2026, 12, 1))
    counts = await learner.tick()
    assert learner.world.notifier.calls == [] and counts["skipped"] == 1 and await learner.last_sent_on() is None


async def test_a_lesson_added_today_owes_nothing():
    learner = await _learner(0)
    learner.phrase("phrase one", "B1", TODAY)
    await learner.tick()
    assert learner.world.notifier.calls == []


async def test_an_unanswered_clock_message_holds_the_offer_until_the_learner_is_active_again():
    held = await _learner(2)
    held.phrase("phrase one", "B1", date(2026, 12, 1))
    assert await held.world.store.record_clock_sent(USER, SLUG, TODAY - timedelta(days=1))
    await held.tick()
    assert held.world.notifier.calls == []
    answered = await _learner(1)                     # active on the day the last message went out
    answered.phrase("phrase one", "B1", date(2026, 12, 1))
    assert await answered.world.store.record_clock_sent(USER, SLUG, TODAY - timedelta(days=1))
    await answered.tick()
    assert answered.lines == [lesson_offer_line("Asking for vitamin C", PHARMACY)]


async def test_an_offer_left_unanswered_is_not_repeated_the_next_day():
    learner = await _learner(1)
    learner.phrase("phrase one", "B1", date(2026, 12, 1))
    await learner.tick()
    assert learner.lines == [lesson_offer_line("Asking for vitamin C", PHARMACY)]
    learner.words = ""                                  # the next day's words: again none due
    learner.phrase("phrase one", "B1", date(2026, 12, 1), answered=TODAY + timedelta(days=1))
    await learner.tick(NOON + timedelta(days=1))
    assert len(learner.world.notifier.calls) == 1 and await learner.last_sent_on() == TODAY


async def test_no_topic_map_gets_no_offer():
    # The start assessment: the plan waits for the learner, and no reminder comes.
    learner = await _learner(1, topics=None)
    counts = await learner.tick()
    assert learner.world.notifier.calls == [] and counts["skipped"] == 1 and await learner.last_sent_on() is None


async def test_after_an_unanswered_offer_the_next_round_proposes_no_lesson():
    learner = await _learner(1)
    learner.phrase("phrase one", "B1", date(2026, 12, 1))
    await learner.tick()
    assert learner.lines == [lesson_offer_line("Asking for vitamin C", PHARMACY)]
    learner.words = ""                                  # the next day: one word due, the learner silent since
    learner.phrase("phrase one", "B1", date(2026, 12, 1), answered=None)
    await learner.tick(NOON + timedelta(days=1))
    assert learner.lines[1:] == [round_line(1)]
    assert await learner.last_sent_on() == TODAY + timedelta(days=1)


async def test_a_map_whose_every_block_is_closed_owes_nothing():
    learner = await _learner(1, topics=f"B1 · {PHARMACY} · Asking for vitamin C · complete\n"
                                       f"B2 · {CAFE} · Ordering a coffee · dropped\n")
    learner.phrase("phrase one", "B1", date(2026, 12, 1))
    await learner.tick()
    assert learner.world.notifier.calls == []


async def test_a_paused_project_gets_no_offer():
    skeleton = load_project_packages(PROJECT_PACKAGES_ROOT).types["learning"].skeleton["state.md"]
    assert SKELETON_PASSPORT in skeleton
    paused = skeleton.replace(SKELETON_PASSPORT, "## Passport\nname: vokabeln\ntype: learning\nstatus: paused\n"
                                                 "last fold: 2026-12-01")
    learner = await _learner(1, state=paused)
    learner.phrase("phrase one", "B1", date(2026, 12, 1))
    counts = await learner.tick()
    assert learner.world.notifier.calls == [] and counts["raised"] == 0


async def test_the_comeback_day_is_unchanged():
    learner = await _learner(7)
    learner.phrase("phrase one", "B1", date(2026, 12, 1))
    await learner.tick()
    assert learner.lines == [comeback_line(TODAY - timedelta(days=7), 7)]
    assert await learner.last_sent_on() is None


async def test_a_round_names_the_next_block_and_records_its_day():
    learner = await _learner(1)
    learner.phrase("phrase one", "B1", date(2026, 12, 1), answered=None)       # due
    await learner.tick()
    assert learner.lines == [round_line(1, ("Asking for vitamin C", PHARMACY))]
    assert await learner.last_sent_on() == TODAY


async def test_a_round_without_a_map_keeps_todays_line():
    learner = await _learner(1, topics=None)
    learner.world.word("Haus")
    await learner.tick()
    assert learner.lines == [round_line(1)]


async def test_a_topic_idle_seven_days_rides_the_offer_and_one_idle_six_days_does_not():
    learner = await _learner(1)
    learner.phrase("phrase one", "B1", date(2026, 12, 8))
    learner.phrase("phrase two", "B2", TODAY - timedelta(days=7))
    await learner.tick()
    assert learner.lines == [lesson_offer_line("Asking for vitamin C", PHARMACY,
                                               (WaitingTopic(CAFE, 7, "Ordering a coffee"),))]
    six = await _learner(1)
    six.phrase("phrase one", "B1", date(2026, 12, 8))
    six.phrase("phrase two", "B2", TODAY - timedelta(days=6))
    await six.tick()
    assert six.lines == [lesson_offer_line("Asking for vitamin C", PHARMACY)]
