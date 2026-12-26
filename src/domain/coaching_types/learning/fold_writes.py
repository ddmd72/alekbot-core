"""What the fold of a course's talk may write to the course's records, and why it is refused (COACHING_PLATFORM_RFC §5.7,
`docs/05_building_blocks/coaching_learning/ENGINEERING.md`). Pure.

The tutor teaches and notes at once, and in a lesson the noting gives way. The fold reads the whole talk afterwards with
nothing else to do, so it may note what was left out. But nobody sees it write, the learner is gone, and what it writes
moves the days of a phrase and the judgement of a line. A record too few costs one question more; a false one is
believed for weeks. So wherever code cannot tell, it refuses, and a refused item is dropped and logged.

The kernel has checked before that the quoted words stand exactly once, in what the learner typed, or in the tutor's answer
for a phrase of the other side (`extension/fold.py`). Here is what an item of each kind means and what else must hold:

| Kind | Its fields | Code checks |
|---|---|---|
| `result`, a phrase to say | `word`, `result` | the phrase is kept, was not added that day and has no result of that day; what had been shown is known (`_seen`); the learner had not written it before in it. `pass`: the quote holds it, letter for letter, and no answer had shown it. `fail`: the message does not hold it, and it is named later that day, else nothing shows that it was asked for |
| `result`, a phrase to recognise | the same | the same of the phrase and the day; the answer the learner replied to held it, and none before it that day. `pass`: its meaning is kept, no answer had shown it, and the reply does not just say the phrase back |
| `heard` | `meaning` | the quoted phrase of the tutor's answer is not kept yet in any of its forms, is no more than a phrase, and is at most the third to recognise added on that day |
| `verdict` | `item`, `verdict` | the item is one the course's pack teaches; nothing of the message says otherwise of it. `right`: what had been shown is known, and no words of the quote were read that day (`said_words.copied`) |
| `sample` | `help` | the message has none; what had been shown is known; less than half of the message was read that day |
| `error` | `mistake`, `item` | the pack has what it names; no error stands on the same words. One that stands on just these words with no id is that very mistake: it is given the ids |

**Read that day** (`_shown`): every answer of the client's day before the message, a daily message among them, and the
answer the learner replied to, which may be of the evening before. A phrase sheet is a file, so the talk holds only that
one was sent: every kept phrase with its meaning may have been on it.

**Known** (`_seen`) is what had been shown only where no fold took part of that day or the answer replied to, and no call of
that day began before the message: what is said in a call is not in the talk. A call nobody sent to the course, or one
reviewed after the fold, code does not see.

**The same thing again.** A stored fold is applied again after a crash, and the tutor may have noted the thing as well. What
stands already in the same sense is `ALREADY`; what stands in another sense is refused here: an item that only quotes a
message must not write a second, contrary answer beside the first. The fold that holds the first for wrong names it and puts
it right (`fold_amends.py`).

Whether a hint had been given, whether an answer fits what a phrase means and whether a mistake is one are the fold's
judgement: no code can tell.

Public interface:
    RESULT, HEARD, VERDICT_ITEM, SAMPLE_ITEM, ERROR_ITEM, KINDS, ANSWER_KINDS
    HEARD_A_DAY, PHRASE_WORDS
    Refusal                                      why an item was refused; its value goes to the log
    ALREADY
    WordRecord(args)                             a `learner_record` call on words.md, dated the item's day
    Observation(record)                          one item of the coaching tool: an observation, or a correction of one
    judged(item, rows, things) -> Refusal | WordRecord | Observation | ALREADY       `rows`: words.md now
    pass_refused(talk, turn, words, row) -> Refusal | None      a pass, as the list of places looks for one
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable, Dict, Final, FrozenSet, Iterable, List, Mapping, Optional, Sequence, Tuple, Union

from ...call_text_markdown import call_project_file_start
from ...coaching.api import EvidenceRecord, FoldItem, FoldTalk, FoldTurn
from ...emphasis import as_read
from ...local_time import known_zone
from . import said_words
from .learner_record_texts import OP_SEND_SHEET
from .lesson_ops import lesson_evidence
from .lesson_rule import CourseThings
from .vocabulary import ERROR, SAMPLE, VERDICT
from .word_schedule import USE_RECOGNISE, USE_SAY, WordClock, WordResult, clock_from_fields

RESULT, HEARD, VERDICT_ITEM, SAMPLE_ITEM, ERROR_ITEM = "result", "heard", "verdict", "sample", "error"
KINDS: Final[Tuple[str, ...]] = (RESULT, HEARD, VERDICT_ITEM, SAMPLE_ITEM, ERROR_ITEM)
ANSWER_KINDS: Final[FrozenSet[str]] = frozenset({HEARD})
HEARD_A_DAY: Final[int] = 3
PHRASE_WORDS: Final[int] = 15                # a phrase is one sentence of life, never a passage
_SKILL: Final[str] = "writing"               # what was typed shows no other
_RIGHT, _WRONG = "right", "wrong"
_HELP: Final[Tuple[str, ...]] = ("alone", "with_help")
_MARKUP: Final[str] = " *_~`\"“”„«»‹›|>#"
_CUT_OFF: Final[str] = " ,;:-\u2013\u2014"
_PAIRS: Final[Tuple[Tuple[str, str], ...]] = (("\u00bf", "?"), ("\u00a1", "!"))
_MEANINGS: Final = re.compile(r"[;,/()]")
_SHEET: Final = re.compile(rf'"op\\*":\s*\\*"\s*{OP_SEND_SHEET}\b', re.IGNORECASE)      # in the tool calls of a turn
Row = Mapping[str, Any]


class Refusal(str, Enum):
    KIND = "no kind the fold writes"
    NOT_TYPED = "the learner did not type these words, or nobody knows"
    FIELDS = "a field is missing or holds what it does not take"
    NO_WORD = "no such phrase among those kept, or its line does not read"
    NOT_ASKED_NOW = "the tutor has taken the phrase out of the rounds, and a result would put it back"
    ANSWERED = "the phrase has its result of that day, or a later one"
    ADDED_THAT_DAY = "the phrase was added that day or after it"
    DAY_NOT_SEEN = ("part of that day, or what the message answers, is not in this talk (an earlier fold, a call), so what "
                    "had been shown is not known")
    NOT_FIRST = "it was not the first time that day"
    NOT_IN_QUOTE = "the quoted words do not hold the phrase as it is kept"
    HOLDS_IT = "the message may hold the phrase, so it was not missed"
    NOT_ASKED = "nothing after the message names the phrase, so nothing shows that it was asked for"
    SHOWN = "it could be read in what the learner had been sent"
    NOT_MET = "the answer they replied to does not hold the phrase"
    NO_MEANING = "the phrase is kept without its meaning, so whether that was given is not known"
    MEANING_SHOWN = "its meaning may stand in what the learner had been sent"
    SAID_BACK = "the reply holds the phrase itself, so it may only say it back or ask"
    NO_PHRASE = "the quoted words are no phrase"
    KEPT = "the phrase is kept already"
    DAY_FULL = "that day has its phrases to recognise"
    UNKNOWN_ID = "the course's pack has no such id"
    STANDS = "the record says otherwise of the same words, and stands"
    NO_ANSWER = "the record it names is no answer of the learner's that a fold puts right"
    NOT_CITED = "it cites no answer on that item in that skill, or something else beside them"
    MISSED_SINCE = "no right answer is cited that stands after every miss"
    NOT_THEIR_WORD = "nobody said that no homework is wanted in the words it gives"
    NO_GAP = "no gap the fold was asked about has that name"


class Already(Enum):
    ALREADY = "already"


ALREADY: Final = Already.ALREADY


@dataclass(frozen=True)
class WordRecord:
    args: Mapping[str, Any]


@dataclass(frozen=True)
class Observation:
    record: Mapping[str, Any]


Judged = Union[Refusal, WordRecord, Observation, Already]


def _text(fields: Mapping[str, Any], name: str) -> str:
    value = fields.get(name)
    return " ".join(value.split()) if isinstance(value, str) else ""


# ----------------------------------------------------------------------------- what they had been sent


def _replied_to(talk: FoldTalk, turn: FoldTurn) -> Optional[FoldTurn]:
    return next((t for t in reversed(talk.turns) if t.number < turn.number and t.answer.strip()), None)


def _shown(talk: FoldTalk, turn: FoldTurn) -> Tuple[str, ...]:
    """The answers the learner could have read it in (module docstring)."""
    last, before = _replied_to(talk, turn), talk.before(turn)
    return tuple(t.answer for t in (*((last,) if last is not None and last not in before else ()), *before) if t.answer.strip())


def _sheet_sent(talk: FoldTalk, turn: FoldTurn) -> bool:
    last = _replied_to(talk, turn)
    return any(_SHEET.search(t.tools) for t in (*talk.before(turn), *((last,) if last is not None else ())))


def _called(talk: FoldTalk, turn: FoldTurn) -> bool:
    """Whether a call of that day began before the message; one whose file does not say when may have."""
    at = turn.at.astimezone(known_zone(talk.zone)).replace(tzinfo=None)
    calls = {e.source.file.rsplit("/", 1)[-1] for e in talk.of_files
             if e.source.file and e.envelope.on == talk.days[turn.number]}
    return any(start is None or start <= at for start in map(call_project_file_start, calls))


def _seen(talk: FoldTalk, turn: FoldTurn) -> bool:
    """Whether `_shown` is all of it (module docstring, "Known")."""
    return talk.sees_day_before(turn) and talk.sees_up_to(turn, _replied_to(talk, turn)) and not _called(talk, turn)


def _read(texts: Iterable[str], phrase: str) -> bool:
    return any(said_words.may_hold(text, phrase) for text in texts)


def _named_after(talk: FoldTalk, turn: FoldTurn, phrase: str) -> bool:
    day = talk.days[turn.number]
    later = (t for t in talk.turns if t.number > turn.number and talk.days[t.number] == day)
    return _read((turn.answer, *(text for t in later for text in (t.words, t.answer))), phrase)


# ----------------------------------------------------------------------------- a phrase's result


def _to_say(row: Row) -> bool:
    return str(row.get("use") or "").strip().lower() == USE_SAY


def _clock(row: Row) -> Optional[WordClock]:
    return clock_from_fields({k: str(v) for k, v in row.items() if k != "id"})


def _any_result(talk: FoldTalk, turn: FoldTurn, row: Row) -> Optional[Refusal]:
    """What holds for a result of either kind, but for the day's own result."""
    clock, day = _clock(row), talk.days[turn.number]
    if clock is None or clock.dropped is not None or not str(row.get("word") or "").strip():
        return Refusal.NO_WORD
    if not clock.in_rounds(day):
        return Refusal.NOT_ASKED_NOW
    if clock.added >= day:
        return Refusal.ADDED_THAT_DAY
    if not _seen(talk, turn):
        return Refusal.DAY_NOT_SEEN
    return None


