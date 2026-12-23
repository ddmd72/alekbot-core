"""Evidence quoted from the file a run reads (COACHING_PLATFORM_RFC §5.3.1 "Quotes"): only a quote, found by the turn's
own exact match; known again by the file, the kind, the fields and the words, whatever turn or process reads the file; the
file's text in no record, no log and no context a specialist gets. Every value is invented."""
import logging
from datetime import date
from dataclasses import replace
from types import SimpleNamespace

import pytest

from src.adapters.firestore_coaching_store import FirestoreCoachingStore
from src.composition.coaching_setup import coaching_run_hooks
from src.domain.coaching import coaching_tool_texts as texts
from src.domain.coaching.extension.vocabulary import FieldKind, FieldSpec
from src.domain.coaching.quote import EMPTY_QUOTE, NO_FILE_MATCH, TWO_FILE_MATCHES
from src.domain.coaching.registry import CoachingRegistry, TypeRegistration
from src.domain.coaching.store_schema import StoreSchema
from src.domain.coaching.validation import TypeAssets
from src.domain.coaching_hooks import ProjectRun, ProjectView
from src.domain.project_turn_keys import RECORD_DAY_KEY, RUN_FILE_KEY, RunFile, run_file_of
from src.domain.turn_event import TURN_EVENT_KEY, TurnEvent
from src.domain.turn_identity import TURN_ID_CONTEXT_KEY
from src.infrastructure.agent_coordinator import _specialist_context
from src.services.coaching.write_service import CoachingWriteService
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import CLIENT_DAYS, PROJECTS, SLUG, USER
from tests.unit.coaching.write_world import DAY, World, item

FILE = "toy-file-7"
FILE_TEXT = "Toy line one.\nLeft was marked, and then left again.\nToy line three."
MARKED = "Left was marked,"


@pytest.fixture
async def world(kit_db):
    w = World(kit_db)
    await w.root()
    return w


def _run(world, turn="call-1", text=FILE_TEXT, file=FILE, **changes):
    days = changes.pop("days", 0)
    return replace(world.run(turn, text="", days=days), file_id=file, file_text=text, **changes)


def _swing(quote=MARKED, reps=9, side="left", **fields):
    return item("observe", kind="toy:swing", fields={"side": side, "reps": reps}, **({"quote": quote} if quote else {}),
                **fields)


async def test_a_quote_from_the_file_is_stored_as_the_file_has_it_with_the_file_and_no_turn(world):
    answer = await world.write("intake", _swing("left WAS marked", note="toy note"), run=_run(world))
    assert not answer.failed, answer.text
    ev = world.raw("coaching_evidence")["ev-1"]
    start = FILE_TEXT.index(MARKED)
    assert ev["source"] == {"kind": "file_quote", "modality": None, "turn_ids": [], "file": FILE,
                            "span": [start, start + len(MARKED)]}
    assert (ev["answer_text"], ev["asked_text"], ev["note"]) == (MARKED, "", "toy note")
    assert ev["turn"]["id"] == "call-1"                                   # the envelope still says which turn wrote it


@pytest.mark.parametrize("quote, reason", [
    ("", texts.FILE_NEEDS_QUOTE), ("Right was marked", NO_FILE_MATCH), ("left", TWO_FILE_MATCHES), ("...", EMPTY_QUOTE),
])
async def test_an_observation_with_no_quote_the_file_holds_once_is_refused(world, quote, reason):
    answer = await world.write("intake", _swing(quote), run=_run(world))
    assert answer.failed and reason in answer.text and world.raw("coaching_evidence") == {}


async def test_a_run_with_a_file_takes_nothing_from_its_turn(world):
    """The turn's own words are there and are not what is quoted; a kind that takes no file's quote is refused."""
    both = replace(_run(world), turn_text="Toy answer one.")
    assert NO_FILE_MATCH in (await world.write("intake", _swing("Toy answer one"), run=both)).text
    assert texts.FILE_NEEDS_QUOTE in (await world.write("intake", _swing(""), run=both)).text
    drill = await world.write("intake", item("observe", kind="toy:drill", fields={"reps": 9}, quote=MARKED), run=both)
    assert drill.failed and "file_quote" in drill.text and world.raw("coaching_evidence") == {}


