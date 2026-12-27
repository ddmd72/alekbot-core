"""CoachingStorePort kit: the promises of `src/ports/coaching_store_port.py` and the layout of
`src/adapters/firestore_coaching_store.py` (COACHING_PLATFORM_RFC §5.2) checked against `FirestoreCoachingStore` on
`kit_db`, with the index refusal ON. Assertions are on the raw stored documents and on what the store returns; the
read counts come from the store's own meter (§5.2.5, HR M13)."""
import ast
import asyncio
import json
from dataclasses import replace
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

import pytest
from google.api_core.exceptions import AlreadyExists

from src.domain.coaching.anchors import Anchor, exit_anchor
from src.domain.coaching.envelope import TurnRef
from src.domain.coaching.facts import LOOKBACK_DAYS
from src.domain.coaching.names import (AVAILABILITY, CHECK_PROGRESS, PAUSES, ClaimState, EntryStatus, PlanKind,
                                       RecordKind, SittingStatus)
from src.domain.coaching.projection import CLOSED_KEPT, DocName, rebuild_projection
from src.domain.coaching.records import (Amendment, ContactIn, EpochRecord, PackCopy, PackPart, PlanFinding,
                                         ProgrammeRoot, ReturnMark, ValueRecord)
from src.domain.coaching.store_calls import CommitNames, CommitWrites, MirrorMark, PointerMark, SittingChange
from src.domain.coaching.store_schema import StoreSchema
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import (CLIENT_DAYS, DAY, REC, SCHEMA, SLUG, USER, CoachingStoreKit, at, closed, drill, env,
                                              kernel_values, note, plan, sitting, three_years, value)
from tests.support.firestore_eval import EvalDb

ROOT = ProgrammeRoot(package="toy", form_version=1, created_at=at(DAY), start_on=DAY)
ADAPTER = Path(__file__).resolve().parents[3] / "src" / "adapters" / "firestore_coaching_store.py"


@pytest.fixture
def kit(kit_db):
    return CoachingStoreKit(kit_db)


def _flat(on: date, minute: int, id: str, by: str = "toy:retest_check") -> ValueRecord:
    return value(id, "toy:check_result", {"result": "flat"}, on, minute, by=by)


# ----------------------------------------------------------------------------- every kind, stored and read back


async def test_every_kind_round_trips_under_its_stored_names(kit):
    turn = TurnRef(id="turn-7", generation=2, seq=7, attempt=1)
    values = kernel_values() + (replace(value("val-5", "toy:level", {"grade": 2.5}, minute=4, standing="stated"),
                                        envelope=env("val-5", RecordKind.VALUE, minute=4, turn=turn)),)
    finding = PlanFinding(envelope=env("find-1", RecordKind.PLAN_FINDING, by="plan_check"), plan="plan-1", version=1,
                          milestone="m1", part="p1", criterion="c1", text="the second block repeats the first")
    copy = PackCopy(envelope=env("pc-1", RecordKind.PACK_COPY, by="engine"), pack="toy-pack", pack_version=3,
                    serves="unit", parts=("a", "b"))
    epoch = EpochRecord(envelope=env("epoch-1", RecordKind.EPOCH), opened_by="intake")
    assert await kit.store.create_root(USER, SLUG, ROOT) == ROOT
    assert await kit.store.create_root(USER, SLUG, replace(ROOT, package="other")) == ROOT    # create-once (§5.2.4)
    await kit.append(*values, drill("ev-1"), note("note-1"), plan("plan-1"), finding, copy, epoch)
    opened = sitting(1)
    await kit.open(opened)
    shut = await kit.close(opened)
    mark = ReturnMark(envelope=env("x", RecordKind.RETURN_MARK, by="return_entry"), entry="brk-1", days_away=9,
                      band="short")
    contact = ContactIn(envelope=env("x", RecordKind.CONTACT_IN, actor="code"), day=DAY, origin="chat", turn_id="t-1")
    await kit.store.append_code_record(USER, SLUG, mark, key="brk-1")
    await kit.store.append_code_record(USER, SLUG, contact, key=f"{DAY.isoformat()}:chat")
    claim = await kit.store.claim_day(USER, SLUG, DAY, at(DAY), task="day-task-1")

    # The wire: ISO days and wall times as strings, integers as integers, instants as timestamps, `for` by name.
    window, limit, sittings, pause = (kit.raw("coaching_values")[f"val-{n}"] for n in (1, 2, 3, 4))
    assert window["fields"] == {"value": "07:30:00"} and window["on"] == "2027-03-08" and window["key"] == "window"
    assert limit["fields"]["value"] == 2 and type(limit["fields"]["value"]) is int
    assert sittings["fields"]["value"] == ["monday", "thursday"] and pause["fields"]["start"] == "2027-03-01"
    assert isinstance(window["at"], datetime) and window["at"] == at(DAY) and window["kind"] == "value"
    assert kit.raw("coaching_values")["val-5"]["turn"] == {"id": "turn-7", "generation": 2, "seq": 7, "attempt": 1}
    assert kit.raw("coaching_plans")["plan-1"]["for"] == "programme"
    assert kit.raw("coaching_programme")["root"] == {"package": "toy", "form_version": 1, "created_at": at(DAY),
                                                      "start_on": "2027-03-08"}
    stored_sitting = kit.raw("coaching_sittings")[opened.envelope.id]
    assert stored_sitting["record"] == {"drills": 3, "felt": "steady"} and stored_sitting["performed_on"] == "2027-03-08"
    assert stored_sitting["line"]["line"] == "u1:l1" and stored_sitting["status"] == "closed"
    assert kit.raw("coaching_code_return_marks")["brk-1"]["days_away"] == 9
    assert kit.raw("coaching_code_contacts_in")["2027-03-08:chat"]["day"] == "2027-03-08"
    assert kit.raw("coaching_code_day_claims")["2027-03-08"]["state"] == "claimed"
    every = [d for sub in ("coaching_values", "coaching_evidence", "coaching_notes", "coaching_plans",
                           "coaching_sittings", "coaching_code_findings") for d in kit.raw(sub).values()]
    assert every and not any("purge_after" in d or "expires_at" in d for d in every)    # nothing here vanishes

    # Read back: every record equal to what was written, its kinds decoded by the schema.
    assert await kit.store.read_root(USER, SLUG) == ROOT
    history = (await kit.store.history(USER, SLUG, AVAILABILITY)).records
    assert sorted(history, key=lambda v: v.envelope.id) == list(values[:3])
    assert [v.envelope.id for v in history] == ["val-3", "val-2", "val-1"]      # newest first (on, at desc)
    assert type(history[2].fields["value"]) is time and type(history[1].fields["value"]) is int
    assert history[0].fields["value"] == ("monday", "thursday")
    assert (await kit.store.history(USER, SLUG, PAUSES)).records == (values[3],)
    assert (await kit.store.history(USER, SLUG, "toy:level")).records == (values[4],)
    assert (await kit.store.evidence_since(USER, SLUG, DAY)).records == (drill("ev-1"),)
    assert (await kit.store.notes_since(USER, SLUG, DAY)).records == (note("note-1"),)
    assert (await kit.store.plans(USER, SLUG, PlanKind.PROGRAMME_PLAN, "programme")).records == (plan("plan-1"),)
    assert (await kit.store.sittings_since(USER, SLUG, DAY)).records == (shut,)
    for kind, record in ((RecordKind.PLAN_FINDING, finding), (RecordKind.PACK_COPY, copy), (RecordKind.EPOCH, epoch),
                         (RecordKind.RETURN_MARK, replace(mark, envelope=replace(mark.envelope, id="brk-1"))),
                         (RecordKind.CONTACT_IN,
                          replace(contact, envelope=replace(contact.envelope, id="2027-03-08:chat"))),
                         (RecordKind.DAY_CLAIM, claim)):
        assert (await kit.store.records_on(USER, SLUG, kind, DAY)).records == (record,)
    exported = [r async for r in kit.store.programme_records(USER, SLUG)]
    assert len(exported) == 15 and {r.envelope.id for r in exported} >= {"val-1", "ev-1", "brk-1", "2027-03-08"}


