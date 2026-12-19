"""The code signals pending at the start of a Learning run (`services/learning_signal_reader.py`): worked out from the
project's words file on the learner's day, nothing stored, so a fact not taken up is found again on the next run and
one handled in the file is not. Words are written by the record tool's own code (`write_learner_record`)."""
from datetime import date, datetime, timedelta, timezone

from src.adapters.filesystem_project_template_loader import load_project_packages
from src.composition.project_setup import PROJECT_PACKAGES_ROOT
from src.domain.learner_record_write import write_learner_record
from src.domain.learning_signal import SignalKind
from src.domain.project_fold_inputs import project_file_path
from src.domain.project_registry import read_registry
from src.domain.project_template import ProjectType, RegistryRole
from src.services.learning_journal_writer import LearningJournalWriter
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

        self.reader = LearningSignalReader(template_of, self.store, self.sessions, LearningJournalWriter(self.store))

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


# ------------------------------------------------------------------------------------------------ the session
# The same read gives the project's open session (`learning_state_layer.md` §4.3): the record's, with the 7-day close
# applied once, conditionally, and its journal rows written only when the close applied.

from src.domain.learning_session import LESSON_KIND, new_session  # noqa: E402

BLOCKS = TEMPLATE.ledgers_with_role(RegistryRole.BLOCKS)[0]
JOURNAL = TEMPLATE.ledgers_with_role(RegistryRole.JOURNAL)[0]
TOPICS = "B1 · Topic one · Block one · open\n"
JOURNAL_PATH = project_file_path(SLUG, JOURNAL.path)
GROUP = new_session("first meeting with a grammar form", "the garden group meeting needs questions",
                    ["explain", "practice"], "G09c", NOW - timedelta(days=6))


def _lesson(world: World) -> None:
    """Three phrases of block B1 added in a chat lesson on DAY."""
    for n in (1, 2, 3):
        out = write_learner_record(TEMPLATE, WORDS, world.text, "", {"op": "add", "word": f"phrase {n}",
                                                                     "meaning": f"meaning {n}", "block": "B1"},
                                   today=DAY, blocks_text=TOPICS)
        assert out.written, out.message
        world.text = out.text
    world.store.seed(USER, project_file_path(SLUG, WORDS.path), world.text)
    world.store.seed(USER, project_file_path(SLUG, BLOCKS.path), TOPICS)


def _journal(world: World) -> str:
    return world.store.live_text(USER, JOURNAL_PATH) if world.store.versions_of(USER, JOURNAL_PATH) else ""


async def test_an_open_session_within_six_days_is_read_and_nothing_is_closed():
    world = World()
    world.sessions.session = GROUP                                                   # its last step 6 days ago
    start = await world.reader.run_start(USER, SLUG, DAY, NOW)
    assert start.session == GROUP and start.session_read and start.lesson_open is False
    assert world.sessions.writes == [] and _journal(world) == ""


async def test_a_session_seven_days_without_a_step_is_closed_by_code_with_its_note_row():
    world = World()
    world.sessions.session = new_session(GROUP.kind, GROUP.why, GROUP.plan, GROUP.item, NOW - timedelta(days=7))
    start = await world.reader.run_start(USER, SLUG, DAY, NOW)
    assert start.session is None and start.session_read and world.sessions.session is None
    rows = [r for r in read_registry(_journal(world), JOURNAL) if r.fields]
    assert [(r.fields["about"], r.fields["entry"]) for r in rows] == [(
        "note", 'session "first meeting with a grammar form" on G09c closed by code: no step for 7 days; '
                'the work recorded stays')]


async def test_a_lesson_session_closed_by_code_also_gets_its_own_row_never_the_sheet_sent_form():
    world = World()
    _lesson(world)
    world.sessions.session = new_session(LESSON_KIND, "", [], "B1", NOW - timedelta(days=9))
    start = await world.reader.run_start(USER, SLUG, DAY, NOW)
    assert start.session is None and start.lesson_open is False
    rows = [(r.fields["about"], r.fields["entry"]) for r in read_registry(_journal(world), JOURNAL) if r.fields]
    assert rows == [
        ("note", 'session "lesson" on B1 closed by code: no step for 9 days; the work recorded stays'),
        ("lesson", "lesson of B1 Block one on 2026-12-10 closed by code: no step for 9 days")]
    assert "its sheet sent" not in _journal(world)


async def test_a_session_that_moved_since_the_read_is_not_closed_and_writes_no_row():
    world = World()
    stale = new_session(GROUP.kind, GROUP.why, GROUP.plan, GROUP.item, NOW - timedelta(days=8))
    world.sessions.session = stale
    real = world.sessions.get_project
    calls = []

    async def get_project(user_id, slug):
        project = await real(user_id, slug)
        if not calls:                      # a learner turn lands after the first read
            calls.append(1)
            world.sessions.move_under_the_run(new_session(stale.kind, stale.why, stale.plan, stale.item, NOW))
        return project

    world.sessions.get_project = get_project
    start = await world.reader.run_start(USER, SLUG, DAY, NOW)
    assert start.session_read and start.session.last_learner_turn_at == NOW        # what the record holds now
    assert world.sessions.writes == [] and _journal(world) == ""


