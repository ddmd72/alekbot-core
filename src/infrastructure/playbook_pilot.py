"""PlaybookPilot — the playbook engine of the project pilot (alek-ops design `project_pm_concept.md`, "Pilot"; build plan
U4, U8). Smart holds one only when the pilot is on (`PROJECT_PLAYBOOK_PILOT`, composition), and uses it on project turns.

A turn under the pilot:
1. `begin` records the run and the code events it sees (U8): a worker's result (the run `notify` starts for a final
   external task, `WORKER_RESULT_RUN_ORIGIN`) and the first run after a fold (with a generation reader: read from the stored
   session; else a higher generation than this process last saw for the project); with the stored session also a new
   project's first owner run and the owner's return after `OWNER_RETURN_GAP_DAYS`, and a run that takes in
   `MANY_ITEMS_MIN` outside items (`run_events.events_for_run` decides from the facts `begin` gathers; the return gap
   is the project type's own where it has one, `run_events.owner_return_gap_days`; a Learning run's return is measured
   by the learner's silent days, which `quiet_reader` counts from their last owner turn or call, and without that
   reader, or when its read fails, no Learning return is known and none fires). Each event points to its entries
   (`EVENT_POINTERS`), or to the project type's own variant of it when the type has one (`event_overrides`,
   `moment_index.event_paths`); they ride the TurnEvent header (Smart's `_with_turn_event`). A Learning
   run's pending code signals come in as `signals` (worked out at the run's start by `read_signals`, never carried by an
   event): they are recorded on the trace, every ranker call of the run reads them (`ChainRankingService`: the
   `CODE SIGNALS` section and one chain per pending kind's card in the ordinary table), and a signal card reaches the
   run only when ranked over the cutoff, carrying its kind's facts under it (`place`, `result_guidance`). The same
   read (`read_run_start`) reads the project's open session; on a Learning owner turn of an open lesson session `begin`
   fires the lesson's event (`run_events`): the open card, unranked, placed in full like the other events. A lapse
   after a pause is the general lapse rule of the tutor's skill, not a card. The read also gives the Learning state's
   inputs, which `read_run_start` completes (the stage's level, the pause on the learner's own turn, the note) and Smart
   renders into the turn's state part; its lines ride the trace to every ranker call (`LEARNING STATE`).
2. `select` (the owner's turn only) runs ONE selector call over the groups, `common/` and the project's type folder,
   on the owner's message, the bot's last reply and the generation's earlier turns (`history_reader`); the chosen entries ride the keyed turn note.
3. `place` renders each pointed entry the run has not placed yet, through the same handler a model's `view` reaches,
   into one text the run's request carries as a keyed part (Smart and the engine add it); nothing is stored, so a
   moment that recurs is placed again in its run.
4. `result_guidance` is the engine's hook (U6): a delegated agent's result gets the guidance field with its event's
   pointers, and an unplaced event body rides a note after that tool turn. Ranked, the cards ranked on a tool result
   ride the field as pointers only (their When line and path); their texts are not placed.
5. `commit` (success) or `end` (any other end) hands the turn's `PlaybookTrace` to the trace sink.

State lives in process memory (build plan D5): the last generation seen and the bot's last reply per project
(the selector's second input, kept on success). It is shared, under one `asyncio.Lock`, by every per-user copy
`with_selector` makes. `pointer_filter` (the harness's) switches a pointer off for a turn: it is neither carried nor
placed, and the trace lists it.
"""
from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta, timezone
from types import MappingProxyType
from typing import Any, Awaitable, Callable, Dict, List, Mapping, Optional, Sequence, Set, Tuple
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ..domain.chain_ranking_texts import ContourState
from ..domain.chain_selection import ChainSelection, chain_identity
from ..domain.exceptions import PlaybookError
from ..domain.learning_run_start import LearningRunStart
from ..domain.code_signal import CodeSignal
from ..domain.learning_signal import card_kind
from ..domain.learning_state_inputs import LearningStateInputs, LearningStateSource
from ..domain.lesson_pause import LessonPause
from ..domain.llm import ToolCall
from ..domain.playbook import (
    EVENT_POINTERS, PLAYBOOK_ROOT, Playbook, PlaybookEvent, PlaybookFile, PlaybookGeneration, PlaybookHistoryTurn, PlaybookPlacement,
    PlaybookTrace, relative_path, render_placed_entries, render_pointer_block, render_selector_group, selector_choices,
)
from ..domain.moment_cut import Contour
from ..domain.moment_cut import Chain
from ..domain.moment_index import event_paths
from ..domain.moment_pointer import (
    IN_RUN_ORDER, RUN_START_ORDER, card_parts, card_when, full_card, hints_block, in_run_what, names_phrase, part_name,
    ranked_short_cards, relevance_labels, run_start_what, short_card,
)
from ..domain.moment_vocabulary import MODE_DIMENSION, ContourType
from ..domain.project_template import ProjectType
from ..domain.ranking import ConversationTurn
from ..domain.result_nature import ResultNature
from ..domain.run_events import (
    DEFAULT_MANY_ITEMS_MIN, DEFAULT_OWNER_RETURN_GAP_DAYS, RunEventFacts, events_for_run, owner_return_gap_days,
)
from ..domain.run_inputs import InputShape, RunInput, outside_item_count
from ..domain.run_start_pieces import run_start_pieces
from ..domain.subproject import Subproject
from ..domain.turn_note import TurnNote
from ..domain.workspace import WORKSPACE_TOOL
from ..utils.logger import logger
from .delegation_engine import DELEGATE_TOOL_NAME, LocalToolHandler, ToolResult
from .playbook_tool_inputs import is_answer, tool_result_piece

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
# The run-start ranking (`ChainRankingService.rank_run_start`, called by keyword: user_id, account_id, contours,
# purposes, history, pieces), the in-run ranking of one tool result (`ChainRankingService.rank_in_run`: the same and
# piece, open_turn, alongside, exclude) and the slice of the moment tree for a project's contours
# (`moment_index.moment_tree`).
PlaybookRanker = Callable[..., Awaitable[ChainSelection]]
ResultRanker = Callable[..., Awaitable[ChainSelection]]
PlaybookSlicer = Callable[[Sequence[Contour]], Playbook]
# (user_id, slug, the learner's day) -> the code signals pending in the project's files (`LearningSignalReader.pending`).
SignalReader = Callable[[str, str, date], Awaitable[Sequence[CodeSignal]]]
# (user_id, slug, the learner's day, the run's start) -> the signals and the open session read at the run's start
# (`LearningSignalReader.run_start`); replaces `SignalReader` when given.
StartReader = Callable[[str, str, date, datetime], Awaitable[LearningRunStart]]
# (user_id, slug) -> what the session record says since the previous owner turn (its start mark, the idle fold's delay
# after it by the scheduler's own rule, the owner's cut since it; composition's `project_lesson_pause_reader`), None
# when the project is gone.
PauseReader = Callable[[str, str], Awaitable[Optional[LessonPause]]]
# (user_id, slug, now) -> a Learning project's silent learner days at the run's start, None when not known
# (`LearningSilenceReader.quiet_days`).
QuietReader = Callable[[str, str, datetime], Awaitable[Optional[int]]]
# (the project's current mode) -> the level that stage corrects up to (`TypePack.stage_corrects`), None for a mode the
# table does not list (composition's `stage_level_reader`).
StageLevel = Callable[[str], Optional[str]]
_COMMON_GROUP = PLAYBOOK_ROOT + "common/"
# The event thresholds: optional knobs, read on each run (`_knob`); unset or not a positive integer: the default.
OWNER_RETURN_GAP_DAYS_ENV = "OWNER_RETURN_GAP_DAYS"
MANY_ITEMS_MIN_ENV = "MANY_ITEMS_MIN"