@pytest.mark.parametrize("bad, why", [
    (value("val-1", AVAILABILITY, {"value": 2 ** 63}, key="limit"), "64-bit"),
    (value("val-1", AVAILABILITY, {"value": time(7, 30, tzinfo=timezone.utc)}, key="window"), "wall time"),
    (value("val-1", AVAILABILITY, {"value": "07:30"}, key="window"), "takes time"),
    (value("val-1", PAUSES, {"start": "2027-03-01"}, key="brk-1"), "takes date"),
    (value("val-1", AVAILABILITY, {"value": True}, key="limit"), "takes integer"),
    (value("val-1", "toy:unknown", {"text": "x"}), "not in the schema"),
    (value("val-1", "toy:skill_label", {"label": "new"}, key="heel/walk"), "holds no '/'"),
    (replace(value("val-1", "toy:level", {"grade": 1}), envelope=replace(env("val-1", RecordKind.VALUE),
                                                                          at=datetime(2027, 3, 8, 9))), "zone"),
])
async def test_a_value_its_kind_cannot_hold_is_refused_and_nothing_is_written(kit, bad, why):
    with pytest.raises((ValueError, TypeError), match=why):
        await kit.append(bad)
    assert kit.raw("coaching_values") == {} and kit.raw("coaching_current") == {}


# ----------------------------------------------------------------------------- the projection and its anchors


async def test_the_projection_holds_what_is_in_force_and_the_anchors(kit):
    await kit.append(_flat(DAY, 5, "val-1"))
    await kit.append(value("val-2", "toy:check_result", {"result": "better"}, DAY, 9, by="toy:retest_check"))
    # Same day, an earlier instant written later: the later `at` stays in force and stays the anchor.
    await kit.append(value("val-3", "toy:check_result", {"result": "better"}, DAY, 1, by="toy:retest_check"))
    read = await kit.store.read_projection(USER, SLUG, ("toy:check_result",))
    doc = read.docs[DocName("toy:check_result")]
    assert [v.envelope.id for v in doc.values] == ["val-2"]       # in force by (on, at), not by write order
    assert doc.anchors.by_step["toy:retest_check"] == Anchor("val-2", DAY, at(DAY, 9))
    assert doc.anchors.by_value[("result", "flat")] == Anchor("val-1", DAY, at(DAY, 5))
    stored = kit.raw("coaching_current")["toy:check_result"]
    assert stored["attribute"] == "toy:check_result" and stored["key"] is None
    assert stored["anchors"]["by_step"]["toy:retest_check"] == {"id": "val-2", "on": "2027-03-08", "at": at(DAY, 9)}
    assert stored["anchors"]["by_value"] == [{"field": "result", "value": "flat", "id": "val-1", "on": "2027-03-08",
                                              "at": at(DAY, 5)}]
    # A record that supersedes another takes its place, in force and as the anchor.
    await kit.append(replace(_flat(DAY + timedelta(days=1), 0, "val-4"), supersedes="val-3"))
    doc = (await kit.store.read_projection(USER, SLUG, ("toy:check_result",))).docs[DocName("toy:check_result")]
    assert [v.envelope.id for v in doc.values] == ["val-4"]
    assert read.anchors()["toy:check_result"] == read.docs[DocName("toy:check_result")].anchors


async def test_a_keyed_attribute_has_one_document_per_key(kit):
    await kit.append(value("val-1", "toy:skill_label", {"label": "new"}, key="heel-walk"),
                     value("val-2", "toy:skill_label", {"label": "shaky"}, minute=1, key="one-leg"))
    keys = kit.raw("coaching_current/toy:skill_label/keys")
    assert set(keys) == {"heel-walk", "one-leg"} and keys["one-leg"]["values"][0]["fields"] == {"label": "shaky"}
    assert "toy:skill_label" not in kit.raw("coaching_current")      # no parent document is written
    every = await kit.store.read_projection(USER, SLUG, (), keys={"toy:skill_label": None})
    assert set(every.docs) == {DocName("toy:skill_label", "heel-walk"), DocName("toy:skill_label", "one-leg")}
    one = await kit.store.read_projection(USER, SLUG, (), keys={"toy:skill_label": ("one-leg", "absent")})
    assert one.docs[DocName("toy:skill_label", "one-leg")].value("one-leg").fields == {"label": "shaky"}
    assert one.docs[DocName("toy:skill_label", "absent")].values == ()
    assert set(one.anchors()) >= {"toy:skill_label/one-leg"}


async def test_the_values_of_an_open_keyed_attribute_are_read_by_key_to_a_limit(kit):
    await kit.append(value("val-1", "toy:skill_label", {"label": "new"}, key="one-leg"),
                     value("val-2", "toy:skill_label", {"label": "shaky"}, minute=1, key="heel-walk"),
                     value("val-3", "toy:skill_label", {"label": "steady"}, minute=2, key="heel-walk"))
    kit.meter.take()
    every = await kit.store.values_by_key(USER, SLUG, "toy:skill_label", 5)
    assert [(v.key, v.fields) for v in every.records] == [("heel-walk", {"label": "steady"}), ("one-leg", {"label": "new"})]
    assert kit.meter.take() == 2 and every.skipped == 0
    first = await kit.store.values_by_key(USER, SLUG, "toy:skill_label", 1)
    assert [v.key for v in first.records] == ["heel-walk"] and kit.meter.take() == 1      # billed by the limit
    stored = kit.raw("coaching_current/toy:skill_label/keys")["one-leg"]
    stored["values"] = [{**stored["values"][0], "kind": "a later kind"}]
    later = await kit.store.values_by_key(USER, SLUG, "toy:skill_label", 5)
    assert [v.key for v in later.records] == ["heel-walk"] and later.skipped == 1
    with pytest.raises(ValueError, match="'toy:level' is no keyed attribute of the schema"):
        await kit.store.values_by_key(USER, SLUG, "toy:level", 5)


