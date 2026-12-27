"""The `coaching_talk_read` `/worker` task (COACHING_PLATFORM_RFC §5.7, hook 10): a folded talk read once more, by a model that
has nothing else to do, and what it finds written to the programme's records. Queued by `TalkReadQueue` at the fold.

1. **The cut.** The hook stands before it, so the task may come first: it looks again `CUT_WAIT_S` later, `CUT_LOOKS` looks in
   all. A cut that never came leaves the turns in the session; the fold delivered again asks the hook anew.
2. **The mark** goes to `running` with everything that waits, a lost task's turns among it. One that is `running` already is
   somebody's work or a dead process's, and nobody can tell which: the task comes back when that is over
   (`talk_read.RUNNING_FOR`), so no talk is paid for twice at once and a deploy in the middle loses nothing but time.
3. **The talk**: the turns, those the session keeps among them, and the earlier words of their first day (`talk_archive.py`).
   The type says which sittings are read, what is asked and what an answer comes to (`ReadsTalk`); the fold's own writer checks
   and stores the items (`fold_writes.py`), then the values that follow. The calls are made side by side, one of them may take
   most of the task's time; if one has no answer, nothing of the others is written, and all of it is read again. So it is when an
   item was not written because the store failed: a rule's refusal is an end, a failure is none. An item that rests on a turn not read now is dropped.
4. **The end**: the numbers go to `read`, the plan that waited for the reading is asked for, and the turns are deleted
   (`talk_keeper.py`). When none of the sittings read is one a plan waits for (`plan_awaits`), none is asked for. A delivery that finds nothing left to read asks too: the one before it may have died in between.

**What fails.** Until the mark is taken, a store that does not answer is a 500 and the queue delivers again. From there on
nothing is: the live queue's five deliveries are over within seconds, and each could pay for a reading. Whatever stops the
reading, the task comes back after the next of `ANSWER_WAITS_S`, and after `MAX_TRIES` readings the talk is given up: the turns go,
the mark says `failed`, the course stands as without a reading, and the log has an error. A second reading of the same talk finds what the first one
stored and answers it as on record. A task the queue lost is the hourly tick's (`TalkKeeper.sweep`).

The client is not asked for, nothing is posted and no sitting is opened or closed. A closed project's last talk is read
like any other. With the switch off the turns go unread.

Public interface:
    CUT_WAIT_S, CUT_LOOKS, ANSWER_WAIT_S, ANSWER_WAITS_S, MAX_TRIES
    TalkCalls(ask, archive, write)                 the task's calls out of itself
    AskModel                    (user id, account id, project, request) -> the answer; raises when there is none
    TalkReadTask(users, projects, store, registry, read, folds, calls, queue, keeper, on, clock)
    __call__(payload, headers) -> (answer, status)
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Dict, List, Mapping, Tuple

from ...domain.coaching.client_day import client_day
from ...domain.coaching.extension.fold import ReadsTalk, TalkReading, TalkRequest, TypeFold, plan_awaits
from ...domain.coaching.extension.services import ProgrammeRef
from ...domain.coaching.registry import CoachingRegistry
from ...domain.coaching.talk_read import (RUNNING_FOR, TalkReadMark, TalkState, looks_again, settled, sitting_numbers, taken, uncut)
from ...domain.coaching_hooks import FoldMoment, FoldWrite, FoldWritesHook, FoldWritten
from ...domain.project import Project
from ...domain.project_fold_inputs import fold_turns
from ...domain.user import UserProfile
from ...ports.coaching_store_port import CoachingStorePort
from ...ports.project_store_port import ProjectStorePort
from ...ports.user_repository import UserRepository
from ...utils.logger import logger
from .fold_writes import read_talk
from .programme_reader import ReadProgramme
from .talk_archive import ArchiveText, earlier_words
from .talk_keeper import TalkKeeper
from .talk_read_queue import TalkLook, TalkReadQueue, read_sittings

CUT_WAIT_S = 60
CUT_LOOKS = 5
ANSWER_WAIT_S = 15 * 60
# After each reading that gave nothing: 15 minutes, 1, 4 and 12 hours after the first, so an outage of a morning loses no talk. All
# of it lies inside `talk_read.KEPT_FOR`, and each wait far inside the 30 days the queue takes a task ahead.
ANSWER_WAITS_S = (ANSWER_WAIT_S, 45 * 60, 3 * 3600, 8 * 3600)
MAX_TRIES = len(ANSWER_WAITS_S) + 1
_AFTER_RUNNING_S = 60           # past the end of another's run, so that the look does not meet it still

AskModel = Callable[[str, str, Project, TalkRequest], Awaitable[Mapping[str, Any]]]
Answer = Tuple[Dict[str, Any], int]


@dataclass(frozen=True)
class TalkCalls:
    """The task's calls out of itself, built by composition: the model that reads, the archive the earlier words of the day come
    from, and the fold's own writer, which stores what was read."""

    ask: AskModel
    archive: ArchiveText
    write: FoldWritesHook


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class TalkReadTask:
    def __init__(self, users: UserRepository, projects: ProjectStorePort, store: CoachingStorePort,
                 registry: CoachingRegistry, read: ReadProgramme, folds: Mapping[str, TypeFold], calls: TalkCalls,
                 queue: TalkReadQueue, keeper: TalkKeeper, on: Callable[[], bool],
                 clock: Callable[[], datetime] = _utc_now) -> None:
        self._users = users
        self._projects = projects
        self._store = store
        self._registry = registry
        self._read = read
        self._folds = folds
        self._write = calls.write
        self._ask = calls.ask
        self._archive = calls.archive
        self._queue = queue
        self._keeper = keeper
        self._on = on
        self._clock = clock

    async def __call__(self, payload: Dict[str, Any], headers: Mapping[str, Any]) -> Answer:
        try:
            look = TalkLook(str(payload["user_id"]), str(payload["slug"]), int(payload["generation"]), str(payload["key"]),
                            int(payload.get("look") or 1), int(payload.get("tries") or 0), str(payload.get("since") or ""))
            if look.since:
                datetime.fromisoformat(look.since)
        except (KeyError, ValueError, TypeError) as e:
            logger.error("[CoachingTalk] malformed payload: %s: %s", type(e).__name__, e)
            return {"error": "malformed payload"}, 400
        who = f"{look.user_id[:8]}:{look.slug}"
        try:
            user = await self._users.get_user(look.user_id)
            project = await self._projects.get_project(look.user_id, look.slug)
            if user is None or not user.is_active or project is None or not self._registry.is_coaching(project.template):
                return {"skipped": "no_such_programme"}, 200        # the tick deletes what waits
            if project.session.generation <= look.generation:
                return await self._no_cut(look)
            half = self._folds.get(project.template)
            if not self._on() or not isinstance(half, ReadsTalk) or look.tries >= MAX_TRIES:
                await self._keeper.give_up(look.user_id, project, look.key,
                                           f"{look.tries} reading(s) gave nothing" if look.tries else "nothing reads it")
                return {"failed": look.tries}, 200
            now = self._clock()
            mark = await self._store.move_talk_read(look.user_id, look.slug, lambda m: taken(m, now, look.key))
            if mark is None:
                return await self._not_taken(look, project)
        except Exception as e:          # the store: the queue delivers again
            logger.error("[CoachingTalk] %s not read: %s: %s", who, type(e).__name__, e, exc_info=True)
            return {"error": "store_failed"}, 500
        try:
            done, awaited = await self._reading(look, user, project, half, mark)
            await self._store.move_talk_read(look.user_id, look.slug, lambda m: settled(
                m, self._clock(), look.key, mark.waiting, TalkState.DONE))
        except Exception as e:
            logger.error("[CoachingTalk] %s reading %d of %d came to nothing: %s: %s", who, look.tries + 1, MAX_TRIES,
                         type(e).__name__, e, exc_info=True)
            return await self._after_a_failure(look, project, mark.waiting)
        await self._over(look, project, awaited)
        return {"read": len(mark.waiting), "written": done.written, "already": done.already, "refused": done.refused}, 200

    # ------------------------------------------------------------------------- the looks

    async def _no_cut(self, look: TalkLook) -> Answer:
        if look.look < CUT_LOOKS:
            await self._queue.look(look.next(look.tries), CUT_WAIT_S)
            return {"waits": "the fold is not cut"}, 200
        logger.error("[CoachingTalk] %s:%s fold %s was never cut; its turns are not read", look.user_id[:8], look.slug,
                     look.key)
        await self._store.move_talk_read(look.user_id, look.slug, lambda m: uncut(m, self._clock(), look.key))
        return {"skipped": "no_cut"}, 200

    async def _not_taken(self, look: TalkLook, project: Project) -> Answer:
        mark = await self._store.talk_read(look.user_id, look.slug)
        if mark is None or not mark.waiting:
            await self._over(look, project)
            return {"skipped": "nothing_waits"}, 200
        # one of this task's own that died has had its try, and may have paid for it
        tries = look.tries + (1 if mark.task == look.key else 0)
        left = (RUNNING_FOR - (self._clock() - mark.at)).total_seconds()
        await self._queue.look(look.next(tries), max(0, int(left)) + _AFTER_RUNNING_S)
        return {"waits": "a reading is under way"}, 200

    async def _after_a_failure(self, look: TalkLook, project: Project, numbers: Tuple[int, ...]) -> Answer:
        """The look is queued before the mark lets go: should either fail, the mark still says `running`, and the delivery
        that follows waits until that is over."""
        try:
            tries = look.tries + 1
            if tries >= MAX_TRIES:
                await self._keeper.give_up(look.user_id, project, look.key, f"{tries} reading(s) gave nothing", numbers)
                return {"failed": tries}, 200
            await self._queue.look(look.next(tries), ANSWER_WAITS_S[tries - 1])
            await self._store.move_talk_read(look.user_id, look.slug, lambda m: looks_again(m, self._clock(), look.key))
            return {"waits": "no answer"}, 200
        except Exception as e:
            logger.error("[CoachingTalk] %s:%s the next look is not queued: %s: %s", look.user_id[:8], look.slug,
                         type(e).__name__, e, exc_info=True)
            return {"error": "store_failed"}, 500

    async def _over(self, look: TalkLook, project: Project, awaited: bool = True) -> None:
        if awaited:
            await self._keeper.over(look.user_id, look.slug, look.key)
        try:
            await self._keeper.clean(look.user_id, project)
        except Exception as e:          # they stand in `read`: the tick deletes them
            logger.error("[CoachingTalk] %s:%s turns not deleted: %s: %s", look.user_id[:8], look.slug, type(e).__name__, e)

    # ------------------------------------------------------------------------- the reading

    async def _reading(self, look: TalkLook, user: UserProfile, project: Project, half: ReadsTalk,
                       mark: TalkReadMark) -> Tuple[FoldWritten, bool]:
        """The calls and what was written, and whether a plan may have waited for it (so it is said of a talk nothing was read of
        too). Raises for whatever stopped it, the model's silence included."""
        user_id, slug, zone, now = look.user_id, look.slug, user.config.timezone, self._clock()
        nothing = FoldWritten()
        cutoff = self._registry.entry(project.template).switches.day_cutoff_hour
        waiting = set(mark.waiting)
        stored = await self._projects.load_turns(user_id, slug, sorted(waiting | set(mark.read)))
        talk_turns = fold_turns(stored)
        first = min((turn.at for turn in talk_turns if turn.number in waiting), default=None)
        root = await self._store.read_root(user_id, slug)
        if first is None or root is None:
            return nothing, True
        earlier, since = await earlier_words(self._archive, user_id, slug, look.generation, talk_turns,
                                             {turn.seq for turn in stored}, first, zone, cutoff, now,
                                             datetime.fromisoformat(look.since) if look.since else None)
        turns = tuple(sorted((*earlier, *talk_turns), key=lambda turn: turn.number))
        programme = ProgrammeRef(user_id, slug)
        # by the stored turns alone: the archive's have no ids, so the end of an earlier sitting of the day is not to be found there
        sittings, held = await read_sittings(self._store, half, programme, talk_turns, zone, cutoff)
        numbers = held & waiting
        if not numbers:
            return nothing, True
        own = tuple(s for s in sittings if sitting_numbers(s, talk_turns) & numbers)
        reading = TalkReading(own, frozenset(numbers))
        awaited = any(plan_awaits(half, s) for s in own)
        moment = FoldMoment(now, since, zone, turns)
        facts = (await self._read(user_id, slug, project.template, client_day(now, zone, cutoff), root.start_on,
                                  state=True)).facts
        talk = await read_talk(self._store, programme, facts, moment, cutoff)
        requests = await half.requests(talk, reading)
        if not requests:
            return nothing, awaited
        answers = await self._answers(user_id, user.account_id or "", project, requests)
        items: List[FoldWrite] = []
        for request, answer in zip(requests, answers):
            asked = half.items(talk, reading, request, answer)
            kept = [item for item in asked if not item.record and item.turn in numbers]
            if len(kept) != len(asked):
                logger.info("[CoachingTalk] %s:%s call %s: %d item(s) rest on no turn read now; dropped", user_id[:8], slug,
                            request.name, len(asked) - len(kept))
            items.extend(kept)
        # the records name the generation their turns were folded in, which the cut has left behind
        folded = project.model_copy(update={"session": project.session.model_copy(update={"generation": look.generation})})
        first_half = await self._stored(user_id, folded, moment, tuple(items)) if items else nothing
        labels = tuple(item for item in await half.labels(await read_talk(self._store, programme, facts, moment, cutoff),
                                                          reading, tuple(requests), answers) if item.record)
        second = await self._stored(user_id, folded, moment, labels) if labels else nothing
        logger.info("[CoachingTalk] %s:%s read: sittings=%d turns=%d calls=%d items=%d written=%d already=%d refused=%d; "
                    "values=%d written=%d already=%d refused=%d", user_id[:8], slug, len(own), len(numbers), len(requests),
                    len(items), first_half.written, first_half.already, first_half.refused, len(labels), second.written,
                    second.already, second.refused)
        return FoldWritten(first_half.written + second.written, first_half.already + second.already,
                           first_half.refused + second.refused), awaited

    async def _stored(self, user_id: str, project: Project, moment: FoldMoment, items: Tuple[FoldWrite, ...]) -> FoldWritten:
        """An item a rule refuses is done with. One that was not written because something failed is not: the talk stays."""
        done = await self._write(user_id, project, moment, items)
        if done.broken:
            raise RuntimeError(f"{done.broken} of {len(items)} item(s) not written: something failed")
        return done

    async def _answers(self, user_id: str, account_id: str, project: Project,
                       requests: Tuple[TalkRequest, ...]) -> Tuple[Mapping[str, Any], ...]:
        """Every call's answer. One that has none stops the reading before anything is written: half a list read would settle the
        talk with the other half unread. The rest are waited for all the same, so that no call goes on behind the next look."""
        found = await asyncio.gather(*(self._ask(user_id, account_id, project, request) for request in requests),
                                     return_exceptions=True)
        answers: List[Mapping[str, Any]] = []
        for request, answer in zip(requests, found):
            if isinstance(answer, BaseException):
                logger.warning("[CoachingTalk] %s:%s call %s has no answer: %s: %s", user_id[:8], project.slug, request.name,
                               type(answer).__name__, answer)
                raise answer
            answers.append(answer)
        return tuple(answers)