def _met(talk: FoldTalk, turn: FoldTurn, phrase: str) -> Optional[Refusal]:
    """A phrase to recognise: whether this was the reply to its first meeting that day."""
    asked = _replied_to(talk, turn)
    if asked is None or not said_words.holds(asked.answer, phrase):
        return Refusal.NOT_MET
    return Refusal.NOT_FIRST if _read((t.answer for t in talk.before(turn) if t is not asked), phrase) else None


def pass_refused(talk: FoldTalk, turn: FoldTurn, words: str, row: Row) -> Optional[Refusal]:
    refused, phrase = _any_result(talk, turn, row), str(row.get("word") or "")
    if refused is not None:
        return refused
    if _to_say(row):
        if not said_words.holds(words, phrase):
            return Refusal.NOT_IN_QUOTE
        if _read((t.words for t in talk.before(turn)), phrase):
            return Refusal.NOT_FIRST
        return Refusal.SHOWN if _sheet_sent(talk, turn) or _read(_shown(talk, turn), phrase) else None
    met = _met(talk, turn, phrase)
    if met is not None:
        return met
    meanings = [m for m in _MEANINGS.split(str(row.get("meaning") or "")) if said_words.word_count(m)]
    if not meanings:
        return Refusal.NO_MEANING
    if _sheet_sent(talk, turn) or any(_read(_shown(talk, turn), meaning) for meaning in meanings):
        return Refusal.MEANING_SHOWN
    return Refusal.SAID_BACK if said_words.may_hold(turn.words, phrase) else None


