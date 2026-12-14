"""PurgingInboxType: an item type whose final hook also starts the purge clock of the digests that showed the item.

The inbox core calls `on_final` on every path an item takes to a final state (a decision, the execution, the tick's expiry,
a type's own decision), so wrapping the registered types is the one place where an end that no surface decided (an expiry)
still reaches the delivery ledger. Everything else is the wrapped type's, unchanged.
"""
from typing import Any, Awaitable, Callable, List, Mapping, Optional, Sequence, Union

from ..domain.owner_inbox import InboxRunContext, OwnerInboxItem
from ..domain.owner_inbox_policy import InboxTypePolicy
from ..domain.owner_inbox_proposal import InboxDecision, InboxProposal
from ..ports.owner_inbox_item_type_port import InboxItemTypePort


class PurgingInboxType(InboxItemTypePort):
    def __init__(self, inner: InboxItemTypePort, item_final: Callable[[str], Awaitable[None]]) -> None:
        self._inner = inner
        self._item_final = item_final

    @property
    def type_id(self) -> str:
        return self._inner.type_id

    @property
    def policy(self) -> InboxTypePolicy:
        return self._inner.policy

    async def prepare(self, item: OwnerInboxItem) -> Union[Mapping[str, Any], InboxDecision]:
        return await self._inner.prepare(item)

    async def process(self, items: Sequence[OwnerInboxItem],
                      context: InboxRunContext) -> Mapping[str, Union[InboxProposal, InboxDecision]]:
        return await self._inner.process(items, context)

    async def render(self, item: OwnerInboxItem) -> List[str]:
        return await self._inner.render(item)

    async def execute(self, items: Sequence[OwnerInboxItem], decision: InboxDecision) -> Mapping[str, Optional[str]]:
        return await self._inner.execute(items, decision)

    async def on_final(self, item: OwnerInboxItem) -> None:
        try:
            await self._inner.on_final(item)
        finally:
            await self._item_final(item.item_id)
