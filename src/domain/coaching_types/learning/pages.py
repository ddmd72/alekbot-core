"""A Learning course's own pages under `client/` (COACHING_PLATFORM_RFC §5.3.3, §5.6.1): what the tutor opens to plan
and to judge, and the summary never carries. Pure.

| Page | What it holds | Read when it is opened, beside the facts |
|---|---|---|
| `levels.md` | the level of each skill, the skills with none yet, the certified level, the stage | nothing |
| `words.md` | the learner's phrases by list: learnt, under review (`word_lists.py` defines both), then the dropped ones and the lines whose clock does not read | the words ledger |
| `can-dos.md` | every can-do of the course with what the learner does with it | the can-dos' values; the copy's can-do parts |
| `typical-mistakes.md` | what people of the learner's first language usually get wrong up to their level (`typical_mistakes.py`) | the copy's parts of that layer |
| `programme-items/<part>.md` | one part of the pack copy, each record whole; a course item with what the learner does with it in each skill, and the days it came right or wrong since that was written (`answers_since.py`) | that part; for the course items the items' labels and the answers of the last weeks |

The texts are the programme's own copy's, never the loaded pack's. A programme with no copy (a language no pack covers)
gets the pages with a line that says so. **The day beside a label or a can-do is the day it was last checked**, not when
it became so: a write that only sets the next check renews it (how old a label is, the log tells). **Beside a shaky
label stands why**, the reason its last write gave, cut at a word: the evidence behind it is not read here. **A label
held in part names the corner not seen, or says that nobody noted it.** What the answers after a label count is
said once, at the head of a page that shows any. A retired
record is shown, and says so: it may stand in what was recorded.

There is a page for every part a copy of the packs held may have, so that no text the tutor plans or judges by is out of its
reach: the part's name has the half-level, and `errors-<layer>-<half>` the first-language layer. The packs held may have more
than the course's copy, made when its level began: such a page says that the copy lacks it and when the course gets more
(`NOT_IN_COPY`), so that nobody plans from a level that is not there.

Public interface:
    LEVELS_PAGE, WORDS_PAGE, CAN_DOS_PAGE, ITEMS_FOLDER, WORDS_LEDGER
    pages(layers, halves, since) -> tuple[Page, ...]     layers, halves: the names of the packs' first-language layers and the
                                                     half-levels they have; every page but `typical-mistakes.md`; `since`: what is said
                                                     of the answers after a label (`AnswersSince`; None: nothing)
    NO_CORNER                                        said of a label held in part whose corner is not on record
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, Final, Iterable, List, Mapping, Optional, Set, Tuple

from ...code_signal import cut_at_word, signal_value
from ...coaching.api import RECENT_DAYS, EvidenceRecord, Facts, Page, PageExtra, PageRead, PageSource, ValueRecord, page_lines, type_page
from .item_clock import on_hold
from .pack import HALVES, PACK_PARTS, half_slug
from .topic_map import Phrase, phrase_of
from .vocabulary import CAN_DO, ERROR, ITEM_LABEL, LEVEL, LEVEL_CERTIFIED, SKILLS, STAGE, VERDICT
from .word_lists import learnt, under_review

LEVELS_PAGE, WORDS_PAGE, CAN_DOS_PAGE, ITEMS_FOLDER = "levels.md", "words.md", "can-dos.md", "programme-items/"
NO_COPY: Final[str] = "(the course has no copy of a pack, or its copy holds no such part)"
NOT_IN_COPY: Final[str] = (
    "(the course's own copy of its pack holds no such part, so nothing here can be planned or judged by: another version of the "
    "pack, or another language's, has it. A course takes the newest version with the first plan of its next level)")
WORDS_LEDGER: Final[str] = "words"                                  # the ledger the type's services read
_CAN_DO: Final[str] = "cando-"                                      # the parts that hold can-dos
_LABELLED: Final = ("grammar", "sounds", "phrases")                 # the parts that hold course items
_SHAKY: Final[str] = "shaky"                                       # the label a reason stands beside
_IN_PART: Final[str] = "in_part"                                    # `lesson_rule.IN_PART`, which reads this module
NO_CORNER: Final[str] = "the corner not seen was not noted"
_NEWER: Final[str] = ('(what stands after "since then" came after the label was written: it is newer than the label and '
                      'counts more)')
_ANSWERS: Final = (VERDICT, ERROR)                                 # the evidence that says how an item came
_WHY_SHOWN: Final[int] = 160                                       # and the characters of it shown
_HEAD: Final = ("id", "part", "half", "text")                       # said first in a record's line, by position


def _said(value: Any) -> str:
    """A stored field in words: a map by its names, a list by commas, a can-do's prompts as its file writes them."""
    if isinstance(value, Mapping):
        return "; ".join(f"{k}: {v}" for k, v in value.items())
    if isinstance(value, (list, tuple)):
        if any(isinstance(v, Mapping) for v in value):
            return "; ".join(" ".join(map(str, v.values())) for v in value)
        return ", ".join(map(str, value))
    return str(value)


