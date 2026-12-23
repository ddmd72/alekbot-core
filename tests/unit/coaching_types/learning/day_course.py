"""The world of the daily message's tests (COACHING_PLATFORM_RFC §5.4): a Learning course (`lesson_world.py`) whose day is
started by code. The real day task plans the day over the course's own records and hands its event to a recording
notifier; the run it starts is then begun through the hooks composition joins, so a test reads the whole of what such a
run is given: the summary, the cards code counted, the event. Every value is a marker."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Tuple

from src.composition.coaching_setup import ServicesDeps, learning_services
from src.domain.agent import AgentStatus
from src.domain.coaching.registry import CoachingRegistry
from src.domain.code_signal import CodeSignal
from src.domain.coaching_hooks import COACHING_DAY_RUN_ORIGIN
from src.domain.notify_result import NotifyResult
from src.domain.turn_event import TURN_EVENT_KEY, TurnEvent
from src.services.coaching.day_task import DayTask
from src.services.coaching.engine_reader import EngineReader
from tests.support.coaching_store_kit import SLUG, USER
from tests.support.learning_kit import words_file
from tests.unit.coaching.write_world import DAY, ZONE, item
from tests.unit.coaching_types.learning.lesson_world import EVENING, LessonWorld, Turn
from tests.unit.coaching_types.learning.test_learning_records import REGISTRY

WORDS_PATH = f"projects/{SLUG}/words.md"


@dataclass(frozen=True)
class DayRun:
    """What the day's run is given; `event` None: code started none that day."""

    answer: Dict[str, Any]
    event: Optional[TurnEvent] = None
    turn: Optional[Turn] = None

    @property
    def lines(self) -> Tuple[str, ...]:
        return self.event.lines if self.event is not None else ()

    @property
    def note(self) -> str:
        return self.turn.note if self.turn is not None else ""

    @property
    def cards(self) -> Tuple[CodeSignal, ...]:
        return tuple(self.turn.start.cards) if self.turn is not None else ()

    @property
    def whole(self) -> str:
        return "\n".join([self.note, "", self.event.header if self.event is not None else "", *self.lines])


class DayCourse(LessonWorld):
    def __init__(self, kit_db: Any, registry: CoachingRegistry = REGISTRY) -> None:
        super().__init__(kit_db)
        self.events: List[TurnEvent] = []
        services = learning_services(ServicesDeps(self.host.projects, self.host.store, self.host.guard))
        user = SimpleNamespace(is_active=True, account_id="acct-toy", config=SimpleNamespace(timezone=ZONE))

        async def get_user(user_id: str) -> Any:
            return user

        async def notify(**kwargs: Any) -> NotifyResult:
            self.events.append(kwargs["turn_event"])
            return NotifyResult(delivered=True, agent_status=AgentStatus.SUCCESS, sent=True, turn_started=True)

        async def ensure(user_id: str) -> None:
            return None

        self.day_task = DayTask(SimpleNamespace(get_user=get_user), self.host.projects, self.store, registry,
                                EngineReader(self.store, registry, {"learning": services}), self.kernel.settle, None,
                                notify, ensure, clock=self.clock)

    async def begin(self, *args: Any, **kwargs: Any) -> "DayCourse":
        await super().begin(*args, **kwargs)
        await self.host.projects.set_bound_channel(USER, SLUG, "C0TOY01")
        return self

    def keep_words(self, *lines: str) -> None:
        """The words file as these lines (`learning_kit.word`)."""
        self.host.store.seed(USER, WORDS_PATH, words_file(*lines))

    async def agree(self, *days: str) -> None:
        await self.wrote((await self.turn()).coaching(
            "start", item("set", attribute="availability", key="sittings", fields={"value": list(days)})))

    async def day(self, on: date) -> DayRun:
        """`on`'s daily message: the claim, the day task, and the start of the run it asks for."""
        self.clock.now = EVENING - timedelta(hours=9) + timedelta(days=(on - DAY).days)        # 09:00 in Berlin
        assert await self.store.claim_day(USER, SLUG, on, self.clock(), task="toy")
        before = len(self.events)
        answer, status = await self.day_task({"user_id": USER, "account_id": "acct-toy", "slug": SLUG,
                                              "day": on.isoformat()}, {})
        assert status == 200, answer
        if len(self.events) == before:
            return DayRun(answer)
        event = self.events[-1]
        turn = await self.turn(text="", learner=False, origin=COACHING_DAY_RUN_ORIGIN,
                               context={TURN_EVENT_KEY: event.to_context()})
        return DayRun(answer, event, turn)

