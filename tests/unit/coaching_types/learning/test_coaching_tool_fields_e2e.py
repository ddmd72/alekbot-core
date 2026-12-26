"""Every field of the `coaching` tool as Learning declares it, sent the way the tutor's model sends it and read back from
the raw stored records (TEST_COVERAGE_SYSTEMIC_RFC §5 P14; the surface `coaching` of `tests/support/tool_fields.py`).

The declaration is built from the shipped descriptor, the calls go through the tool's own handler and the kernel's write
service into the store on `kit_db`. A field is either stored as it was sent, or refused because code writes it; each
line of `tests/unit/agents/tool_field_ledger.txt` names the test here that shows which. Every value is a marker."""
from datetime import timedelta
from typing import Any, Dict, List, Mapping, Tuple

import pytest

from src.adapters.firestore_coaching_store import FirestoreCoachingStore
from src.domain.coaching.envelope import TurnRef
from src.domain.coaching.names import Modality
from src.domain.coaching.records import ProgrammeRoot
from src.domain.coaching.run import CoachingRun
from src.domain.coaching.store_schema import StoreSchema
from src.domain.llm import ToolCall
from src.infrastructure.coaching.coaching_tool import make_coaching_handler
from src.services.coaching.after_write import AfterWriteDispatch
from src.services.coaching.write_service import CoachingWriteService
from tests.support.coaching_store_kit import CLIENT_DAYS, PROJECTS, SLUG, USER, CoachingStoreKit
from tests.support.tool_fields import unused
from tests.unit.coaching.write_world import DAY, MORNING, ZONE, Clock
from tests.unit.coaching_types.learning.test_learning_records import LEARNING, REGISTRY

ANSWER = "Respuesta número uno."
WHY = "Toy reason"

