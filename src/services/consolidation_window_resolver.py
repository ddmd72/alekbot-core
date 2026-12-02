"""ConsolidationWindowResolver — the sliding window of one session for `FirestoreSessionStore` (its `threshold_resolver`):
`(max_history_length, batch_size)`.

Every session takes the resolved SYSTEM consolidation settings (`consolidation_threshold`, `consolidation_batch_size`; SYSTEM-only
settings over the environment's global values, CONFIG_OVERRIDE_HIERARCHY_RFC §5 S3). They are read through
`ConfigurationService.effective_for_system`, which serves the process's cached SYSTEM level: an owner's edit in the
administration area invalidates that cache, so the next message's window has it, and a message costs no read of its own.
"""
from typing import TYPE_CHECKING, Optional, Tuple

if TYPE_CHECKING:
    from .configuration_service import ConfigurationService

Window = Tuple[int, int]


class ConsolidationWindowResolver:

    def __init__(self, configuration: "ConfigurationService") -> None:
        self._configuration = configuration

    async def resolve(self, session_id: str) -> Optional[Window]:
        effective = await self._configuration.effective_for_system()
        return effective.consolidation_threshold, effective.consolidation_batch_size
