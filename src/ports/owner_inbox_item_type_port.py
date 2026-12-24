from abc import ABC, abstractmethod
from typing import Any, Mapping, Sequence, Union

from ..domain.owner_inbox import HandOutcome, InboxRunContext, OwnerInboxItem, PrepareDiscard
from ..domain.owner_inbox_cabinet_view import InboxCard
from ..domain.owner_inbox_policy import InboxTypePolicy


class InboxItemTypePort(ABC):
    """One kind of thing that arrives from outside the chat and waits in the owner inbox for its run (VOICE_NOTES_RFC
    §9.4): a voice note, later others. The inbox owns the item's life (receipt, states, schedules, runs, retries, sweeps,
    purge); a type supplies only what differs: how its payload is made readable and what "hand on" means. One
    implementation per type, registered in composition by its `type_id`.

    `prepare` that raises counts one attempt on its item; after MAX_ATTEMPTS the item is `failed` and the owner can retry
    it. `hand` that raises counts nothing: it is a hand-over that did not start, and the run is retried. `prepare` and
    `on_final` must be idempotent by `item_id`: a redelivered task or the tick's backstop runs them again.
    """

    @property
    @abstractmethod
    def type_id(self) -> str:
        """The type's stable id (`voice_note`): the items' `type_id`, the settings' family member."""

    @property
    @abstractmethod
    def policy(self) -> InboxTypePolicy:
        """The built-in settings (the bottom of the settings hierarchy) and the invariants (§9.2)."""

    @abstractmethod
    async def prepare(self, item: OwnerInboxItem) -> Union[Mapping[str, Any], PrepareDiscard]:
        """Run at once after receipt: the raw payload made readable and kept (voice: decrypted, transcribed, the verbatim
        file written), as the item's new payload; or a discard by the type's own rule (an empty recording), which ends
        the item `discarded`. A type with nothing to prepare returns the payload unchanged."""

    @abstractmethod
    async def hand(self, items: Sequence[OwnerInboxItem], context: InboxRunContext) -> HandOutcome:
        """Hand a run's `pending` items on (voice: one wake-up turn of the bot in the owner's main chat, §10.4): started,
        with a reference per item handed (those become `done`) and a read note per handed item not (fully) read, or not
        started (nothing changes, the run is retried). Called only with one or more items."""

    async def sent_again(self, item: OwnerInboxItem) -> bool:
        """The owner pressed Send on an item of a press-only type that already went. The item stays `done` and is not handed
        on again; a type whose work on it may have failed since starts that anew (a lesson call nobody could read). False
        when that was due and could not be started: the press is then answered as failed."""
        return True

    @abstractmethod
    async def render(self, item: OwnerInboxItem) -> InboxCard:
        """The item's card for the Cabinet: structured fields (title, text lines, files, sender, a voice note's length),
        so the page parses no text; every value is shown escaped."""

    @abstractmethod
    async def on_final(self, item: OwnerInboxItem) -> None:
        """Cleanup once the item is final (`done`, `discarded`, `expired`): voice deletes the ciphertext."""
