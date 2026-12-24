"""The step at work and its progress (COACHING_PLATFORM_RFC §5.3.7 items 3 and 5). Pure: stdlib and domain.

**The step at work** is computed from records, never written: the step of the coach's latest `coaching` call unless
that step's exit write came after it, and the step `bound_for` names; at most two, the latest call's first. Before the
first coach write, with nothing bound, it is `start`: a programme begins there, and nothing written could say so. Code
reads what the coach wrote and decides no next step.
- The latest call is the newest anchor (`on`, then `at`) a coach write left: a value's per-step anchors, a plan
  record's exit anchor, the newest evidence per kind. Writes `by: engine` and a sitting's close (code's, at the day's
  end or a pause) are no call.
- Its step has exited when the step's exit write (`EXIT_WRITES` for a kernel step, `StepUse.exit_write` for a type's)
  is at or after that step's latest write: the exit is the call's last word.

**The progress section** is, for one step at work, its exit row (for intake: whether every placed belief has a value
or `not_shown`, and the type's intake-complete fact) and, only where the type declares one, its checklist. A done
attribute item carries its value; the summary words it (`value_words`: free text quoted on one line, so a value can
never add a line to the system-voice part). One window:
records after this step's last exit write, and for intake within the current epoch, so a re-intake never starts out
done. An evidence item counts what its kind may come from (`evidence_sources.counts`, the write's own rule); its key,
where it has one, is matched with the record's `page_by` field when the kind declares that field, else with what the
record is `about`. An item of `entries` is a line only while its attribute holds nothing in force, whenever it would
have been written; it is no belief that intake places, so the exit does not wait for it. An item of `told`, what only the
client can say, is there while the record holds nothing of it, whenever it was told, so a second intake asks for none of
it again; the exits of `start` and `intake` wait for it (`write_rules.held_at_end`). An open attribute item whose evidence of
the same key is in says so: what it waits for is the coach's own judgement.

Public interface:
    steps_at_work(anchors, latest_evidence, bound_for, descriptor) -> tuple of step ids
    step_exit(anchors, step, descriptor) -> Optional[Anchor]
    ProgressItem(name, state, detail, words, shown_by), ProgressState
    progress(step, descriptor, facts, epoch, evidence, since, empty) -> Tuple[ProgressItem, ...]
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum
from typing import Any, Collection, Dict, Iterable, List, Mapping, Optional, Tuple

from .anchors import Anchor, Anchors, exit_anchor
from .descriptor import TypeDescriptor
from .evidence_sources import counts
from .extension.steps import ChecklistItem, ChecklistKind
from .extension.vocabulary import EvidenceKind, MergeRule
from .facts import Facts
from .kernel_vocabulary import KERNEL_VOCABULARY
from .names import ENGINE, INTAKE, NOT_SHOWN, START, Actor, RecordKind
from .records import EvidenceRecord, ValueRecord
from .write_rules import is_told, placed_beliefs

_NOT_CALLS = frozenset({RecordKind.SITTING.value})       # exit documents written by code alone


def _later(a: Anchor, b: Optional[Anchor]) -> bool:
    return b is None or (a.on, a.at) > (b.on, b.at)


def _latest_writes(anchors: Mapping[str, Anchors],
                   latest_evidence: Iterable[EvidenceRecord]) -> Dict[str, Anchor]:
    """Each step's latest coach write, over every anchor read."""
    latest: Dict[str, Anchor] = {}
    for path, doc in anchors.items():
        if path in _NOT_CALLS or path.endswith("/"):     # a computed every-entry exit is no call (`anchors`)
            continue
        for step, anchor in doc.by_step.items():
            if step != ENGINE and _later(anchor, latest.get(step)):
                latest[step] = anchor
    for record in latest_evidence:
        env = record.envelope
        anchor = Anchor(env.id, env.on, env.at)
        if env.actor == Actor.COACH_TURN.value and env.by != ENGINE and _later(anchor, latest.get(env.by)):
            latest[env.by] = anchor
    return latest


