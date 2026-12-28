"""The bricks of a sent call: what a reading of a call of the intake shows of each form and phrase in speaking, on record with the
label that follows, and the labels a lesson's call moves (COACHING_PLATFORM_RFC §5.6.2;
`docs/05_building_blocks/coaching_learning/ENGINEERING.md`).

`read` goes the way of a finished meeting in the chat (`fold_writes.LearningFold`, "read once more"), over the call as a talk of its
own (`call_talk_read.py`): the list, a request for each part of it at once, the quotes judged and written as verdicts in speaking by
code, then the labels by rule from what is on record then. It answers which bricks are left:

| What happened | Left for the next try |
|---|---|
| every request was answered and written | none |
| a request had no answer | the bricks of that request; those of the others are written and labelled |
| nothing could be asked, or a write failed | raises: all that was asked for |

The calls of that day which began before this one are read too, since Lelik's words there had been shown as well: those the
course's records quote, by the path they give. One that has left nothing on record yet is not known here, and a file that is gone
is passed over.

A quote a rule refuses is done with: it is counted in the log and nothing is asked again. What is on record of the call is not
written twice, by the kernel and by the judge (`fold_bricks.py`).

`recount` follows the review of a lesson's call (`brick_label.recounted`): nothing is read, and a label that is not there is not made.

Two public names beside the service on purpose: they are its own argument and its own answer.

Public interface:
    SentCall(user_id, slug, zone, path, text, day)
    AskBricks                       (account id, project, text, language, in a hurry) -> the answer; raises when there is none
    ReadText                        (user id, workspace path) -> the file's text, or None
    CallBricks(sources, day, ask, write, kept, clock)        `kept`: reads a kept call's file
        .read(call, account_id, project, language, in_a_hurry, only=None) -> the ids left      awaitable; `only`: the ids wanted
        .recount(call) -> int                                                                  awaitable; how many labels were written
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Any, Awaitable, Callable, Collection, Dict, List, Mapping, Optional, Protocol, Sequence, Set, Tuple

from ....domain.call_text_markdown import call_project_file_start
from ....domain.coaching.api import BoundProgramme, CoachingRun, FoldItem, FoldTalk, FoldTurn, FoldWrite, WriteAnswer
from ....domain.coaching_types.learning.brick_label import brick_labels, recounted
from ....domain.coaching_types.learning.call_evidence import BY_CODE
from ....domain.coaching_types.learning.call_talk_read import SPEAKING, EarlierCall, answers_in, call_talk, place_of, request_text
from ....domain.coaching_types.learning.fold_amends import amended
from ....domain.coaching_types.learning.fold_bricks import brick
from ....domain.coaching_types.learning.fold_gaps import Shelf
from ....domain.coaching_types.learning.fold_judging import Observation, sheet_sent
from ....domain.coaching_types.learning.kept_call import learner_lines
from ....domain.coaching_types.learning.talk_answer import BrickReading, brick_writes, read_answer
from ....domain.coaching_types.learning.talk_list import brick_calls
from ....domain.coaching_types.learning.tutor_call_review_texts import TUTOR_CALL_RUN_ORIGIN, is_call_file_path
from ....domain.coaching_types.learning.vocabulary import PACKAGE
from ....domain.local_time import known_zone
from ....domain.project import Project
from ....utils.logger import logger
from .fold_writes import BrickSources
from .lesson_desk import SITTING_STEP

_WHY = "read in the text of the whole call"
AskBricks = Callable[[str, Project, str, str, bool], Awaitable[Mapping[str, Any]]]
ReadText = Callable[[str, str], Awaitable[Optional[str]]]
Write = Callable[[CoachingRun, Mapping[str, Any]], Awaitable[WriteAnswer]]


@dataclass(frozen=True)
class SentCall:
    """One kept call of a course; `day`: the course's day of it."""

    user_id: str
    slug: str
    zone: str
    path: str
    text: str = field(repr=False)
    day: date

    @property
    def who(self) -> str:
        return f"{self.user_id[:8]}/{self.slug}"

    @property
    def began(self) -> datetime:
        started = call_project_file_start(self.path.rsplit("/", 1)[-1])
        if started is None:
            raise ValueError("the file's name does not say when the call began")
        return started.replace(tzinfo=known_zone(self.zone))


