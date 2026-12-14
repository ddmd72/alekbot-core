"""
The companion call's end-of-call consumer: the `summary_consumer` the voice control plane calls once a
companion call has ended (`src/web/voice_control_plane_app.py::submit_transcript`). It was inline in
`main.py`; it lives here so that its decisions are tested.

A call leaves a trace only for what the caller brought into it: a fact about the caller's life, a decision
or plan, or a request left open (decisions/lelik_call_summary_keep.md). Two gates keep a call that brought
none of these out of the history and the memory inbox:

- a call in which the caller said nothing never reaches the summarizer (no model call);
- the summarizer answers keep=false for a call that holds nothing worth keeping, and then nothing is posted
  and no event/note pair is written.

A kept note is written to the session history by `UserNotificationService.record_call_summary` (the pair Alek and
Lelik's next call read); it is not posted to the chat (decisions/chat_carries_conversation_only.md). Its facts reach
memory only through the owner's check: after that write the note, with where the owner called from when the relay
knew it (`call_place`), goes to the owner's memory inbox as one item from the system's call source
(`LELIK_CALL_CLIENT`), an ordinary source with the rules of an outside assistant: triage makes candidates and the
owner answers each one in the Cabinet. In the chat history the note stays a model message, from which the consolidator
takes no facts (its echo rule); the retelling never sits in the owner's own text. A failed
or refused submission is logged and never touches the history write. The calls kept as files (interpreter, tutor) do
not pass through here (`CallTextFileService`).
"""
from typing import Any, Awaitable, Callable, Dict, List, Optional

from src.domain.secret_digest import fingerprint
from src.domain.memory_inbox import LELIK_CALL_CLIENT, SubmissionDraft
from src.domain.voice_call_note import call_event_from_turns, call_note_submission, caller_spoke
from src.domain.voice_ticket_keys import call_kind_key
from src.ports.companion_extractor_port import CompanionExtractorPort
from src.ports.ephemeral_store import EphemeralStore
from src.ports.user_repository import UserRepository
from src.services.memory_inbox_service import MemoryInboxService
from src.services.user_notification_service import UserNotificationService
from src.utils.logger import logger

VoiceSummaryConsumer = Callable[..., Awaitable[None]]


def build_voice_summary_consumer(
    *,
    extractor: CompanionExtractorPort,
    user_repo: UserRepository,
    ephemeral_store: EphemeralStore,
    digest_key: bytes,
    notification_service: UserNotificationService,
    memory_inbox: Optional[MemoryInboxService],
) -> VoiceSummaryConsumer:
    """The consumer for `create_voice_control_plane_blueprint(summary_consumer=...)`. It raises what the
    summarizer raises: the control plane's `except` alerts on it. `memory_inbox` is None without a task queue (no
    inbox); a kept note is then written to the history and its facts are not offered."""

    async def consume(*, call_id: str, user_id: str, account_id: str, transcript_text: str,
                      turns: List[Dict[str, Any]], call_place: Optional[str] = None) -> None:
        call = fingerprint(call_id)
        if not caller_spoke(turns):
            logger.info(f"voice call {call}: the caller said nothing, no summary")
            return
        # The relay's turns are already {"request_text", "response_text", ...} dicts, the shape
        # CompanionExtractorRunner.extract() takes, so they go over unchanged.
        extraction = await extractor.extract(
            companion_type="voice",
            account_id=account_id,
            created_by_user_id=user_id,
            messages=turns,
        )
        if not extraction.get("keep"):
            # The title only: the summary text is the owner's content and never reaches a log.
            logger.info(f"voice call {call}: nothing worth keeping, no note (title: {extraction.get('title', '')!r})")
            return
        profile = await user_repo.get_user(user_id)
        timezone = profile.config.timezone if profile else "UTC"
        try:
            kind_record = await ephemeral_store.get(call_kind_key(digest_key, call_id))
            call_kind = (kind_record or {}).get("call_kind", "phone")
        except Exception:
            # The note is the last stop of the call pipeline: a lookup failure here must not lose it.
            # Fall back to the default header and keep delivering.
            logger.warning(f"voice call {call}: failed to read call kind, defaulting to phone", exc_info=True)
            call_kind = "phone"
        await notification_service.record_call_summary(
            user_id, account_id, extraction["summary"],
            call_event=call_event_from_turns(turns, timezone, call_kind=call_kind),
        )
        await _offer_to_inbox(call, user_id, account_id,
                              lambda: call_note_submission(extraction["summary"], call_place, turns, timezone),
                              call_place is not None)

    async def _offer_to_inbox(call: str, user_id: str, account_id: str, draft: Callable[[], SubmissionDraft],
                              with_place: bool) -> None:
        """After the history write, so nothing here can touch it: every failure is logged and swallowed."""
        if memory_inbox is None:
            logger.info(f"voice call {call}: no memory inbox, the note's facts are not offered")
            return
        try:
            receipt = await memory_inbox.submit(user_id=user_id, account_id=account_id, client=LELIK_CALL_CLIENT,
                                                drafts=[draft()])
        except Exception as exc:
            # The type only: an exception's message can carry the note's text.
            logger.error(f"voice call {call}: [MemoryInbox] call note submit failed: {type(exc).__name__}")
            return
        if receipt.stored:
            logger.info(f"voice call {call}: [MemoryInbox] call note submitted, place={'yes' if with_place else 'no'}")
        else:
            # The inbox's own day caps hold for the call source too: a refusal is reported, never bypassed.
            logger.warning(f"voice call {call}: [MemoryInbox] call note not stored, the day's inbox cap is reached "
                           f"(over_day={receipt.over_day})")

    return consume
