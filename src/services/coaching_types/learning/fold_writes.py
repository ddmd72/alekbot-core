"""Learning's half of the fold (COACHING_PLATFORM_RFC §5.7, hooks 8 and 9; the kernel's `TypeFold`): the places code found
where the record may lack something of the talk, with the course's typical mistakes before them, and
the records the fold asks for, each judged by the rules of `domain/coaching_types/learning/fold_writes.py` and written only
when they let it.

A phrase or its result goes the way of the tutor's own (`WordsLedgerService.learner_record`), dated the day of the
message; words.md is read anew for each item, so two items of one fold see each other, and a fold applied again
finds what the first try wrote. A phrase the fold adds belongs to no block, so it is of no lesson: neither its sheet
nor the phrases a call is told of are changed by it. Evidence goes through the run of its message (`item.programme.write`).

The fold may name the typical mistake an error is a case of, by an id it has read, and it can open no page. So the text of
the course's page stands before the places. It is read only for a talk that has places, once a fold.

A refusal, the write's own among them, is a reason in the kernel's log line and nothing else: ids, never the learner's words.

Public interface:
    LearningFold(record_word, ledger, things, mistakes=None)      the kernel's `TypeFold`; `mistakes`: the text of the page
                                                                  for a programme and its facts (None: no list)
        .answer_kinds
        .places(talk) -> str                     awaitable
        .write(item) -> FoldResult               awaitable
"""
from __future__ import annotations

from typing import Any, Awaitable, Callable, FrozenSet, Mapping, Optional, Tuple

from ....domain.coaching.api import Facts, FoldItem, FoldResult, FoldTalk, ProgrammeRef
from ....domain.coaching_types.learning.fold_places import fold_places
from ....domain.coaching_types.learning.fold_writes import ALREADY, ANSWER_KINDS, Observation, Refusal, judged
from ....domain.coaching_types.learning.learner_record_texts import LEARNER_RECORD_TOOL
from ....domain.coaching_types.learning.lesson_rule import CourseThings
from ....domain.coaching_types.learning.pages import WORDS_LEDGER
from ....domain.workspace import WorkspaceCall, WorkspaceResult
from .lesson_desk import SITTING_STEP

FOLD_ORIGIN = "background:project_fold"
_ALL_ROWS = 100_000                          # every phrase of the course: a cut list would call a kept one new
_WORDS_REFUSED, _EVIDENCE_REFUSED = "the words file did not take it", "the record did not take it"

RecordWord = Callable[..., Awaitable[WorkspaceResult]]              # `WordsLedgerService.learner_record`
Ledger = Callable[[ProgrammeRef, str, int], Awaitable[Tuple[Mapping[str, Any], ...]]]  # `LearningServices.ledger`
Mistakes = Callable[[ProgrammeRef, Facts], Awaitable[str]]          # the page `typical-mistakes.md` (`typical_mistakes.py`)


class LearningFold:
    """See the module docstring; one serves every course."""

    answer_kinds: FrozenSet[str] = ANSWER_KINDS

    def __init__(self, record_word: RecordWord, ledger: Ledger, things: CourseThings,
                 mistakes: Optional[Mistakes] = None) -> None:
        self._record_word = record_word
        self._ledger = ledger
        self._things = things
        self._mistakes = mistakes

    async def places(self, talk: FoldTalk) -> str:
        places = fold_places(talk)
        if not places or self._mistakes is None:
            return places
        return f"{(await self._mistakes(talk.programme, talk.facts)).strip()}\n\n{places}"

    async def write(self, item: FoldItem) -> FoldResult:
        programme = item.talk.programme
        verdict = judged(item, await self._ledger(programme, WORDS_LEDGER, _ALL_ROWS), self._things)
        if isinstance(verdict, Refusal):
            return FoldResult(refused=verdict.value)
        if verdict is ALREADY:
            return FoldResult(already=True)
        if isinstance(verdict, Observation):
            answer = await item.programme.write({"step": SITTING_STEP, "records": [verdict.record]})
            return FoldResult(written=answer.written) if answer.written else FoldResult(
                refused=_EVIDENCE_REFUSED if answer.failed else "", already=not answer.failed)
        done = await self._record_word(WorkspaceCall(programme.user_id, FOLD_ORIGIN), programme.slug, LEARNER_RECORD_TOOL,
                                       verdict.args, item.day, capped=False)
        return FoldResult(refused=_WORDS_REFUSED) if done.failed else FoldResult(written=(str(verdict.args.get("id") or "word"),))