def step_exit(anchors: Mapping[str, Anchors], step: str, descriptor: TypeDescriptor) -> Optional[Anchor]:
    """`step`'s latest exit write, or None (a type step's from its `StepUse.exit_write`)."""
    use = descriptor.steps.use(step)
    if use is not None and use.exit_write is not None:
        return exit_anchor(anchors, step, use.exit_write.attribute, use.exit_write.every_entry)
    return exit_anchor(anchors, step)


def steps_at_work(anchors: Mapping[str, Anchors], latest_evidence: Iterable[EvidenceRecord],
                  bound_for: Optional[str], descriptor: TypeDescriptor) -> Tuple[str, ...]:
    latest = _latest_writes(anchors, latest_evidence)
    if not latest and not bound_for:
        return (START,)
    steps = []
    if latest:
        step, anchor = max(latest.items(), key=lambda item: (item[1].on, item[1].at))
        done = step_exit(anchors, step, descriptor)
        if done is None or (done.on, done.at) < (anchor.on, anchor.at):
            steps.append(step)
    if bound_for and bound_for not in steps:
        steps.append(bound_for)
    return tuple(steps[:2])


class ProgressState(str, Enum):
    DONE = "done"
    NOT_SHOWN = "not_shown"
    OPEN = "open"
    YES = "yes"
    NO = "no"
    NOT_COMPUTED = "not_computed"
    NONE_YET = "none_yet"
    UNTOLD = "untold"


@dataclass(frozen=True)
class ProgressItem:
    """One line of the progress section: an exit-row item (`exit` True) or a checklist item; `detail` is what was
    gathered (an evidence item's count), `value` a done attribute item's value, `words` the item's own
    (`ChecklistItem.words`), `shown_by` the evidence item that is in while this belief is open."""

    name: str
    state: ProgressState
    detail: str = ""
    exit: bool = False
    value: Optional[ValueRecord] = None          # a done attribute item's value, worded by the summary (quoted)
    words: str = ""
    shown_by: str = ""


def _attribute(descriptor: TypeDescriptor, name: str) -> Any:
    return KERNEL_VOCABULARY.attribute(name) or descriptor.vocabulary.attribute(name)


def _in_window(env: Any, since: Optional[Anchor]) -> bool:
    return since is None or (env.on, env.at) > (since.on, since.at)


def _keyed(record: EvidenceRecord, kind: EvidenceKind, key: Optional[str], page_by: Optional[str]) -> bool:
    """Whether a record is of the item's key (module docstring)."""
    if key is None:
        return True
    if page_by and any(spec.name == page_by for spec in kind.fields):
        return record.fields.get(page_by) == key
    return key in record.about


def _attribute_item(item: ChecklistItem, descriptor: TypeDescriptor, facts: Facts, epoch: Optional[str],
                    since: Optional[Anchor], intake: bool) -> ProgressItem:
    name = f"{item.name}:{item.key}" if item.key else item.name
    value = facts.value(item.name, item.key)
    attribute = _attribute(descriptor, item.name)
    if value is None:
        return ProgressItem(name, ProgressState.OPEN, words=item.words)
    if intake and attribute is not None and attribute.merge is MergeRule.STANDING:
        fresh = value.epoch == epoch
    else:
        fresh = _in_window(value.envelope, since)
    if not fresh:
        return ProgressItem(name, ProgressState.OPEN, words=item.words)
    if value.standing == NOT_SHOWN:
        return ProgressItem(name, ProgressState.NOT_SHOWN)
    return ProgressItem(name, ProgressState.DONE, value=value)


