"""PlaybookPilot — the playbook engine of the project pilot (alek-ops design `project_pm_concept.md`, "Pilot"; build plan
U4, U8). Smart holds one only when the pilot is on (`PROJECT_PLAYBOOK_PILOT`, composition), and uses it on project turns.

A turn under the pilot:
1. `begin` records the run and the code events it sees (U8): a worker's result (the run `notify` starts for a final
   external task, `WORKER_RESULT_RUN_ORIGIN`) and the first run after a fold (with a generation reader: read from the stored
   session; else a higher generation than this process last saw for the project). Each event points to its entries (`EVENT_POINTERS`); they ride the TurnEvent header (Smart's
   `_with_turn_event`).
2. `select` (the owner's turn only) runs ONE selector call over the groups, `common/` and the project's type folder,
   on the owner's message, the bot's last reply and the generation's earlier turns (`history_reader`); the chosen entries ride the keyed turn note.
3. `place` puts each pointed entry's text into the request once per generation: a synthetic workspace `view` of its
   path through the same handler a model's `view` reaches, wrapped by `build_tool_turn`. The ledger of placed
   (path, sha256) pairs per (user, project, generation) is written only when the turn succeeds (`commit`); a fold
   starts a new generation, whose ledger is empty, so an entry is placed again when next pointed.
4. `result_guidance` is the engine's hook (U6): a delegated agent's result gets the guidance field with its event's
   pointers, and an unplaced body is placed right after that tool turn.
5. `commit` (success) or `end` (any other end) hands the turn's `PlaybookTrace` to the trace sink.

State lives in process memory (build plan D5): the ledger, the last generation seen and the bot's last reply per project
(the selector's second input, kept on success). It is shared, under one `asyncio.Lock`, by every per-user copy
`with_selector` makes. `pointer_filter` (the harness's) switches a pointer off for a turn: it is neither carried nor
placed, and the trace lists it.
"""
from __future__ import annotations

import asyncio
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Awaitable, Callable, Dict, List, Mapping, Optional, Sequence, Set, Tuple

from ..domain.chain_selection import TURN_START_INPUT, ChainSelection
from ..domain.exceptions import PlaybookError
from ..domain.llm import LLMResponse, Message, ToolCall, build_tool_turn
from ..domain.playbook import (
    EVENT_POINTERS, PLAYBOOK_ROOT, WORKER_RESULT_RUN_ORIGIN, Playbook, PlaybookEvent, PlaybookFile, PlaybookGeneration, PlaybookHistoryTurn, PlaybookPlacement,
    PlaybookTrace, relative_path, render_pointer_block, render_selector_group, selector_choices,
)
from ..domain.moment_cut import Contour
from ..domain.moment_pointer import render_moment_pointers
from ..domain.moment_vocabulary import ContourType
from ..domain.ranking import ConversationTurn
from ..domain.workspace import WORKSPACE_TOOL
from ..utils.logger import logger
from .delegation_engine import DELEGATE_TOOL_NAME, LocalToolHandler, ToolResult

# One group's selector: `select(group_block=, choices=, owner_message=, last_reply=, user_id=, account_id=)` returning the
# chosen entries relative to the root (`PlaybookSelectorAgent.select`).
PlaybookSelector = Callable[..., Awaitable[List[str]]]
# (user_id, slug) -> the current generation's earlier turns, oldest first (composition's reader of the project store).
HistoryReader = Callable[[str, str], Awaitable[Sequence[PlaybookHistoryTurn]]]
# (user_id, slug) -> the project's current generation read once per run (turns and the after-fold mark); None when the
# project is gone (composition's `project_generation_reader`).
GenerationReader = Callable[[str, str], Awaitable[Optional[PlaybookGeneration]]]
TraceSink = Callable[[PlaybookTrace], None]
# (the turn's trace, a pointed path) -> keep it; False switches the pointer off for this turn.
PointerFilter = Callable[[PlaybookTrace, str], bool]
# The chain ranking (`ChainRankingService.rank_turn_start`, called by keyword: user_id, account_id, contours, purposes,
# history, owner_message) and the slice of the moment tree for a project's contours (`moment_index.moment_tree`).
PlaybookRanker = Callable[..., Awaitable[ChainSelection]]
PlaybookSlicer = Callable[[Sequence[Contour]], Playbook]
_COMMON_GROUP = PLAYBOOK_ROOT + "common/"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _call_id() -> str:
    """The id of one synthetic `view` call (a provider's tool-call id alphabet: letters, digits, '_')."""
    return f"toolu_playbook_{secrets.token_hex(8)}"


