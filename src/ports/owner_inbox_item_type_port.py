from abc import ABC, abstractmethod
from typing import Any, List, Mapping, Optional, Sequence, Union

from ..domain.owner_inbox import InboxRunContext, OwnerInboxItem
from ..domain.owner_inbox_policy import InboxTypePolicy
from ..domain.owner_inbox_proposal import InboxDecision, InboxProposal


class InboxItemTypePort(ABC):
    """One kind of thing that waits in the owner inbox for the owner's decision (VOICE_NOTES_RFC §9.4): a voice note, an
    outside assistant's memory submission, later a bank transaction. The inbox owns the item's life (receipt, states,
    schedules, decisions, sweeps, purge); a type supplies only what differs. One implementation per type, registered in
    composition by its `type_id`.

    A method that raises counts one attempt of its step on every item it was given; after MAX_ATTEMPTS the item is
    `failed` and can be retried by the owner. `prepare`, `execute` and `on_final` must be idempotent by `item_id`: a
    redelivered task or the tick's backstop runs them again.
    """

    @property
    @abstractmethod
    def type_id(self) -> str:
        """The type's stable id (`voice_note`, `memory_submission`): the items' `type_id`, the settings' family member."""

    @property
    @abstractmethod
    def policy(self) -> InboxTypePolicy:
        """The built-in settings (the bottom of the settings hierarchy) and the invariants (§9.2)."""

    @abstractmethod
    async def prepare(self, item: OwnerInboxItem) -> Union[Mapping[str, Any], InboxDecision]:
        """Run at once after receipt: the raw payload made readable (voice: decrypted and transcribed), as the item's new
        payload; or a decision the type takes itself (an empty transcript), which ends the item `discarded`. A type with
        nothing to prepare returns the payload unchanged."""

    @abstractmethod
    async def process(self, items: Sequence[OwnerInboxItem],
                      context: InboxRunContext) -> Mapping[str, Union[InboxProposal, InboxDecision]]:
        """A batch of `pending` items turned into one proposal per item id (a model call, a code rule, a triage pass), or
        a decision the type takes itself where its rules allow (a triage discard). An item left out of the answer counts
        a failed attempt. A corrected item carries the owner's words in `corrections` and its previous proposal."""

    @abstractmethod
    async def render(self, item: OwnerInboxItem) -> List[str]:
        """The item's lines for the digest and the Cabinet, as plain text; the inbox shows them literally."""

    @abstractmethod
    async def execute(self, items: Sequence[OwnerInboxItem], decision: InboxDecision) -> Mapping[str, Optional[str]]:
        """Perform the accepted action of `items`, all decided with `decision`'s option (each item also carries its own
        decision): one item for an `immediate` type, the debounced batch for a `batched` one. The answer maps each item
        id done to a reference to what was made (None: nothing to point at); an item left out counts a failed attempt."""

    @abstractmethod
    async def on_final(self, item: OwnerInboxItem) -> None:
        """Cleanup once the item is final (`done`, `discarded`, `expired`): voice deletes the ciphertext."""