def _judged(value: ValueRecord) -> str:
    """A label or a can-do as it stands, with the day it was last checked and the next check when one is set."""
    fields = value.fields
    parts = [str(fields.get("value") or "not judged"), f"checked {value.envelope.on.isoformat()}"]
    if fields.get("excused"):
        parts.append("excused")
    if fields.get("next_check"):
        parts.append(f"next check {fields['next_check']}")
    if fields.get("check"):
        parts.append(f"how: {fields['check']}")
    elif fields.get("value") == _IN_PART:
        parts.append(NO_CORNER)
    return ", ".join(parts)


def _levels(facts: Facts, extra: PageExtra) -> str:
    lines: List[str] = []
    for attribute in (LEVEL, LEVEL_CERTIFIED, STAGE):
        for value in facts.values.get(attribute, ()):
            named = f"{attribute}:{value.key}" if value.key else attribute
            said = ", ".join(f"{k} {_said(v)}" for k, v in value.fields.items())
            lines += page_lines(value.envelope.id, value.envelope.kind, " · ".join(
                [named, said, *([f"standing {value.standing}"] if value.standing else []),
                 f"by {value.envelope.by} on {value.envelope.on.isoformat()}"]))
    none = [skill for skill in SKILLS if facts.value(LEVEL, skill) is None]
    return type_page(LEVELS_PAGE, "the level of each skill, the certified level and the stage.",
                     [*lines, *([f"(no level yet: {', '.join(none)})"] if none else [])])


def _phrase(phrase: Phrase, meaning: str) -> List[str]:
    clock = phrase.clock
    parts = [phrase.word, meaning, f"step {clock.step}", f"added {clock.added.isoformat()}"]
    if clock.dropped is not None:
        parts.append(f"dropped {clock.dropped.isoformat()}")
    else:
        parts.append(f"due {clock.due.isoformat()}")
        if clock.parked_until is not None:
            parts.append(f"parked until {clock.parked_until.isoformat()}")
        if clock.corrected is not None and on_hold(clock):
            parts.append(f"corrected {clock.corrected.isoformat()}, not said in a call since")
    return page_lines(phrase.record_id, "word", " · ".join(p for p in parts if p))


def _words(facts: Facts, extra: PageExtra) -> str:
    rows = {str(row["id"]): row for row in extra.ledgers.get(WORDS_LEDGER, ())}
    read = {id_: phrase_of(id_, row) for id_, row in rows.items()}
    phrases = [p for p in read.values() if p is not None]
    lines: List[str] = []
    for title, found in (("learnt", learnt(phrases)), ("under review", under_review(phrases)),
                         ("dropped", [p for p in phrases if p.clock.dropped is not None])):
        lines += ["", f"## {title}: {len(found)}"]
        for phrase in found:
            lines += _phrase(phrase, str(rows[phrase.record_id].get("meaning") or ""))
    broken = [id_ for id_, phrase in read.items() if phrase is None]
    if broken:
        lines += ["", f"(in no list, their schedule does not read: {', '.join(broken)})"]
    return type_page(WORDS_PAGE, "the phrases by how they stand now.", lines)


def _why_shaky(value: ValueRecord) -> str:
    """Why a label is shaky, in the words of the write that set it, short: what was missed is what to ask next."""
    if value.fields.get("value") != _SHAKY or not value.envelope.why.strip():
        return ""
    return f", why: {signal_value(cut_at_word(value.envelope.why, _WHY_SHOWN), _WHY_SHOWN)}"


# (the facts, the answers read) -> what is said of the answers after a label
Since = Callable[[Facts, Iterable[EvidenceRecord]], Callable[[ValueRecord], str]]


