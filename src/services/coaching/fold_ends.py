"""How a fold ends a sitting nobody ended (COACHING_PLATFORM_RFC §5.7): the kernel's half of what a type's fold asks through
`FoldItem.end`. The type says what goes on the record and which text the client is to get; here is when that may happen,
which is the same for every type.

Nothing is closed and nothing kept when the client may be back: the fold did not come because they were quiet, or they
have written since (`FoldTalk.quiet`, read anew before the items); another sitting is open or a later one was held; or the
open one has counted a message that this talk does not hold. The last is judged in the transaction of the close itself, so
a message that comes while the fold writes keeps its sitting open.

The close is the sitting service's own, with a closer of the type's: the rule judges the evidence there is by then, the
items of this fold among it, and moves the pointer or leaves it. The text goes the way of every kept text, by day alone,
since the client is away (`kept_texts.py`). The two are two writes: a text that could not be kept after the close leaves a
closed sitting without it, which the type may ask about at its next fold. The same item again finds what stands and writes
nothing. A field the type gives as None is cleared, so that the text can take its place.

Public interface:
    FoldEnds(store, sittings, keep=None)
        .end(run, talk, key, closer, fields, text) -> FoldResult
"""
from typing import Any, Awaitable, Callable, Final, Mapping, Optional, Tuple

from ...domain.coaching.extension.fold import FoldResult, FoldTalk
from ...domain.coaching.sitting_interface import SittingInterface
from ...domain.coaching.names import SittingStatus
from ...domain.coaching.records import SittingRecord
from ...domain.coaching.run import CoachingRun
from ...ports.coaching_store_port import CoachingStorePort
from .plan_run_queue import held_open

NOT_QUIET: Final[str] = "the client may be back: the fold did not come because they were quiet, or they have written since"
NO_SITTING: Final[str] = "the record holds no such sitting"
LATER_SITTING: Final[str] = "another sitting is open, or a later one was held"
TEXT_NOT_TAKEN: Final[str] = "the sitting takes no text now: its field was filled meanwhile, or a text of it is being posted"
NO_QUEUE: Final[str] = "no task queue is there to give the text"
FOLD_ENDS_WHY: Final[str] = "written at the fold, once the client was quiet"
Keep = Callable[..., Awaitable[bool]]                   # `KeptTexts.keep`


def _when(sitting: SittingRecord) -> Tuple[Any, ...]:
    return sitting.performed_on, sitting.opened_at


class FoldEnds:
    def __init__(self, store: CoachingStorePort, sittings: SittingInterface, keep: Optional[Keep] = None) -> None:
        self._store = store
        self._sittings = sittings
        self._keep = keep

    async def end(self, run: CoachingRun, talk: FoldTalk, key: str, closer: str, fields: Mapping[str, Any],
                  text: Optional[Tuple[str, str]] = None) -> FoldResult:
        """The sitting `key` closed by `closer` with `fields`, or, closed already, given those its record lacks; and `text`,
        a record field and the words that fill it once the client has them, kept to be given."""
        if not talk.quiet:
            return FoldResult(refused=NOT_QUIET)
        open_now = (await self._store.open_sittings(run.user_id, run.slug)).records
        known = {s.envelope.id: s for s in talk.facts.recent_sittings}
        held = next((s for s in open_now if s.envelope.id == key), known.get(key))
        if held is None:
            return FoldResult(refused=NO_SITTING)
        since = (await self._store.sittings_since(run.user_id, run.slug, held.performed_on)).records
        held = next((s for s in since if s.envelope.id == key), held)
        if held_open(s for s in open_now if s.envelope.id != key) or held_open(
                s for s in since if s.box == held.box and _when(s) > _when(held)):
            return FoldResult(refused=LATER_SITTING)
        new = {name: value for name, value in fields.items() if held.record.get(name) != value}
        done = False
        if held.status is SittingStatus.OPEN:
            heard = {"", *(turn.id for turn in talk.turns)}
            answer = await self._sittings.close(run, held.box, closer, dict(fields),
                                                still=lambda s: s.envelope.id == key and s.last_message in heard)
            if isinstance(answer, str):
                return FoldResult(refused=answer)
            done = True
        elif new:
            answer = await self._sittings.report(run, held.box, closer, held.performed_on, new, FOLD_ENDS_WHY, held.origin,
                                                 held.line, of_line=True)
            if isinstance(answer, str):
                return FoldResult(refused=answer)
            done = True
        if text is not None and held.kept_text is None and not {**held.record, **fields}.get(text[0]):
            name, words = text
            if self._keep is None:
                return FoldResult(refused=NO_QUEUE)
            if not await self._keep(run.user_id, run.slug, key, name, words, by_day=True):
                return FoldResult(refused=TEXT_NOT_TAKEN)
            done = True
        return FoldResult(written=(key,), filled=True) if done else FoldResult(already=True, filled=True)
