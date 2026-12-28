"""What the fold of a course's talk may put right on record, and why it is refused (COACHING_PLATFORM_RFC §5.7,
`docs/04_solution_strategy/decisions/fold_puts_the_record_right.md`). Pure.

`fold_writes.py` judges what rests on the talk; here is what names a thing on record (`fold_gaps.py` gives the names), and what
the learner told of their life. Whether an id fits, whether words were theirs and which slip is which are the fold's to
judge. Code keeps to what it can know:

| Kind | Its fields | Code checks |
|---|---|---|
| `correct` | `item`, `mistake`, `verdict` | the record is a mistake or a verdict; the ids are the course's; a verdict keeps an item |
| `split` | `into`: objects with `item`, `mistake`, `note` | the record is a mistake; at least two parts, each with an id or a note; the ids |
| `withdraw` | | the record is a mistake or a verdict |
| `label` | `value`, `cites`, `next_check`, `check` | the name is an item of the course and a skill; `said_right` is of speaking alone; what it cites, or what replaced that, are answers on that item in that skill; a known one has a right answer cited and no miss on that day or later; the check's day is one to come; null takes the day or the words of the check away, and one left out stays |
| `leave` | `answer` | the name is a gap the fold was asked about |
| `lesson_end` | `homework_message`, `call_sheet` | `fold_end.py` |
| `fact` | `about`, `date` | the kernel has found the quote in typed words; the record has no such entry yet |

A record that was corrected already is left to the write itself, which knows whether it was by this very item, applied again
after a crash. A label and a gap's reason that stand with the same content are `ALREADY`,
a label only when its value, its check and the check's day are the same. Where the course stands, its plans,
the homework as it was given and the levels are no kind here: they are the tutor's to agree with the learner.

Public interface:
    CORRECT, SPLIT, WITHDRAW, LABEL, LEAVE, FACT, RECORD_KINDS       the kinds; all but `fact` name a record
    FACTS                                    the kernel's lists a `fact` may be added to
    FOLD_SETS                                the attributes a fold may set or add to (`TypeDescriptor.fold_sets`)
    amended(item, things, shelf, words=()) -> Refusal | Observation | End | ALREADY       the observation is the write's one
                                             record; `words`: the ids of the learner's words, which a sheet may look for
"""
from __future__ import annotations

from datetime import date
from typing import Any, Callable, Collection, Dict, Final, List, Mapping, Optional, Tuple, Union

from ...coaching.api import EvidenceRecord, FoldItem, nameable
from .boxes import LESSON_BOX
from .fold_gaps import Shelf, failed, lacks
from .fold_end import LESSON_END, End, lesson_end
from .fold_writes import ALREADY, Already, Observation, Refusal
from .lesson_rule import IN_PART, KNOWN, WHOLE_IN, CourseThings, LabelOf
from .vocabulary import ERROR, GAP_ANSWER, ITEM_LABEL, SKILLS, VERDICT

CORRECT, SPLIT, WITHDRAW, LABEL, LEAVE, FACT = "correct", "split", "withdraw", "label", "leave", "fact"
RECORD_KINDS: Final[Tuple[str, ...]] = (CORRECT, SPLIT, WITHDRAW, LABEL, LEAVE, LESSON_END)
FACTS: Final[Tuple[str, ...]] = ("events", "situations", "interests", "requests")
FOLD_SETS: Final[Tuple[str, ...]] = (ITEM_LABEL, GAP_ANSWER, *FACTS)
LEFT_ANSWERS: Final[Tuple[str, ...]] = ("no_id_fits", "not_sure")
_LABEL_VALUES: Final[Tuple[str, ...]] = ("unknown", "shaky", IN_PART, *KNOWN)
_DATED: Final[Tuple[str, ...]] = ("events", "situations")
_AGAIN: Final[str] = "correction: "                 # the kernel's sign that a value of the same day is put right

Amended = Union[Refusal, Observation, Already, End]


def _text(value: Any) -> str:
    return " ".join(value.split()) if isinstance(value, str) else ""


def _held(item: FoldItem) -> Optional[EvidenceRecord]:
    return next((e for e in item.talk.evidence if e.envelope.id == item.write.record), None)


