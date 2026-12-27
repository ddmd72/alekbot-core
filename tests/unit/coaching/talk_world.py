"""The world of a talk that is read after its fold (hook 10, COACHING_PLATFORM_RFC §5.7): `DayWorld` with the hook, the task and
the keeper as composition builds them, over the real stores, the fold's real writer and a toy half that reads its held
box. The model is scripted (`Reader`), the queue is `Queue`: it holds names as Cloud Tasks does and the test delivers. `fold`
stands where the host stands: it archives, asks the hook, cuts, and deletes what nobody kept. Every value is invented."""
from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import timedelta
from typing import Any, Dict, List, Optional, Sequence

from src.domain.coaching.api import FoldResult, result_of
from src.domain.coaching.envelope import TurnRef
from src.domain.coaching.extension.fold import TalkRequest
from src.domain.coaching.names import SittingStatus
from src.domain.coaching.store_calls import SittingChange
from src.domain.coaching_hooks import FoldMoment, FoldWrite
from src.domain.project import PendingFold, ProjectTurnDraft, SessionCut, TurnKind
from src.domain.project_archive import archive_base, render_archive
from src.domain.project_fold_inputs import archive_turns, fold_turns
from src.services.coaching.day_tick_task import DayTickTask
from src.services.coaching.fold_writes import FoldWriter
from src.services.coaching.programme_reader import ProgrammeReader
from src.services.coaching.talk_keeper import TalkKeeper
from src.services.coaching.talk_read_queue import TalkReadQueue
from src.services.coaching.talk_read_task import TalkCalls, TalkReadTask
from src.services.coaching.write_service import CoachingWriteService
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import SLUG, USER, closed, sitting
from tests.unit.coaching.day_world import DAY, DEADLINE, ZONE, DayWorld
from tests.unit.coaching.write_world import item


class Queue:
    """Cloud Tasks: a name is taken once; `waiting` are the tasks nobody delivered yet."""

    def __init__(self) -> None:
        self.names: set = set()
        self.waiting: List[Dict[str, Any]] = []
        self.fail = False

    async def enqueue_worker_task(self, task_type, payload, delay_seconds=0, deadline_seconds=None, dedup_key=None):
        if self.fail:
            raise RuntimeError("toy queue down")
        if dedup_key in self.names:
            return None
        self.names.add(dedup_key)
        self.waiting.append({"type": task_type, "payload": dict(payload), "delay": delay_seconds})
        return dedup_key


class Half:
    """The toy's half. A `drill` item is an observation of its turn; a `label` names what is on record and is kept here."""

    answer_kinds = frozenset()

    def __init__(self) -> None:
        self.asked: List[Any] = []
        self.labelled: List[Any] = []
        self.labels_down = False

    async def places(self, talk) -> str:
        return ""

    async def write(self, given):
        if given.write.record:
            self.labelled.append(given.write.fields["on"])
            return FoldResult(written=("val-toy",))
        return result_of(await given.programme.write({"step": "intake", "records": [
            item("observe", kind="toy:drill", fields=dict(given.write.fields))]}))

    def reads_sitting(self, record) -> bool:
        return record.box == toy.SESSION

    async def requests(self, talk, reading):
        self.asked.append((talk, reading))
        return (TalkRequest("toy talk", "1 of 2"), TalkRequest("toy talk", "2 of 2"))

    def items(self, talk, reading, request, answer):
        return tuple(FoldWrite(n, turn, "drill", talk_words(talk, turn), "toy reason", {"side": side, "reps": 12})
                     for n, (turn, side) in enumerate(answer.get("drills", ()), start=1))

    async def labels(self, talk, reading, requests, answers):
        assert len(requests) == len(answers)
        if self.labels_down:
            raise RuntimeError("toy labels down")
        return (FoldWrite(1, 0, "label", "", "toy reason", {"on": len(talk.evidence)}, record="toy-label"),)


def talk_words(talk, number: int) -> str:
    return next(t.words for t in talk.turns if t.number == number)


class Reader:
    """The model: `script` gives each call's answer by the request's name; an exception is raised; `during` runs in the call."""

    def __init__(self) -> None:
        self.calls: List[str] = []
        self.script: Dict[str, Any] = {}
        self.during: Optional[Any] = None
        self.open = self.most = 0           # the calls under way at once

    async def __call__(self, user_id, account_id, project, request):
        self.calls.append(request.name)
        self.open += 1
        self.most = max(self.most, self.open)
        await asyncio.sleep(0)
        self.open -= 1
        if self.during is not None:
            await self.during()
        answer = self.script.get(request.name, {})
        if isinstance(answer, BaseException):
            raise answer
        return answer