# (the step, the write, its fields as they are stored when that is not as they were sent)
VALUES: Tuple[Tuple[str, Dict[str, Any], Dict[str, Any]], ...] = (
    ("intake", {"op": "add", "attribute": "events", "fields": {
        "text": "toy event", "date": "2027-04-01", "outcome": "toy end"}}, {}),
    ("intake", {"op": "add", "attribute": "goals", "fields": {
        "what": "toy goal", "priority": "first", "success": "toy sign", "date": "2027-05-01", "outcome": "open"}}, {}),
    ("intake", {"op": "set", "attribute": "learning:level_certified", "fields": {"level": "A2", "status": "done"}}, {}),
    ("intake", {"op": "set", "attribute": "learning:item_label", "key": "G01", "fields": {
        "value": "shaky", "next_check": "2027-03-20", "check": "toy check", "excused": True}}, {}),
    ("start", {"op": "set", "attribute": "learning:first_language", "fields": {"value": "other", "name": "Toyish"}}, {}),
    ("start", {"op": "set", "attribute": "learning:lesson_length", "fields": {"minutes": "25"}}, {"minutes": 25}),
    ("sitting", {"op": "add", "attribute": "agreed_dates", "fields": {
        "moved_from": "2027-03-10", "moved_to": "2027-03-11"}}, {}),
    ("review", {"op": "add", "attribute": "replan_trigger", "fields": {"text": "toy trigger"}}, {}),
    ("review", {"op": "set", "attribute": "last_replan", "fields": {
        "mode": "triggered", "triggers": ["trig-1"], "changed": "toy change", "option": "toy option"}}, {}),
    ("pause", {"op": "add", "attribute": "pauses", "fields": {
        "start": "2027-03-20", "resumes_on": "2027-03-28", "break_kind": "ordinary", "practice": "a_little",
        "contact": "may_write", "span_kind": "pause"}}, {}),
    ("return_end", {"op": "set", "attribute": "last_return", "fields": {
        "entry": "toy entry", "conclusion": "toy conclusion", "exit": "unit_plan"}}, {}),
)
# Values that need a unit under way; the item let go is one its first plan named and the plan in force does not.
IN_A_UNIT: Tuple[Tuple[str, Dict[str, Any], Dict[str, Any]], ...] = (
    ("sitting", {"op": "add", "attribute": "let_go", "fields": {"thing": "G01"}}, {}),
    ("unit_end", {"op": "set", "attribute": "unit_result", "fields": {"result": "not_met", "part": "toy part"}},
     {"result": "not_met", "part": "toy part", "unit": "u1", "attempt": 1}),
)
EVIDENCE: Tuple[Dict[str, Any], ...] = (
    {"kind": "learning:can_do_attempt", "fields": {
        "can_do": "CD001", "skill": "writing", "help": "alone", "prompt": "p1"}},
    {"kind": "learning:task_step", "fields": {
        "step": "run", "skill": "writing", "help": "with_help", "can_do": "CD001"}},
    {"kind": "learning:check_task", "fields": {"task": "CT001", "skill": "writing", "score": 3, "max": 4}},
    {"kind": "learning:verdict", "quote": "número uno", "fields": {
        "item": "G01", "skill": "writing", "verdict": "right"}},
    {"kind": "learning:error", "quote": "número uno", "fields": {
        "item": "G01", "skill": "writing", "mistake": "XL001"}},
)
BY_CODE = "is written by code"
# The declaration lists each field of every attribute, and these belong to values code writes: each is refused by name.
REFUSED: Tuple[Tuple[str, str, Dict[str, Any], str], ...] = (
    ("unit_plan", "unit", {"id": "u2"}, BY_CODE),
    ("unit_plan", "unit", {"lineage": "u1"}, BY_CODE),
    ("unit_plan", "unit", {"kind": "unit"}, BY_CODE),
    ("unit_plan", "unit", {"attempt": 2}, BY_CODE),
    ("unit_end", "unit_result", {"result": "met", "unit": "u1"}, "the field unit " + BY_CODE),
    ("plan", "programme_plan", {"plan": "plan-1", "version": 1}, "the field version " + BY_CODE),
    ("unit_plan", "unit_plan", {"under_check": 1}, "never by set"),
    ("unit_plan", "unit_plan", {"unchecked": True}, "never by set"),
    ("plan_check", "plan_check", {"status": "retry", "milestone": "first_plan"}, BY_CODE),
    ("plan_check", "plan_check", {"status": "retry", "held": ["toy"]}, BY_CODE),
    ("plan_check", "plan_check", {"status": "retry", "failures": 1}, BY_CODE),
    ("pause", "pauses", {"start": "2027-03-20", "ended_on": "2027-03-21"}, "the field ended_on " + BY_CODE),
)
LINE = {"what": "toy line", "lineage": "u0", "kind": "toy kind", "size": 2, "success": "toy sign", "items": ["G01"],
        "can_dos": ["CD001"], "check_tasks": ["CT001"], "call_gives": "toy reason", "to_understand": "toy question", "ask_once": "toy one-time question?"}
UNIT_PLAN = {"op": "plan", "kind": "unit_plan", "for": "u1", "text": "toy prose", "outline": [LINE], "in_force": True}
FIRST_VERSION = {"op": "plan", "kind": "programme_plan", "for": "A2", "text": "toy version one", "outline": [
    LINE, {"what": "toy line two", "call_gives": "toy reason two"}]}
TWO_LINES = {**UNIT_PLAN, "outline": [LINE, {"what": "toy line two", "call_gives": "toy reason two"}]}
# What a line of an older plan may hold and no line is given any more (`test_plan_lines_without_scenes.py`).
OLD_FIELDS = {"call": "toy call", "practice": "toy practice", "talk": "toy way", "pace": "slow"}
WITH_OLD_FIELDS = {**UNIT_PLAN, "outline": [LINE, {"what": "toy line two", "call_gives": "toy reason two", **OLD_FIELDS}]}
SECOND_VERSION = {**FIRST_VERSION, "text": "toy version two", "derived_from": "plan-1"}
ONE_LINE_CHANGED = {**UNIT_PLAN, "derived_from": "plan-1", "outline": [{"line": 2, "call_gives": "toy other reason"}, {"line": 1}]}
NOTE = {"op": "note", "topic": "toytopic", "text": "toy note text", "about": ["G01"]}
BELIEF = {"op": "set", "as": "belief", "attribute": "patterns", "value": "toy pattern", "standing": "provisional"}
SAMPLE = {"op": "observe", "as": "sample", "kind": "learning:sample", "fields": {"skill": "writing", "help": "alone"},
          "about": ["$belief"], "note": "toy remark"}
