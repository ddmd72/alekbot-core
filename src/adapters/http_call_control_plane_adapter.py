import asyncio
from typing import Callable, Optional, Sequence, Tuple

import httpx

from src.domain.voice_call_buffer import VoiceCallBuffer
from src.domain.voice_manner import Manner, MannerSlots, MannerTexts, MannerTurn
from src.domain.voice_call_pace import PACE_REPORT_FIELD, CallPace
from src.domain.voice_pause import PAUSE_FIELD, WaitingPause
from src.domain.voice_text_view import TEXT_VIEW_FIELD, TextMark, marks_to_record
from src.ports.call_control_plane_port import CallControlPlanePort
from src.domain.secret_digest import fingerprint
from src.utils.logger import logger

# Router -> Smart -> specialists takes tens of seconds; the relay's own wait_for is the
# authoritative limit (300 s, owner 2026-09-28), this only has to outlast it (httpx defaults to 5 s).
_DELEGATE_TIMEOUT_S = 330.0
# Abandoning is best effort and runs during call teardown: it must never hold the call up.
_ABANDON_TIMEOUT_S = 5.0
# The main side summarizes and flushes before responding.
_SUBMIT_TRANSCRIPT_TIMEOUT_S = 60.0
# Above the main side's own ranking deadline (5 s, composition/lelik_manner_setup.py), so its answer is the one heard.
_MANNER_TIMEOUT_S = 8.0


class HttpCallControlPlaneAdapter(CallControlPlanePort):
    """Relay-side only. Lives in adapters/, not services/, so REQ-ARCH-18's
    httpx ban (services/ only) does not apply here."""

    def __init__(self, main_service_url: str, id_token_provider: Callable[[], str], http_client: Optional[httpx.AsyncClient] = None) -> None:
        self._base_url = main_service_url.rstrip("/")
        self._id_token_provider = id_token_provider
        self._client = http_client or httpx.AsyncClient()

    async def _headers(self) -> dict:
        # fetch_id_token blocks; off the loop so a mid-call request never stalls audio.
        token = await asyncio.to_thread(self._id_token_provider)
        return {"Authorization": f"Bearer {token}"}

    async def fetch_session_config(self, ticket: str) -> dict:
        response = await self._client.post(
            f"{self._base_url}/voice/session-config", json={"ticket": ticket}, headers=await self._headers()
        )
        response.raise_for_status()
        return response.json()

    async def submit_transcript(self, call_id: str, user_id: str, account_id: str, buffer: VoiceCallBuffer,
                                resume_handle: Optional[str] = None, resume_provider: Optional[str] = None,
                                provider: Optional[str] = None, call_place: Optional[str] = None,
                                send_to_project: bool = False, pace: Optional[CallPace] = None,
                                pause: Optional[WaitingPause] = None,
                                text_marks: Sequence[TextMark] = ()) -> None:
        payload = {
            "call_id": call_id,
            "user_id": user_id,
            "account_id": account_id,
            "transcript_text": buffer.transcript_text,
            "usage_by_model": buffer.usage_by_model,
            "turns": [
                {
                    "request_text": t.request_text,
                    "response_text": t.response_text,
                    "started_at": t.started_at.isoformat(),
                    "ended_at": t.ended_at.isoformat(),
                    "finish_reason": t.finish_reason,
                }
                for t in buffer.turns
            ],
        }
        if provider:
            payload["provider"] = provider
        if resume_handle:
            payload["resume_handle"] = resume_handle
            payload["resume_provider"] = resume_provider
        if call_place:
            payload["call_place"] = call_place
        if send_to_project:
            payload["send_to_project"] = True
        if pace is not None:
            payload[PACE_REPORT_FIELD] = pace.to_record()
        if pause is not None:
            payload[PAUSE_FIELD] = pause.value
        if text_marks:
            payload[TEXT_VIEW_FIELD] = marks_to_record(text_marks)
        response = await self._client.post(
            f"{self._base_url}/voice/submit-transcript", json=payload, headers=await self._headers(),
            timeout=_SUBMIT_TRANSCRIPT_TIMEOUT_S,
        )
        response.raise_for_status()

    async def delegate(self, user_id: str, account_id: str, arguments: dict, call_context: list,
                       ticket: str = "", call_id: str = "", request: str = "") -> str:
        response = await self._client.post(
            f"{self._base_url}/voice/delegate",
            json={"user_id": user_id, "account_id": account_id,
                  "arguments": arguments, "call_context": call_context,
                  "ticket": ticket, "call_id": call_id, "request": request},
            headers=await self._headers(),
            timeout=_DELEGATE_TIMEOUT_S,
        )
        response.raise_for_status()
        return response.json()["output"]

    async def abandon_delegation(self, ticket: str, call_id: str) -> None:
        try:
            response = await self._client.post(
                f"{self._base_url}/voice/delegate/abandon", json={"ticket": ticket, "call_id": call_id},
                headers=await self._headers(), timeout=_ABANDON_TIMEOUT_S,
            )
            response.raise_for_status()
        except Exception as exc:
            # Never raises: a lost abandon only means the late answer stays unposted (TTL cleans it).
            logger.warning(f"voice call {fingerprint(ticket)}: abandoning delegation {call_id} failed: {exc}")

    async def next_manner(self, ticket: str, user_id: str, account_id: str, turns: Sequence[MannerTurn],
                          current: Manner, slots: MannerSlots) -> Tuple[Manner, MannerTexts]:
        response = await self._client.post(
            f"{self._base_url}/voice/manner",
            json={"ticket": ticket, "user_id": user_id, "account_id": account_id,
                  "tone": current.tone, "role": current.role, "slots": slots.to_dict(),
                  "turns": [{"caller": turn.caller, "reply": turn.reply,
                             "tone": turn.manner.tone, "role": turn.manner.role} for turn in turns]},
            headers=await self._headers(), timeout=_MANNER_TIMEOUT_S,
        )
        response.raise_for_status()
        answer = response.json()
        return Manner(answer["tone"], answer["role"]), MannerTexts(answer["identity"], answer["voice"])