def _ids(item: FoldItem, things: CourseThings, given: Mapping[str, Any]) -> Union[Refusal, Dict[str, Optional[str]]]:
    """The ids `given` sets, as the pack writes them; None for one it takes away."""
    facts, found = item.talk.facts, {}
    for name, known in (("item", things.items_of(facts)), ("mistake", things.mistakes_of(facts))):
        if name in given:
            sent = _text(given[name])
            if given[name] is not None and not sent:
                return Refusal.FIELDS
            found[name] = next((i for i in known if i.casefold() == sent.casefold()), "") if sent else None
            if found[name] == "":
                return Refusal.UNKNOWN_ID
    return found


def _amend(item: FoldItem, **how: Any) -> Observation:
    return Observation({"op": "amend", "record": item.write.record, "why": item.write.why, **how})


def _correct(item: FoldItem, things: CourseThings, shelf: Shelf) -> Amended:
    held, sent = _held(item), item.write.fields
    if held is not None and held.evidence_kind not in (ERROR, VERDICT):
        return Refusal.NO_ANSWER
    ids = _ids(item, things, sent)
    if isinstance(ids, Refusal):
        return ids
    fields: Dict[str, Any] = dict(ids)
    of_verdict = "verdict" in sent
    if of_verdict:
        fields["verdict"] = _text(sent["verdict"]).lower()
    if not fields or of_verdict and fields["verdict"] not in ("right", "wrong"):
        return Refusal.FIELDS
    if held is not None and (fields.get("item", "") is None or "mistake" in fields if held.evidence_kind == VERDICT else of_verdict):
        return Refusal.FIELDS                       # a verdict is of an item and names no mistake; a mistake has no verdict
    return _amend(item, into=[{"fields": fields}])


def _split(item: FoldItem, things: CourseThings, shelf: Shelf) -> Amended:
    held, into = _held(item), item.write.fields.get("into")
    if held is not None and held.evidence_kind != ERROR:
        return Refusal.NO_ANSWER
    if not isinstance(into, list) or len(into) < 2 or not all(isinstance(part, Mapping) for part in into):
        return Refusal.FIELDS
    parts: List[Dict[str, Any]] = []
    for part in into:
        ids, note = _ids(item, things, part), _text(part.get("note"))
        if isinstance(ids, Refusal):
            return ids
        if not note and not any(ids.values()):
            return Refusal.FIELDS
        parts.append({"fields": {"item": None, "mistake": None, **ids}, "note": note})
    return _amend(item, into=parts)


def _withdraw(item: FoldItem, things: CourseThings, shelf: Shelf) -> Amended:
    held = _held(item)
    return Refusal.NO_ANSWER if held is not None and held.evidence_kind not in (ERROR, VERDICT) else _amend(item, withdraw=True)


def _set(item: FoldItem, attribute: str, key: str, stands: bool, **what: Any) -> Observation:
    return Observation({"op": "set", "attribute": attribute, "key": key,
                        "why": f"{_AGAIN if stands else ''}{item.write.why}", **what})


def _to_come(value: Any, today: date) -> Optional[date]:
    try:
        found = date.fromisoformat(_text(value))
    except ValueError:
        return None
    return found if found > today else None