async def test_the_same_quote_of_the_same_file_is_written_once_whatever_reads_it(world):
    await world.write("intake", _swing(), run=_run(world))
    fresh = CoachingWriteService(world.store, _registry(toy.descriptor()), world.dispatch.dispatch, clock=world.clock)
    for writes, turn in ((world.writes, "call-1"), (world.writes, "call-2"), (fresh, "call-3")):
        again = await writes.write(_run(world, turn), {"step": "intake", "records": [
            _swing("LEFT was marked", why="another reason", note="another note", as_="s"),
            item("note", topic="call", text="toy note", about=["$s"])]})
        assert texts.no_op_file("ev-1") in again.text and not again.failed
    assert list(world.raw("coaching_evidence")) == ["ev-1"]
    assert all(n["about"] == ["ev-1"] for n in world.raw("coaching_notes").values())        # the label still names it


@pytest.mark.parametrize("second, file", [
    (_swing(reps=8), FILE), (_swing("Toy line three"), FILE), (_swing(), "toy-file-8"),
    (item("observe", kind="toy:remark", fields={"text": "marked"}, quote=MARKED), FILE),
])
async def test_other_words_fields_kind_or_file_are_another_record(world, second, file):
    first = _swing()
    await world.write("intake", first, run=_run(world))
    answer = await world.write("intake", second, run=_run(world, "call-2", file=file))
    kinds_taken = toy.descriptor().vocabulary.evidence_kind(second["kind"]).sources
    assert answer.failed is ("file_quote" not in kinds_taken)
    assert len(world.raw("coaching_evidence")) == (1 if answer.failed else 2)


async def test_a_quote_longer_than_what_is_stored_is_known_again(world):
    long = " ".join(f"word{n}" for n in range(500))
    for turn in ("call-1", "call-2"):
        answer = await world.write("intake", _swing(long), run=_run(world, turn, text=f"Before. {long} After."))
        assert not answer.failed, answer.text
    [kept] = world.raw("coaching_evidence").values()
    assert len(kept["answer_text"]) <= 2000 < len(long)


async def test_the_file_read_again_on_a_later_day_is_known_by_the_day_it_is_about(world):
    """A call reviewed again days later: the run dates by the call's day, where the first review's records are."""
    await world.write("intake", _swing(), run=_run(world, record_day=DAY))
    await world.write("intake", _swing("Toy line one"), run=_run(world, "chat-9", file="toy-file-9", days=2))
    again = await world.write("intake", _swing(), run=_run(world, "call-2", days=5, record_day=DAY))
    assert texts.no_op_file("ev-1") in again.text and len(world.raw("coaching_evidence")) == 2


async def test_a_turns_quote_of_the_same_words_is_no_quote_of_the_file(world):
    await world.write("intake", _swing("", side="right"), run=world.run("t-1", text=MARKED))
    await world.write("intake", _swing(side="right"), run=_run(world))
    found = [(e["source"]["kind"], e["answer_text"], e["fields"]) for e in world.raw("coaching_evidence").values()]
    assert found == [("turn", MARKED, {"side": "right", "reps": 9}), ("file_quote", MARKED, {"side": "right", "reps": 9})]


async def test_only_a_run_with_a_file_reads_for_it(world):
    world.kit.meter.take()
    await world.write("intake", _swing("", side="right"), run=world.run("t-1"))
    plain = world.kit.meter.take()
    await world.write("intake", _swing(), run=_run(world))
    assert world.kit.meter.take() == plain + 1                 # the one swing of the day, which the turn wrote


def _registry(descriptor):
    return CoachingRegistry.build([TypeRegistration(descriptor, assets=TypeAssets(toy.SKILLS, toy.TEXTS))])


async def test_the_pack_version_code_adds_does_not_make_it_another_record(world):
    plain = toy.descriptor()
    kinds = tuple(replace(k, fields=k.fields + (FieldSpec("pack_version", FieldKind.INTEGER),))
                  if k.id == "toy:swing" else k for k in plain.vocabulary.evidence_kinds)
    versioned = replace(plain, vocabulary=replace(plain.vocabulary, evidence_kinds=kinds))
    store = FirestoreCoachingStore(world.kit.db, PROJECTS, CLIENT_DAYS, StoreSchema.of([versioned]))
    writes = CoachingWriteService(store, _registry(versioned), world.dispatch.dispatch, clock=world.clock)
    await writes.write(_run(world), {"step": "intake", "records": [_swing()]})
    world.kit.raw("coaching_evidence")["ev-1"]["fields"]["pack_version"] = 3
    again = await writes.write(_run(world, "call-2"), {"step": "intake", "records": [_swing()]})
    assert texts.no_op_file("ev-1") in again.text