def _signals_only(reader: SignalReader) -> StartReader:
    """A signal reader read as a start reader that reads no session (`session_read` False)."""
    async def read(user_id: str, slug: str, day: date, now: datetime) -> LearningRunStart:
        return LearningRunStart(signals=tuple(await reader(user_id, slug, day)))
    return read


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _knob(name: str, default: int) -> int:
    """A positive integer knob read at its call site; unset, blank or invalid gives `default` (an invalid value is
    logged)."""
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        value = 0
    if value < 1:
        logger.warning("[PlaybookPilot] %s=%r is not a positive integer; using %d", name, raw, default)
        return default
    return value


@dataclass
class _Shared:
    """The process-memory state every per-user copy shares (module docstring)."""
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    seen_generation: Dict[Tuple[str, str], int] = field(default_factory=dict)
    last_reply: Dict[Tuple[str, str], str] = field(default_factory=dict)
    no_description: Set[Tuple[str, str]] = field(default_factory=set)   # projects already logged as undescribed
    no_mode: Set[Tuple[str, str]] = field(default_factory=set)   # mode-having projects already logged as unmigrated
    bad_child_type: Set[Tuple[str, str]] = field(default_factory=set)   # (slug, child id) already logged: no contour type


def _input_label(piece: RunInput) -> str:
    return f"{piece.shape.value}:{piece.value or '-'}"


