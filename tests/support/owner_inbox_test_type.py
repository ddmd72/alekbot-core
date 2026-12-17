"""A code-only owner inbox item type for the chat surface's tests (VOICE_NOTES_RFC §9.4): `hand` hands every item on
(`process_fails` makes it raise); `render` returns a card whose title and one text line are the note's text;
`render_fails` makes its render raise."""
from datetime import time
from typing import Any, List, Mapping, Sequence, Union

from src.domain.owner_inbox import HandOutcome, InboxRunContext, OwnerInboxItem, PrepareDiscard
from src.domain.owner_inbox_cabinet_view import InboxCard
from src.domain.owner_inbox_policy import (
    InboxInvariants,
    InboxSchedule,
    InboxSettings,
    InboxTypePolicy,
    Provenance,
)
from src.ports.owner_inbox_item_type_port import InboxItemTypePort

DAILY = InboxSettings(schedule=InboxSchedule.DAILY, run_times=(time(8, 30),))


class CodeType(InboxItemTypePort):
    def __init__(self, type_id: str = "voice_note") -> None:
        self._type_id = type_id
        self.settings = InboxSettings(schedule=InboxSchedule.DAILY, run_times=(time(8, 30),))
        self._policy = InboxTypePolicy(settings=self.settings,
                                       invariants=InboxInvariants(provenance=Provenance.OWNER_DEVICE, wakes_bot=True))
        self.render_fails = False
        self.process_fails = False
        self.finals: List[str] = []
        self.executed: List[str] = []

    @property
    def type_id(self) -> str:
        return self._type_id

    @property
    def policy(self) -> InboxTypePolicy:
        return self._policy

    async def prepare(self, item: OwnerInboxItem) -> Union[Mapping[str, Any], PrepareDiscard]:
        return dict(item.payload)

    async def hand(self, items: Sequence[OwnerInboxItem], context: InboxRunContext) -> HandOutcome:
        if self.process_fails:
            raise RuntimeError("model unavailable")
        self.executed.extend(i.item_id for i in items)
        return HandOutcome.handed({i.item_id: f"kept:{i.source_id}" for i in items})

    async def render(self, item: OwnerInboxItem) -> InboxCard:
        if self.render_fails:
            raise RuntimeError("cannot render")
        text = str(item.payload.get("text", ""))
        return InboxCard(title=text, text=(text,))

    async def on_final(self, item: OwnerInboxItem) -> None:
        self.finals.append(item.item_id)
