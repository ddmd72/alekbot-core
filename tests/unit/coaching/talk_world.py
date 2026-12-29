"""The world of a talk that is gone over once more at its fold (COACHING_PLATFORM_RFC §5.7): `DayWorld` with the pass as composition
builds it (`TalkPass`) and the real runner (`ProjectFoldPasses`), over the real stores, the fold's real writer and a toy half that reads
its held box. The model is scripted (`Reader`). `fold` stands where the fold task stands: it stores the pending fold, runs the
pass, archives, cuts, tells of the cut and deletes the turns that leave. Every value is invented."""
from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import timedelta
from typing import Any, Dict, List, Optional, Sequence

from src.domain.coaching.api import FoldResult, result_of
from src.domain.coaching.envelope import TurnRef
from src.domain.coaching.names import SittingStatus
from src.domain.coaching.store_calls import SittingChange
from src.domain.coaching_hooks import FoldMoment, FoldWrite, no_after_cut
from src.domain.project_policy import Gardener, ProjectPolicy
from src.domain.project import PendingFold, ProjectTurnDraft, SessionCut, TurnKind
from src.domain.project_archive import archive_base, render_archive
from src.domain.project_fold_inputs import archive_turns, fold_turns
from src.domain.project_fold_pass import PassedFold, PassRequest
from src.services.coaching.fold_writes import FoldWriter
from src.services.coaching.programme_reader import ProgrammeReader
from src.services.coaching.talk_pass import TalkPass
from src.services.coaching.unread_sittings import UnreadSittings
from src.services.coaching.write_service import CoachingWriteService
from src.services.project_fold_passes import ProjectFoldPasses
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import SLUG, USER, closed, sitting
from tests.unit.coaching.day_world import DAY, ZONE, DayWorld
from tests.unit.coaching.write_world import item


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
        return (PassRequest("toy talk, 1 of 2", "1 of 2"), PassRequest("toy talk, 2 of 2", "2 of 2"))

    def check_answer(self, answer) -> None:
        if not isinstance(answer.get("drills", ()), (list, tuple)):
            raise ValueError("drills is a list")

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

    async def __call__(self, user_id, account_id, slug, seqs, call):
        name = call.text.split(", ")[1]
        self.calls.append(name)
        self.open += 1
        self.most = max(self.most, self.open)
        await asyncio.sleep(0)
        self.open -= 1
        if self.during is not None:
            await self.during()
        answer = self.script.get(name, {})
        if isinstance(answer, BaseException):
            raise answer
        call.read(answer)
        return answer


class TalkWorld(DayWorld):
    def __init__(self, kit_db) -> None:
        super().__init__(kit_db)
        self.half, self.model, self.after_cut = Half(), Reader(), no_after_cut
        self.files: Dict[str, str] = {}
        folds = {toy.PACKAGE: self.half}
        reader = ProgrammeReader(self.store, self.registry, {toy.PACKAGE: self.services})

        async def nothing(*args: Any, **kwargs: Any) -> None:
            return None

        async def archive(user_id: str, path: str) -> Optional[str]:
            return self.files.get(path)

        writes = CoachingWriteService(self.store, self.registry, nothing, clock=self.clock)
        self.unread = UnreadSittings(self.store, folds).unread
        self.writer = FoldWriter(self.store, self.registry, reader.read, writes.write, folds)
        self.talk_pass = TalkPass(self.store, self.registry, reader.read, folds, archive, self.writer.write)
        self.passes = ProjectFoldPasses(self.projects, (self.talk_pass,), self.model, 600.0,
                                        lambda _: ProjectPolicy(gardener=Gardener((TalkPass.name,), True)))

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

    # -- the fold task's part

    async def goes_over(self, keep: Sequence[int] = ()) -> List[int]:
        """Up to the archive: the pending fold, as stored by this delivery or one before it, and the passes; the turns that leave."""
        project = await self.projects.get_project(USER, SLUG)
        state = project.session
        pending = await self.projects.get_pending_fold(USER, SLUG) or await self.projects.save_pending_fold(USER, SLUG, PendingFold(
            fold_id=f"toy-fold-{state.generation}", generation=state.generation, active_from_seq=state.next_seq, kept_seqs=list(keep),
            output={}, stored_at=self.clock.now))
        turns = await self.projects.load_turns(USER, SLUG, state.current_seqs())
        self.moment = FoldMoment(pending.stored_at, state.folded_at, ZONE, fold_turns(turns))
        await self.passes.run(PassedFold(USER, "a1", project, pending.fold_id, tuple(t.seq for t in turns), self.moment, lambda: 1200.0))
        return [t.seq for t in turns if t.seq not in keep]

    async def fold(self, keep: Sequence[int] = ()) -> None:
        leaving = await self.goes_over(keep)
        project = await self.projects.get_project(USER, SLUG)
        for name, text in render_archive(archive_turns(await self.projects.load_turns(USER, SLUG, leaving)), project.session.generation):
            self.files[archive_base(SLUG, self.clock.now.strftime("%Y-%m")) + name] = text
        pending = await self.projects.get_pending_fold(USER, SLUG)
        assert await self.projects.commit_cut(USER, SLUG, SessionCut(
            fold_id=pending.fold_id, expected_generation=pending.generation, active_from_seq=pending.active_from_seq,
            kept_seqs=pending.kept_seqs, folded_at=self.clock.now))
        await self.after_cut(USER, project, self.moment)
        await self.projects.delete_turns(USER, SLUG, leaving)

    # -- what is there

    def turns(self) -> List[int]:
        return sorted(int(doc["seq"]) for doc in self.kit.raw("turns").values())

    def drills(self) -> List[Any]:
        return sorted((e["turn"]["seq"], e["fields"]["side"]) for e in self.kit.raw("coaching_evidence").values())


__all__ = ["DAY", "TalkWorld"]
