from typing import Any, Dict, List, Optional, Sequence, Tuple
from abc import ABC, abstractmethod

from src.domain.voice_call_buffer import VoiceCallBuffer
from src.domain.voice_manner import Manner, MannerSlots, MannerTexts, MannerTurn
from src.domain.voice_call_pace import CallPace
from src.domain.voice_pause import WaitingPause
from src.domain.voice_text_view import TextMark


class CallControlPlanePort(ABC):
    """The relay's only edge to the main service (RFC §4.5). Slice 1 shipped
    two operations; Slice 2 adds delegate."""

    @abstractmethod
    async def fetch_session_config(self, ticket: str) -> Dict[str, Any]:
        """Exchange an opaque ticket for the session config the answer
        webhook stashed (persona instructions, resolved identity)."""

    @abstractmethod
    async def submit_transcript(self, call_id: str, user_id: str, account_id: str, buffer: VoiceCallBuffer,
                                resume_handle: Optional[str] = None, resume_provider: Optional[str] = None,
                                provider: Optional[str] = None, call_place: Optional[str] = None,
                                send_to_project: bool = False, pace: Optional[CallPace] = None,
                                pause: Optional[WaitingPause] = None,
                                text_marks: Sequence[TextMark] = ()) -> None:
        """Flush the call-scoped buffer at call end. No retry on failure
        (RFC §4.7 corner-case table: transport failure fails loudly, does
        not re-run).

        user_id/account_id identify which user the call belongs to, needed
        by later Slice 1 work (end-of-call summary delivery, one-call-marker
        release) that consumes the submitted payload on the main-service side.

        `resume_handle` is the provider's conversation id, when the provider has one: the main service keeps it
        for a re-dial within the resume window, unless the call ended by the hang-up button (RFC §6.2).
        `resume_provider` names the provider that issued it; only a later call on the same provider uses it.
        `provider` is the realtime provider of the call, recorded with each turn (absent when no session existed).
        `call_place` is where the call was made from, in words (never coordinates), when a position was shared on it:
        the main service sends it with a kept call note to the owner's memory inbox (decisions/lelik_call_summary_keep.md).
        `send_to_project`: the learner asked Lelik during a tutor call to send it to their Learning project
        (`domain/voice_call_to_project.py`); the main service builds the call's file from `buffer.turns` and sends it.
        `pace`: how fast Lelik spoke and every change asked for (`domain/voice_call_pace.py`); None: the usual pace, and
        nobody asked for another.
        `pause`: how long Lelik waited at the call's end, for a re-dial that continues it; None: as usual.
        `text_marks`: where a tutor call's text left the learner's screen and came back (`domain/voice_text_view.py`).
        """

    @abstractmethod
    async def delegate(self, user_id: str, account_id: str, arguments: Dict[str, Any], call_context: List[Any],
                       ticket: str = "", call_id: str = "", request: str = "") -> str:
        """Run one delegate_to_specialist call from the live session on the main service
        (RFC §4.7) and return the result as text. No retry.

        `ticket` + `call_id` name the delegation so the main side can keep its result and post
        it to chat if the relay stops waiting (`abandon_delegation`); `request` is the short
        label that post is headed with. All three optional: without them nothing is kept."""

    @abstractmethod
    async def abandon_delegation(self, ticket: str, call_id: str) -> None:
        """Tell the main service the relay no longer waits for this delegation (timed out, or
        the call ended): its answer goes to the user's chat instead. Best effort; never raises."""

    @abstractmethod
    async def next_manner(self, ticket: str, user_id: str, account_id: str, turns: Sequence[MannerTurn],
                          current: Manner, slots: MannerSlots) -> Tuple[Manner, MannerTexts]:
        """The manner Lelik takes after `turns` (the whole talk so far, the last turn with the caller's words) and the
        persona texts of it (decisions/lelik_manner.md). Raises on any failure; the manner in force then stays."""