def _fail_refused(talk: FoldTalk, turn: FoldTurn, row: Row) -> Optional[Refusal]:
    refused, phrase = _any_result(talk, turn, row), str(row.get("word") or "")
    if refused is not None:
        return refused
    if not _to_say(row):
        return _met(talk, turn, phrase)
    if said_words.may_hold(turn.words, phrase):
        return Refusal.HOLDS_IT
    if _read((t.words for t in talk.before(turn)), phrase):
        return Refusal.NOT_FIRST
    return None if _named_after(talk, turn, phrase) else Refusal.NOT_ASKED


def _result(item: FoldItem, rows: Sequence[Row], things: CourseThings) -> Judged:
    word, result = _text(item.write.fields, "word").upper(), _text(item.write.fields, "result").lower()
    if result not in (WordResult.PASS.value, WordResult.FAIL.value) or not word:
        return Refusal.FIELDS
    row = next((r for r in rows if str(r.get("id") or "").upper() == word), None)
    clock = _clock(row) if row is not None else None
    if row is None or clock is None:
        return Refusal.NO_WORD
    of_day = next((e for e in clock.history if e.day == item.day), None)
    if of_day is not None:
        return ALREADY if of_day.result.value == result else Refusal.ANSWERED
    if clock.history and clock.history[-1].day > item.day:
        return Refusal.ANSWERED
    refused = (pass_refused(item.talk, item.turn, item.words, row) if result == WordResult.PASS.value
               else _fail_refused(item.talk, item.turn, row))
    return refused if refused is not None else WordRecord({"kind": "word", "op": "update", "id": word, "result": result})


