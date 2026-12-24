"""The words a call of a course works with and tells of (COACHING_PLATFORM_RFC §5.6.1, §5.6.2). Pure: stdlib and domain.

**must_say_today, the phrases a call is judged on.** Two kinds need the learner's own voice, and both wait for it:

| Kind | Why it needs a call | How long it has waited |
|---|---|---|
| a word to say, due today and not answered today | being said aloud is what it trains | since the day it fell due |
| a phrase on hold (`item_clock`): said wrongly once and given right | only a call ends its hold | since its last answer or its correction, whichever is later |

They stand in one order: when the call has the scene of a plan line, the phrases that belong to it first
(`call_scene.Scene`, by exact names alone); then the longest waiting, a due word first on equal days, then by id. The first
`MUST_SAY_CAP` are the call's, and the rest wait as they did: nothing marks a phrase as passed over. **A scene with fewer
phrases of its own is filled up in the old order**, not left short: a hold ends in a call and nowhere else, so a course whose
every call has a scene would else keep the holds of its past scenes for ever, and the room would go to the latest lesson's
phrases, which get no result. **Nor may scenes that are full keep a hold waiting for ever**: when the scene's own phrases take
every place, the last of them goes to the oldest hold that stood before the last call on record already, so a call passes a
hold over once and not always. A word that is due needs no such place, since a round in the chat asks it too. A phrase on hold is here whatever its `use`, and also on a day a round has answered it
right: the review keeps the call's pass (`said_after_the_round`) and gives no second result. Left out are a phrase out of
the rounds, one missed today (that day's answer stands) and one corrected today (a phrase given today is repeated, not
recalled).

**What the learner can ask for** is `word_lists.py`'s three lists, each a call-local tool of its own name, so that a
phrase that holds, one still being learnt and one not taught yet are never told as one: `learnt_phrases`,
`phrases_under_review`, `next_phrases`. The last names no phrase the learner's list holds already, a dropped one included:
when nothing is left, it says what the line is about. None of them hands out a phrase of must_say_today: the call is judged on those.
The first two give the weakest first. Nothing is recorded by any of them.

The lists ride the call's session config as neutral call-local tools (`domain/call_local_tool.py`, COACHING_PLATFORM_RFC
§6.6), and the relay, which never meets Learning, answers them from it at once: no route, no silence while a round trip
runs. A phrase given once in a call is not given again by a later ask, so asking again brings the next ones.

Public interface:
    LEARNT_PHRASES, UNDER_REVIEW_PHRASES, NEXT_PHRASES, LIST_CAP, ANSWER_CAP
    course_must_say(words, words_text, today, scene=Scene(), last_call=None) -> Tuple[MustSayWord, ...]
    course_tools(words, words_text, blocks, blocks_text, today, must_say, course) -> Tuple[ServeList, ...]
"""
from __future__ import annotations

import json
from datetime import date
from typing import Any, Dict, Final, List, Optional, Sequence, Tuple

from ...call_local_tool import DAYS_BACK, FOLDED, ListFilter, ListItem, ServeList, fold
from ...code_signal import cut_at_word
from ...project_registry import read_registry
from ...project_template import LedgerFile
from .call_course import CallCourse
from .call_scene import Scene
from .item_clock import on_hold
from .topic_map import Phrase, read_blocks, read_phrases
from .tutor_call_block import MUST_SAY_CAP, MustSayWord
from .word_lists import learnt, same_phrase, under_review
from .word_schedule import USE_SAY, WordResult

LEARNT_PHRASES: Final[str] = "learnt_phrases"
UNDER_REVIEW_PHRASES: Final[str] = "phrases_under_review"
NEXT_PHRASES: Final[str] = "next_phrases"
LIST_CAP: Final[int] = 300                      # the phrases of one list a call's config carries, the weakest first
ANSWER_CAP: Final[int] = 12                     # the phrases of one answer
TOPIC_PARAM, DAYS_PARAM = "topic", "days"
_VALUE_MAX = 80
_WORD, _MEANING, _TOPIC, _ADDED = "word", "meaning", "topic", "added"
_AREAS_SHOWN = 8

_LEARNT_DESCRIPTION = (
    "Returns the phrases the learner has learnt in their course: each was recalled on two later days after its lesson "
    "and has not failed since. Every phrase comes with its meaning as the course records it and its area, the weakest "
    "first, at most twelve. The course schedules every phrase by its own days and judges this call only on "
    "must_say_today, so these get no result from it: they are for practice and for telling the learner what they have "
    "learnt. A phrase still being learnt is not here but in phrases_under_review. Call it when the learner asks what "
    "they have learnt or wants to go over it. It answers at once, and asking again in this call brings the next ones.")