async def test_the_values_of_given_keys_are_read_and_no_other(kit):
    await kit.append(*(value(f"val-{n}", "toy:skill_label", {"label": "new"}, minute=n, key=key)
                       for n, key in enumerate(("heel-walk", "one-leg", "side-step"), 1)))
    kit.meter.take()
    found = await kit.store.values_of(USER, SLUG, "toy:skill_label", ("side-step", "absent", "heel-walk", "side-step"))
    assert [v.key for v in found.records] == ["side-step", "heel-walk"] and kit.meter.take() == 3
    assert (await kit.store.values_of(USER, SLUG, "toy:skill_label", ())).records == () and kit.meter.take() == 0
    with pytest.raises(ValueError, match="'toy:level' is no keyed attribute of the schema"):
        await kit.store.values_of(USER, SLUG, "toy:level", ("one-leg",))


async def test_the_values_that_fall_due_come_the_earliest_first_until_they_are_moved_or_rested(kit):
    again = {"heel-walk": 9, "one-leg": 2, "side-step": 4}
    await kit.append(*(value(f"val-{n}", "toy:skill_label", {"label": "new", "again": DAY + timedelta(days=days)},
                             minute=n, key=key) for n, (key, days) in enumerate(again.items(), 1)),
                     value("val-7", "toy:skill_label", {"label": "steady"}, minute=7, key="toe-stand"))
    kit.meter.take()

    async def due(limit=9):
        return [v.key for v in (await kit.store.values_due(USER, SLUG, "toy:skill_label", limit)).records]

    assert await due() == ["one-leg", "side-step", "heel-walk"] and kit.meter.take() == 3
    assert await due(1) == ["one-leg"] and kit.meter.take() == 1
    assert kit.raw("coaching_current/toy:skill_label/keys")["one-leg"]["due"] == "2027-03-10"
    await kit.append(value("val-8", "toy:skill_label", {"label": "steady", "again": DAY + timedelta(days=30)}, minute=8,
                           key="one-leg"),
                     value("val-9", "toy:skill_label", {"label": "new", "again": DAY, "rested": True}, minute=9,
                           key="side-step"))
    assert await due() == ["heel-walk", "one-leg"]
    with pytest.raises(ValueError, match="'toy:level' declares no date its values fall due on"):
        await kit.store.values_due(USER, SLUG, "toy:level", 5)


async def test_a_list_keeps_its_open_entries_and_the_latest_closed_ones(kit):
    total = CLOSED_KEPT + 5
    for n in range(1, total + 1):
        on = DAY + timedelta(days=n)
        await kit.append(value(f"val-{n}", PAUSES, {"start": on, "ended_on": on}, on, key=f"brk-{n}",
                               status=EntryStatus.ENDED.value, by="pause"))
    await kit.append(value("val-open", PAUSES, {"start": DAY}, DAY + timedelta(days=total + 1), key="brk-open",
                           status=EntryStatus.OPEN.value, by="pause"))
    doc = (await kit.store.read_projection(USER, SLUG, (PAUSES,))).docs[DocName(PAUSES)]
    kept = {v.key for v in doc.values}
    assert len(kept) == CLOSED_KEPT + 1 and "brk-open" in kept and "brk-1" not in kept and f"brk-{total}" in kept
    assert len((await kit.store.history(USER, SLUG, PAUSES)).records) == total + 1     # the log keeps every entry
    assert len(json.dumps(kit.raw("coaching_current")[PAUSES], default=str).encode()) < 64 * 1024


async def test_plan_records_and_sitting_closes_anchor_their_steps_beside_the_record(kit):
    await kit.append(plan("plan-1", 1, DAY, 3))
    await kit.append(plan("plan-2", 2, DAY, 1))       # an earlier instant does not move the anchor
    first, second = sitting(1), sitting(2)
    await kit.open(first)
    await kit.open(second)
    await kit.close(first, minute=40)
    read = await kit.store.read_projection(USER, SLUG, ())
    assert exit_anchor(read.anchors(), "plan") == Anchor("plan-1", DAY, at(DAY, 3))
    assert exit_anchor(read.anchors(), "sitting") == Anchor(first.envelope.id, DAY, at(DAY, 40))
    assert set(kit.raw("coaching_current")) == {"_exit_plan", "_exit_sitting"}
    # A commit closes an open sitting it read (a pause's span): its close anchors too.
    names = CommitNames(open_sittings=True)
    await kit.store.commit(USER, SLUG, names, lambda reads: CommitWrites(
        sittings=tuple(closed(s, minute=55) for s in reads.open_sittings)))
    read = await kit.store.read_projection(USER, SLUG, ())
    assert exit_anchor(read.anchors(), "sitting") == Anchor(second.envelope.id, DAY, at(DAY, 55))
    assert (await kit.store.open_sittings(USER, SLUG)).records == ()


async def test_plan_versions_lists_every_saved_version_by_kind_then_for_then_version(kit):
    unit_v1 = replace(plan("plan-3"), plan_kind=PlanKind.UNIT_PLAN.value, for_="u1")
    other_for = replace(plan("plan-4"), for_="toy:long_stand")
    await kit.append(plan("plan-2", 2, DAY, 1), unit_v1, other_for, plan("plan-1", 1, DAY, 3))
    every = (await kit.store.plan_versions(USER, SLUG)).records
    assert [p.envelope.id for p in every] == ["plan-1", "plan-2", "plan-4", "plan-3"]
    programme = (await kit.store.plan_versions(USER, SLUG, PlanKind.PROGRAMME_PLAN)).records
    assert [p.envelope.id for p in programme] == ["plan-1", "plan-2", "plan-4"]
    assert (await kit.store.plan_versions(USER, "another-slug")).records == ()



async def test_the_newest_note_per_step_is_anchored_beside_it_and_rebuilds_from_the_log(kit):
    """A note is a coaching call the step at work follows (COACHING_PLATFORM_RFC §5.3.7 item 3): its newest one per
    step is anchored in `_last_note`, read with the projection, and equal to the log's rebuild."""
    later = replace(note("note-2"), envelope=env("note-2", RecordKind.NOTE, minute=9, by="toy:retest_check"))
    earlier = replace(note("note-3"), envelope=env("note-3", RecordKind.NOTE, minute=2, by="toy:retest_check"))
    await kit.append(note("note-1"))
    await kit.append(later)
    await kit.append(earlier)                       # an earlier instant does not move the step's anchor
    read = await kit.store.read_projection(USER, SLUG, ())
    by_step = read.exits["note"].by_step
    assert by_step["intake"] == Anchor("note-1", DAY, at(DAY, 0))
    assert by_step["toy:retest_check"] == Anchor("note-2", DAY, at(DAY, 9))
    assert "_last_note" in kit.raw("coaching_current")
    records = [r async for r in kit.store.programme_records(USER, SLUG)]
    rebuilt = rebuild_projection([], SCHEMA.attribute, notes=[r for r in records if r.envelope.kind == "note"])
    assert read.exits == rebuilt.exits