QUOTED = {"op": "observe", "kind": "learning:verdict", "quote": "numero uno", "about": ["G01"],
          "fields": {"item": "G01", "skill": "writing", "verdict": "right"}}
PART = {"op": "set", "attribute": "availability", "key": "window", "value": "07:30", "cites": ["$sample"]}


def _args(step: str, *records: Mapping[str, Any]) -> Dict[str, Any]:
    return {"step": step, "records": [{"why": WHY, **record} for record in records]}


class ToolWorld:
    """The tool's handler over the write service, each call a turn of its own, `calls` what was sent."""

    def __init__(self, kit_db: Any) -> None:
        self.db = CoachingStoreKit(kit_db).db
        self.store = FirestoreCoachingStore(self.db, PROJECTS, CLIENT_DAYS, StoreSchema.of([LEARNING]))
        self.writes = CoachingWriteService(self.store, REGISTRY, AfterWriteDispatch({}).dispatch, clock=Clock())
        self.calls: List[Mapping[str, Any]] = []

    async def call(self, args: Dict[str, Any]) -> Any:
        self.calls.append(args)
        run = CoachingRun(user_id=USER, slug=SLUG, package="learning", zone=ZONE,
                          now=MORNING + timedelta(minutes=len(self.calls)), origin="chat", modality=Modality.TYPED,
                          turn=TurnRef(f"t-{len(self.calls)}", 1, 0, 1), turn_text=ANSWER,
                          asked_text="Toy question one?")
        handler = make_coaching_handler(lambda sent: self.writes.write(run, sent))
        return await handler(ToolCall(name="coaching", args=args))

    async def wrote(self, args: Dict[str, Any]) -> None:
        result = await self.call(args)
        assert not result.failed and "not written" not in result.result_str, result.result_str

    def raw(self, collection: str) -> Dict[str, Dict[str, Any]]:
        return dict(self.db.collection(f"{PROJECTS}/{USER}:{SLUG}/{collection}").docs)


@pytest.fixture
async def world(kit_db):
    made = ToolWorld(kit_db)
    await made.store.create_root(USER, SLUG, ProgrammeRoot(package="learning", form_version=1, created_at=MORNING,
                                                           start_on=DAY))
    return made


async def test_a_plan_is_stored_with_every_field_of_its_lines(world):
    await world.wrote(_args("unit_plan", UNIT_PLAN))
    [plan] = world.raw("coaching_plans").values()
    assert plan["outline"] == [LINE]
    assert (plan["plan_kind"], plan["for"], plan["text"]) == ("unit_plan", "u1", "toy prose")
    in_force = {v["attribute"]: v["fields"] for v in world.raw("coaching_values").values()}
    assert in_force == {"unit_plan": {"plan": "plan-1", "version": 1},
                        "unit": {"id": "u1", "lineage": "u1", "attempt": 1}}


async def test_a_unit_plan_is_stored_without_the_scene_an_older_line_had_and_with_all_the_rest(world):
    answer = await world.call(_args("unit_plan", WITH_OLD_FIELDS))
    [plan] = world.raw("coaching_plans").values()
    assert not answer.failed and plan["outline"] == TWO_LINES["outline"]
    assert all(f"line 2: {name}: a line no longer takes this field" in answer.result_str for name in OLD_FIELDS)


@pytest.mark.parametrize("name, most", [("call_gives", 300), ("to_understand", 600)])
async def test_a_lines_words_that_are_too_long_are_cut_and_the_answer_says_so(world, name, most):
    line = {k: v for k, v in LINE.items() if k != name}
    answer = await world.call(_args("unit_plan", {**UNIT_PLAN, "outline": [{**line, name: "x" * (most + 1)}]}))
    assert f"line 1: of the {most + 1} characters of {name} the first {most} fit" in answer.result_str
    [plan] = world.raw("coaching_plans").values()
    assert plan["outline"] == [{**line, name: "x" * most}]


