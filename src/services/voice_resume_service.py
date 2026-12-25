from typing import Optional, Tuple

from src.domain.voice_call_pace import pace_of
from src.domain.voice_pace import VoicePace
from src.domain.voice_pause import WaitingPause, pause_of
from src.domain.voice_resume import RESUME_TTL_S, resume_key
from src.ports.ephemeral_store import EphemeralStore
from src.utils.logger import logger


class VoiceResumeService:
    """The one record that lets a re-dial continue a dropped voice call (VOICE_CALL_CONTROL_CHANNEL_RFC §6.2):
    the provider's conversation handle plus the mode, the provider and, for a call a project fed, the project it belongs to
    (a lesson of one course never goes on inside another's call), and the pace and the waiting pause the
    caller had asked Lelik for, keyed by user, expiring with the store's TTL. No transcript content is ever kept here."""

    def __init__(self, ephemeral_store: EphemeralStore, ttl_s: int = RESUME_TTL_S) -> None:
        self._store = ephemeral_store
        self._ttl_s = ttl_s

    async def keep(self, user_id: str, handle: str, mode: str, provider: str,
                   pace: Optional[VoicePace] = None, pause: Optional[WaitingPause] = None,
                   project: Optional[str] = None) -> None:
        """`pace`, `pause`: how the call ended, when that is not how such a call starts. `project`: the slug of the project
        that fed the call; None: none did."""
        await self._store.set(resume_key(user_id), {"handle": handle, "mode": mode, "provider": provider,
                                                    **({"pace": pace.value} if pace is not None else {}),
                                                    **({"pause": pause.value} if pause is not None else {}),
                                                    **({"project": project} if project is not None else {})},
                              ttl_s=self._ttl_s)

    async def kept_voice(self, user_id: str) -> Tuple[Optional[VoicePace], Optional[WaitingPause]]:
        """The pace and the pause on the record, read before `take` consumes it; they count only when `take` then gives
        the handle."""
        record = await self._store.get(resume_key(user_id)) or {}
        return pace_of(record.get("pace")), pause_of(record.get("pause"))

    async def take(self, user_id: str, mode: str, provider: str, project: Optional[str] = None) -> Optional[str]:
        """The handle for a new call of this mode, provider and project, consumed (one resume per handle); None when
        there is none, it expired, or it belongs to another mode, provider or project (that record is left to its TTL)."""
        record = await self._store.get(resume_key(user_id))
        if record is None:
            return None
        if (record.get("mode"), record.get("provider"), record.get("project")) != (mode, provider, project):
            logger.info(f"voice resume: record kept for another mode, provider or project, call opens fresh (mode={mode})")
            return None
        claimed = await self._store.get_and_delete(resume_key(user_id))
        handle = (claimed or {}).get("handle")
        return handle if isinstance(handle, str) and handle else None
