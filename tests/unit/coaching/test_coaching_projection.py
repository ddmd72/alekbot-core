"""The sharded projection (`src/domain/coaching/projection.py`, COACHING_PLATFORM_RFC §5.2.5, §5.2.6): which document
a value lands in, what is in force after a write, the closed list entries kept, the record-kind exits' anchors, the
newest evidence per kind, and the rebuild from the log. The store's kit checks the same fold on stored documents."""
from dataclasses import replace
from datetime import timedelta

import pytest

from src.domain.coaching.anchors import Anchor, Anchors
from src.domain.coaching.names import EntryStatus, PAUSES, SittingStatus
from src.domain.coaching.projection import (CLOSED_KEPT, DocName, ProjectionDoc, doc_name, exit_of, fold_value,
                                            in_force, rebuild_projection, with_evidence, with_exit)
from src.domain.coaching.store_schema import StoreSchema
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import at, closed, drill, plan, sitting

from .kit import DAY, value

SCHEMA = StoreSchema.of([toy.descriptor()])
CHECK, LEVEL, LABEL = (SCHEMA.attribute(k) for k in ("toy:check_result", "toy:level", "toy:skill_label"))


def _fold(attribute, *records):
    doc = ProjectionDoc(doc_name(attribute, records[0]))
    for record in records:
        doc = fold_value(doc, record, attribute)
    return doc


def test_a_value_lands_in_its_attributes_document_or_its_keys():
    assert doc_name(CHECK, value("val-1", "toy:check_result", {"result": "flat"})) == DocName("toy:check_result")
    keyed = doc_name(LABEL, value("val-2", "toy:skill_label", {"label": "new"}, key="heel-walk"))
    assert keyed == DocName("toy:skill_label", "heel-walk") and keyed.path == "toy:skill_label/heel-walk"
    with pytest.raises(ValueError, match="names its key"):
        doc_name(LABEL, value("val-3", "toy:skill_label", {"label": "new"}))
    with pytest.raises(ValueError, match="does not land"):
        fold_value(ProjectionDoc(DocName("toy:level")), value("val-4", "toy:check_result", {"result": "flat"}), CHECK)


def test_the_latest_write_is_in_force_unless_a_standing_keeps_the_stronger_one():
    doc = _fold(CHECK, value("val-1", "toy:check_result", {"result": "flat"}),
                value("val-2", "toy:check_result", {"result": "better"}, minute=1))
    assert [v.envelope.id for v in doc.values] == ["val-2"] and doc.value().fields == {"result": "better"}
    tested = value("val-3", "toy:level", {"grade": 3}, by="toy:retest_check")
    tested = replace(tested, standing="tested")
    stated = replace(value("val-4", "toy:level", {"grade": 1}, minute=1), standing="stated")
    doc = _fold(LEVEL, tested, stated)
    assert doc.value().envelope.id == "val-3"                   # M3: a weaker standing is kept in the log only
    assert doc.anchors.by_step["intake"].id == "val-4"          # but every write moves its step's anchor


def test_a_superseding_record_takes_the_superseded_ones_place():
    first = value("val-1", "toy:check_result", {"result": "flat"}, by="toy:retest_check")
    fix = replace(value("val-2", "toy:check_result", {"result": "better"}, minute=1, by="toy:retest_check"),
                  supersedes="val-1")
    doc = _fold(CHECK, first, fix)
    assert [v.envelope.id for v in doc.values] == ["val-2"] and doc.anchors.by_step["toy:retest_check"].id == "val-2"


def test_a_list_keeps_its_open_entries_and_its_latest_closed_ones():
    pauses = SCHEMA.attribute(PAUSES)
    records = [value(f"val-{n}", PAUSES, {"start": DAY}, DAY + timedelta(days=n), key=f"brk-{n}")
               for n in range(CLOSED_KEPT + 3)]
    records = [replace(r, status=EntryStatus.ENDED.value) for r in records]
    records.append(replace(value("val-open", PAUSES, {"start": DAY}, DAY, key="brk-open"),
                           status=EntryStatus.OPEN.value))
    doc = _fold(pauses, *records)
    keys = [v.key for v in doc.values]
    assert len(keys) == CLOSED_KEPT + 1 and "brk-open" in keys and {"brk-0", "brk-1", "brk-2"}.isdisjoint(keys)
    assert keys == sorted(keys)


