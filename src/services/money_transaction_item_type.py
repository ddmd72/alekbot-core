"""MoneyTransactionItemType: the `money_transaction` box of the owner inbox (`domain/money_transaction.py`).

Store only, until the skill that sorts these records with the owner exists: `prepare` keeps the payload as it came (a
record is already validated at the door, `InboxIntakeService`), so the item becomes `pending` at once; the policy is
`store_only`, so no run hands it on (`OwnerInboxService` never calls `hand`); `render` gives the Cabinet its plain
lines; nothing is held outside the item, so `on_final` has nothing to clean.
"""
from typing import Any, List, Mapping, Sequence, Union

from ..domain.money_transaction import MONEY_TRANSACTION_POLICY, MONEY_TRANSACTION_TYPE_ID, money_record_lines
from ..domain.owner_inbox import HandOutcome, InboxRunContext, OwnerInboxItem, PrepareDiscard
from ..domain.owner_inbox_policy import InboxTypePolicy
from ..ports.owner_inbox_item_type_port import InboxItemTypePort


class MoneyTransactionItemType(InboxItemTypePort):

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
        return money_record_lines(item.payload)

    async def on_final(self, item: OwnerInboxItem) -> None:
        return None
