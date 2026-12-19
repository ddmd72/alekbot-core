"""The code signals pending at the start of a Learning run (`services/learning_signal_reader.py`): worked out from the
project's words file on the learner's day, nothing stored, so a fact not taken up is found again on the next run and
one handled in the file is not. Words are written by the record tool's own code (`write_learner_record`)."""
from datetime import date, datetime, timedelta, timezone

from src.adapters.filesystem_project_template_loader import load_project_packages
from src.composition.project_setup import PROJECT_PACKAGES_ROOT
from src.domain.learner_record_write import write_learner_record
from src.domain.learning_signal import SignalKind
from src.domain.project_fold_inputs import project_file_path
from src.domain.project_template import ProjectType, RegistryRole
from src.services.learning_signal_reader import LearningSignalReader
from tests.support.fake_session_records import FakeSessionRecords
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

SLUG = "vokabeln"
USER = "u1"
DAY = date(2026, 12, 10)
NOW = datetime(2026, 12, 10, 18, 0, tzinfo=timezone.utc)
TEMPLATE = load_project_packages(PROJECT_PACKAGES_ROOT).compose(SLUG, ProjectType.LEARNING, [])
GOAL = load_project_packages(PROJECT_PACKAGES_ROOT).compose("shed", ProjectType.GOAL, [])
WORDS = TEMPLATE.ledgers_with_role(RegistryRole.WORDS)[0]


class World:
    def __init__(self, template=TEMPLATE) -> None:
        self.store = InMemoryWorkspaceStore()
        self.sessions = FakeSessionRecords()
        self.text = ""

        async def template_of(user_id: str, slug: str):
            return template

        self.reader = LearningSignalReader(template_of, self.store, self.sessions)

    def write(self, day: date, **args) -> str:
        out = write_learner_record(TEMPLATE, WORDS, self.text, "", args, today=day)
        assert out.written, out.message
        self.text = out.text
        self.store.seed(USER, project_file_path(SLUG, WORDS.path), self.text)
        return out.record_id

    def leech(self, word: str, first_pass: date) -> str:
        record_id = self.write(first_pass - timedelta(days=1), op="add", word=word)
        self.write(first_pass, op="update", id=record_id, result="pass")
        for offset in (1, 2, 3):
            self.write(first_pass + timedelta(days=offset), op="update", id=record_id, result="fail")
        return record_id


async def test_a_leech_in_the_words_file_is_pending_and_offered_again_on_the_next_run_until_handled():
    world = World()
    tisch = world.leech("Tisch", date(2026, 12, 5))
    first = await world.reader.pending(USER, SLUG, DAY, NOW)
    assert [(s.kind, s.subject) for s in first] == [(SignalKind.WORD_LEECH, tisch)]
    assert await world.reader.pending(USER, SLUG, DAY + timedelta(days=1), NOW) == first    # not taken up: offered again
    world.write(DAY + timedelta(days=1), op="reset", id=tisch, measure="back to the first step")
    assert await world.reader.pending(USER, SLUG, DAY + timedelta(days=2), NOW) == ()        # handled in the file: closed


async def test_no_words_file_or_no_words_ledger_has_nothing_pending():
    assert await World().reader.pending(USER, SLUG, DAY, NOW) == ()
    assert await World(GOAL).reader.pending(USER, "shed", DAY, NOW) == ()


# ------------------------------------------------------------------------------------------------ the lesson's state
# The same read gives whether the latest lesson is open (owner 2026-12-17): open while journal.md holds no closing row
# for it, the row code writes when the lesson's sheet is sent; a journal that cannot be read leaves it unknown.

from src.domain.learner_record_write import lesson_row, send_sheet_result  # noqa: E402

BLOCKS = TEMPLATE.ledgers_with_role(RegistryRole.BLOCKS)[0]
JOURNAL = TEMPLATE.ledgers_with_role(RegistryRole.JOURNAL)[0]
TOPICS = "B1 · Topic one · Block one · open\n"


def _lesson(world: World) -> None:
    """Three phrases of block B1 added in a chat lesson on DAY."""
    for n in (1, 2, 3):
        out = write_learner_record(TEMPLATE, WORDS, world.text, "", {"op": "add", "word": f"phrase {n}",
                                                                     "meaning": f"meaning {n}", "block": "B1"},
                                   today=DAY, blocks_text=TOPICS)
        assert out.written, out.message
        world.text = out.text
    world.store.seed(USER, project_file_path(SLUG, WORDS.path), world.text)


def _close(world: World) -> None:
    """The lesson's sheet sent: code's journal row for it."""
    _, sheet = send_sheet_result(WORDS, world.text, BLOCKS, TOPICS, {"op": "send_sheet", "scope": "lesson"}, DAY)
    assert sheet is not None
    row = lesson_row(TEMPLATE, JOURNAL, "", "", sheet, BLOCKS, TOPICS, DAY)
    assert row is not None and row.written
    world.store.seed(USER, project_file_path(SLUG, JOURNAL.path), row.text)


async def test_a_lesson_is_open_until_its_sheet_is_sent():
    world = World()
    _lesson(world)
    assert (await world.reader.run_start(USER, SLUG, DAY)).lesson_open is True        # no journal yet: open
    _close(world)
    assert (await world.reader.run_start(USER, SLUG, DAY)).lesson_open is False


async def test_no_lesson_phrase_is_no_open_lesson_and_another_type_knows_none():
    world = World()
    world.leech("phrase one", date(2026, 12, 5))                                       # a word with no block
    assert (await world.reader.run_start(USER, SLUG, DAY)).lesson_open is False
    assert (await World().reader.run_start(USER, SLUG, DAY)).lesson_open is False      # no words file
    assert (await World(GOAL).reader.run_start(USER, "shed", DAY)).lesson_open is None


async def test_a_failed_journal_read_leaves_the_lesson_unknown_and_keeps_the_signals():
    world = World()
    leech = world.leech("phrase one", date(2026, 12, 5))
    _lesson(world)
    journal_path = project_file_path(SLUG, JOURNAL.path)
    real = world.store.read

    async def read(user_id, path, *args, **kwargs):
        if path == journal_path:
            raise OSError("the store is down")
        return await real(user_id, path, *args, **kwargs)

    world.store.read = read
    start = await world.reader.run_start(USER, SLUG, DAY)
    assert start.lesson_open is None
    assert [(s.kind, s.subject) for s in start.signals] == [(SignalKind.WORD_LEECH, leech)]