class _Day(Protocol):
    """`services/coaching/day_talk.DayTalk`."""

    async def before(self, user_id: str, slug: str, zone: str, at: datetime) -> FoldTalk: ...

    async def records(self, user_id: str, slug: str, zone: str) -> FoldTalk: ...


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class CallBricks:
    """See the module docstring."""

    def __init__(self, sources: BrickSources, day: _Day, ask: Optional[AskBricks], write: Write,
                 kept: ReadText, clock: Callable[[], datetime] = _utc_now) -> None:
        self._sources = sources
        self._day = day
        self._ask = ask
        self._write = write
        self._kept = kept
        self._clock = clock

    async def read(self, call: SentCall, account_id: str, project: Project, language: str, in_a_hurry: bool,
                   only: Optional[Collection[str]] = None) -> Tuple[str, ...]:
        if self._ask is None:
            raise RuntimeError("no model to read a call's bricks with")
        chat = await self._day.before(call.user_id, call.slug, call.zone, call.began)
        earlier = await self._earlier(call, chat)
        talk, shelf, numbers = self._talk(call, chat, earlier), await self._shelf(chat), answers_in(call.text)
        asked = brick_calls(talk, self._sources.things, shelf, numbers, skill=SPEAKING, only=only)
        found = await asyncio.gather(*(self._ask(account_id, project, request_text(language, part.text, talk, call.text), language,
                                                 in_a_hurry) for part in asked), return_exceptions=True)
        readings: List[BrickReading] = []
        items: List[FoldWrite] = []
        left: List[str] = []
        for part, answer in zip(asked, found):
            if isinstance(answer, BaseException):
                logger.warning("[CallBricks] %s: %d bricks have no answer: %s: %s", call.who, len(part.ids), type(answer).__name__, answer)
                left.extend(part.ids)
                continue
            read = read_answer(answer, part.ids)
            readings.extend(read.bricks)
            items.extend(brick_writes(read, _WHY))
        written, refused = await self._quotes(call, talk, items) if items else (0, 0)
        labels = await self._labels(call, chat, readings) if readings else 0
        logger.info("[CallBricks] %s: read: requests=%d without an answer=%d bricks=%d quotes=%d written=%d refused=%d labels=%d",
                    call.who, len(asked), sum(isinstance(a, BaseException) for a in found), len(readings), len(items), written,
                    refused, labels)
        return tuple(left)

    async def recount(self, call: SentCall) -> int:
        talk = await self._day.records(call.user_id, call.slug, call.zone)
        shelf = await self._shelf(talk)
        return await self._set(call, talk, shelf, recounted(talk, self._sources.things, shelf, call.path))

    # ------------------------------------------------------------------------- the parts

    @staticmethod
    def _talk(call: SentCall, chat: FoldTalk, earlier: Sequence[EarlierCall] = ()) -> FoldTalk:
        return call_talk(chat, call.path, call.text, call.day, call.began, earlier)

    async def _earlier(self, call: SentCall, chat: FoldTalk) -> Tuple[EarlierCall, ...]:
        """The other calls of that day before this one that are on record (module docstring)."""
        paths = {e.source.file for e in chat.evidence if e.envelope.on == call.day and e.source.file and is_call_file_path(call.slug, e.source.file)}
        found: List[EarlierCall] = []
        for path in sorted(paths - {call.path}):
            started = call_project_file_start(path.rsplit("/", 1)[-1])
            at = started.replace(tzinfo=known_zone(call.zone)) if started is not None else None
            if at is None or at > call.began:
                continue
            text = await self._kept(call.user_id, path)
            if text is None:
                logger.warning("[CallBricks] %s: an earlier call of that day has no file; what was said there is not known", call.who)
                continue
            found.append(EarlierCall(path, text, at))
        return tuple(found)

    async def _shelf(self, talk: FoldTalk) -> Shelf:
        """`read_apart`: nobody but this count takes a label in speaking down, so one missed since stays on the list."""
        held = await self._sources.shelf(talk.programme)
        return Shelf(held.labels, held.answers, read_apart=True)

    async def _quotes(self, call: SentCall, talk: FoldTalk, items: Sequence[FoldWrite]) -> Tuple[int, int]:
        """The quotes as verdicts, and how many were written and refused; raises when a write failed."""
        run = self._run(call, file=True)
        turns = {turn.number: turn for turn in talk.turns if turn.number > 0}
        rows = await self._sources.rows(talk.programme) if any(sheet_sent(talk, turn) for turn in turns.values()) else ()
        records: List[Dict[str, Any]] = []
        judged: Set[Tuple[str, int, int]] = set()
        refused = 0
        for item in items:
            place = place_of(call.text, item.turn, item.quote)
            key = (str(item.fields["item"]), place[0], place[1]) if place is not None else None
            if place is None or key in judged:
                refused += 1
                continue
            judged.add((str(item.fields["item"]), place[0], place[1]))
            verdict = brick(self._item(run, talk, item, turns[item.turn], place[2]), rows, self._sources.things, SPEAKING)
            if isinstance(verdict, Observation):
                records.append({**{k: v for k, v in verdict.record.items() if k != "quote"}, "span": [place[0], place[1]]})
            else:
                refused += 1
        return await self._stored(run, records), refused

    async def _labels(self, call: SentCall, chat: FoldTalk, readings: Sequence[BrickReading]) -> int:
        now = await self._day.records(call.user_id, call.slug, call.zone)
        talk = self._talk(call, FoldTalk(now.programme, now.facts, now.zone, chat.turns, chat.days, evidence=now.evidence,
                                         replaced=now.replaced))
        shelf = await self._shelf(talk)
        return await self._set(call, talk, shelf, brick_labels(talk, self._sources.things, shelf, readings, answers_in(call.text),
                                                               skill=SPEAKING))

    async def _set(self, call: SentCall, talk: FoldTalk, shelf: Shelf, labels: Sequence[FoldWrite]) -> int:
        run = self._run(call, file=False)
        none = FoldTurn(0, "", run.now)
        judged = (amended(self._item(run, talk, label, none, ""), self._sources.things, shelf) for label in labels)
        return await self._stored(run, [dict(verdict.record) for verdict in judged if isinstance(verdict, Observation)])

    async def _stored(self, run: CoachingRun, records: Sequence[Mapping[str, Any]]) -> int:
        """Each is a commit of its own; what an earlier try wrote is answered so. A store that failed raises."""
        if not records:
            return 0
        answer = await self._write(run, {"step": SITTING_STEP, "records": list(records)})
        if answer.broken:
            raise RuntimeError(f"{answer.refused} of {len(records)} record(s) not written: the store failed")
        if answer.refused:
            logger.warning("[CallBricks] %s/%s: %d of %d record(s) refused by the write", run.user_id[:8], run.slug,
                           answer.refused, len(records))
        return len(answer.written)

    def _item(self, run: CoachingRun, talk: FoldTalk, write: FoldWrite, turn: FoldTurn, words: str) -> FoldItem:
        async def bound(args: Mapping[str, Any]) -> WriteAnswer:
            return await self._write(run, args)

        return FoldItem(write, turn, words, talk.facts.day, talk, BoundProgramme(run, bound, talk.facts))

    def _run(self, call: SentCall, file: bool) -> CoachingRun:
        """Code's own run: over the learner's lines of the call, dated by its day, for what quotes them; of today for a label."""
        of_file: Dict[str, Any] = {"file_id": call.path, "file_text": learner_lines(call.text), "record_day": call.day} if file else {}
        return CoachingRun(user_id=call.user_id, slug=call.slug, package=PACKAGE, zone=call.zone, now=self._clock(),
                           origin=TUTOR_CALL_RUN_ORIGIN, actor=BY_CODE, **of_file)