# ----------------------------------------------------------------------------- a phrase of the other side


def _whole(phrase: str) -> str:
    """A phrase taken out of a longer sentence, without what is left of it at the edges: a comma, a colon, a dash, or a sign
    that opens a question or an exclamation the phrase does not close."""
    phrase = phrase.strip(_MARKUP).strip(_CUT_OFF)
    for opens, closes in _PAIRS:
        if phrase.startswith(opens) and closes not in phrase:
            phrase = phrase[1:].lstrip()
    return phrase


def _heard(item: FoldItem, rows: Sequence[Row], things: CourseThings) -> Judged:
    phrase, meaning = _whole(item.words), _text(item.write.fields, "meaning")
    if not meaning or said_words.same(phrase, meaning):
        return Refusal.FIELDS
    if not 0 < said_words.word_count(phrase) <= PHRASE_WORDS or any(sign in phrase for sign in "\n*`|"):
        return Refusal.NO_PHRASE
    kept = next((r for r in rows if said_words.same(str(r.get("word") or ""), phrase)), None)
    to_recognise = [r for r in rows if str(r.get("use") or "").lower() == USE_RECOGNISE and r.get("added") == item.day.isoformat()]
    if kept is not None:
        return ALREADY if kept in to_recognise else Refusal.KEPT
    if len(to_recognise) >= HEARD_A_DAY:
        return Refusal.DAY_FULL
    return WordRecord({"kind": "word", "op": "add", "word": phrase, "meaning": meaning, "use": USE_RECOGNISE})


# ----------------------------------------------------------------------------- evidence


def _observed(item: FoldItem, kind: str, fields: Mapping[str, str], quote: bool = True) -> Observation:
    """The item as `learner_record` hands a lesson's evidence on. A sample is the message whole, so it quotes nothing."""
    sent = {"kind": kind, "fields": {**fields, "skill": _SKILL}, "why": item.write.why, **({"quote": item.words} if quote else {})}
    return Observation(lesson_evidence({"evidence": [sent]})[0])


def _of(item: FoldItem, kind: str) -> List[EvidenceRecord]:
    return [e for e in item.talk.on_record.get(item.turn.number, ()) if e.evidence_kind == kind]


def _overlap(item: FoldItem, held: EvidenceRecord) -> bool:
    """Whether the evidence rests on words the item quotes; one whose words are not found in the message may."""
    words, quoted, stands = (as_read(text) for text in (item.turn.words, item.words, held.answer_text))
    one, other = words.find(quoted), words.find(stands)
    return one < 0 or other < 0 or one < other + len(stands) and other < one + len(quoted)


def _named(value: str, known: Iterable[str]) -> str:
    """The id as the pack writes it; "" for one it does not have."""
    return next((i for i in known if i.casefold() == value.casefold()), "")


