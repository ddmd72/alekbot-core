"""Where a call bound to a project goes at its end, as the voice routes see it (COACHING_PLATFORM_RFC §6.2 row 30).
Pure: stdlib and domain.

The control plane's `/voice/submit-transcript` hands a bound call's reported turns to the handoff, and the call page's
routes ask it to send the page's own call; what "bound" means, where the call is kept and where it is sent are the
type's. Learning's `TutorCallHandoff` is the one implementation.

Public interface:
    CallHandoff
        .call_ended(user_id, account_id, ticket, kind_record, turns, send_requested, pace=None, text_marks=()) -> None
        .page_call_ended(user_id, call_id, ticket) -> None
        .requested(user_id, account_id, call_id) -> CallTextFileOutcome
"""
from typing import Any, Dict, Optional, Protocol, Sequence

from .call_text_file import CallTextFileOutcome
from .voice_call_pace import CallPace
from .voice_text_view import TextMark


class CallHandoff(Protocol):
    """The type's side of a bound call's end."""

    async def call_ended(self, user_id: str, account_id: str, ticket: str, kind_record: Optional[Dict[str, Any]],
                         turns: Any, send_requested: bool, pace: Optional[CallPace] = None,
                         text_marks: Sequence[TextMark] = ()) -> None:
        """The call's end report: keep the bound call that just ended, and send it now when the caller asked to.
        `pace`: how fast the voice spoke and what was asked of it, kept with the call; None: nothing was reported.
        `text_marks`: where the call's text left the caller's screen and came back, kept with the call too.
        Raises on a malformed or oversized report or a store error (the route alerts)."""
        ...

    async def page_call_ended(self, user_id: str, call_id: str, ticket: str) -> None:
        """The page's hang-up: record which call the page's `call_id` is. Never raises."""
        ...

    async def requested(self, user_id: str, account_id: str, call_id: Optional[str]) -> CallTextFileOutcome:
        """The page's button: send the page's own call to its project, once. Never raises."""
        ...