async def test_the_newest_evidence_per_kind_pointer_mirror_and_counters(kit):
    await kit.append(drill("ev-1", minute=5), drill("ev-2", minute=2))
    remark = replace(drill("ev-3", minute=1), evidence_kind="toy:remark", fields={"text": "toy remark one"})
    await kit.append(remark)
    names = CommitNames(counters=("value", "goal"), pointer=True, mirror=True)
    def apply(reads):
        assert reads.pointer is None and reads.mirror is None
        ids = (reads.allocate("value"), reads.allocate("value"), reads.allocate("goal"))
        return CommitWrites(records=(value(f"val-{ids[0]}", CHECK_PROGRESS, {"value": "gained"}, by="check"),),
                            pointer=PointerMark("u1:l2"), mirror=MirrorMark("stage", 3, DAY), answer=ids)

    assert (await kit.store.commit(USER, SLUG, names, apply)).answer == (1, 2, 1)
    second = await kit.store.commit(USER, SLUG, names, lambda reads: CommitWrites(
        answer=(reads.allocate("value"), reads.pointer.line, reads.mirror)))
    assert second.answer == (3, "u1:l2", MirrorMark("stage", 3, DAY))
    assert kit.raw("coaching_current/_ids/counters") == {"value": {"next": 4}, "goal": {"next": 2}}
    read = await kit.store.read_projection(USER, SLUG, ())
    assert {k: r.envelope.id for k, r in read.latest_evidence.items()} == {"toy:drill": "ev-1", "toy:remark": "ev-3"}
    assert read.pointer == "u1:l2" and read.mirror == MirrorMark("stage", 3, DAY)


async def test_evidence_pages_filter_kinds_and_group_by_a_typed_field(kit):
    await kit.append(drill("ev-1", minute=3, side="right"), drill("ev-2", minute=1, side="left"),
                     drill("ev-3", DAY - timedelta(days=1)))
    page = await kit.store.evidence_since(USER, SLUG, DAY, kinds=("toy:drill",))
    assert [r.envelope.id for r in page.records] == ["ev-2", "ev-1"]       # in (on, at) order
    grouped = await kit.store.evidence_since(USER, SLUG, DAY - timedelta(days=1), page_by="side")
    assert [r.fields["side"] for r in grouped.records] == ["left", "left", "right"]
    assert (await kit.store.evidence_since(USER, SLUG, DAY, kinds=("toy:remark",))).records == ()


# ----------------------------------------------------------------------------- create-only, conditional, claims


async def test_a_record_id_already_written_aborts_the_whole_commit(kit):
    await kit.append(_flat(DAY, 0, "val-1"))
    before = dict(kit.raw("coaching_current"))
    with pytest.raises(AlreadyExists):
        await kit.append(value("val-2", "toy:level", {"grade": 1}), _flat(DAY, 5, "val-1"))
    assert set(kit.raw("coaching_values")) == {"val-1"} and kit.raw("coaching_current") == before
    with pytest.raises(ValueError, match="distinct ids"):
        await kit.append(_flat(DAY, 0, "val-9"), _flat(DAY, 1, "val-9"))


async def test_code_records_are_create_only_by_key_or_take_the_next_id(kit):
    mark = ReturnMark(envelope=env("x", RecordKind.RETURN_MARK, by="return_entry"), entry="brk-1", days_away=9,
                      band="short")
    first = await kit.store.append_code_record(USER, SLUG, mark, key="brk-1")
    again = await kit.store.append_code_record(USER, SLUG, replace(mark, days_away=30), key="brk-1")
    assert first.created and not again.created and again.record.days_away == 9
    finding = PlanFinding(envelope=env("x", RecordKind.PLAN_FINDING, by="plan_check"), plan="plan-1", version=1,
                          milestone="m1", part="p1", criterion="c1", text="too long")
    ids = [(await kit.store.append_code_record(USER, SLUG, finding)).record.envelope.id for _ in range(2)]
    assert ids == ["find-1", "find-2"] and set(kit.raw("coaching_code_findings")) == {"find-1", "find-2"}
    with pytest.raises(ValueError, match="by its key"):
        await kit.store.append_code_record(USER, SLUG, mark)
    with pytest.raises(ValueError, match="does not take"):
        await kit.store.append_code_record(USER, SLUG, note("note-1"))


async def test_a_sitting_moves_only_forward_and_only_from_what_was_expected(kit):
    opened = sitting(1)
    assert await kit.open(opened) == opened
    assert await kit.open(opened) is None                                   # already there: not open-from-nothing
    assert await kit.store.sitting_conditional(USER, SLUG, opened.envelope.id, SittingStatus.CLOSED,
                                               lambda s, line: SittingChange(closed(s))) is None
    with pytest.raises(ValueError, match="fed, not amended"):
        await kit.store.sitting_conditional(USER, SLUG, opened.envelope.id, SittingStatus.OPEN, lambda s, line: (
            SittingChange(replace(s, amendments=(Amendment(DAY, at(DAY), "code", {"drills": 1}),)))))
    shut = await kit.store.sitting_conditional(USER, SLUG, opened.envelope.id, SittingStatus.OPEN,
                                               lambda s, line: SittingChange(closed(s), PointerMark("u1:l2")))
    assert shut.status is SittingStatus.CLOSED and (await kit.store.read_projection(USER, SLUG, ())).pointer == "u1:l2"
    with pytest.raises(ValueError, match="never reopens"):
        await kit.store.sitting_conditional(USER, SLUG, opened.envelope.id, SittingStatus.CLOSED,
                                            lambda s, line: SittingChange(replace(s, status=SittingStatus.OPEN)))
    added = Amendment(DAY + timedelta(days=1), at(DAY, 90), "coach_turn", {"drills": 4}, why="forgot one")
    amended = await kit.store.sitting_conditional(USER, SLUG, opened.envelope.id, SittingStatus.CLOSED,
                                                  lambda s, line: SittingChange(replace(s, amendments=(added,))))
    assert (await kit.store.sittings_since(USER, SLUG, DAY)).records == (amended,)
    assert kit.raw("coaching_sittings")[opened.envelope.id]["amendments"][0]["on"] == "2027-03-09"


