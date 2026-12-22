"""The kernel's part of hooks 1 and 2 (COACHING_PLATFORM_RFC §5.7), as P11 needs it: the `coaching` tool declared
for a project whose type is a registered coaching type, and its handler bound to the run. The summary, the anchor
lines, the progress section, the cards and the run line join in P12; the inbound contact in P13.

- **Hook 2** (`project_tools`): the tool's declaration for the project's type, from the descriptor alone (built once
  per type at construction), so every run of a generation declares the same tools; nothing for any other project.
- **Hook 1** (`run_start`): for a registered type's project it reads the programme root; a project with no root is
  no programme, and a read that fails leaves the run without its record: in both cases the handler answers every call
  with a `Tool error` and writes nothing. Otherwise it runs `settle` (a failure is logged and the run goes on: a sitting
  left open is closed by the next settle) and binds the handler to a `CoachingRun` built from what the host told it:
  the user, project and type, the user's zone and the run's origin, the client day the run's records are dated by
  (`RECORD_DAY_KEY`, else the client day of the run's start), the turn it serves (`TURN_ID_CONTEXT_KEY`, with this
  run's attempt), and the client's words of the turn when the owner is in the run (a voice note's transcript is
  `spoken`). The host's `serial` binding puts the handler under the run's workspace lock.
- **The attempt** a run serves is counted here: every run start of one turn id counts one more (Smart re-runs a whole
  turn on another provider with the same context, so the same id). The count is in-process, bounded to the latest
  `TURNS_COUNTED` turns and guarded by an asyncio.Lock.

Collaborators come in as callables (REQ-ARCH-22: no service imports another; REQ-ARCH-14: no service imports
infrastructure): the write service's `write`, the sitting service's `settle`, and the tool's declaration and handler
builders.

Public interface:
    KernelRunHooks(registry, store, write, settle, declare, handler, clock)
    .hooks() -> ProjectRunHooks
"""
import asyncio
from collections import OrderedDict
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Dict, Mapping, Optional, Tuple

from ...domain.coaching import coaching_tool_texts as texts
from ...domain.coaching.descriptor import TypeDescriptor
from ...domain.coaching.envelope import TurnRef
from ...domain.coaching.names import Modality
from ...domain.coaching.registry import CoachingRegistry
from ...domain.coaching.run import CoachingRun
from ...domain.coaching.write_call import WriteAnswer
from ...domain.coaching_hooks import ProjectRun, ProjectRunHooks, ProjectView, RunStart, ToolHandler
from ...domain.project_turn_keys import RECORD_DAY_KEY, SPOKEN_TURN_KEY, record_day_of
from ...domain.turn_identity import TURN_ID_CONTEXT_KEY
from ...ports.coaching_store_port import CoachingStorePort
from ...utils.logger import logger

Write = Callable[[CoachingRun, Mapping[str, Any]], Awaitable[WriteAnswer]]
BoundWrite = Callable[[Mapping[str, Any]], Awaitable[WriteAnswer]]
Settle = Callable[[CoachingRun], Awaitable[Any]]
Declare = Callable[[TypeDescriptor], Dict[str, Any]]
MakeHandler = Callable[[BoundWrite], ToolHandler]
TURNS_COUNTED = 256


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _turn_text(context: Mapping[str, Any]) -> str:
    """The client's own words of the turn: the text of the current message's parts."""
    parts = context.get("current_message_parts") or ()
    return "\n".join(t for t in (getattr(p, "text", "") or "" for p in parts) if t.strip())


class KernelRunHooks:
    def __init__(self, registry: CoachingRegistry, store: CoachingStorePort, write: Write, settle: Settle,
                 declare: Declare, handler: MakeHandler, clock: Callable[[], datetime] = _utc_now) -> None:
        self._store = store
        self._write = write
        self._settle = settle
        self._handler = handler
        self._clock = clock
        self._declarations = {d.package: declare(d) for d in registry.descriptors()}
        self._attempts: "OrderedDict[Tuple[str, str, str], int]" = OrderedDict()
        self._lock = asyncio.Lock()

    def hooks(self) -> ProjectRunHooks:
        return ProjectRunHooks(run_start=self.run_start, project_tools=self.project_tools)

    def project_tools(self, project: ProjectView) -> Tuple[Dict[str, Any], ...]:
        declaration = self._declarations.get(project.project_type)
        return (declaration,) if declaration is not None else ()

    async def run_start(self, project: ProjectView, run: ProjectRun) -> RunStart:
        package = project.project_type
        if package not in self._declarations or not run.user_id:
            return RunStart()
        try:
            root = await self._store.read_root(run.user_id, project.slug)
        except Exception as e:
            logger.error("[CoachingHooks] %s:%s root not read: %s: %s", run.user_id[:8], project.slug,
                         type(e).__name__, e)
            return self._refusing(run, texts.RUN_UNREAD)
        if root is None:
            return self._refusing(run, texts.NO_PROGRAMME)
        coaching = await self._run(project, run)
        try:
            await self._settle(coaching)
        except Exception as e:      # the next run's settle closes what is left open
            logger.error("[CoachingHooks] %s:%s settle failed: %s: %s", run.user_id[:8], project.slug,
                         type(e).__name__, e, exc_info=True)

        async def write(args: Mapping[str, Any]) -> WriteAnswer:
            return await self._write(coaching, args)

        return RunStart(handlers={texts.COACHING_TOOL: self._bound(run, self._handler(write))})

    # ------------------------------------------------------------------------- the parts

    def _bound(self, run: ProjectRun, handler: ToolHandler) -> ToolHandler:
        return run.serial(handler) if run.serial is not None else handler

    def _refusing(self, run: ProjectRun, reason: str) -> RunStart:
        async def write(args: Mapping[str, Any]) -> WriteAnswer:
            return WriteAnswer(texts.call_refused(reason), failed=True)

        return RunStart(handlers={texts.COACHING_TOOL: self._bound(run, self._handler(write))})

    async def _attempt(self, user_id: str, slug: str, turn_id: str) -> int:
        key = (user_id, slug, turn_id)
        async with self._lock:
            attempt = self._attempts.get(key, 0) + 1
            self._attempts[key] = attempt
            self._attempts.move_to_end(key)
            while len(self._attempts) > TURNS_COUNTED:
                self._attempts.popitem(last=False)
        return attempt

    async def _run(self, project: ProjectView, run: ProjectRun) -> CoachingRun:
        context = run.context
        turn_id = str(context.get(TURN_ID_CONTEXT_KEY) or "")
        turn: Optional[TurnRef] = None
        if turn_id:
            # The turn's place in the session is unknown before it is stored (seq 0); its id and attempt key it.
            turn = TurnRef(id=turn_id, generation=run.generation, seq=0,
                           attempt=await self._attempt(run.user_id, project.slug, turn_id))
        spoken = bool(context.get(SPOKEN_TURN_KEY))
        return CoachingRun(user_id=run.user_id, slug=project.slug, package=project.project_type, zone=run.zone,
                           now=self._clock(), origin=run.run_origin,
                           modality=Modality.SPOKEN if spoken else Modality.TYPED, turn=turn,
                           turn_text=_turn_text(context) if run.owner_present else "",
                           record_day=record_day_of(context.get(RECORD_DAY_KEY)))
