"""`learnt_phrases`: a tutor call bound to a Learning project lets the learner go over what they have learnt. Pure:
stdlib and domain.

At call start code draws the learnt list from the project's files (`learnt_from_words`): every word of `words.md` not
dropped with at least one result and not in the call's must_say_today (the call is judged on those), each with its meaning, its block's topic, the day it was added, the day of its last
result, its step, its lapses and whether its last result was a fail, the weakest first (last result a fail, then a lower
step, then more lapses, then id order), at most `LEARNT_CAP`. The list rides the call's session config under
`LEARNT_FIELD` (`LearntList.to_config`), next to the tool's declaration, so a call has the tool exactly when it has the
data (`VoiceCallSetupService.prepare`; only a call bound to a project has either).

The relay answers the tool itself, at once (`answer`), the way it answers `send_call_to_project`: no new authenticated
route, no silence while a round trip runs, and the data cannot change during the call (the call records nothing; its
review runs after it). The answer is at most `ANSWER_CAP` phrases, the weakest first, filtered by `topic` and `days`;
a phrase given once in a call is not given again by a later ask of the same call, so asking again brings the next ones.
Nothing is recorded: these phrases get no result from the call (the review scores only must_say_today).

The module holds the phrase and the call's list on purpose (one concept), waiving the one-public-class rule.

Public interface:
    LEARNT_PHRASES, LEARNT_FIELD, LEARNT_CAP, ANSWER_CAP
    LearntPhrase, LearntList(day, phrases)
    LearntList.to_config() -> dict, LearntList.from_config(value) -> Optional[LearntList]
    learnt_from_words(words, words_text, blocks, blocks_text, exclude=()) -> Tuple[LearntPhrase, ...]
    answer(learnt, arguments, given) -> (text, given_now)
    learnt_phrases_tool_declaration() -> dict
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Collection, Dict, Final, List, Optional, Sequence, Set, Tuple

from .project_registry import read_registry
from .project_template import LedgerFile
from .topic_map import block_id_of, read_blocks
from .word_schedule import WordResult, clock_from_fields

LEARNT_PHRASES: Final[str] = "learnt_phrases"
LEARNT_FIELD: Final[str] = "tutor_learnt"
LEARNT_CAP: Final[int] = 300
ANSWER_CAP: Final[int] = 12
TOPIC_PARAM, DAYS_PARAM = "topic", "days"
_VALUE_MAX = 80
_DAY, _PHRASES = "day", "phrases"
_WORD, _MEANING, _TOPIC, _ADDED, _LAST_DAY, _STEP, _LAPSES, _LAST_FAIL = (
    "word", "meaning", "topic", "added", "last_result_day", "step", "lapses", "last_fail")

NONE_LEARNT: Final[str] = (
    "Tool note: the learner has no learnt phrase answered yet, so there is nothing to go over. Tell them so in a few "
    "words and go on with the lesson.")
DAYS_NO_MATCH: Final[str] = (
    "Tool note: no phrase first learnt in that time has been answered yet; the newest phrases, when there are any, are "
    "in new_phrases or must_say_today. Call again with more days, or without them.")
NO_AREAS: Final[str] = (
    "Tool note: no learnt phrase is in that area; the learner's learnt phrases carry no area. Call again without one.")
_AREAS_SHOWN = 8
ALL_GIVEN: Final[str] = (
    "Tool note: every learnt phrase that matches was given earlier in this call. Go over those again, or ask the "
    "learner for another area or time.")
BAD_DAYS: Final[str] = (
    "Tool error: days is a whole number of days, 0 or more; call again with one, or without it.")
MORE_LEFT: Final[str] = "More phrases match: call again for the next ones."
NONE_LEFT: Final[str] = "These are all the phrases that match."

_DESCRIPTION = (
    "Returns phrases the learner has learnt in their Learning project and answered at least once, none of them in "
    "must_say_today, for practice in this call: each with its meaning as the project records it and its area, the weakest first, at most twelve. The "
    "project schedules every phrase by its own days and judges this call only on must_say_today, so these phrases "
    "get no result from it. Call it when the learner asks to go over what they have learnt, for one area of their life or "
    "over recent days. It answers at once, and asking again in this call brings the next phrases.")


@dataclass(frozen=True)
class LearntPhrase:
    """A learnt word as the call carries it: its text, meaning and topic ("" when none), the day it was added, the day
    of its last result, its step and lapses, and whether its last result was a fail."""

    word: str
    meaning: str
    topic: str
    added: date
    last_result_day: date
    step: int
    lapses: int
    last_fail: bool

    def weakness(self) -> Tuple[bool, int, int]:
        """The sort key, weakest first: last result a fail, then a lower step, then more lapses."""
        return (not self.last_fail, self.step, -self.lapses)


def _id_number(record_id: str) -> int:
    digits = "".join(c for c in record_id if c.isdigit())
    return int(digits) if digits else 0


def learnt_from_words(words: LedgerFile, words_text: str, blocks: Optional[LedgerFile], blocks_text: str,
                      exclude: Collection[str] = ()) -> Tuple[LearntPhrase, ...]:
    """Every word of `words_text` not dropped with at least one result, the weakest first (then id order), at most
    `LEARNT_CAP`; its topic is its block's (none without a blocks ledger). The ids in `exclude` (the call's
    must_say_today) are left out: the call is judged on them, so the tool must never hand one to Lelik."""
    topics = {b.record_id: b.topic for b in read_blocks(blocks, blocks_text)} if blocks is not None else {}
    found = []
    for record in read_registry(words_text, words):
        fields = record.fields
        clock = clock_from_fields(fields) if fields is not None else None
        if (fields is None or clock is None or clock.dropped is not None or not clock.history
                or record.record_id in exclude):
            continue
        last = clock.history[-1]
        phrase = LearntPhrase(
            word=fields.get(_WORD, ""), meaning=fields.get(_MEANING, ""),
            topic=topics.get(block_id_of(fields.get("block", "")), ""), added=clock.added,
            last_result_day=last.day, step=clock.step, lapses=clock.lapses, last_fail=last.result is WordResult.FAIL)
        found.append((phrase.weakness(), _id_number(record.record_id), phrase))
    found.sort(key=lambda item: item[:2])
    return tuple(phrase for _, _, phrase in found[:LEARNT_CAP])


@dataclass(frozen=True)
class LearntList:
    """The call's learnt phrases as drawn at its start (`day`: the learner's day then), weakest first."""

    day: date
    phrases: Tuple[LearntPhrase, ...]

    def to_config(self) -> Dict[str, Any]:
        """The list for the session config, each text cut as the answer cuts it (`_text`): a longer one would only
        weigh on the ticket."""
        return {_DAY: self.day.isoformat(), _PHRASES: [
            {_WORD: _text(p.word), _MEANING: _text(p.meaning), _TOPIC: _text(p.topic), _ADDED: p.added.isoformat(),
             _LAST_DAY: p.last_result_day.isoformat(), _STEP: p.step, _LAPSES: p.lapses, _LAST_FAIL: p.last_fail}
            for p in self.phrases]}

    @staticmethod
    def from_config(value: Any) -> Optional["LearntList"]:
        """The list `to_config` wrote; None for any other shape (never repaired)."""
        if not isinstance(value, dict) or not isinstance(value.get(_PHRASES), list):
            return None
        try:
            day = date.fromisoformat(value[_DAY])
            phrases = []
            for item in value[_PHRASES]:
                texts = [item[_WORD], item[_MEANING], item[_TOPIC]]
                numbers = [item[_STEP], item[_LAPSES]]
                if not (all(isinstance(t, str) for t in texts) and all(type(n) is int for n in numbers)
                        and isinstance(item[_LAST_FAIL], bool)):
                    return None
                phrases.append(LearntPhrase(texts[0], texts[1], texts[2], date.fromisoformat(item[_ADDED]),
                                            date.fromisoformat(item[_LAST_DAY]), numbers[0], numbers[1],
                                            item[_LAST_FAIL]))
        except (KeyError, TypeError, ValueError):
            return None
        return LearntList(day, tuple(phrases))


def _key(text: str) -> str:
    return " ".join(text.split()).lower()


def _text(text: str) -> str:
    """A value as the call shows it: whitespace collapsed, at most `_VALUE_MAX` characters, no trailing space (so a cut
    value cut again is the same)."""
    return " ".join(str(text).split())[:_VALUE_MAX].rstrip()


def _value(text: str) -> str:
    return json.dumps(_text(text), ensure_ascii=False)


def _no_area_match(phrases: Sequence[LearntPhrase]) -> str:
    """The note for a topic no learnt phrase is in: the areas the list holds, each once, as data."""
    areas: List[str] = []
    for phrase in phrases:
        if phrase.topic and _key(phrase.topic) not in {_key(a) for a in areas}:
            areas.append(phrase.topic)
    if not areas:
        return NO_AREAS
    shown = ", ".join(_value(a) for a in areas[:_AREAS_SHOWN])
    more = " and more" if len(areas) > _AREAS_SHOWN else ""
    return (f"Tool note: no learnt phrase is in that area. The areas the learner's learnt phrases are in: {shown}{more}. "
            "Call again with one of them as written, or without an area.")


def _days(raw: Any) -> Tuple[bool, Optional[int]]:
    """(valid, days): None days when not given."""
    if raw is None or raw == "":
        return True, None
    if isinstance(raw, bool):
        return False, None
    if isinstance(raw, float) and raw.is_integer():
        raw = int(raw)
    if isinstance(raw, str) and raw.strip().isdigit():
        raw = int(raw.strip())
    return (True, raw) if isinstance(raw, int) and raw >= 0 else (False, None)


def _arguments(arguments: Any) -> Dict[str, Any]:
    if isinstance(arguments, dict):
        return arguments
    if not isinstance(arguments, str) or not arguments.strip():
        return {}
    try:
        parsed = json.loads(arguments)
    except ValueError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def answer(learnt: LearntList, arguments: Any, given: Set[str]) -> Tuple[str, Tuple[str, ...]]:
    """The tool's answer to one call and the words it gives now (the caller adds them to `given`, the words already
    given in this call, which are not given again). `topic` keeps the phrases of that topic (case and spaces
    ignored); `days` those added on or after `days` days before the list's day. A topic no phrase is in gets the
    areas the list holds; a time no phrase of the area was added in gets its own note. Records nothing."""
    if not learnt.phrases:
        return NONE_LEARNT, ()
    args = _arguments(arguments)
    valid, days = _days(args.get(DAYS_PARAM))
    if not valid:
        return BAD_DAYS, ()
    topic = _key(args[TOPIC_PARAM]) if isinstance(args.get(TOPIC_PARAM), str) else ""
    since = learnt.day - timedelta(days=days) if days is not None else None
    in_area = [p for p in sorted(learnt.phrases, key=LearntPhrase.weakness) if not topic or _key(p.topic) == topic]
    if not in_area:
        return _no_area_match(learnt.phrases), ()
    matching = [p for p in in_area if since is None or p.added >= since]
    if not matching:
        return DAYS_NO_MATCH, ()
    fresh = [p for p in matching if _key(p.word) not in given]
    if not fresh:
        return ALL_GIVEN, ()
    shown = fresh[:ANSWER_CAP]
    lines: List[str] = [f"{LEARNT_PHRASES}: ["]
    lines += [f"    {{word: {_value(p.word)}, meaning: {_value(p.meaning)}, topic: {_value(p.topic)}}}" for p in shown]
    lines += ["]", MORE_LEFT if len(fresh) > len(shown) else NONE_LEFT]
    return "\n".join(lines), tuple(_key(p.word) for p in shown)


def learnt_phrases_tool_declaration() -> Dict[str, Any]:
    """The tool in the neutral shape the realtime adapters wrap (the adapter adds `"type": "function"`)."""
    return {
        "name": LEARNT_PHRASES,
        "description": _DESCRIPTION,
        "parameters": {
            "type": "object",
            "properties": {
                TOPIC_PARAM: {"type": "string", "description": (
                    "The area's name as the learner's project writes it. topics lists only the open areas; phrases "
                    "of other areas exist too. Leave it out for every area.")},
                DAYS_PARAM: {"type": "integer", "description": (
                    "Only phrases first learnt, that is added to the project, within this many days: it counts from "
                    "that day, not from when a phrase was last practised. Leave it out for every phrase.")},
            },
        },
    }