async def test_the_day_claim_is_forward_only(kit):
    first = await kit.store.claim_day(USER, SLUG, DAY, at(DAY), task="t1")
    assert (first.state, first.attempt) == ("claimed", 1)
    assert await kit.store.claim_day(USER, SLUG, DAY, at(DAY, 1)) is None               # held
    assert await kit.store.mark_day(USER, SLUG, DAY, ClaimState.CLAIMED, ClaimState.STARTED)
    assert await kit.store.claim_day(USER, SLUG, DAY, at(DAY, 2)) is None               # a started day never reruns
    assert not await kit.store.mark_day(USER, SLUG, DAY, ClaimState.CLAIMED, ClaimState.STARTED)
    assert await kit.store.mark_day(USER, SLUG, DAY, ClaimState.STARTED, ClaimState.CLAIMED)    # a failed read
    assert await kit.store.mark_day(USER, SLUG, DAY, ClaimState.CLAIMED, ClaimState.RELEASED)   # a failed enqueue
    retaken = await kit.store.claim_day(USER, SLUG, DAY, at(DAY, 3), task="t2")
    assert (retaken.state, retaken.attempt, retaken.task) == ("claimed", 2, "t2")
    with pytest.raises(ValueError, match="never moves"):
        await kit.store.mark_day(USER, SLUG, DAY, ClaimState.SENT, ClaimState.CLAIMED)
    assert await kit.store.claim_day(USER, SLUG, DAY + timedelta(days=1), at(DAY, 4))
    assert await kit.store.claim_day(USER, SLUG, DAY, at(DAY, 5)) is None               # a stale day is refused
    assert kit.raw("coaching_current")["_claims"] == {"last_claimed_on": "2027-03-09"}


async def test_the_client_day_counts_each_programme_once_up_to_the_limit(kit):
    assert await kit.store.count_client_day(USER, DAY, "balance-drills", 1)
    assert not await kit.store.count_client_day(USER, DAY, "rope-skipping", 1)
    assert await kit.store.count_client_day(USER, DAY, "balance-drills", 1)             # already counted
    assert await kit.store.count_client_day(USER, DAY + timedelta(days=1), "rope-skipping", 1)
    days = kit.db.collection(CLIENT_DAYS).docs
    assert days == {f"{USER}:2027-03-08": {"sent": ["balance-drills"]}, f"{USER}:2027-03-09": {"sent": ["rope-skipping"]}}


# ----------------------------------------------------------------------------- rollback: a later version's data


async def test_a_later_versions_data_is_kept_on_write_and_counted_on_read(kit):
    later_entry = {**{"id": "val-8", "kind": "value", "form_version": 2, "on": "2027-03-07", "at": at(DAY),
                      "by": "intake", "actor": "coach_turn", "why": "", "flags": []},
                   "attribute": "toy:check_result", "fields": {"result": "flat", "confidence": 0.7},
                   "key": None, "later_field": "kept"}
    unknown_entry = {**later_entry, "id": "val-9", "attribute": "toy:check_result", "kind": "future_kind"}
    kit.raw("coaching_current")["toy:check_result"] = {
        "attribute": "toy:check_result", "key": None, "values": [later_entry, unknown_entry],
        "anchors": {"by_step": {}, "by_value": []}, "later_doc_field": {"n": 1}}
    kit.raw("coaching_values")["val-9"] = {**unknown_entry, "kind": "value", "attribute": "toy:future"}
    read = await kit.store.read_projection(USER, SLUG, ("toy:check_result",))
    assert read.skipped == 1 and read.docs[DocName("toy:check_result")].value().envelope.id == "val-8"
    await kit.append(value("val-10", "toy:level", {"grade": 1}))
    await kit.append(_flat(DAY, 30, "val-11"))
    stored = kit.raw("coaching_current")["toy:check_result"]
    assert stored["later_doc_field"] == {"n": 1}
    assert [e["id"] for e in stored["values"]] == ["val-11", "val-9"]       # val-8 replaced, the unread one kept
    page = await kit.store.history(USER, SLUG, "toy:future")
    assert page.records == () and page.skipped == 1


async def test_a_later_versions_keys_of_a_readable_entry_survive_a_rewrite(kit):
    await kit.append(value("val-1", "toy:skill_label", {"label": "new"}, key="heel-walk"))
    doc = kit.raw("coaching_current/toy:skill_label/keys")["heel-walk"]
    kit.raw("coaching_current/toy:skill_label/keys")["heel-walk"] = {
        **doc, "values": [{**doc["values"][0], "later_field": "kept"}]}
    await kit.append(value("val-2", "toy:skill_label", {"label": "shaky"}, minute=1, key="other"))
    names = CommitNames(docs=(DocName("toy:skill_label", "heel-walk"),))
    await kit.store.commit(USER, SLUG, names, lambda reads: CommitWrites(
        records=(value("val-3", "toy:check_result", {"result": "better"}),)))
    await kit.append(value("val-4", "toy:skill_label", {"label": "new"}, minute=5, key="heel-walk"))
    assert kit.raw("coaching_current/toy:skill_label/keys")["heel-walk"]["values"][0]["id"] == "val-4"
    opened = sitting(1)
    await kit.open(opened)
    kit.raw("coaching_sittings")[opened.envelope.id] = {**kit.raw("coaching_sittings")[opened.envelope.id],
                                                       "later_field": 1}
    await kit.close(opened)
    assert kit.raw("coaching_sittings")[opened.envelope.id]["later_field"] == 1


# ----------------------------------------------------------------------------- the projection is the log's fold