def _evidence_item(item: ChecklistItem, descriptor: TypeDescriptor, evidence: Tuple[EvidenceRecord, ...],
                   since: Optional[Anchor]) -> ProgressItem:
    name = f"{item.name}:{item.key}" if item.key else item.name
    # Registration refuses a checklist's undeclared evidence kind (validation.py), so the kind is declared.
    kind = {k.id: k for k in descriptor.vocabulary.evidence_kinds}[item.name]
    have = sum(1 for e in evidence if e.evidence_kind == item.name and _in_window(e.envelope, since)
               and _keyed(e, kind, item.key, descriptor.views.page_by)
               and counts(kind, e.source.kind, e.source.modality, e.fields))
    if have >= item.count:
        return ProgressItem(name, ProgressState.DONE, f"{have} of {item.count}")
    return ProgressItem(name, ProgressState.OPEN, f"{have} of {item.count}" if have else "")


def _with_evidence(items: Tuple[ProgressItem, ...], checklist: Tuple[ChecklistItem, ...]) -> Tuple[ProgressItem, ...]:
    """The items, each open attribute item with the evidence item of its key that is done."""
    done = {i.name for i in items if i.state is ProgressState.DONE}
    shown = {i.key: name for i in checklist if i.kind is ChecklistKind.EVIDENCE and i.key is not None
             and (name := f"{i.name}:{i.key}") in done}
    waits = {f"{i.name}:{i.key}": shown[i.key] for i in checklist
             if i.kind is ChecklistKind.ATTRIBUTE and i.key in shown}
    return tuple(replace(i, shown_by=waits[i.name]) if i.state is ProgressState.OPEN and i.name in waits else i
                 for i in items)


def _fact_state(facts: Facts, name: str) -> ProgressState:
    if "type_facts" in facts.unread_sources or name not in facts.type_facts.typed:
        return ProgressState.NOT_COMPUTED
    return ProgressState.YES if facts.type_facts.typed[name] else ProgressState.NO


def progress(step: str, descriptor: TypeDescriptor, facts: Facts, epoch: Optional[str],
             evidence: Tuple[EvidenceRecord, ...], since: Optional[Anchor],
             empty: Collection[str] = ()) -> Tuple[ProgressItem, ...]:
    """The progress items of `step` (module docstring): `since` is the step's last exit write, `epoch` the current
    epoch, `evidence` the evidence read from the window's day on, `empty` the attributes of its `entries` items that hold
    nothing."""
    intake = step == INTAKE
    items: List[ProgressItem] = []
    if intake:
        placed = placed_beliefs(descriptor)
        beliefs = [_attribute_item(i, descriptor, facts, epoch, since, True) for i in placed]
        settled = all(b.state in (ProgressState.DONE, ProgressState.NOT_SHOWN) for b in beliefs)
        items.append(ProgressItem("placed beliefs", ProgressState.YES if settled else ProgressState.NO, exit=True))
        fact = descriptor.steps.intake_complete
        if fact:
            items.append(ProgressItem(fact, _fact_state(facts, fact), exit=True,
                                      words=descriptor.steps.intake_complete_words))
    use = descriptor.steps.use(step)
    checklist = use.checklist if use is not None else ()
    for item in checklist:
        if item.kind is ChecklistKind.ATTRIBUTE:
            items.append(_attribute_item(item, descriptor, facts, epoch, since, intake))
        elif item.kind is ChecklistKind.EVIDENCE:
            items.append(_evidence_item(item, descriptor, evidence, since))
        elif item.kind is ChecklistKind.TOLD:
            items.extend([] if is_told(facts.values.get(item.name, ())) else [
                ProgressItem(item.name, ProgressState.UNTOLD, words=item.words)])
        elif item.kind is ChecklistKind.ENTRIES:
            items.extend([ProgressItem(item.name, ProgressState.NONE_YET)] if item.name in empty else [])
        else:
            state = _fact_state(facts, item.name)
            items.append(ProgressItem(item.name, ProgressState.DONE if state is ProgressState.YES else
                                      ProgressState.OPEN if state is ProgressState.NO else state))
    return _with_evidence(tuple(items), checklist)