def _by_item(values: Iterable[ValueRecord], since: Callable[[ValueRecord], str]) -> Tuple[Dict[str, List[str]], Set[str]]:
    """What is held of each item, a skill at a time (the key is `<item>:<skill>`), and the items answered since."""
    out: Dict[str, List[str]] = {}
    answered: Set[str] = set()
    for value in values:
        item, _, skill = (value.key or "").partition(":")
        later = since(value)
        if later:
            answered.add(item)
        out.setdefault(item, []).append(f"{skill}: {_judged(value)}{_why_shaky(value)}{f', {later}' if later else ''}")
    return out, answered


def _can_dos(facts: Facts, extra: PageExtra) -> str:
    held = {value.key: value for value in extra.values.get(CAN_DO, ())}
    lines: List[str] = []
    for record in (r for part, records in extra.parts.items() if part.startswith(_CAN_DO) for r in records):
        value = held.pop(record["id"], None)
        lines += page_lines(record["id"], "can_do", " · ".join(
            [record["half"], record["skill"], record["text"], *(["retired"] if record.get("retired") else []),
             *([_judged(value)] if value is not None else [])]))
    if not extra.parts:
        lines.append(NO_COPY)
    for key, value in held.items():                     # a can-do the copy in force does not hold
        lines += page_lines(str(key), "can_do", _judged(value))
    return type_page(CAN_DOS_PAGE, "the course's can-dos and what the learner does with each.", lines)


@dataclass(frozen=True)
class _PartPage:
    """The page of one part, compared by its fields so that two descriptors of one package are equal."""

    part: str
    since: Optional[Since] = None

    def __call__(self, facts: Facts, extra: PageExtra) -> str:
        answers = [e for kind in _ANSWERS for e in extra.evidence.get(kind, ())]
        since = self.since(facts, answers) if self.since is not None else lambda label: ""
        labels, answered = _by_item(extra.values.get(ITEM_LABEL, ()), since)
        records = extra.parts.get(self.part, ())
        kind = self.part.partition("-")[0]
        lines: List[str] = [_NEWER] if any(record["id"] in answered for record in records) else []
        for record in records:
            rest = [f"{name}: {_said(value)}" for name, value in record.items() if name not in _HEAD]
            lines += page_lines(record["id"], str(record.get("part") or kind), " · ".join(
                [*([record["half"]] if record.get("half") else []), record["text"], *rest,
                 *labels.get(record["id"], [])]))
        return type_page(f"{ITEMS_FOLDER}{self.part}.md", "one part of the course's own copy of its pack.",
                         lines or [NO_COPY if extra.held_parts is None else NOT_IN_COPY])


def _parts(layers: Iterable[str], halves: Tuple[str, ...]) -> List[str]:
    """Every part a copy may hold, by the shapes of `PACK_PARTS`."""
    names: List[str] = []
    for shape in PACK_PARTS:
        named = [shape.replace("<layer>", layer) for layer in layers] if "<layer>" in shape else [shape]
        names += [name.replace("<half>", half_slug(half)) for name in named
                  for half in (halves if "<half>" in name else HALVES[:1])]
    return names


def pages(layers: Iterable[str], halves: Iterable[str] = HALVES, since: Optional[Since] = None) -> Tuple[Page, ...]:
    """The pages (module docstring)."""
    named = _parts(tuple(layers), tuple(halves))
    labels = (PageRead(PageSource.ATTRIBUTE, ITEM_LABEL), *(
        PageRead(PageSource.EVIDENCE, kind, days=RECENT_DAYS) for kind in (_ANSWERS if since is not None else ())))
    parts = tuple(Page(f"{ITEMS_FOLDER}{part}.md", _PartPage(part, since), (
        PageRead(PageSource.PACK_PART, part), *(labels if part.partition("-")[0] in _LABELLED else [])))
        for part in named)
    return (Page(LEVELS_PAGE, _levels),
            Page(WORDS_PAGE, _words, (PageRead(PageSource.LEDGER, WORDS_LEDGER),)),
            Page(CAN_DOS_PAGE, _can_dos, (PageRead(PageSource.ATTRIBUTE, CAN_DO),
                                          *(PageRead(PageSource.PACK_PART, part) for part in named if part.startswith(_CAN_DO)))),
            *parts)