async def test_the_projection_equals_the_rebuild_of_the_log(kit):
    await kit.append(*kernel_values())
    for n in range(1, 30):
        on = DAY + timedelta(days=n // 3)
        await kit.append(value(f"val-{100 + n}", "toy:check_result", {"result": "flat" if n % 4 else "better"}, on,
                               n, by="toy:retest_check" if n % 2 else "intake"),
                         value(f"val-{200 + n}", "toy:skill_label", {"label": "steady"}, on, n, key=f"k{n % 3}"),
                         value(f"val-{300 + n}", "toy:level", {"grade": n}, on, n, by="toy:retest_check",
                               standing="stated" if n % 2 else "tested"))
    # Written last, dated first (a call review carries the call's day, §5.2.3): the log's fold is in (on, at) order,
    # so a record older than the value of its key does not take force, here as in the rebuild.
    await kit.append(value("val-401", "toy:check_result", {"result": "better"}, DAY, 0, by="intake"),
                     value("val-402", "toy:skill_label", {"label": "new"}, DAY, 0, key="k1"))
    await kit.append(plan("plan-1"))
    records = [r async for r in kit.store.programme_records(USER, SLUG)]
    rebuilt = rebuild_projection([r for r in records if isinstance(r, ValueRecord)], SCHEMA.attribute,
                                 plans=[r for r in records if r.envelope.kind == "plan"])
    attributes = tuple(sorted({n.attribute for n in rebuilt.docs if n.key is None}))
    read = await kit.store.read_projection(USER, SLUG, attributes, keys={"toy:skill_label": None})
    assert {n: (d.values, d.anchors) for n, d in read.docs.items()} == {
        n: (d.values, d.anchors) for n, d in rebuilt.docs.items()}
    assert read.exits == rebuilt.exits


# ----------------------------------------------------------------------------- what a read costs over three years


# A run's facts read on the three-year fixture (HR M13): one document per attribute the schema knows (36), the five
# small documents a projection read takes, the open sittings' query (one when it finds none) and the look-back's
# sittings (two a day on six days of seven). It never reads the growing log.
# Look-back: 12 weeks + one review period (`review.due`, 8 weeks), RFC §5.2.5 / HR M13; P10 read the period as 1 week.
# Budget raised from 200 for the same reason (P13 review R2): ~240 sittings in 140 days + the schema's documents.
FACTS_READ_BUDGET = 300
LOOKBACK = timedelta(days=LOOKBACK_DAYS)


def _unkeyed() -> tuple:
    return tuple(sorted(k for k, a in SCHEMA.attributes.items() if a.key_kind.value != "keyed_open"))


async def _facts_shaped_read(kit, today: date) -> int:
    """What a run's facts read takes (§5.2.5): the projection's documents with the small ones, the open sittings and
    the sittings of the look-back."""
    kit.meter.take()
    await kit.store.read_projection(USER, SLUG, _unkeyed())
    await kit.store.open_sittings(USER, SLUG)
    await kit.store.sittings_since(USER, SLUG, today - LOOKBACK)
    return kit.meter.take()


@pytest.mark.slow
async def test_a_facts_read_over_three_years_stays_under_its_budget_and_every_document_stays_small(kit):
    fixture = await three_years(kit)
    assert fixture.values > 12_000 and fixture.evidence > 8_500 and fixture.sittings > 1_850
    today = fixture.last + timedelta(days=1)
    in_lookback = sum(1 for d in kit.raw("coaching_sittings").values()
                      if d["performed_on"] >= (today - LOOKBACK).isoformat())
    reads = await _facts_shaped_read(kit, today)
    # bounded by the schema and the look-back alone; 6 small documents: `_latest_evidence`, `_pointer`, `_mirror`,
    # `_exit_plan`, `_exit_sitting` and `_last_note` (the newest note per step, RFC §5.3.7 item 3; P12)
    assert reads == len(_unkeyed()) + 6 + 1 + in_lookback
    assert reads <= FACTS_READ_BUDGET
    largest = max(len(json.dumps(d, default=str).encode())
                  for sub in ("coaching_current", "coaching_current/toy:skill_label/keys")
                  for d in kit.raw(sub).values())
    assert largest < 64 * 1024


async def test_the_store_writes_its_documents_under_the_pinned_names(kit):
    """Every key the store writes in its own documents is a name of `names.py`, the golden file's source."""
    from src.domain.coaching import names as n

    await kit.append(_flat(DAY, 0, "val-1"), drill("ev-1"), plan("plan-1"))
    await kit.store.commit(USER, SLUG, CommitNames(counters=("value",)), lambda reads: CommitWrites(
        pointer=PointerMark("u1:l1"), mirror=MirrorMark("stage", 1, DAY), answer=reads.allocate("value")))
    await kit.store.claim_day(USER, SLUG, DAY, at(DAY))
    await kit.store.count_client_day(USER, DAY, SLUG, 1)
    current = kit.raw("coaching_current")
    projection = current["toy:check_result"]
    # A stored map has no order of its keys (Firestore gives them back in its own), so each document is compared by its
    # names; sorted, not as a set, so a name pinned twice fails too.
    for document, pinned in (
            (projection, n.PROJECTION_FIELDS),
            (projection["anchors"], n.ANCHORS_FIELDS),
            (projection["anchors"]["by_step"]["toy:retest_check"], n.ANCHOR_FIELDS),
            (projection["anchors"]["by_value"][0], n.ANCHOR_VALUE_FIELDS),
            (current[n.EXIT_DOCUMENTS[RecordKind.PLAN]], n.EXIT_FIELDS),
            (current["_latest_evidence"], n.LATEST_EVIDENCE_FIELDS),
            (current["_pointer"], n.POINTER_FIELDS),
            (current["_mirror"], n.MIRROR_FIELDS),
            (current["_claims"], n.CLAIMS_FIELDS),
            (kit.raw(f"{n.CURRENT_COLLECTION}/{n.ID_COUNTERS}/{n.COUNTERS_COLLECTION}")["value"], n.COUNTER_FIELDS),
            (kit.db.collection(CLIENT_DAYS).docs[f"{USER}:2027-03-08"], n.CLIENT_DAY_FIELDS)):
        assert sorted(document) == sorted(pinned)
    assert set(n.RECORD_COLLECTIONS.values()) | {n.PROGRAMME_COLLECTION, n.CURRENT_COLLECTION,
                                                 n.CLIENT_DAYS_COLLECTION} == set(n.COLLECTIONS)


# ----------------------------------------------------------------------------- nothing is erased


def test_the_store_never_deletes():
    """No delete in the port (§5.2.4): the adapter calls no `delete` and writes no `purge_after`."""
    tree = ast.parse(ADAPTER.read_text())
    calls = {n.func.attr for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
    assert "delete" not in calls and "recursive_delete" not in calls
    assert "purge_after" not in {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant)}


def test_a_schema_names_the_kernel_and_every_registered_type():
    schema = StoreSchema.of([toy.descriptor()])
    assert schema.attribute(AVAILABILITY) is not None and schema.attribute("toy:kit") is not None
    assert schema.record_fields(toy.SESSION) and schema.line_fields("toy")[0].name == "drill"
    assert StoreSchema.of().attribute("toy:kit") is None and schema.line_fields("absent") == ()
    assert REC == f"{USER}:{SLUG}"


# ----------------------------------------------------------------------------- a pack copy and its parts


def _copy(id: str = "pc-1", parts=("drills-left", "drills-right")) -> PackCopy:
    return PackCopy(envelope=env(id, RecordKind.PACK_COPY, by="engine", actor="code"), pack="toy-pack", pack_version=3,
                    serves="start", parts=parts)


LEFT = PackPart("drills-left", ({"id": "D1", "text": "toy drill one", "tags": ("one", "two")},))
RIGHT = PackPart("drills-right", ({"id": "D2", "held": [{"kind": "k1", "text": "toy text"}]},))


async def _write_copy(kit, *records, parts) -> None:
    await kit.store.commit(USER, SLUG, CommitNames(),
                           lambda reads: CommitWrites(records=tuple(records), pack_parts=tuple(parts)))


async def test_a_pack_copy_and_its_parts_are_one_commit_and_a_part_is_one_read(kit):
    await _write_copy(kit, _copy(), parts=(RIGHT, LEFT))
    assert set(kit.raw("coaching_code_pack_copies")) == {"pc-1"}
    assert kit.raw("coaching_code_pack_copies/pc-1/parts") == {
        "drills-left": {"part": "drills-left", "records": [{"id": "D1", "text": "toy drill one", "tags": ["one", "two"]}]},
        "drills-right": {"part": "drills-right", "records": [{"id": "D2", "held": [{"kind": "k1", "text": "toy text"}]}]}}
    kit.meter.take()
    assert await kit.store.read_pack_part(USER, SLUG, "pc-1", "drills-right") == RIGHT
    assert await kit.store.read_pack_part(USER, SLUG, "pc-1", "drills-up") is None
    assert await kit.store.read_pack_part(USER, SLUG, "pc-2", "drills-left") is None
    assert kit.meter.take() == 3
    # The copy's record is read without its parts, which no list of records carries.
    assert (await kit.store.records_on(USER, SLUG, RecordKind.PACK_COPY, DAY)).records == (_copy(),)
    assert [r async for r in kit.store.programme_records(USER, SLUG)] == [_copy()]


@pytest.mark.parametrize("records, parts", [
    ((_copy(),), (LEFT,)),                                                        # a part it names is not given
    ((_copy(parts=("drills-left",)),), (LEFT, RIGHT)),                            # a part it does not name
    ((_copy(parts=("drills-left",)),), (LEFT, LEFT)),                             # one part twice
    ((), (LEFT,)),                                                                # parts of no copy
    ((_copy(parts=("drills-left",)), _copy("pc-2", ("drills-left",))), (LEFT,)),  # which of the two copies
])
async def test_parts_that_are_not_the_ones_the_copy_names_write_nothing(kit, records, parts):
    with pytest.raises(ValueError, match="the ones its one pack copy names"):
        await _write_copy(kit, *records, parts=parts)
    assert kit.raw("coaching_code_pack_copies") == {} and kit.raw("coaching_code_pack_copies/pc-1/parts") == {}


async def test_a_part_that_cannot_name_a_document_is_refused(kit):
    for name in ("", "drills/left"):
        with pytest.raises(ValueError, match="cannot name a pack part"):
            await _write_copy(kit, _copy(parts=(name,)), parts=(PackPart(name, ()),))
        with pytest.raises(ValueError, match="cannot name a pack part"):
            await kit.store.read_pack_part(USER, SLUG, "pc-1", name)
    assert kit.raw("coaching_code_pack_copies") == {}


async def test_two_copies_at_once_are_two_whole_copies(kit):
    """The body that lost the race runs again from fresh reads and allocates the next id: each copy has its own parts.
    The fake always interleaves the two commits, so there the lost race itself is pinned; a real database may as well
    run them one after the other, so there only what holds in any order is."""
    attempts = []

    def apply(reads):
        number = reads.allocate("pack_copy")
        attempts.append(number)
        return CommitWrites(records=(_copy(f"pc-{number}"),), pack_parts=(LEFT, RIGHT), answer=number)

    names = CommitNames(counters=("pack_copy",))
    done = await asyncio.gather(*(kit.store.commit(USER, SLUG, names, apply) for _ in range(2)))
    if isinstance(kit.db, EvalDb):
        assert sorted(attempts) == [1, 1, 2]
    assert sorted(d.answer for d in done) == [1, 2]    # what each commit kept: no id allocated twice
    assert set(kit.raw("coaching_code_pack_copies")) == {"pc-1", "pc-2"}
    for id_ in ("pc-1", "pc-2"):
        assert set(kit.raw(f"coaching_code_pack_copies/{id_}/parts")) == {"drills-left", "drills-right"}


# ----------------------------------------------------------------------------- the stamped pointer, a day's new sitting

STAMPED = PointerMark("u1:l2", "plan-1", 2, 1)


async def test_the_pointer_is_stored_with_its_plan_and_read_back_whole(kit):
    await kit.store.commit(USER, SLUG, CommitNames(), lambda reads: CommitWrites(pointer=STAMPED))
    assert kit.raw("coaching_current")["_pointer"] == {"line": "u1:l2", "plan": "plan-1", "version": 2, "attempt": 1}
    seen = []
    record = sitting(1)
    await kit.store.sitting_conditional(USER, SLUG, record.envelope.id, None, lambda s, p: (
        seen.append(p), SittingChange(record, replace(p, line=None)))[1])
    again = await kit.store.commit(USER, SLUG, CommitNames(pointer=True), lambda reads: CommitWrites(answer=reads.pointer))
    assert seen == [STAMPED] and again.answer == replace(STAMPED, line=None)


async def test_a_pointer_that_does_not_read_is_no_pointer_and_is_logged(kit, caplog):
    await kit.db.collection(f"eval_projects/{USER}:{SLUG}/coaching_current").document("_pointer").set(
        {"line": "u1:l2", "plan": 7, "version": "two", "attempt": 1})
    read = await kit.store.commit(USER, SLUG, CommitNames(pointer=True), lambda reads: CommitWrites(answer=reads.pointer))
    assert read.answer is None and "the pointer does not read" in caplog.text


async def test_a_commit_reads_the_days_sittings_and_adds_one_of_that_day_only(kit):
    first, other_day = sitting(1), sitting(1, on=DAY + timedelta(days=1))
    await kit.open(first)
    shut = await kit.close(first)
    await kit.open(other_day)
    told = closed(sitting(2))
    names = CommitNames(sittings_on=DAY)
    done = await kit.store.commit(USER, SLUG, names, lambda reads: CommitWrites(sittings=(told,),
                                                                               answer=reads.day_sittings))
    assert done.answer == (shut,) and set(kit.raw("coaching_sittings")) == {
        first.envelope.id, told.envelope.id, other_day.envelope.id}
    for wrong, why in ((sitting(1), "adds one of the day it read"), (sitting(3, on=DAY + timedelta(days=2)), "of the day"),
                       (replace(told, envelope=sitting(4).envelope, closed_at=None), "a close sets closed_at"),
                       (replace(closed(sitting(5)), amendments=(Amendment(DAY, at(DAY), "code", {"drills": 1}),)), "open")):
        with pytest.raises(ValueError, match=why):
            await kit.store.commit(USER, SLUG, names, lambda reads: CommitWrites(sittings=(wrong,)))
    with pytest.raises(ValueError, match="of the day it read"):
        await kit.store.commit(USER, SLUG, CommitNames(), lambda reads: CommitWrites(sittings=(sitting(6),)))


async def test_a_sittings_flags_may_change_when_it_is_judged_and_nothing_else_of_its_opening(kit):
    opened = sitting(1)
    await kit.open(opened)
    flagged = replace(opened.envelope, flags=("yes_kept_partial",))
    shut = await kit.store.sitting_conditional(USER, SLUG, opened.envelope.id, SittingStatus.OPEN, lambda s, p: (
        SittingChange(replace(closed(s), envelope=flagged, closed_turn="t-9"))))
    assert shut.envelope.flags == ("yes_kept_partial",)
    added = Amendment(DAY, at(DAY, 90), "code", {"drills": 4}, turn="t-10")
    for wrong in (replace(shut, closed_turn="t-11", amendments=(added,)),
                  replace(shut, envelope=replace(flagged, why="other"), amendments=(added,))):
        with pytest.raises(ValueError):
            await kit.store.sitting_conditional(USER, SLUG, opened.envelope.id, SittingStatus.CLOSED,
                                                lambda s, p: SittingChange(wrong))
    kept = await kit.store.sitting_conditional(USER, SLUG, opened.envelope.id, SittingStatus.CLOSED, lambda s, p: (
        SittingChange(replace(shut, envelope=opened.envelope, amendments=(added,)))))
    assert kept.envelope.flags == () and kept.amendments[0].turn == "t-10"


@pytest.mark.parametrize("late", [False, True], ids=["both-at-once", "one-after-the-other-committed"])
async def test_a_sitting_written_since_the_days_were_read_runs_the_commit_again_over_it(kit, monkeypatch, late):
    """Two openers of one empty day, both past their reading of it before either writes: one opens the sitting, the
    other's commit runs again and is fed the day as it is now. The other sitting comes from a second commit, never from a
    write inside `apply`: on the real database the open transaction holds the day it read, empty or not, so such a write
    waits for the transaction and the transaction for `apply`. For the same reason the late opener cannot hold its
    reading there until the first has committed (the fake locks no empty query result): it goes on after a second."""
    key = sitting(1).envelope.id
    arrived, both, committed = [], asyncio.Event(), asyncio.Event()
    read = kit.db.get_all

    async def held(refs, **kwargs):             # the one read after `apply`: the new sitting's own key
        arrived.append(key)
        last = late and len(arrived) == 2
        found = [] if last else [snap async for snap in read(refs, **kwargs)]
        if len(arrived) >= 2:
            both.set()
        await asyncio.wait_for(both.wait(), 20)
        if last:
            await asyncio.wait([asyncio.ensure_future(committed.wait())], timeout=1)
            found = [snap async for snap in read(refs, **kwargs)]
        for snap in found:
            yield snap

    monkeypatch.setattr(kit.db, "get_all", held)
    seen = {1: [], 2: []}
    theirs = {n: replace(sitting(1), opened_at=at(DAY, n)) for n in seen}

    async def opener(n):
        def apply(reads):
            seen[n].append(tuple(s.envelope.id for s in reads.day_sittings))
            return CommitWrites(answer="fed") if reads.day_sittings else CommitWrites(sittings=(theirs[n],), answer="opened")

        done = await kit.store.commit(USER, SLUG, CommitNames(sittings_on=DAY), apply)
        committed.set()
        return done.answer

    answers = dict(zip(seen, await asyncio.gather(*(opener(n) for n in seen))))
    assert sorted(answers.values()) == ["fed", "opened"]
    opened, fed = sorted(answers, key=answers.get, reverse=True)
    assert set(seen[opened]) == {()}
    assert len(seen[fed]) > 1 and seen[fed] == [()] * (len(seen[fed]) - 1) + [(key,)]
    assert (await kit.store.sittings_since(USER, SLUG, DAY)).records == (theirs[opened],)


async def test_a_sitting_closed_in_a_commit_keeps_the_keys_a_later_version_wrote(kit):
    opened = sitting(1)
    await kit.open(opened)
    kit.raw("coaching_sittings")[opened.envelope.id]["toy_later"] = "kept"
    await kit.store.commit(USER, SLUG, CommitNames(open_sittings=True), lambda reads: CommitWrites(
        sittings=(closed(reads.open_sittings[0]),)))
    stored = kit.raw("coaching_sittings")[opened.envelope.id]
    assert (stored["status"], stored["toy_later"]) == ("closed", "kept")


# ----------------------------------------------------------------------------- evidence corrected by a later record


def _instead(id: str, old, **over):
    return replace(old, envelope=replace(old.envelope, id=id), supersedes=old.envelope.id, **over)


async def _latest(kit) -> dict:
    """The newest evidence per kind as read, which must be the rebuild's."""
    records = [r async for r in kit.store.programme_records(USER, SLUG)]
    rebuilt = rebuild_projection([], SCHEMA.attribute, evidence=[r for r in records if r.envelope.kind == "evidence"])
    held = (await kit.store.read_projection(USER, SLUG, ())).latest_evidence
    assert held == rebuilt.latest_evidence
    return {kind: r.envelope.id for kind, r in held.items()}


async def test_a_superseded_record_is_kept_in_the_log_and_read_by_nobody_else(kit):
    old, other = drill("ev-1", minute=1), drill("ev-2", minute=2)
    await kit.append(old, other)
    left = _instead("ev-3", old, fields={"reps": 5, "side": "left"}, named_at_first={"side": None})
    right = _instead("ev-4", old, fields={"reps": 7, "side": "right"})
    before = dict(kit.raw("coaching_evidence")["ev-1"])
    await kit.append(left, right)
    assert (await kit.store.evidence_since(USER, SLUG, DAY)).records == (left, right, other)
    assert kit.raw("coaching_evidence")["ev-1"] == before                       # nothing is erased or changed
    assert await kit.store.evidence_record(USER, SLUG, "ev-1") == old
    assert await _latest(kit) == {"toy:drill": "ev-2"}
    seen = []
    await kit.store.commit(USER, SLUG, CommitNames(evidence_on=DAY), lambda reads: seen.append(
        (reads.day_evidence, reads.day_replaced)) or CommitWrites())
    assert [(sorted(r.envelope.id for r in counting), [r.envelope.id for r in rest]) for counting, rest in seen] == [
        (["ev-2", "ev-3", "ev-4"], ["ev-1"])]


async def test_the_newest_evidence_follows_a_correction_a_withdrawal_and_its_undoing(kit):
    yesterday, old = drill("ev-1", DAY - timedelta(days=1)), drill("ev-2", minute=3)
    await kit.append(yesterday, old)
    better = _instead("ev-3", old, fields={"reps": 9, "side": "right"})
    await kit.append(better)
    assert await _latest(kit) == {"toy:drill": "ev-3"}
    gone = _instead("ev-4", better, withdrawn=True)
    await kit.append(gone)
    assert await _latest(kit) == {"toy:drill": "ev-1"}                          # the newest one left, of another day
    assert (await kit.store.evidence_since(USER, SLUG, DAY)).records == ()
    await kit.append(_instead("ev-5", gone, withdrawn=False))
    assert await _latest(kit) == {"toy:drill": "ev-5"}
    await kit.append(_instead("ev-6", yesterday, withdrawn=True))
    assert await _latest(kit) == {"toy:drill": "ev-5"}                          # an older one withdrawn moves nothing


async def test_a_kind_whose_only_record_is_withdrawn_has_no_newest_one(kit):
    await kit.append(drill("ev-1"))
    await kit.append(_instead("ev-2", drill("ev-1"), withdrawn=True))
    assert await _latest(kit) == {}


async def test_a_record_written_before_corrections_existed_reads_as_it_did(kit):
    await kit.append(drill("ev-1"))
    stored = kit.raw("coaching_evidence")["ev-1"]
    for name in ("supersedes", "withdrawn", "named_at_first"):
        del stored[name]
    assert (await kit.store.evidence_since(USER, SLUG, DAY)).records == (drill("ev-1"),)
    assert drill("ev-1").line_fields == drill("ev-1").fields


@pytest.mark.parametrize("record_id", ["", "ev-9", "ev/1"])
async def test_evidence_that_is_not_on_record_is_none(kit, record_id):
    assert await kit.store.evidence_record(USER, SLUG, record_id) is None