class TalkWorld(DayWorld):
    def __init__(self, kit_db) -> None:
        super().__init__(kit_db)
        self.on = True
        self.half, self.model, self.queue = Half(), Reader(), Queue()
        self.files: Dict[str, str] = {}
        folds = {toy.PACKAGE: self.half}
        reader = ProgrammeReader(self.store, self.registry, {toy.PACKAGE: self.services})

        async def nothing(*args: Any, **kwargs: Any) -> None:
            return None

        async def archive(user_id: str, path: str) -> Optional[str]:
            return self.files.get(path)

        writes = CoachingWriteService(self.store, self.registry, nothing, clock=self.clock)
        self.hook = TalkReadQueue(self.queue, self.store, self.registry, folds, lambda: self.on, self.clock)
        self.keeper = TalkKeeper(self.store, self.projects, self.registry, self.clock)
        self.task = TalkReadTask(self.users, self.projects, self.store, self.registry, reader.read, folds,
                                 TalkCalls(self.model, archive,
                                           FoldWriter(self.store, self.registry, reader.read, writes.write, folds).write), self.hook, self.keeper, lambda: self.on, self.clock)
        self.tick = DayTickTask(self.users, self.projects, self.store, self.registry, self.dispatch, DEADLINE,
                                clock=self.clock, talks=self.keeper)

    # -- the talk

    async def say(self, *words: str, minute: int = 0, spoken: bool = False, answer: str = "Toy answer.") -> List[int]:
        out = []
        for n, text in enumerate(words):
            at = self.clock.now + timedelta(minutes=minute + n)
            seq = (await self.session()).next_seq
            turn = await self.projects.append_turn(USER, SLUG, ProjectTurnDraft(
                kind=TurnKind.OWNER, created_at=at, started_at=at, message_at=at, text=text, answer=answer,
                prompt_text=answer, spoken=spoken), f"t-{seq}")
            out.append(turn.seq)
        return out

    async def practice(self, first: int, last: Optional[int], seq: int = 1, box: str = toy.SESSION, on=DAY,
                       messages: Optional[int] = None) -> None:
        """A sitting from turn `first` to turn `last` (None: it is open)."""
        record = sitting(seq, on=on, box=box)
        record = replace(record, envelope=replace(record.envelope, turn=TurnRef(f"t-{first}", 0, first, 1)))
        if record.envelope.id not in self.kit.raw("coaching_sittings"):
            await self.kit.open(record)
        if last is not None:
            await self.store.sitting_conditional(USER, SLUG, record.envelope.id, SittingStatus.OPEN, lambda s, line: SittingChange(
                replace(closed(s), closed_turn=f"t-{last}", messages=messages)))

    async def session(self):
        return (await self.projects.get_project(USER, SLUG)).session

    # -- the host's part

    async def offer(self, keep: Sequence[int] = ()):
        """Up to the hook: what it answered, and the turns."""
        project = await self.projects.get_project(USER, SLUG)
        turns = await self.projects.load_turns(USER, SLUG, project.session.current_seqs())
        leaving = [t for t in turns if t.seq not in keep]
        for name, text in render_archive(archive_turns(leaving), project.session.generation):
            self.files[archive_base(SLUG, self.clock.now.strftime("%Y-%m")) + name] = text
        moment = FoldMoment(self.clock.now, project.session.folded_at, ZONE, fold_turns(turns))
        return await self.hook.talk_leaves(USER, project, moment, tuple(t.seq for t in leaving)), [t.seq for t in leaving]

    async def cut(self, keep: Sequence[int] = ()) -> None:
        state = await self.session()
        name = f"toy-fold-{state.generation}"
        await self.projects.save_pending_fold(USER, SLUG, PendingFold(
            fold_id=name, generation=state.generation, active_from_seq=state.next_seq, kept_seqs=list(keep), output={},
            stored_at=self.clock.now))
        assert await self.projects.commit_cut(USER, SLUG, SessionCut(
            fold_id=name, expected_generation=state.generation, active_from_seq=state.next_seq, kept_seqs=list(keep),
            folded_at=self.clock.now))

    async def fold(self, keep: Sequence[int] = ()) -> bool:
        kept, leaving = await self.offer(keep)
        await self.cut(keep)
        if not kept:
            await self.projects.delete_turns(USER, SLUG, leaving)
        return kept

    # -- the queue's part

    async def deliver(self, payload: Optional[Dict[str, Any]] = None):
        """The next task, delivered; or a delivery of `payload`."""
        return await self.task(payload or self.queue.waiting.pop(0)["payload"], {})

    async def run_out(self, limit: int = 20) -> int:
        """Delivers until nothing waits, the clock moving on by each task's delay; how many."""
        done = 0
        while self.queue.waiting:
            assert done < limit, "the task goes on for ever"
            task = self.queue.waiting.pop(0)
            self.clock.now += timedelta(seconds=task["delay"])
            assert (await self.task(task["payload"], {}))[1] == 200
            done += 1
        return done

    async def killed(self) -> Dict[str, Any]:
        """The next task, its instance gone in the middle of the model's calls; its payload, which the queue delivers again."""
        payload = self.queue.waiting.pop(0)["payload"]

        async def deploy() -> None:
            raise asyncio.CancelledError()
        self.model.during = deploy
        try:
            await self.task(payload, {})
        except asyncio.CancelledError:
            pass
        self.model.during = None
        return payload

    # -- what is there

    def turns(self) -> List[int]:
        return sorted(int(doc["seq"]) for doc in self.kit.raw("turns").values())

    def drills(self) -> List[Any]:
        return sorted((e["turn"]["seq"], e["fields"]["side"]) for e in self.kit.raw("coaching_evidence").values())

    async def mark(self):
        return await self.store.talk_read(USER, SLUG)


__all__ = ["DAY", "TalkWorld"]
