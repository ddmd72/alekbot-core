"""What every judge of the fold's items shares (`fold_writes.py`, `fold_bricks.py`, `fold_amends.py`; COACHING_PLATFORM_RFC
§5.7): the answers a judge may give, what the learner had been sent when they wrote, and how an item becomes evidence. Pure.
What each of it means for a kind stands in `fold_writes.py`.

Public interface:
    Refusal, Already, ALREADY, WordRecord, Observation, Judged, Row
    text_of(fields, name) -> str                 a field as one line, "" for one that is no text
    replied_to(talk, turn), sheet_sent(talk, turn)
    shown_turns(talk, turn), shown(talk, turn)   the turns whose answers they could have read it in, and those answers
    seen(talk, turn) -> bool                     whether `shown` is all of it
    read_there(item, rows)                       `shown`, and the phrases a sheet may have held
    SKILL                                        what was typed shows no other; a call shows speaking (`call_talk_read.py`)
    observed(item, kind, fields, quote=True, skill=SKILL)     the item as evidence of that skill
    of_message(item, kind)                       what its message has on record
    words_overlap(message, quoted, stands) -> bool, overlaps(item, held) -> bool
    named_in(value, known) -> str                the id as the pack writes it, "" for one it does not have
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import Any, Final, Iterable, List, Mapping, Optional, Sequence, Tuple, Union

from ...call_text_markdown import call_project_file_start
from ...coaching.api import EvidenceRecord, FoldItem, FoldTalk, FoldTurn
from ...emphasis import as_read
from ...local_time import known_zone
from .learner_record_texts import OP_SEND_SHEET
from .lesson_ops import lesson_evidence

SKILL: Final[str] = "writing"                # what was typed shows no other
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


def text_of(fields: Mapping[str, Any], name: str) -> str:
    value = fields.get(name)
    return " ".join(value.split()) if isinstance(value, str) else ""


# ----------------------------------------------------------------------------- what they had been sent


def replied_to(talk: FoldTalk, turn: FoldTurn) -> Optional[FoldTurn]:
    return next((t for t in reversed(talk.turns) if t.number < turn.number and t.answer.strip()), None)


def shown_turns(talk: FoldTalk, turn: FoldTurn) -> Tuple[FoldTurn, ...]:
    """The turns whose answers the learner could have read it in (`fold_writes.py`, "Read that day")."""
    last, before = replied_to(talk, turn), talk.before(turn)
    return tuple(t for t in (*((last,) if last is not None and last not in before else ()), *before) if t.answer.strip())


def shown(talk: FoldTalk, turn: FoldTurn) -> Tuple[str, ...]:
    return tuple(t.answer for t in shown_turns(talk, turn))


def sheet_sent(talk: FoldTalk, turn: FoldTurn) -> bool:
    last = replied_to(talk, turn)
    return any(_SHEET.search(t.tools) for t in (*talk.before(turn), *((last,) if last is not None else ())))


def _called(talk: FoldTalk, turn: FoldTurn) -> bool:
    """Whether a call of that day began before the message; one whose file does not say when may have."""
    at = turn.at.astimezone(known_zone(talk.zone)).replace(tzinfo=None)
    calls = {e.source.file.rsplit("/", 1)[-1] for e in talk.of_files
             if e.source.file and e.envelope.on == talk.days[turn.number]}
    return any(start is None or start <= at for start in map(call_project_file_start, calls))


def seen(talk: FoldTalk, turn: FoldTurn) -> bool:
    """Whether `shown` is all of it (`fold_writes.py`, "Known")."""
    return talk.sees_day_before(turn) and talk.sees_up_to(turn, replied_to(talk, turn)) and not _called(talk, turn)


# ----------------------------------------------------------------------------- evidence


def observed(item: FoldItem, kind: str, fields: Mapping[str, str], quote: bool = True, skill: str = SKILL) -> Observation:
    """The item as `learner_record` hands a lesson's evidence on. A sample is the message whole, so it quotes nothing."""
    sent = {"kind": kind, "fields": {**fields, "skill": skill}, "why": item.write.why, **({"quote": item.words} if quote else {})}
    return Observation(lesson_evidence({"evidence": [sent]})[0])


def of_message(item: FoldItem, kind: str) -> List[EvidenceRecord]:
    return [e for e in item.talk.on_record.get(item.turn.number, ()) if e.evidence_kind == kind]


def words_overlap(message: str, quoted: str, stands: str) -> bool:
    """Whether two pieces of a message share any of its words; one that is not found in it may."""
    words, first, second = (as_read(text) for text in (message, quoted, stands))
    one, other = words.find(first), words.find(second)
    return one < 0 or other < 0 or one < other + len(second) and other < one + len(first)


def overlaps(item: FoldItem, held: EvidenceRecord) -> bool:
    """Whether the evidence rests on words the item quotes."""
    return words_overlap(item.turn.words, item.words, held.answer_text)


def named_in(value: str, known: Iterable[str]) -> str:
    """The id as the pack writes it; "" for one it does not have."""
    return next((i for i in known if i.casefold() == value.casefold()), "")


def read_there(item: FoldItem, rows: Sequence[Row]) -> Tuple[str, ...]:
    """What the words of a message may have been read in: `shown`, and the phrases a sheet may have held."""
    sheet = (str(row.get("word") or "") for row in rows) if sheet_sent(item.talk, item.turn) else ()
    return (*shown(item.talk, item.turn), *sheet)
