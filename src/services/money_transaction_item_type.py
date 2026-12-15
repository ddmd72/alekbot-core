"""MoneyTransactionItemType: the `money_transaction` box of the owner inbox (`domain/money_transaction.py`).

Store only, until the skill that sorts these items with the owner exists: `prepare` keeps the payload as it came (an
envelope is already read at the door, `InboxIntakeService`), so the item becomes `pending` at once; the policy is
`store_only`, so no run hands it on (`OwnerInboxService` never calls `hand`); `render` gives the Cabinet its plain lines
(`envelope_lines`). The envelope's attachments live in the media bucket (the payload holds their refs), so `on_final`
deletes them, as the voice note type deletes its sealed blob: every ref is tried, and the first failure is raised after
the others (the inbox service logs it).
"""
from typing import Any, List, Mapping, Optional, Sequence, Union

from ..domain.inbox_envelope import envelope_lines
from ..domain.money_transaction import MONEY_TRANSACTION_POLICY, MONEY_TRANSACTION_TYPE_ID
from ..domain.owner_inbox import HandOutcome, InboxRunContext, OwnerInboxItem, PrepareDiscard
from ..domain.owner_inbox_policy import InboxTypePolicy
from ..ports.media_storage_port import MediaStoragePort
from ..ports.owner_inbox_item_type_port import InboxItemTypePort


class MoneyTransactionItemType(InboxItemTypePort):

    def __init__(self, media: MediaStoragePort) -> None:
        self._media = media

    @property
    def type_id(self) -> str:
        return MONEY_TRANSACTION_TYPE_ID

    @property
    def policy(self) -> InboxTypePolicy:
        return MONEY_TRANSACTION_POLICY

    async def prepare(self, item: OwnerInboxItem) -> Union[Mapping[str, Any], PrepareDiscard]:
        return dict(item.payload)

    async def hand(self, items: Sequence[OwnerInboxItem], context: InboxRunContext) -> HandOutcome:
        """Never called while the policy is `store_only`; were it called, it would hand nothing on (the items stay
        `pending`) and still count as a run that started, so no retry loop follows."""
        return HandOutcome.handed({})

    async def render(self, item: OwnerInboxItem) -> List[str]:
        return envelope_lines(item.payload)

    async def on_final(self, item: OwnerInboxItem) -> None:
        failure: Optional[Exception] = None
        for ref in item.payload.get("attachments") or []:
            path = ref.get("path") if isinstance(ref, Mapping) else None
            if not path:
                continue
            try:
                await self._media.delete(str(path))
            except Exception as exc:
                failure = failure or exc
        if failure is not None:
            raise failure
