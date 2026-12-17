"""EnvelopeBoxItemType: one type for every envelope box of the owner inbox (a box of the intake door, `inbox_envelope.py`,
whose registration names a `SecretaryBox`; the money transaction box is the first). Replaces the money box's own type.

- `prepare`: the payload as it came (an envelope is read at the door, `InboxIntakeService`), so the item becomes
  `pending` at once; at the box's first letter the box's default skill is seeded for the owner, once
  (`OwnerInboxSkillSeed`).
- `hand`: the secretary session (`InboxSecretaryService.session`): each letter read and written into one read-only
  batch, the letters written handed with the batch's name as their reference.
- `render`: the Cabinet's card (`envelope_card`): title, text lines, files, the sender.
- `on_final`: nothing. The originals stay in the media bucket until its 30-day rule, so a batch's refs keep opening;
  the handed item itself is kept `purge_after_final` for its text and its attachments' hashes (the identity window).

The secretary service and the seed are injected (REQ-ARCH-22: no runtime import of another service).
"""
from typing import TYPE_CHECKING, Any, Mapping, Optional, Sequence, Union

from ..domain.inbox_envelope import envelope_card
from ..domain.inbox_secretary import SecretaryBox
from ..domain.owner_inbox import HandOutcome, InboxRunContext, OwnerInboxItem, PrepareDiscard
from ..domain.owner_inbox_cabinet_view import InboxCard
from ..domain.owner_inbox_policy import InboxTypePolicy
from ..ports.owner_inbox_item_type_port import InboxItemTypePort

if TYPE_CHECKING:
    from .inbox_secretary_service import InboxSecretaryService
    from .owner_inbox_skill_seed import OwnerInboxSkillSeed


class EnvelopeBoxItemType(InboxItemTypePort):

    def __init__(self, *, type_id: str, policy: InboxTypePolicy, title: str, box: SecretaryBox,
                 secretary: "InboxSecretaryService", seed: Optional["OwnerInboxSkillSeed"] = None) -> None:
        self._type_id = type_id
        self._policy = policy
        self._title = title
        self._box = box
        self._secretary = secretary
        self._seed = seed            # None: no seed (the box then runs without its default skill)

    @property
    def type_id(self) -> str:
        return self._type_id

    @property
    def policy(self) -> InboxTypePolicy:
        return self._policy

    async def prepare(self, item: OwnerInboxItem) -> Union[Mapping[str, Any], PrepareDiscard]:
        if self._seed is not None:
            await self._seed.once(item, self._box.skill(), log_tag="InboxSecretary")
        return dict(item.payload)

    async def hand(self, items: Sequence[OwnerInboxItem], context: InboxRunContext) -> HandOutcome:
        return await self._secretary.session(items, context, self._box, title=self._title,
                                             keep=self._policy.invariants.purge_after_final)

    async def render(self, item: OwnerInboxItem) -> InboxCard:
        return envelope_card(item.payload)

    async def on_final(self, item: OwnerInboxItem) -> None:
        return None