class PlaybookPilot:
    """Public interface: `with_selector`, `read_signals`, `begin`, `select`, `note_pointer_block`,
    `event_pointer_block`, `place`, `result_guidance`, `commit`, `end`; `playbook`."""

    def __init__(self, playbook: Playbook, *, selector: Optional[PlaybookSelector] = None,
                 event_pointers: Mapping[PlaybookEvent, Sequence[str]] = EVENT_POINTERS,
                 event_overrides: Mapping[PlaybookEvent, Mapping[ContourType, Sequence[str]]] = MappingProxyType({}),
                 trace_sink: Optional[TraceSink] = None, pointer_filter: Optional[PointerFilter] = None,
                 clock: Callable[[], datetime] = _utc_now,
                 history_reader: Optional[HistoryReader] = None, ranker: Optional[PlaybookRanker] = None,
                 slicer: Optional[PlaybookSlicer] = None, result_ranker: Optional[ResultRanker] = None,
                 result_natures: Optional[Mapping[str, ResultNature]] = None,
                 generation_reader: Optional[GenerationReader] = None,
                 signal_reader: Optional[SignalReader] = None, quiet_reader: Optional[QuietReader] = None,
                 start_reader: Optional[StartReader] = None, pause_reader: Optional[PauseReader] = None,
                 stage_level: Optional[StageLevel] = None, _shared: Optional[_Shared] = None) -> None:
        named = [p for paths in event_pointers.values() for p in paths]
        named += [p for by_type in event_overrides.values() for paths in by_type.values() for p in paths]
        missing = sorted(p for p in named if playbook.get(p) is None)
        if missing:
            raise PlaybookError(f"the event pointers name entries the playbook does not hold: {', '.join(missing)}")
        self._playbook = playbook
        self._selector = selector
        self._event_pointers = {event: tuple(paths) for event, paths in event_pointers.items()}
        self._event_overrides = {event: {kind: tuple(paths) for kind, paths in by_type.items()}
                                 for event, by_type in event_overrides.items()}
        # One run-start read: a signal reader alone (it knows no lesson) is read as a start reader without one.
        self._start_reader = start_reader if start_reader is not None else (
            _signals_only(signal_reader) if signal_reader is not None else None)
        self._pause_reader = pause_reader
        self._stage_level = stage_level
        self._quiet_reader = quiet_reader
        self._trace_sink = trace_sink
        self._pointer_filter = pointer_filter
        self._clock = clock
        self._history_reader = history_reader
        self._ranker = ranker
        self._slicer = slicer
        self._result_ranker = result_ranker
        self._result_natures: Mapping[str, ResultNature] = dict(result_natures or {})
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
        """A copy for one user's agents: that user's selector, and everything else (the tree, the lock, the
        sink, the filter, the clock) shared with this one."""
        return PlaybookPilot(self._playbook, selector=selector, event_pointers=self._event_pointers,
                             event_overrides=self._event_overrides, trace_sink=self._trace_sink, pointer_filter=self._pointer_filter, clock=self._clock,
                             history_reader=self._history_reader,
                             ranker=self._ranker, slicer=self._slicer, result_ranker=self._result_ranker,
                             result_natures=self._result_natures,
                             generation_reader=self._generation_reader,
                             quiet_reader=self._quiet_reader, start_reader=self._start_reader,
                             pause_reader=self._pause_reader, stage_level=self._stage_level, _shared=self._shared)

    # -- the turn ------------------------------------------------------------------------------------------------

    async def read_signals(self, *, user_id: str, slug: str, project_type: str, timezone_name: str
                           ) -> Tuple[CodeSignal, ...]:
        """The code signals of `read_run_start`."""
        return (await self.read_run_start(user_id=user_id, slug=slug, project_type=project_type,
                                          timezone_name=timezone_name)).signals

    async def read_run_start(self, *, user_id: str, slug: str, project_type: str, timezone_name: str,
                             mode: Optional[str] = None, owner_turn: bool = False, note: Optional[TurnNote] = None
                             ) -> LearningRunStart:
        """What a Learning project's files say at the start of its run, whatever started it: the code signals pending,
        the project's open session (7-day close applied) and the Learning state's inputs, read by the start reader (a
        signal reader alone reads no session and no state) for the learner's day (in `timezone_name`; an unknown zone
        reads UTC). The state is completed here with what only the pilot has: the level the project's `mode` corrects
        up to, the project's latest `note`, and, on the learner's own turn (`owner_turn`) with a session open, the
        pause since their previous turn (`pause_reader`; on any other run it is not read, so no lapse is ever shown).
        Nothing for another type or without a reader. A read that fails as a whole (logged) leaves the run without signals
        and a state naming every source unread, never no block."""
        if project_type != ProjectType.LEARNING.value or self._start_reader is None:
            return LearningRunStart()
        try:
            zone = ZoneInfo(timezone_name)
        except (ZoneInfoNotFoundError, ValueError):
            zone = ZoneInfo("UTC")
        now = self._clock()
        day = now.astimezone(zone).date()
        try:
            start = await self._start_reader(user_id, slug, day, now)
        except Exception as e:
            logger.warning("[PlaybookPilot] signal read failed project=%s; the run goes on without signals: %s: %s",
                           slug, type(e).__name__, e)
            return LearningRunStart(state=LearningStateInputs(now=now, today=day, note=note,
                                                              unread=frozenset(LearningStateSource)))
        if start.state is None:
            return start
        pause = await self._pause(user_id, slug) if owner_turn and start.session is not None else LessonPause()
        stage = self._stage_level(mode) if self._stage_level is not None and mode else None
        return replace(start, state=replace(start.state, stage_level=stage, pause=pause, note=note))

    async def _pause(self, user_id: str, slug: str) -> LessonPause:
        """What the session record says since the learner's previous turn; an `unread` pause without the reader, for a
        project that is gone, or when the read fails (logged): the state then says the lapse could not be read."""
        if self._pause_reader is None:
            return LessonPause(unread=True)
        try:
            return await self._pause_reader(user_id, slug) or LessonPause(unread=True)
        except Exception as e:
            logger.warning("[PlaybookPilot] pause read failed project=%s; the state says the lapse is unread: %s: %s",
                           slug, type(e).__name__, e)
            return LessonPause(unread=True)

    async def begin(self, *, user_id: str, slug: str, project_type: str, generation: int, run_origin: str,
                    owner_turn: bool, title: Optional[str] = None,
                    description: Optional[str] = None, mode: Optional[str] = None,
                    context: Optional[Mapping[str, Any]] = None,
                    subprojects: Sequence[Subproject] = (), signals: Sequence[CodeSignal] = (),
                    lesson_open: Optional[bool] = None, learning_state: Sequence[str] = ()) -> PlaybookTrace:
        """The turn's trace, with the code events it sees and their pointers (U8); `title` and `description` are the
        project's owner-saved names, which name and describe its contour to the ranker; `mode` is the mode in force now
        (the record's current one), which the contour carries so `_for_<mode>` moments reach the run; `context` is the
        run's context, whose outside items the many-items event counts. The events are decided by
        `run_events.events_for_run` from the facts gathered here. `subprojects` are the project's open children, fresh from
        the record: each is a contour of its own beside the project's. `signals` are the code signals pending at the run's
        start (`read_signals`): recorded on the trace for every ranker call of the run; none places anything here. A
        Learning run's return is measured by the learner's silent days alone (`_quiet_days`), never by the stored owner
        turn's time. `lesson_open` is whether the project's open session is a lesson (`read_run_start`; None: the session
        was not read): on a Learning owner turn of an open lesson the lesson's event fires. `learning_state` is the state
        block's lines (`read_run_start`, rendered by the caller): every ranker call of the run reads them."""
        trace = PlaybookTrace(at=self._clock(), user_id=user_id, slug=slug, project_type=project_type,
                              generation=generation, run_origin=run_origin, owner_turn=owner_turn,
                              title=title, description=description, mode=mode,
                              subprojects=tuple(subprojects), code_signals=tuple(signals),
                              learning_state=tuple(learning_state))
        trace.signals.extend(dict.fromkeys(signal.kind_name() for signal in signals))
        async with self._shared.lock:
            seen = self._shared.seen_generation.get((user_id, slug))
        read = await self._read_generation(trace)
        learning = project_type == ProjectType.LEARNING.value
        facts = RunEventFacts(
            run_origin=run_origin, owner_turn=owner_turn, generation=generation, now=trace.at,
            after_fold=read.after_fold if read is not None else (seen is not None and generation > seen),
            owner_turn_stored=read.owner_turn_stored if read is not None else None,
            last_owner_turn_at=read.last_owner_turn_at if read is not None and not learning else None,
            outside_items=outside_item_count(owner_turn=owner_turn, context=context or {}),
            quiet_days=await self._quiet_days(user_id, slug, trace.at) if learning and owner_turn else None,
            lesson_open=lesson_open if learning and owner_turn else None)
        gap_days = owner_return_gap_days(project_type,
                                         _knob(OWNER_RETURN_GAP_DAYS_ENV, DEFAULT_OWNER_RETURN_GAP_DAYS))
        events = events_for_run(facts, owner_return_gap=timedelta(days=gap_days),
                                many_items_min=_knob(MANY_ITEMS_MIN_ENV, DEFAULT_MANY_ITEMS_MIN))
        trace.events.extend(event.value for event in events)
        pointed = [p for event in events for p in self._event_entries(event, project_type)]
        trace.event_pointers.extend(self._kept(trace, list(dict.fromkeys(pointed))))
        return trace

    async def _quiet_days(self, user_id: str, slug: str, at: datetime) -> Optional[int]:
        """A Learning learner's silent days at the run's start (`quiet_reader`); None without the reader or when the
        read fails (logged): no return is then known."""
        if self._quiet_reader is None:
            return None
        try:
            return await self._quiet_reader(user_id, slug, at)
        except Exception as e:
            logger.warning("[PlaybookPilot] silence read failed project=%s; no learner return known this run: %s: %s",
                           slug, type(e).__name__, e)
            return None

    async def select(self, trace: PlaybookTrace, owner_message: str, *, account_id: Optional[str]) -> List[str]:
        """The owner's turn: one selector call over all groups; the chosen paths ride the turn note. Nothing is
        chosen without a selector, on another run, or when the selector call failed."""
        if self._ranker is not None:
            if not trace.owner_turn:
                return []
            return await self.rank_run_start(trace, owner_message, {}, account_id=account_id)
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
        """The turn note's pointers (a line per selected entry, then the note and the push); empty when none, and
        always empty when ranked: the ranked cards are placed with their relevance, never pointed at run start
        (owner, 2026-12-07)."""
        if self.ranked:
            return ""
        return render_pointer_block(self._files(trace.note_pointers))

    def event_pointer_block(self, trace: PlaybookTrace) -> str:
        """The TurnEvent header's pointers; empty when none, and always empty when ranked: the event cards ride the
        behaviour hints block with the ranked ones (owner, 2026-12-07)."""
        if self.ranked:
            return ""
        return render_pointer_block(self._files(trace.event_pointers))

    def served_playbook(self, trace: PlaybookTrace) -> Optional[Playbook]:
        """The project's slice of the moment tree for the workspace this turn (its type's moments); None without a
        slicer, or for a type no contour has."""
        contours = self._contours(trace)
        if self._slicer is None or not contours:
            return None
        return self._slicer(tuple(contours))

    async def place(self, handler: Optional[LocalToolHandler], paths: Sequence[str],
                    trace: Optional[PlaybookTrace] = None) -> PlaybookPlacement:
        """The text for the pointed entries this run has not placed yet (by the trace); empty when there is none or no
        workspace handler. A view the handler fails is left out (not placed). A recurring moment is placed again in the
        run it recurs in: nothing is remembered across runs. Ranked, the text is the run-start behaviour hints block
        (owner, 2026-12-07, Markdown): the event cards first, then the ranked ones (`trace.relevance`) with their
        relevance, under the heading for the run's input (`run_start_what`); a ranked code-signal card carries its kind's
        facts under its heading. The selector mode renders `render_placed_entries` as before."""
        entries = await self._take(handler, paths, trace)
        if not entries:
            return PlaybookPlacement()
        placed = tuple((f.path, f.sha256) for f, _ in entries)
        if not self.ranked:
            return PlaybookPlacement(text=render_placed_entries([view for _, view in entries]), placed=placed)
        relevance = trace.relevance if trace is not None else {}
        names = self._part_names(trace) if trace is not None else None
        parts = {f.path: trace.card_parts.get(f.path, []) for f, _ in entries} if trace is not None else {}
        events = [full_card(f.path, f.text) for f, _ in entries if f.path not in relevance]
        ranked = [full_card(f.path, f.text, relevance[f.path],
                            names_phrase([names[p] for p in parts[f.path] if p in names]) if names else None,
                            self._facts(trace, f.path))
                  for f, _ in entries if f.path in relevance]
        what = run_start_what([p.shape for p in trace.run_pieces] if trace is not None else [],
                              trace.run_origin if trace is not None else "")
        several = bool(names) and any(len(parts[f.path]) > 1 for f, _ in entries if f.path in relevance)
        text = hints_block(what, events, ranked, RUN_START_ORDER, for_each=several)
        return PlaybookPlacement(text=text, placed=placed)

    async def _take(self, handler: Optional[LocalToolHandler], paths: Sequence[str],
                    trace: Optional[PlaybookTrace]) -> List[Tuple[PlaybookFile, str]]:
        """The entries of `paths` this run has not placed yet, each with its workspace view, marked placed on the
        trace; one already placed is listed in `already_placed`; a failed view, or no handler, places nothing."""
        done = set(trace.placed) if trace is not None else set()
        todo: List[PlaybookFile] = []
        for f in self._files(paths):
            if f.path in done:
                if trace is not None and f.path not in trace.already_placed:
                    trace.already_placed.append(f.path)
            elif f not in todo:
                todo.append(f)
        if handler is None or not todo:
            return []
        entries: List[Tuple[PlaybookFile, str]] = []
        for f in todo:
            result = await handler(ToolCall(name=WORKSPACE_TOOL, args={"command": "view", "path": f.path}))
            if result.failed:
                logger.warning("[PlaybookPilot] placement view failed path=%s: %s", f.path, result.result_str[:200])
                continue
            entries.append((f, result.result_str))
        if trace is not None:
            trace.placed.extend(f.path for f, _ in entries)
        return entries

    async def result_guidance(self, trace: PlaybookTrace, handler: Optional[LocalToolHandler], tool_call: ToolCall,
                              tool_result: ToolResult, *, account_id: Optional[str] = None
                              ) -> Tuple[Optional[str], List[str]]:
        """The engine's hook (U6): a delegated agent's answer (`is_answer`) gets the guidance field (its event's pointers), and with
        the ranking on every result that is a decision input (`tool_result_piece`) also the chains ranked on it which
        the run has not pointed yet. Ranked (owner, 2026-12-07), the field is one behaviour hints block for the tool and its
        main argument: the event card with its text when this call placed it (else one line), then one line per ranked
        card (its relevance, When line and path; a code-signal card's facts under it), never its text; no note follows
        the tool turn. The selector mode keeps the pointer block
        and the note of the unplaced body. A ranking failure is recorded and never raised: a hook failure must not fail
        the turn."""
        fixed: List[str] = []
        # The specialist-answer event card reads an answer: a failure, a refusal or a started job's acknowledgement
        # (it answers in a later run) is no answer, so it gets none.
        if tool_call.name == DELEGATE_TOOL_NAME and is_answer(tool_result):
            fixed = self._kept(trace, list(self._event_entries(PlaybookEvent.DELEGATED_RESULT, trace.project_type)))
        ranked = await self._rank_result(trace, tool_call, tool_result, account_id)
        if not fixed and not ranked:
            return None, []
        if fixed and PlaybookEvent.DELEGATED_RESULT.value not in trace.events:
            trace.events.append(PlaybookEvent.DELEGATED_RESULT.value)
        paths = list(dict.fromkeys([*fixed, *(chain.moment.path for chain, _ in ranked)]))
        args = tool_call.args or {}
        label = (str(args.get("intent") or "") if tool_call.name == DELEGATE_TOOL_NAME
                 else f"workspace:{args.get('path') or ''}")
        trace.guidance.append((label, list(paths)))
        if not self.ranked:
            async with trace.place_lock:   # the hooks of one batch run at once
                placement = await self.place(handler, fixed, trace)
            return (render_pointer_block(self._files(fixed)),
                    [placement.text] if placement.text else [])
        async with trace.place_lock:   # the hooks of one batch run at once
            taken = {f.path for f, _ in await self._take(handler, fixed, trace)}
        events = [full_card(f.path, f.text) if f.path in taken else short_card(f.path, card_when(f.text))
                  for f in self._files(fixed)]
        if tool_call.name == DELEGATE_TOOL_NAME:
            tool, argument = str(args.get("intent") or DELEGATE_TOOL_NAME), str(args.get("query") or "")
        else:
            tool, argument = tool_call.name, str(args.get("path") or "")
        chains = [c for c, _ in ranked]
        names = self._part_names(trace)
        several = names is not None and any(len(card_parts(c.moment.path, chains, names)) > 1 for c in chains)
        facts = {c.moment.path: self._facts(trace, c.moment.path) for c in chains}
        return hints_block(in_run_what(tool, argument), events, ranked_short_cards(chains, names, facts), IN_RUN_ORDER,
                           for_each=several), []

    async def rank_run_start(self, trace: PlaybookTrace, message_text: str, context: Mapping[str, Any], *,
                             account_id: Optional[str]) -> List[str]:
        """The run's start pieces (`run_start_pieces`, derived from what the run carries), each ranked at once: the
        chosen chains' moments are the run's to place (`note_pointers`), each with its relevance (`trace.relevance`);
        nothing rides the turn note. No piece, no call. A failure (an exception or an
        unavailable engine) is recorded once under "ranking"; the chains that did come back are still used. The run's
        pending code signals go to every call (`signals`); a signal card is placed only when ranked."""
        ranker = self._ranker
        trace.run_pieces = list(run_start_pieces(context, message_text, trace.run_origin, trace.owner_turn))
        pieces = list(trace.run_pieces)
        contours = self._contours(trace)
        if ranker is None or not contours or not pieces:
            return []
        purposes, history = await self._ranking_context(trace, contours)
        trace.inputs_ranked.extend(_input_label(p) for p in pieces)
        try:
            selection = await ranker(user_id=trace.user_id, account_id=account_id or "", contours=contours,
                                     purposes=purposes, history=history, pieces=pieces,
                                     states=self._states(trace), kept_lead=trace.kept_lead,
                                     signals=trace.code_signals, learning_state=trace.learning_state)
        except Exception as e:
            logger.warning("[PlaybookPilot] ranking failed; nothing chosen: %s: %s", type(e).__name__, e)
            trace.selector_failures.append("ranking")
            return []
        if selection.unavailable is not None:
            logger.warning("[PlaybookPilot] ranking unavailable: %s", selection.unavailable)
            trace.selector_failures.append("ranking")
        kept = self._kept_chains(trace, selection)
        paths = list(dict.fromkeys(c.moment.path for c, _ in kept))
        trace.note_pointers.extend(paths)
        trace.selected[PLAYBOOK_ROOT + "moments/"] = list(paths)
        trace.pointed_chains.update(chain_identity(c) for c, _ in kept)
        self._record_parts(trace, [c for c, _ in kept])
        for chain, label in zip([c for c, _ in kept], relevance_labels([c for c, _ in kept])):
            trace.relevance.setdefault(chain.moment.path, label)
        return list(trace.note_pointers)

    async def commit(self, trace: PlaybookTrace, reply_text: str) -> None:
        """The turn succeeded: the generation is seen, the reply is the project's last; then the trace goes to the
        sink."""
        key = (trace.user_id, trace.slug)
        async with self._shared.lock:
            seen = self._shared.seen_generation.get(key)
            if seen is None or trace.generation > seen:
                self._shared.seen_generation[key] = trace.generation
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

    def _contours(self, trace: PlaybookTrace) -> List[Contour]:
        """The run's contours: the project's, named by its title (the slug when it has none), of its type, then one per
        open child in record order, `(parent name, child title)` of the child's type and current mode. Empty for a
        project type outside `ContourType`, which no project can hold; a child of such a type is skipped (logged once
        per process)."""
        try:
            kind = ContourType(trace.project_type)
        except ValueError:
            logger.warning("[PlaybookPilot] project type %r is no contour type; nothing ranked project=%s",
                           trace.project_type, trace.slug)
            return []
        parent = trace.title or trace.slug
        contours = [Contour(path=(parent,), type=kind, mode=trace.mode)]
        for child in trace.subprojects:
            try:
                child_kind = ContourType(child.template)
            except ValueError:
                key = (trace.slug, child.id)
                if key not in self._shared.bad_child_type:
                    self._shared.bad_child_type.add(key)
                    logger.warning("[PlaybookPilot] subproject type %r is no contour type; it is not ranked project=%s "
                                   "subproject=%s", child.template, trace.slug, child.id)
                continue
            contours.append(Contour(path=(parent, child.title), type=child_kind, mode=child.mode))
        return contours

    @staticmethod
    def _facts(trace: Optional[PlaybookTrace], path: str) -> Tuple[str, ...]:
        """The fact lines a ranked card carries: its kind's pending signals when it is a code-signal card, else none."""
        kind = card_kind(path)
        if trace is None or kind is None:
            return ()
        return tuple(signal.line() for signal in trace.code_signals if signal.kind is kind)

    def _part_names(self, trace: PlaybookTrace) -> Optional[Dict[Tuple[str, ...], str]]:
        """The card names of the run's parts (parent first, then the record's order); None without a subproject."""
        if not trace.subprojects:
            return None
        parent = trace.title or trace.slug
        ids = {(parent, c.title): c.id for c in trace.subprojects}
        return {c.path: part_name(c, ids.get(c.path)) for c in self._contours(trace)}

    def _record_parts(self, trace: PlaybookTrace, chains: Sequence[Chain]) -> None:
        """Add each chain's contour to its moment's `card_parts`, kept in name order."""
        order = {c.path: i for i, c in enumerate(self._contours(trace))}
        for chain in chains:
            parts = trace.card_parts.setdefault(chain.moment.path, [])
            if chain.contour.path not in parts:
                parts.append(chain.contour.path)
                parts.sort(key=lambda p: order.get(p, len(order)))

    @staticmethod
    def _states(trace: PlaybookTrace) -> Dict[Tuple[str, ...], ContourState]:
        """The project's state as the last fold wrote it, keyed by its contour path, and each open child's snapshot
        under its own path; empty when there is none."""
        states: Dict[Tuple[str, ...], ContourState] = {}
        parent = trace.title or trace.slug
        if trace.state_text.strip():
            states[(parent,)] = ContourState(trace.state_text, trace.folded_on)
        for child in trace.subprojects:
            text = trace.child_states.get(child.id, "")
            if text.strip():
                states[(parent, child.title)] = ContourState(text, trace.folded_on)
        return states

    async def _ranking_context(self, trace: PlaybookTrace, contours: Sequence[Contour]
                               ) -> Tuple[Dict[Tuple[str, ...], str], List[ConversationTurn]]:
        """The purposes (the project's description, or none: logged once) and the history (the generation's turns, else
        the bot's last reply) every ranking call of the run reads."""
        contour = contours[0]
        purposes: Dict[Tuple[str, ...], str] = {}
        if trace.description:
            purposes[contour.path] = trace.description
        else:
            async with self._shared.lock:
                first = (trace.user_id, trace.slug) not in self._shared.no_description
                self._shared.no_description.add((trace.user_id, trace.slug))
            if first:
                logger.info("[PlaybookPilot] no description project=%s: ranking on its type alone", trace.slug)
        if trace.mode is None and contour.type.value in MODE_DIMENSION.groups:
            async with self._shared.lock:
                first_unmoded = (trace.user_id, trace.slug) not in self._shared.no_mode
                self._shared.no_mode.add((trace.user_id, trace.slug))
            if first_unmoded:
                logger.info("[PlaybookPilot] no mode project=%s: an unmigrated record; only moments open to every %s "
                            "mode reach it", trace.slug, contour.type.value)
        by_path = {(contour.path[0], c.title): c.description for c in trace.subprojects}
        purposes.update({c.path: by_path[c.path] for c in contours[1:] if c.path in by_path})
        async with self._shared.lock:
            last_reply = self._shared.last_reply.get((trace.user_id, trace.slug), "")
        history = [ConversationTurn(user=t.owner_text, reply=t.answer) for t in await self._history(trace)]
        if not history and last_reply:
            history = [ConversationTurn("", last_reply)]
        return purposes, history

    def _kept_chains(self, trace: PlaybookTrace, selection: ChainSelection) -> List[Tuple[Chain, str]]:
        """The selection's chains (with their kind lines) whose moment the pointer filter keeps."""
        paths = set(self._kept(trace, list(selection.paths)))
        return [(c, selection.kind_of(i)) for i, c in enumerate(selection.chains) if c.moment.path in paths]

    async def _rank_result(self, trace: PlaybookTrace, tool_call: ToolCall, tool_result: ToolResult,
                           account_id: Optional[str]) -> List[Tuple[Chain, str]]:
        """The chains ranked on one tool result that is a decision input, the ones the run pointed already left out;
        empty when the result is no input, there is no result ranker, or the ranking failed (recorded)."""
        ranker = self._result_ranker
        contours = self._contours(trace)
        if ranker is None or not contours:
            return []
        piece = tool_result_piece(tool_call, tool_result, self._result_natures)
        if piece is None:
            return []
        owner = next((p for p in trace.run_pieces if p.shape is InputShape.OWNER_TEXT), None)
        alongside = [p for p in trace.run_pieces if p is not owner]
        purposes, history = await self._ranking_context(trace, contours)
        trace.inputs_ranked.append(_input_label(piece))
        try:
            selection = await ranker(user_id=trace.user_id, account_id=account_id or "", contours=contours,
                                     purposes=purposes, history=history, piece=piece,
                                     open_turn=owner.text if owner else "", alongside=alongside,
                                     exclude=frozenset(trace.pointed_chains),
                                     states=self._states(trace), kept_lead=trace.kept_lead,
                                     signals=trace.code_signals, learning_state=trace.learning_state)
        except Exception as e:
            logger.warning("[PlaybookPilot] result ranking failed: %s: %s", type(e).__name__, e)
            trace.selector_failures.append("ranking:result")
            return []
        if selection.unavailable is not None:
            logger.warning("[PlaybookPilot] result ranking unavailable: %s", selection.unavailable)
            trace.selector_failures.append("ranking:result")
        # The run's pointed chains are read after the await, not before it: a sibling hook of the batch may have
        # pointed the same chain meanwhile. No await between the filter and the update.
        kept = [(c, k) for c, k in self._kept_chains(trace, selection) if chain_identity(c) not in trace.pointed_chains]
        trace.pointed_chains.update(chain_identity(c) for c, _ in kept)
        return kept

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

    async def _read_generation(self, trace: PlaybookTrace) -> Optional[PlaybookGeneration]:
        """The run's one read of the stored generation (its turns `_history` reuses, the state the ranker reads, the
        facts the events read); None without a generation reader or when the read fails. Without it the fold is
        decided by the process-memory rule (a generation above the last this process saw), and the events that need
        storage (project opened, owner returns) do not fire."""
        if self._generation_reader is None:
            return None
        try:
            read = await self._generation_reader(trace.user_id, trace.slug)
        except Exception as e:
            logger.warning("[PlaybookPilot] generation read failed; fold from process memory: %s: %s",
                           type(e).__name__, e)
            return None
        if read is None:
            logger.warning("[PlaybookPilot] generation read failed; fold from process memory: project gone")
            return None
        trace.history_turns = list(read.turns)
        trace.kept_lead = read.kept_lead
        trace.child_states = dict(read.child_states)
        if read.state_text.strip() or any(t.strip() for t in read.child_states.values()):
            at = read.folded_at
            trace.state_text = read.state_text if read.state_text.strip() else ""
            if at is not None:
                trace.folded_on = (at.astimezone(timezone.utc) if at.tzinfo is not None else at).date()
        return read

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

    def _event_entries(self, event: PlaybookEvent, project_type: str) -> Tuple[str, ...]:
        """The entries `event` points to in a run of `project_type`: the type's own variant, else the general ones."""
        return event_paths(event, project_type, self._event_pointers, self._event_overrides)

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