_UNDER_REVIEW_DESCRIPTION = (
    "Returns the phrases the learner was taught in their course and does not hold yet, or no longer holds: they are "
    "still being learnt, and saying they are learnt would mislead the learner. Every phrase comes with its meaning as "
    "the course records it and its area, the weakest first, at most twelve; none of them is in must_say_today, and "
    "they get no result from this call. Call it when the learner asks what they are still working on, or wants to go "
    "over more than they have learnt. It answers at once, and asking again in this call brings the next ones.")
_NEXT_DESCRIPTION = (
    "Returns what the learner's next lesson in their course brings: its phrases as the plan words them, or what it is about "
    "when none is new. None of them was given to the learner in the course before, so they are for telling what comes next and "
    "not for asking the learner to know them; they get no result from this call. An entry may be the plan's note on what will be "
    "said and no phrase of the language: tell what it means, and never say it as a phrase. Call it when the learner asks what comes next.")
_TOPIC_ABOUT = ("The area's name as the learner's course writes it. topics lists only the open areas; phrases of other "
                "areas exist too. Leave it out for every area.")
_DAYS_ABOUT = ("Only phrases added to the course within this many days: it counts from that day, not from when a phrase "
               "was last practised. Leave it out for every phrase.")

BAD_DAYS: Final[str] = (
    "Tool error: days is a whole number of days, 0 or more; call again with one, or without it.")
MORE_LEFT: Final[str] = "More phrases match: call again for the next ones."
NONE_LEFT: Final[str] = "These are all the phrases that match."
NONE_LEARNT: Final[str] = (
    "Tool note: no phrase outside must_say_today is learnt yet: a phrase counts as learnt once it was recalled on two "
    "later days after its lesson. What the learner is still working on is in phrases_under_review.")
NONE_UNDER_REVIEW: Final[str] = (
    "Tool note: no phrase outside must_say_today is still being learnt. What the learner has learnt is in "
    "learnt_phrases.")
_NO_AREA_MATCH = ("Tool note: no phrase of this list is in that area. The areas its phrases are in: {values}{more}. Call "
                  "again with one of them as written, or without an area.")
_NO_AREAS = "Tool note: no phrase of this list is in that area, and none of them carries one. Call again without an area."
_NO_DAYS_MATCH = ("Tool note: no phrase of this list was added in that time. Call again with more days, or without them.")
_ALL_GIVEN = ("Tool note: every phrase of this list that matches was given earlier in this call. Go over those again, or "
              "ask the learner for another area or time.")

NEXT_UNREAD: Final[str] = (
    "Tool note: the course's plan could not be read for this call, so what comes next is not known here. Tell the "
    "learner so; their course's chat can say it.")
NO_NEXT: Final[str] = (
    "Tool note: the course has no next lesson planned now, so there is nothing to name. Tell the learner so; the next "
    "part is planned with them in their course's chat.")
NEXT_IN_MUST_SAY: Final[str] = "Tool note: every phrase of the next lesson is already in must_say_today."
_NEXT_GIVEN = "Tool note: every phrase of the next lesson was given earlier in this call."


def next_about(about: str) -> str:
    """The answer when the next line names no phrase, or none that is new: what it is about, as data."""
    return (f"Tool note: the next lesson names no phrase that is new. What it is about, as the course's plan has it: "
            f"{json.dumps(about, ensure_ascii=False)}.")


def _id_number(record_id: str) -> int:
    digits = "".join(c for c in record_id if c.isdigit())
    return int(digits) if digits else 0


def _waiting(phrase: Phrase, use: str, today: date) -> Optional[Tuple[date, bool]]:
    """Since when `phrase` waits for a call of `today`, and whether as a held one; None when it does not."""
    clock = phrase.clock
    if not clock.in_rounds(today) or (clock.corrected is not None and clock.corrected >= today):
        return None
    if use == USE_SAY and clock.due <= today and not clock.answered_on(today):
        return clock.due, False
    if clock.corrected is None or not on_hold(clock):
        return None
    if clock.answered_on(today) and clock.history[-1].result is WordResult.FAIL:
        return None
    return max(clock.history[-1].day, clock.corrected) if clock.history else clock.corrected, True


def course_must_say(words: LedgerFile, words_text: str, today: date, scene: Scene = Scene(),
                    last_call: Optional[date] = None) -> Tuple[MustSayWord, ...]:
    """The phrases a call of `today` is judged on (module docstring); `last_call`: the day of the last one on record."""
    fields = {r.record_id: r.fields for r in read_registry(words_text, words) if r.fields is not None}
    found: List[Tuple[Tuple[bool, date, bool, int], MustSayWord]] = []
    passed: List[Tuple[date, int, MustSayWord]] = []
    for phrase in read_phrases(words, words_text):
        held = fields[phrase.record_id]
        since = _waiting(phrase, held.get("use", "").strip().lower(), today)
        if since is not None:
            word, number = MustSayWord(phrase.record_id, phrase.word, held.get(_MEANING, "")), _id_number(phrase.record_id)
            of_scene, corrected = scene.holds(phrase.record_id, phrase.word), phrase.clock.corrected
            found.append(((not of_scene, *since, number), word))
            if not of_scene and last_call is not None and on_hold(phrase.clock) and corrected and corrected < last_call:
                passed.append((corrected, number, word))
    first = sorted(found, key=lambda item: item[0])[:MUST_SAY_CAP]
    if passed and len(first) == MUST_SAY_CAP and not any(elsewhere for (elsewhere, *_), _ in first):
        return (*(word for _, word in first[:-1]), min(passed, key=lambda item: item[:2])[2])
    return tuple(word for _, word in first)