@dataclass
class _Shared:
    """The process-memory state every per-user copy shares (module docstring)."""
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    placed: Dict[Tuple[str, str, int], Set[Tuple[str, str]]] = field(default_factory=dict)
    seen_generation: Dict[Tuple[str, str], int] = field(default_factory=dict)
    last_reply: Dict[Tuple[str, str], str] = field(default_factory=dict)
    no_description: Set[Tuple[str, str]] = field(default_factory=set)   # projects already logged as undescribed


class PlaybookPilot:
    """Public interface: `with_selector`, `begin`, `select`, `note_pointer_block`, `event_pointer_block`, `place`,
    `result_guidance`, `commit`, `end`; `playbook`."""

    def __init__(self, playbook: Playbook, *, selector: Optional[PlaybookSelector] = None,
                 event_pointers: Mapping[PlaybookEvent, Sequence[str]] = EVENT_POINTERS,
                 trace_sink: Optional[TraceSink] = None, pointer_filter: Optional[PointerFilter] = None,
                 clock: Callable[[], datetime] = _utc_now, call_id: Callable[[], str] = _call_id,
                 history_reader: Optional[HistoryReader] = None, ranker: Optional[PlaybookRanker] = None,
                 slicer: Optional[PlaybookSlicer] = None,
                 generation_reader: Optional[GenerationReader] = None, _shared: Optional[_Shared] = None) -> None:
        missing = sorted(p for paths in event_pointers.values() for p in paths if playbook.get(p) is None)
        if missing:
            raise PlaybookError(f"the event pointers name entries the playbook does not hold: {', '.join(missing)}")
        self._playbook = playbook
        self._selector = selector
        self._event_pointers = {event: tuple(paths) for event, paths in event_pointers.items()}
        self._trace_sink = trace_sink
        self._pointer_filter = pointer_filter
        self._clock = clock
        self._call_id = call_id
        self._history_reader = history_reader
        self._ranker = ranker
        self._slicer = slicer
        self._generation_reader = generation_reader
        self._shared = _shared if _shared is not None else _Shared()

    @property
    def playbook(self) -> Playbook:
        return self._playbook

    @property
    def ranked(self) -> bool:
        """Whether the owner's turn is ranked by the chain ranking service (no selector is then needed)."""
        return self._ranker is not None

    def with_selector(self, selector: Optional[PlaybookSelector]) -> "PlaybookPilot":
        """A copy for one user's agents: that user's selector, and everything else (the tree, the ledger, the lock, the
        sink, the filter, the clock) shared with this one."""
        return PlaybookPilot(self._playbook, selector=selector, event_pointers=self._event_pointers,
                             trace_sink=self._trace_sink, pointer_filter=self._pointer_filter, clock=self._clock,
                             call_id=self._call_id, history_reader=self._history_reader,
                             ranker=self._ranker, slicer=self._slicer,
                             generation_reader=self._generation_reader, _shared=self._shared)

    # -- the turn ------------------------------------------------------------------------------------------------

    async def begin(self, *, user_id: str, slug: str, project_type: str, generation: int, run_origin: str,
                    owner_turn: bool, title: Optional[str] = None,
                    description: Optional[str] = None) -> PlaybookTrace:
        """The turn's trace, with the code events it sees and their pointers (U8); `title` and `description` are the
        project's owner-saved names, which name and describe its contour to the ranker."""
        trace = PlaybookTrace(at=self._clock(), user_id=user_id, slug=slug, project_type=project_type,
                              generation=generation, run_origin=run_origin, owner_turn=owner_turn,
                              title=title, description=description)
        async with self._shared.lock:
            seen = self._shared.seen_generation.get((user_id, slug))
        events: List[PlaybookEvent] = []
        if run_origin == WORKER_RESULT_RUN_ORIGIN:
            events.append(PlaybookEvent.WORKER_RESULT)
        if await self._after_fold(trace, seen):
            events.append(PlaybookEvent.FOLD)
        trace.events.extend(event.value for event in events)
        pointed = [p for event in events for p in self._event_pointers.get(event, ())]
        trace.event_pointers.extend(self._kept(trace, list(dict.fromkeys(pointed))))
        return trace

    async def select(self, trace: PlaybookTrace, owner_message: str, *, account_id: Optional[str]) -> List[str]:
        """The owner's turn: one selector call over all groups; the chosen paths ride the turn note. Nothing is
        chosen without a selector, on another run, or when the selector call failed."""
        if self._ranker is not None:
            return await self._rank(trace, owner_message, account_id=account_id) if trace.owner_turn else []
        if self._selector is None or not trace.owner_turn:
            return []
        async with self._shared.lock:
            last_reply = self._shared.last_reply.get((trace.user_id, trace.slug), "")
        groups = [g for g in dict.fromkeys([_COMMON_GROUP, f"{PLAYBOOK_ROOT}{trace.project_type}/"])
                  if self._playbook.is_folder(g)]
        history = await self._history(trace)
        pointed = await self._select_groups(trace, groups, owner_message, last_reply, account_id, history)
        trace.note_pointers.extend(self._kept(trace, list(dict.fromkeys(pointed))))
        return list(trace.note_pointers)

    def note_pointer_block(self, trace: PlaybookTrace) -> str:
        """The turn note's pointers (the heading and a line per entry; the ranker's chain lines when it chose); empty
        when none."""
        if trace.note_block:
            return trace.note_block
        return render_pointer_block(self._files(trace.note_pointers))

    def event_pointer_block(self, trace: PlaybookTrace) -> str:
        """The TurnEvent header's pointers; empty when none."""
        return render_pointer_block(self._files(trace.event_pointers))

    def served_playbook(self, trace: PlaybookTrace) -> Optional[Playbook]:
        """The project's slice of the moment tree for the workspace this turn (its type's moments); None without a
        slicer, or for a type no contour has."""
        contour = self._contour(trace)
        if self._slicer is None or contour is None:
            return None
        return self._slicer((contour,))

    async def place(self, handler: Optional[LocalToolHandler], user_id: str, slug: str, generation: int,
                    paths: Sequence[str], trace: Optional[PlaybookTrace] = None) -> PlaybookPlacement:
        """The synthetic `view` turn for the pointed entries whose body this generation has not placed yet (by the
        ledger, or earlier in this turn); empty when there is none or no workspace handler. A view the handler fails
        is left out (not placed). The ledger itself is written only by `commit`."""
        files = self._files(paths)
        pending = set(trace.pending) if trace is not None else set()
        async with self._shared.lock:
            ledger = set(self._shared.placed.get((user_id, slug, generation), ()))
        todo: List[PlaybookFile] = []
        for f in files:
            if (f.path, f.sha256) in ledger or (f.path, f.sha256) in pending:
                if trace is not None and f.path not in trace.already_placed:
                    trace.already_placed.append(f.path)
            elif f not in todo:
                todo.append(f)
        if handler is None or not todo:
            return PlaybookPlacement()
        entries = []
        for f in todo:
            call = ToolCall(name=WORKSPACE_TOOL, args={"command": "view", "path": f.path},
                            thought_signature=self._call_id())
            result = await handler(call)
            if result.failed:
                logger.warning("[PlaybookPilot] placement view failed path=%s: %s", f.path, result.result_str[:200])
                continue
            entries.append((f, call, result.result_str))
        if not entries:
            return PlaybookPlacement()
        messages = build_tool_turn(LLMResponse(text="", tool_calls=[call for _, call, _ in entries]),
                                   [(call, text) for _, call, text in entries])
        placed = tuple((f.path, f.sha256) for f, _, _ in entries)
        if trace is not None:
            trace.pending.extend(placed)
            trace.placed.extend(path for path, _ in placed)
        return PlaybookPlacement(messages=tuple(messages), placed=placed)

    async def result_guidance(self, trace: PlaybookTrace, handler: Optional[LocalToolHandler], tool_call: ToolCall,
                              tool_result: ToolResult) -> Tuple[Optional[str], List[Message]]:
        """The engine's hook (U6): a delegated agent's result gets the guidance field (its event's pointers), and the
        bodies not yet placed are placed after the tool turn. Any other tool's result: nothing."""
        if tool_call.name != DELEGATE_TOOL_NAME:
            return None, []
        paths = self._kept(trace, list(self._event_pointers.get(PlaybookEvent.DELEGATED_RESULT, ())))
        if not paths:
            return None, []
        if PlaybookEvent.DELEGATED_RESULT.value not in trace.events:
            trace.events.append(PlaybookEvent.DELEGATED_RESULT.value)
        trace.guidance.append((str((tool_call.args or {}).get("intent") or ""), list(paths)))
        placement = await self.place(handler, trace.user_id, trace.slug, trace.generation, paths, trace)
        return render_pointer_block(self._files(paths)), list(placement.messages)

    async def commit(self, trace: PlaybookTrace, reply_text: str) -> None:
        """The turn succeeded: its placements enter the generation's ledger, the generation is seen, the reply is the
        project's last; then the trace goes to the sink."""
        key = (trace.user_id, trace.slug)
        async with self._shared.lock:
            self._shared.placed.setdefault((trace.user_id, trace.slug, trace.generation), set()).update(trace.pending)
            seen = self._shared.seen_generation.get(key)
            if seen is None or trace.generation > seen:
                self._shared.seen_generation[key] = trace.generation
                for old in [k for k in self._shared.placed
                            if k[:2] == key and k[2] < trace.generation]:   # a folded generation's ledger
                    del self._shared.placed[old]
            if reply_text:
                self._shared.last_reply[key] = reply_text
        trace.committed = True
        self.end(trace)

    def end(self, trace: PlaybookTrace) -> None:
        """Hand the trace to the sink once (a turn that did not commit ends uncommitted)."""
        if trace.ended:
            return
        trace.ended = True
        if self._trace_sink is None:
            return
        try:
            self._trace_sink(trace)
        except Exception as e:   # the harness's sink must never break a turn
            logger.error("[PlaybookPilot] trace sink failed: %s: %s", type(e).__name__, e)

    # -- helpers -------------------------------------------------------------------------------------------------

    def _contour(self, trace: PlaybookTrace) -> Optional[Contour]:
        """The project's contour: named by its title (the slug when it has none), of its type; None for a type outside
        `ContourType`, which no project can hold."""
        try:
            kind = ContourType(trace.project_type)
        except ValueError:
            logger.warning("[PlaybookPilot] project type %r is no contour type; nothing ranked project=%s",
                           trace.project_type, trace.slug)
            return None
        return Contour(path=(trace.title or trace.slug,), type=kind)

    async def _rank(self, trace: PlaybookTrace, owner_message: str, *, account_id: Optional[str]) -> List[str]:
        """ONE ranking call for the project's contour: the chosen chains' moments ride the turn note as chain lines.
        A failure (an exception or an unavailable engine) chooses nothing, recorded under "ranking"."""
        ranker = self._ranker
        contour = self._contour(trace)
        if ranker is None or contour is None:
            return []
        purposes: Dict[Tuple[str, ...], str] = {}
        if trace.description:
            purposes[contour.path] = trace.description
        else:
            async with self._shared.lock:
                first = (trace.user_id, trace.slug) not in self._shared.no_description
                self._shared.no_description.add((trace.user_id, trace.slug))
            if first:
                logger.info("[PlaybookPilot] no description project=%s: ranking on its type alone", trace.slug)
        async with self._shared.lock:
            last_reply = self._shared.last_reply.get((trace.user_id, trace.slug), "")
        history = [ConversationTurn(user=t.owner_text, reply=t.answer) for t in await self._history(trace)]
        if not history and last_reply:
            history = [ConversationTurn("", last_reply)]
        try:
            selection = await ranker(user_id=trace.user_id, account_id=account_id or "", contours=[contour],
                                           purposes=purposes, history=history, owner_message=owner_message)
        except Exception as e:
            logger.warning("[PlaybookPilot] ranking failed; nothing chosen: %s: %s", type(e).__name__, e)
            trace.selector_failures.append("ranking")
            return []
        if selection.unavailable is not None:
            logger.warning("[PlaybookPilot] ranking unavailable; nothing chosen: %s", selection.unavailable)
            trace.selector_failures.append("ranking")
            return []
        paths = self._kept(trace, list(selection.paths))
        kept_chains = [c for c in selection.chains if c.moment.path in paths]
        trace.note_pointers.extend(paths)
        trace.selected[PLAYBOOK_ROOT + "moments/"] = list(paths)
        trace.note_block = render_moment_pointers(kept_chains, TURN_START_INPUT)
        return list(trace.note_pointers)

    async def _select_groups(self, trace: PlaybookTrace, groups: Sequence[str], owner_message: str, last_reply: str,
                             account_id: Optional[str], history: Sequence[PlaybookHistoryTurn] = ()) -> List[str]:
        """ONE selector call for all the groups: their blocks joined, the union of their choices. A failure chooses
        nothing (recorded once, under "all"); an answer outside the union is discarded; `trace.selected` is split per
        group by the chosen paths' folder."""
        by_group = {g: selector_choices(self._playbook, g) for g in groups}
        choices = [c for group_choices in by_group.values() for c in group_choices]
        if self._selector is None or not choices:
            return []
        block = "\n\n".join(render_selector_group(self._playbook, g) for g, c in by_group.items() if c)
        try:
            chosen = await self._selector(group_block=block, choices=choices, owner_message=owner_message,
                                          last_reply=last_reply, history=list(history), user_id=trace.user_id, account_id=account_id)
        except Exception as e:
            logger.warning("[PlaybookPilot] selector failed; nothing chosen: %s: %s", type(e).__name__, e)
            trace.selector_failures.append("all")
            return []
        paths = [PLAYBOOK_ROOT + c for c in dict.fromkeys(chosen) if c in choices]
        for group, group_choices in by_group.items():
            if group_choices:
                trace.selected[group] = [p for p in paths if relative_path(p) in group_choices]
        return paths

    async def _after_fold(self, trace: PlaybookTrace, seen: Optional[int]) -> bool:
        """Whether this is the first run after a fold. With a generation reader: from storage (one read, whose turns
        `_history` reuses); a failed read falls back to the process-memory rule, which is also the rule without a
        reader (a generation above the last this process saw)."""
        if self._generation_reader is not None:
            try:
                read = await self._generation_reader(trace.user_id, trace.slug)
            except Exception as e:
                read = None
                logger.warning("[PlaybookPilot] generation read failed; fold from process memory: %s: %s",
                               type(e).__name__, e)
            else:
                if read is None:
                    logger.warning("[PlaybookPilot] generation read failed; fold from process memory: project gone")
            if read is not None:
                trace.history_turns = list(read.turns)
                return read.after_fold
        return seen is not None and trace.generation > seen

    async def _history(self, trace: PlaybookTrace) -> List[PlaybookHistoryTurn]:
        """The current generation's earlier turns for the selector; empty without a reader or when the read fails.
        The turns `begin` already read from storage are reused."""
        if trace.history_turns is not None:
            return list(trace.history_turns)
        if self._history_reader is None:
            return []
        try:
            return list(await self._history_reader(trace.user_id, trace.slug))
        except Exception as e:
            logger.warning("[PlaybookPilot] history read failed; selecting without it: %s: %s", type(e).__name__, e)
            return []

    def _kept(self, trace: PlaybookTrace, paths: List[str]) -> List[str]:
        if self._pointer_filter is None:
            return paths
        kept = []
        for path in paths:
            if self._pointer_filter(trace, path):
                kept.append(path)
            elif path not in trace.filtered:
                trace.filtered.append(path)
        return kept

    def _files(self, paths: Sequence[str]) -> List[PlaybookFile]:
        return [f for f in (self._playbook.get(p) for p in paths) if f is not None]
