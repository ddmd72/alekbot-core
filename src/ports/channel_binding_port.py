"""
ChannelBindingPort — store and retrieve channel-to-agent bindings.

Used by ConversationHandler to determine whether a channel has a direct
agent routing override (bypass Router).
"""

from abc import ABC, abstractmethod
from typing import Optional

from src.domain.channel_binding import ChannelBinding


class ChannelBindingPort(ABC):
    """Channel -> agent routing overrides, one binding per channel id.

    Tenancy: keyed by channel id only; no user scoping (`created_by` is recorded, and checked only by `unbind_if` when
    the caller names an owner). Nothing lists or purges bindings: the binding of an archived channel stays until
    `delete`. Backend errors propagate.
    Atomicity: `save`/`delete` are unconditional (last writer wins); `bind_if_absent`/`unbind_if` read and write in one
    transaction, so a binding another writer stored between a caller's read and its write is never overwritten or
    deleted by them.
    Legacy: a stored binding without `kind` is an agent binding.
    """

    @abstractmethod
    async def get(self, channel_id: str) -> Optional[ChannelBinding]:
        """The channel's binding, or None when not bound.

        companion_config: None when absent; within it a missing optional field takes the CompanionConfig default.
        A missing window_threshold or batch_size, an unknown text_mode or session domain, or a missing top-level
        field: no writer produces one; behaviour pending the data audit.
        """

    @abstractmethod
    async def save(self, binding: ChannelBinding) -> None:
        """Create or replace the channel's binding (the whole record).

        Idempotency: a repeat stores the same binding.
        """

    @abstractmethod
    async def delete(self, channel_id: str) -> None:
        """Remove the channel's binding; a missing one is a no-op."""

    @abstractmethod
    async def bind_if_absent(self, binding: ChannelBinding, *, replaceable_kind: Optional[str] = None) -> bool:
        """Write the whole binding (the same fields as `save`) when the channel has no binding, or when the stored
        binding's `kind` equals `replaceable_kind`; True. Any other stored binding: nothing written, False."""

    @abstractmethod
    async def unbind_if(self, channel_id: str, *, kind: str, owner: Optional[str] = None,
                        slug: Optional[str] = None) -> bool:
        """Delete the channel's binding when it exists, its `kind` equals `kind` and, when given, its `created_by`
        equals `owner` and its `project_slug` equals `slug`; True. Absent or not matching: nothing written, False."""