async def test_a_revision_is_stored_with_the_plan_it_derives_from(world):
    await world.wrote(_args("plan", FIRST_VERSION))
    await world.wrote(_args("plan", SECOND_VERSION))
    second = world.raw("coaching_plans")["plan-2"]
    assert (second["derived_from"], second["version"], second["text"]) == ("plan-1", 2, "toy version two")


async def test_a_line_named_by_its_number_is_stored_whole_as_it_stood_with_what_is_changed_of_it(world):
    await world.wrote(_args("unit_plan", TWO_LINES))
    await world.wrote(_args("unit_plan", ONE_LINE_CHANGED))
    first, second = TWO_LINES["outline"]
    assert world.raw("coaching_plans")["plan-2"]["outline"] == [{**second, "call_gives": "toy other reason"}, first]


async def test_the_common_fields_of_a_write_are_stored(world):
    await world.wrote(_args("intake", BELIEF, SAMPLE, PART, NOTE, QUOTED))
    belief, window = (world.raw("coaching_values")[i] for i in ("val-1", "val-2"))
    assert (belief["attribute"], belief["standing"], belief["fields"]) == (
        "patterns", "provisional", {"text": "toy pattern"})
    assert (belief["by"], belief["why"]) == ("intake", WHY)
    assert (window["key"], window["fields"], window["cites"]) == ("window", {"value": "07:30:00"}, ["ev-1"])
    sample, quoted = (world.raw("coaching_evidence")[i] for i in ("ev-1", "ev-2"))
    assert (sample["evidence_kind"], sample["about"], sample["note"]) == ("learning:sample", ["val-1"], "toy remark")
    assert quoted["answer_text"] == "número uno."
    [note] = world.raw("coaching_notes").values()
    assert (note["topic"], note["text"], note["about"]) == ("toytopic", "toy note text", ["G01"])


async def test_every_field_of_a_value_is_stored(world):
    for step, write, stored in VALUES:
        await world.wrote(_args(step, write))
        [value] = [v for v in world.raw("coaching_values").values()
                   if (v["attribute"], v["by"]) == (write["attribute"], step)]
        assert value["fields"] == {**write["fields"], **stored}


async def test_a_value_of_a_unit_under_way_is_stored(world):
    await world.wrote(_args("unit_plan", UNIT_PLAN))
    await world.wrote(_args("unit_plan", {
        **UNIT_PLAN, "why": "correction: toy", "outline": [{**LINE, "items": ["G02"]}]}))
    for step, write, stored in IN_A_UNIT:
        await world.wrote(_args(step, write))
        [value] = [v for v in world.raw("coaching_values").values() if v["attribute"] == write["attribute"]]
        assert value["fields"] == {**write["fields"], **stored}


async def test_every_field_of_an_observation_is_stored(world):
    for number, observed in enumerate(EVIDENCE, start=1):
        await world.wrote(_args("sitting", {"op": "observe", **observed}))
        evidence = world.raw("coaching_evidence")[f"ev-{number}"]
        assert evidence["evidence_kind"] == observed["kind"]
        assert {name: evidence["fields"].get(name) for name in observed["fields"]} == observed["fields"]


async def test_a_field_code_writes_is_refused_by_name_and_nothing_is_stored(world):
    for step, attribute, fields, reason in REFUSED:
        result = await world.call(_args(step, {"op": "add" if attribute == "pauses" else "set", "attribute": attribute,
                                               "fields": fields}))
        assert result.failed and reason in result.result_str, (attribute, fields, result.result_str)
    assert world.raw("coaching_values") == {}


CALLS = ([_args(step, write) for step, write, _ in VALUES + IN_A_UNIT]
         + [_args("sitting", {"op": "observe", **observed}) for observed in EVIDENCE]
         + [_args(step, {"op": "set", "attribute": attribute, "fields": fields}) for step, attribute, fields, _ in REFUSED]
         + [_args("unit_plan", UNIT_PLAN), _args("unit_plan", TWO_LINES), _args("plan", FIRST_VERSION), _args("plan", SECOND_VERSION),
            _args("unit_plan", ONE_LINE_CHANGED), _args("intake", BELIEF, SAMPLE, PART, NOTE, QUOTED)])


def test_the_scripted_calls_use_every_declared_field():
    assert unused("coaching", "coaching", CALLS) == []