def _label(item: FoldItem, things: CourseThings, shelf: Shelf) -> Amended:
    sent, facts = item.write.fields, item.talk.facts
    named, _, skill = item.write.record.partition(":")
    thing = next((i for i in things.items_of(facts) if i.casefold() == named.strip().casefold()), "")
    skill, value = skill.strip().lower(), _text(sent.get("value")).lower()
    if not thing or skill not in SKILLS:
        return Refusal.UNKNOWN_ID
    if value not in _LABEL_VALUES or value == WHOLE_IN["speaking"] and skill != "speaking":
        return Refusal.FIELDS
    key, of = f"{thing}:{skill}", LabelOf(things)
    answers = [e for e in item.talk.evidence if e.evidence_kind in (ERROR, VERDICT) and of(key, e.fields, facts)]
    given = sent.get("cites")
    about = {e.envelope.id for e in answers}
    # the fold knows a record by the id it was shown; one put right since is cited by what stands in its place
    now_of = [[i for i in item.talk.now_of(_text(c)) if i in about] for c in (given if isinstance(given, list) else [given])]
    if not now_of or not all(now_of):
        return Refusal.NOT_CITED
    cites = list(dict.fromkeys(i for ids in now_of for i in ids))
    cited = [e for e in answers if e.envelope.id in cites]
    if value in KNOWN:
        right = max((e.envelope.on for e in cited if not failed(e)), default=None)
        if right is None or any(failed(e) and e.envelope.on >= right for e in answers):
            return Refusal.MISSED_SINCE
    now = shelf.label(key)
    held = now.fields if now is not None else {}
    fields: Dict[str, Any] = {"value": value}
    for name in ("next_check", "check"):            # the write merges: what is not named stays as it is
        if sent.get(name) is not None:
            day = _to_come(sent[name], item.day) if name == "next_check" else None
            text = _text(sent[name]) if name == "check" else day.isoformat() if day is not None else ""
            if not text:
                return Refusal.FIELDS
            fields[name] = text
        elif name in sent and held.get(name) is not None:
            fields[name] = None
    stands = now is not None and all(v is not None and str(held.get(name)) == v for name, v in fields.items())
    if now is not None and stands and not any(
            e.counts_from > now.envelope.at for e in answers):       # one written before an answer it could not count is said anew
        return ALREADY
    return _set(item, ITEM_LABEL, key, now is not None, fields=fields, cites=cites)


def _leave(item: FoldItem, things: CourseThings, shelf: Shelf) -> Amended:
    answer = _text(item.write.fields.get("answer")).lower()
    if answer not in LEFT_ANSWERS:
        return Refusal.FIELDS
    lack = next((g for g in lacks(item.talk, things, shelf) if g.gap.id == item.write.record), None)
    if lack is None:        # answered at the first try of this very fold, or none the fold was asked about
        return ALREADY if any(
            f"{v.key}:".startswith(f"{item.write.record}:") for v in shelf.answers) else Refusal.NO_GAP
    return _set(item, GAP_ANSWER, lack.key, False, value=answer)


def _fact(item: FoldItem, things: CourseThings, shelf: Shelf) -> Amended:
    about, sent = _text(item.write.fields.get("about")).lower(), item.write.fields.get("date")
    if about not in FACTS or not item.words or sent is not None and about not in _DATED:
        return Refusal.FIELDS
    fields: Dict[str, Any] = {"text": item.words}
    if sent is not None:
        try:
            fields["date"] = date.fromisoformat(_text(sent)).isoformat()
        except ValueError:
            return Refusal.FIELDS
    kept = (_text(v.fields.get("text")).casefold() for v in item.talk.facts.values.get(about, ()))
    if _text(item.words).casefold() in kept:
        return ALREADY
    return Observation({"op": "add", "attribute": about, "fields": fields, "why": item.write.why})


_JUDGES: Final[Mapping[str, Callable[[FoldItem, CourseThings, Shelf], Amended]]] = {
    CORRECT: _correct, SPLIT: _split, WITHDRAW: _withdraw, LABEL: _label, LEAVE: _leave, FACT: _fact}


def _nameable(item: FoldItem, things: CourseThings, words: Collection[str]) -> Tuple[str, ...]:
    """What the sheet of the lesson's call may name: the reading the lesson's plan and the tutor's own sheet have."""
    facts = item.talk.facts
    return nameable(LESSON_BOX, facts.standing.versions if facts.standing is not None else (),
                    lambda name: facts.values.get(name, ()),
                    (*things.ids, *things.items_of(facts), *things.tasks(facts), *things.mistakes, *words))


def amended(item: FoldItem, things: CourseThings, shelf: Shelf, words: Collection[str] = ()) -> Amended:
    if item.write.kind == LESSON_END and item.write.record:
        return lesson_end(item, _nameable(item, things, words))
    judge = _JUDGES.get(item.write.kind)
    if judge is None or (item.write.kind == FACT) == bool(item.write.record):
        return Refusal.KIND
    return judge(item, things, shelf)