def _read_there(item: FoldItem, rows: Sequence[Row]) -> Tuple[str, ...]:
    """What the words of a message may have been read in: `_shown`, and the phrases a sheet may have held."""
    sheet = (str(row.get("word") or "") for row in rows) if _sheet_sent(item.talk, item.turn) else ()
    return (*_shown(item.talk, item.turn), *sheet)


def _verdict(item: FoldItem, rows: Sequence[Row], things: CourseThings) -> Judged:
    named, verdict = _text(item.write.fields, "item"), _text(item.write.fields, "verdict").lower()
    if not named or verdict not in (_RIGHT, _WRONG):
        return Refusal.FIELDS
    thing = _named(named, things.items_of(item.talk.facts))
    if not thing:
        return Refusal.UNKNOWN_ID
    held = [e for e in _of(item, VERDICT) if e.fields.get("item") == thing]
    if held:
        return ALREADY if all(e.fields.get("verdict") == verdict for e in held) else Refusal.STANDS
    if verdict == _RIGHT:
        if any(_overlap(item, e) for e in _of(item, ERROR)):
            return Refusal.STANDS
        if not _seen(item.talk, item.turn):
            return Refusal.DAY_NOT_SEEN
        if any(said_words.copied(item.words, text) for text in _read_there(item, rows)):
            return Refusal.SHOWN
    return _observed(item, VERDICT, {"item": thing, "verdict": verdict})


def _sample(item: FoldItem, rows: Sequence[Row], things: CourseThings) -> Judged:
    help_ = _text(item.write.fields, "help").lower()
    if help_ not in _HELP:
        return Refusal.FIELDS
    if _of(item, SAMPLE):
        return ALREADY
    if not _seen(item.talk, item.turn):
        return Refusal.DAY_NOT_SEEN
    size = said_words.word_count(item.turn.words)
    if any(2 * said_words.copied(item.turn.words, text) >= size for text in _read_there(item, rows)):
        return Refusal.SHOWN
    return _observed(item, SAMPLE, {"help": help_}, quote=False)


def _error(item: FoldItem, rows: Sequence[Row], things: CourseThings) -> Judged:
    facts, sent = item.talk.facts, item.write.fields
    named = {name: _text(sent, name) for name in ("item", "mistake") if _text(sent, name)}
    if not named:
        return Refusal.FIELDS
    known: Dict[str, Tuple[str, ...]] = {"item": things.items_of(facts), "mistake": things.mistakes_of(facts)}
    fields = {name: _named(value, known[name]) for name, value in named.items()}
    if not all(fields.values()):
        return Refusal.UNKNOWN_ID
    held = [e for e in _of(item, ERROR) if _overlap(item, e)]
    if held:
        if any(all(e.fields.get(n) == v for n, v in fields.items()) for e in held):
            return ALREADY
        [first, *more] = held
        loose = not first.fields.get("item") and not first.fields.get("mistake")
        if loose and not more and as_read(first.answer_text) == as_read(item.words):
            return Observation({"op": "amend", "record": first.envelope.id, "into": [{"fields": fields}], "why": item.write.why})
        return Refusal.STANDS                       # other words of the message may hold another slip
    if any(e.fields.get("verdict") == _RIGHT and e.fields.get("item") == fields.get("item") and _overlap(item, e)
           for e in _of(item, VERDICT)):
        return Refusal.STANDS
    return _observed(item, ERROR, fields)


_JUDGES: Final[Mapping[str, Callable[[FoldItem, Sequence[Row], CourseThings], Judged]]] = {
    RESULT: _result, HEARD: _heard, VERDICT_ITEM: _verdict, SAMPLE_ITEM: _sample, ERROR_ITEM: _error}


def judged(item: FoldItem, rows: Sequence[Row], things: CourseThings) -> Judged:
    judge = _JUDGES.get(item.write.kind)
    if judge is None:
        return Refusal.KIND
    if item.write.kind not in ANSWER_KINDS and not item.turn.typed:      # the kernel's check, held here again
        return Refusal.NOT_TYPED
    skill = _text(item.write.fields, "skill").lower()
    return Refusal.FIELDS if skill not in ("", _SKILL) else judge(item, rows, things)