def _text(text: str) -> str:
    return cut_at_word(text, _VALUE_MAX)


def _weakness(phrase: Phrase) -> Tuple[bool, int, int, int]:
    clock = phrase.clock
    failed = bool(clock.history) and clock.history[-1].result is WordResult.FAIL
    return not failed, clock.step, -clock.lapses, _id_number(phrase.record_id)


def _declaration(name: str, description: str, properties: Dict[str, Any]) -> Dict[str, Any]:
    return {"name": name, "description": description, "parameters": {"type": "object", "properties": properties}}


def _phrases_tool(name: str, description: str, none: str, phrases: Sequence[Phrase], meanings: Dict[str, str],
                  topics: Dict[str, str], today: date) -> ServeList:
    items = tuple(ListItem(_text(p.word), ((_WORD, _text(p.word)), (_MEANING, _text(meanings.get(p.record_id, ""))),
                                           (_TOPIC, _text(topics.get(p.block, ""))),
                                           (_ADDED, p.clock.added.isoformat())))
                  for p in sorted(phrases, key=_weakness)[:LIST_CAP])
    return ServeList(
        declaration=_declaration(name, description, {
            TOPIC_PARAM: {"type": "string", "description": _TOPIC_ABOUT},
            DAYS_PARAM: {"type": "integer", "description": _DAYS_ABOUT}}),
        day=today, items=items, shown=(_WORD, _MEANING, _TOPIC),
        filters=(ListFilter(TOPIC_PARAM, _TOPIC, FOLDED, _NO_AREA_MATCH, no_values=_NO_AREAS,
                            values_shown=_AREAS_SHOWN, values_more=" and more"),
                 ListFilter(DAYS_PARAM, _ADDED, DAYS_BACK, _NO_DAYS_MATCH, bad_argument=BAD_DAYS)),
        cap=ANSWER_CAP, texts={"none": none, "all_given": _ALL_GIVEN, "more_left": MORE_LEFT, "none_left": NONE_LEFT})


def _next_tool(course: CallCourse, must_say: Sequence[MustSayWord], given: Sequence[str], today: date) -> ServeList:
    """`given`: every phrase of the learner's list, whatever became of it."""
    said = {fold(w.word) for w in must_say}
    coming = course.next_up
    judged = bool(coming.phrases) and all(fold(p) in said for p in coming.phrases)
    about = coming.about or course.next_about
    if not course.read:
        none = NEXT_UNREAD
    elif about and not judged:
        none = next_about(_text(about))
    else:
        none = NEXT_IN_MUST_SAY if coming.phrases else NO_NEXT
    return ServeList(
        declaration=_declaration(NEXT_PHRASES, _NEXT_DESCRIPTION, {}), day=today,
        items=tuple(ListItem(_text(p), ((_WORD, _text(p)),)) for p in coming.phrases
                    if not any(same_phrase(p, word) for word in given)),
        shown=(_WORD,), filters=(), cap=ANSWER_CAP,
        texts={"none": none, "all_given": _NEXT_GIVEN, "more_left": MORE_LEFT, "none_left": NONE_LEFT})


def course_tools(words: LedgerFile, words_text: str, blocks: Optional[LedgerFile], blocks_text: str, today: date,
                 must_say: Sequence[MustSayWord], course: CallCourse) -> Tuple[ServeList, ...]:
    """The three lists as the relay answers them (module docstring)."""
    judged = {w.record_id for w in must_say}
    phrases = tuple(p for p in read_phrases(words, words_text) if p.record_id not in judged)
    held = {r.record_id: r.fields for r in read_registry(words_text, words) if r.fields is not None}
    meanings = {record_id: fields.get(_MEANING, "") for record_id, fields in held.items()}
    topics = {b.record_id: b.topic for b in read_blocks(blocks, blocks_text)} if blocks is not None else {}
    return (_phrases_tool(LEARNT_PHRASES, _LEARNT_DESCRIPTION, NONE_LEARNT, learnt(phrases), meanings, topics, today),
            _phrases_tool(UNDER_REVIEW_PHRASES, _UNDER_REVIEW_DESCRIPTION, NONE_UNDER_REVIEW, under_review(phrases),
                          meanings, topics, today),
            _next_tool(course, must_say, [w.word for w in must_say] + [f.get(_WORD, "") for f in held.values()], today))