def test_the_record_kind_exits_anchor_a_plan_and_a_sittings_close():
    assert exit_of(plan("plan-1", minute=3)) == Anchor("plan-1", DAY, at(DAY, 3))
    opened = sitting(1)
    assert exit_of(opened) is None
    assert exit_of(closed(opened, 40)) == Anchor(opened.envelope.id, DAY, at(DAY, 40))
    later, earlier = Anchor("plan-1", DAY, at(DAY, 3)), Anchor("plan-2", DAY, at(DAY, 1))
    assert with_exit(with_exit(Anchors(), "plan", later), "plan", earlier).by_step["plan"] == later
    assert closed(opened).status is SittingStatus.CLOSED


def test_the_newest_evidence_of_each_kind_is_kept():
    latest = with_evidence({}, drill("ev-2", minute=5))
    latest = with_evidence(latest, drill("ev-1", minute=1))
    assert latest["toy:drill"].envelope.id == "ev-2"
    assert with_evidence(latest, drill("ev-3", DAY + timedelta(days=1)))["toy:drill"].envelope.id == "ev-3"


def test_the_rebuild_folds_the_log_in_written_order_and_counts_what_it_cannot_read():
    written = [value("val-2", "toy:check_result", {"result": "better"}, minute=5, by="toy:retest_check"),
               value("val-1", "toy:check_result", {"result": "flat"}, minute=1, by="toy:retest_check"),
               value("val-9", "toy:future", {"text": "x"})]
    rebuilt = rebuild_projection(written, SCHEMA.attribute, plans=[plan("plan-1")], sittings=[closed(sitting(1))],
                                 evidence=[drill("ev-1")])
    doc = rebuilt.docs[DocName("toy:check_result")]
    assert doc.value().envelope.id == "val-2" and doc.anchors.by_value[("result", "flat")].id == "val-1"
    assert rebuilt.skipped == 1 and set(rebuilt.exits) == {"plan", "sitting"}
    assert rebuilt.latest_evidence["toy:drill"].envelope.id == "ev-1"


def test_a_record_written_late_but_dated_earlier_stays_in_the_log_only():
    """The stored projection is the (on, at) fold of the log (§5.2.8): a call review carrying the call's day, written
    after a newer value, does not take force; its step's anchor is still the newest of that step."""
    newer = value("val-2", "toy:check_result", {"result": "better"}, DAY + timedelta(days=1), by="intake")
    late = value("val-3", "toy:check_result", {"result": "flat"}, DAY, 30, by="toy:retest_check")
    doc = _fold(CHECK, newer, late)
    assert doc.value().envelope.id == "val-2" and doc.anchors.by_step["toy:retest_check"].id == "val-3"
    assert doc == rebuild_projection([newer, late], SCHEMA.attribute).docs[DocName("toy:check_result")]


def _corrected(id: str, old, **over):
    return replace(old, envelope=replace(old.envelope, id=id), supersedes=old.envelope.id, **over)


def test_evidence_is_in_force_while_nothing_supersedes_it_and_it_is_not_withdrawn():
    first, other = drill("ev-1", minute=1), drill("ev-2", minute=2)
    left, right = _corrected("ev-3", first, fields={"side": "left"}), _corrected("ev-4", first, fields={"side": "right"})
    gone = _corrected("ev-5", other, withdrawn=True)
    back = _corrected("ev-6", gone, withdrawn=False)
    assert in_force([first, other]) == (first, other)
    assert in_force([first, left, right, other]) == (left, right, other)            # a split, or two at the same moment
    assert in_force([first, other, gone]) == (first,)
    assert in_force([other, gone, back]) == (back,)                                 # a chain: its last link alone


def test_the_newest_evidence_rebuilds_from_what_is_in_force_in_written_order():
    ten, nine = drill("ev-10", minute=5), drill("ev-9", minute=5)
    late = _corrected("ev-12", drill("ev-2", minute=1), note="toy note")
    gone = _corrected("ev-11", drill("ev-3", minute=9), withdrawn=True)
    rebuilt = rebuild_projection([], SCHEMA.attribute, evidence=[ten, nine, late, drill("ev-3", minute=9), gone,
                                                               drill("ev-2", minute=1)])
    assert rebuilt.latest_evidence == {"toy:drill": ten}