async def test_a_failed_record_read_is_not_read_never_none_and_the_signals_stay():
    world = World()
    leech = world.leech("phrase one", date(2026, 12, 5))
    world.sessions.fail_reads = True
    start = await world.reader.run_start(USER, SLUG, DAY, NOW)
    assert start.session is None and start.session_read is False and start.lesson_open is None
    assert [(s.kind, s.subject) for s in start.signals] == [(SignalKind.WORD_LEECH, leech)]


async def test_a_project_without_a_record_or_a_reader_without_one_is_not_read():
    world = World()
    world.sessions.exists = False
    assert (await world.reader.run_start(USER, SLUG, DAY, NOW)).session_read is False
    assert (await World(GOAL).reader.run_start(USER, "shed", DAY, NOW)).session_read is False
    world.reader._sessions = None
    assert (await world.reader.run_start(USER, SLUG, DAY, NOW)).session_read is False


async def test_a_failed_journal_write_after_the_close_is_logged_and_never_raised(caplog):
    world = World()
    world.sessions.session = new_session(GROUP.kind, GROUP.why, GROUP.plan, GROUP.item, NOW - timedelta(days=8))
    world.store.read = _raise_on(world.store.read, JOURNAL_PATH)

    start = await world.reader.run_start(USER, SLUG, DAY, NOW)
    assert start.session is None and start.session_read and world.sessions.session is None   # closed all the same
    assert any(r.levelname == "ERROR" and "journal rows were not written" in r.message for r in caplog.records)


def _raise_on(real, path):
    async def read(user_id, p, *args, **kwargs):
        if p == path:
            raise OSError("the store is down")
        return await real(user_id, p, *args, **kwargs)
    return read


async def test_an_open_lesson_session_is_the_one_source_of_an_open_lesson():
    world = World()
    world.sessions.session = new_session(LESSON_KIND, "", [], "B1", NOW - timedelta(days=1))
    start = await world.reader.run_start(USER, SLUG, DAY, NOW)
    assert start.lesson_open is True and start.at == NOW
    world.sessions.session = None
    assert (await world.reader.run_start(USER, SLUG, DAY, NOW)).lesson_open is False


# ------------------------------------------------------------------------------------------ the state's inputs
# The same read gathers what the Learning state block shows: the map, targets, topics, profile and words files in
# parallel, the session and the clock from the record. A source that fails is its own `unread` entry, never "none".

from src.domain.course_map import COURSE_MAP_FILE  # noqa: E402
from src.domain.learning_clock_state import LearningClockState  # noqa: E402
from src.domain.learning_state_inputs import LearningStateSource  # noqa: E402

TARGETS = TEMPLATE.ledgers_with_role(RegistryRole.TARGETS)[0]
PROFILE = TEMPLATE.ledgers_with_role(RegistryRole.PROFILE)[0]
MAP = "## Grammar\n- G01 · greeting forms · correct from A1\n  - 2026-12-01 · passed · shown\n"


def _seed(world: World, path: str, text: str) -> None:
    world.store.seed(USER, project_file_path(SLUG, path), text)


async def test_the_state_inputs_hold_the_map_targets_topics_profile_words_and_the_session():
    world = World()
    _lesson(world)
    _seed(world, COURSE_MAP_FILE, MAP)
    _seed(world, TARGETS.path, "T1 · G01 · why: the group meeting\n")
    profile = ""
    for day, modes in ((date(2026, 12, 1), "slow pace"), (date(2026, 12, 10), "normal pace")):
        out = write_learner_record(TEMPLATE, PROFILE, profile, "", {"op": "add", "language": "Spanish", "modes": modes},
                                   today=day)
        assert out.written, out.message
        profile = out.text
    _seed(world, PROFILE.path, profile)
    world.sessions.session = GROUP
    state = (await world.reader.run_start(USER, SLUG, DAY, NOW)).state
    assert state.today == DAY and state.now == NOW and state.unread == frozenset()
    assert state.course_map.item_ids == ("G01",) and [r.record_id for r in state.targets] == ["T1"]
    assert [b.record_id for b in state.blocks] == ["B1"] and len(state.phrases) == 3 and len(state.words) == 3
    assert state.modes_in_force == ("2026-12-01 slow pace", "2026-12-10 normal pace")
    assert state.session == GROUP and state.round_sent_today is False


async def test_a_project_without_files_has_an_empty_state_and_nothing_unread():
    state = (await World().reader.run_start(USER, SLUG, DAY, NOW)).state
    assert state.course_map is None and state.targets == () and state.words == () and state.modes_in_force == ()
    assert state.unread == frozenset()


