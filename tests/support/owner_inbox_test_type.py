"""A code-only owner inbox item type for the chat surface's tests (VOICE_NOTES_RFC §9.4): options accept/ACCEPT,
defer/DEFER, discard/DISCARD; `process` proposes `keep` with the options (accept, defer); `render` returns the note's text
and an action line. `summary_only` makes it a type whose text never reaches chat; `render_fails` makes its render raise."""
from datetime import time
from typing import Any, List, Mapping, Sequence, Union

from src.domain.owner_inbox import InboxRunContext, OwnerInboxItem
from src.domain.owner_inbox_policy import (
    ChatDetail,
    InboxExecution,
    InboxInvariants,
    InboxOption,
    InboxSchedule,
    InboxSettings,
    InboxTypePolicy,
    OptionEffect,
)
from src.domain.owner_inbox_proposal import InboxDecision, InboxProposal
from src.ports.owner_inbox_item_type_port import InboxItemTypePort

DAILY = InboxSettings(schedule=InboxSchedule.DAILY, run_times=(time(8, 30),))


class CodeType(InboxItemTypePort):
    def __init__(self, type_id: str = "voice_note", summary_only: bool = False, digest_max_items: int = 10) -> None:
        self._type_id = type_id
        self.settings = InboxSettings(schedule=InboxSchedule.DAILY, run_times=(time(8, 30),),
                                      digest_max_items=digest_max_items)
        self._policy = InboxTypePolicy(settings=self.settings, invariants=InboxInvariants(
            chat_detail=ChatDetail.SUMMARY_ONLY if summary_only else ChatDetail.FULL,
            execution=InboxExecution.immediate(),
            options=(InboxOption("accept", OptionEffect.ACCEPT), InboxOption("defer", OptionEffect.DEFER),
                     InboxOption("discard", OptionEffect.DISCARD))))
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

    async def prepare(self, item: OwnerInboxItem) -> Union[Mapping[str, Any], InboxDecision]:
        return dict(item.payload)

    async def process(self, items: Sequence[OwnerInboxItem],
                      context: InboxRunContext) -> Mapping[str, Union[InboxProposal, InboxDecision]]:
        if self.process_fails:
            raise RuntimeError("model unavailable")
        return {i.item_id: InboxProposal(summary="keep", action="keep", action_line=f"Keep: {i.payload.get('text', '')}",
                                         options=("accept", "defer")) for i in items}

    async def render(self, item: OwnerInboxItem) -> List[str]:
        if self.render_fails:
            raise RuntimeError("cannot render")
        return [str(item.payload.get("text", "")), f"Keep this note ({item.revision})"]

    async def execute(self, items: Sequence[OwnerInboxItem], decision: InboxDecision) -> Mapping[str, Any]:
        self.executed.extend(i.item_id for i in items)
        return {i.item_id: f"kept:{i.source_id}" for i in items}

    async def on_final(self, item: OwnerInboxItem) -> None:
        self.finals.append(item.item_id)