# ----------------------------------------------------------------------------- the host's key

@pytest.mark.parametrize("value", [None, "toy text", {}, {"id": FILE}, {"id": " ", "text": "toy"}, {"id": FILE, "text": " "},
                                   {"id": 7, "text": "toy"}, {"id": FILE, "text": ["toy"]}])
def test_a_value_with_no_id_or_no_text_is_no_file(value):
    assert run_file_of(value) is None


def test_a_file_is_its_id_and_its_text_and_its_text_is_in_no_repr(world):
    assert run_file_of({"id": f" {FILE} ", "text": FILE_TEXT}) == RunFile(FILE, FILE_TEXT)
    assert "marked" not in repr(RunFile(FILE, FILE_TEXT)) and "marked" not in repr(_run(world))


async def _review(world, file, *records, owner=False):
    hooks = coaching_run_hooks(_registry(toy.descriptor()), world.store, {toy.PACKAGE: world.services})
    context = {TURN_ID_CONTEXT_KEY: "call-1", RECORD_DAY_KEY: "2027-03-08", RUN_FILE_KEY: file,
               "current_message_parts": [SimpleNamespace(text="Toy answer one.")]}
    start = await hooks.run_start(ProjectView(slug=SLUG, project_type=toy.PACKAGE), ProjectRun(
        user_id=USER, owner_present=owner, context=context, zone="Europe/Berlin", run_origin="notify", generation=3))
    answer = await start.handlers[texts.COACHING_TOOL](SimpleNamespace(
        name=texts.COACHING_TOOL, args={"step": "intake", "records": list(records)}))
    return start, answer


async def test_the_hosts_file_reaches_the_write_and_nothing_logs_or_stores_it_whole(world, caplog):
    caplog.set_level(logging.DEBUG)
    start, answer = await _review(world, {"id": FILE, "text": FILE_TEXT}, _swing(), _swing("right was marked"))
    ev = world.raw("coaching_evidence")["ev-1"]
    assert (ev["answer_text"], ev["source"]["file"], ev["on"]) == (MARKED, FILE, "2027-03-08")
    assert NO_FILE_MATCH in answer.result_str
    stored = str([c.docs for c in world.kit.db.cols.values()])
    assert MARKED in stored
    assert "line three" not in stored + caplog.text + " ".join(start.summary) + answer.result_str


async def test_a_file_that_does_not_read_is_logged_without_its_text_and_the_run_has_none(world, caplog):
    _, answer = await _review(world, {"id": "", "text": FILE_TEXT}, _swing())
    assert texts.TURN_TEXT_MISSING in answer.result_str and world.raw("coaching_evidence") == {}
    assert "the run's file has no id or no text" in caplog.text and "marked" not in caplog.text


@pytest.mark.parametrize("intent", ["search_web", "open_drive_file"])
def test_no_specialist_and_no_task_body_gets_the_file(intent):
    context = {"user_id": "u", RUN_FILE_KEY: {"id": FILE, "text": FILE_TEXT}}
    assert _specialist_context(intent, context) == {"user_id": "u"} and RUN_FILE_KEY in context


@pytest.mark.parametrize("intent", ["search_web", "open_drive_file"])
def test_no_specialist_and_no_task_body_gets_the_event_that_started_the_run(intent):
    context = {"user_id": "u", TURN_EVENT_KEY: TurnEvent("a call was sent", (FILE_TEXT,)).to_context()}
    assert _specialist_context(intent, context) == {"user_id": "u"} and TURN_EVENT_KEY in context


async def test_the_day_of_the_runs_file_dates_the_course_before_the_projects_own_day(world):
    """A programme's day ends hours after midnight, the project's records at midnight."""
    file = RunFile(FILE, FILE_TEXT, day=date(2027, 3, 7))
    await _review(world, file.to_context(), _swing())
    assert world.raw("coaching_evidence")["ev-1"]["on"] == "2027-03-07"
    assert run_file_of(file.to_context()) == file and "day" not in RunFile(FILE, FILE_TEXT).to_context()
    assert run_file_of({"id": FILE, "text": FILE_TEXT, "day": "no day"}).day is None