async def test_the_clocks_last_sent_day_says_whether_todays_round_went_out():
    world = World()
    real = world.sessions.get_project

    async def with_clock(user_id, slug):
        project = await real(user_id, slug)
        return project.model_copy(update={"clock": LearningClockState(last_sent_on=DAY)})

    world.sessions.get_project = with_clock
    assert (await world.reader.run_start(USER, SLUG, DAY, NOW)).state.round_sent_today is True


async def test_each_failed_read_is_its_own_unread_source_and_a_warning(caplog):
    for source, path in ((LearningStateSource.COURSE_MAP, COURSE_MAP_FILE), (LearningStateSource.TARGETS, TARGETS.path),
                         (LearningStateSource.TOPICS, BLOCKS.path), (LearningStateSource.PROFILE, PROFILE.path),
                         (LearningStateSource.WORDS, WORDS.path)):
        world = World()
        world.store.read = _raise_on(world.store.read, project_file_path(SLUG, path))
        caplog.clear()
        state = (await world.reader.run_start(USER, SLUG, DAY, NOW)).state
        assert state.unread == frozenset({source}), source
        assert any(r.levelname == "WARNING" and path in r.message for r in caplog.records)


async def test_a_map_that_does_not_parse_is_unread_and_a_failed_record_read_is_the_record_unread():
    world = World()
    _seed(world, COURSE_MAP_FILE, "## Grammar\nno items here\n")
    assert (await world.reader.run_start(USER, SLUG, DAY, NOW)).state.unread == {LearningStateSource.COURSE_MAP}
    world = World()
    world.sessions.fail_reads = True
    state = (await world.reader.run_start(USER, SLUG, DAY, NOW)).state
    assert state.unread == {LearningStateSource.RECORD} and state.session is None


async def test_a_failed_template_read_names_every_source_unread(caplog):
    world = World()

    async def broken(user_id, slug):
        raise OSError("the template source is down")

    world.reader._template_of = broken
    start = await world.reader.run_start(USER, SLUG, DAY, NOW)
    assert start.state.unread == frozenset(LearningStateSource) and start.signals == ()
    assert "template was not read" in caplog.text


async def test_a_project_without_a_words_ledger_has_no_state():
    assert (await World(GOAL).reader.run_start(USER, "shed", DAY, NOW)).state is None


async def test_a_close_with_no_journal_writer_is_logged_and_the_session_is_still_closed(caplog):
    world = World()
    world.reader._journal_writer = None
    world.sessions.session = new_session(GROUP.kind, GROUP.why, GROUP.plan, GROUP.item, NOW - timedelta(days=8))
    start = await world.reader.run_start(USER, SLUG, DAY, NOW)
    assert start.session is None and start.session_read and _journal(world) == ""
    assert any("closed by code with no journal row" in r.message for r in caplog.records)


async def test_an_expired_session_is_not_closed_when_words_md_was_not_read_and_the_next_run_closes_it_with_its_rows():
    world = World()
    _lesson(world)
    world.sessions.session = new_session(LESSON_KIND, "", [], "B1", NOW - timedelta(days=9))
    real = world.store.read
    world.store.read = _raise_on(real, project_file_path(SLUG, WORDS.path))
    start = await world.reader.run_start(USER, SLUG, DAY, NOW)
    assert start.session is not None and start.session_read and world.sessions.writes == [] and _journal(world) == ""
    assert start.state.unread == {LearningStateSource.WORDS}
    world.store.read = real
    again = await world.reader.run_start(USER, SLUG, DAY, NOW)
    assert again.session is None and world.sessions.session is None
    assert [r.fields["about"] for r in read_registry(_journal(world), JOURNAL) if r.fields] == ["note", "lesson"]


# ------------------------------------------------------------------------------------- the map feeds the finders too
# A grammar form with two rounds that ended another_round a fortnight apart is a target-stuck fact; a map that does
# not parse gives none and is named unread.

STUCK_MAP = ("## Grammar\n- G01 · a test form · correct from A1\n"
             "  - 2026-11-02 · another_round · a test reason\n  - 2026-11-16 · another_round · a test reason\n")


async def test_a_stuck_item_in_the_course_map_is_a_pending_target_stuck_fact():
    world = World()
    _seed(world, COURSE_MAP_FILE, STUCK_MAP)
    start = await world.reader.run_start(USER, SLUG, DAY, NOW)      # no words file at all: the map still counts
    assert [(s.kind, s.subject) for s in start.signals] == [(SignalKind.TARGET_STUCK, "G01")]
    assert start.signals[0].fact.startswith('item G01 "a test form" (a grammar form): 2 rounds in a row')


async def test_a_map_that_does_not_parse_gives_no_target_stuck_fact_and_is_unread():
    world = World()
    _lesson(world)
    _seed(world, COURSE_MAP_FILE, "no part holds an item here\n")
    start = await world.reader.run_start(USER, SLUG, DAY, NOW)
    assert start.signals == () and LearningStateSource.COURSE_MAP in start.state.unread
