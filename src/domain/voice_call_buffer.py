from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional

# A turn's `finish_reason`: the reply ran to its end, or the caller cut it (its `response_text` then holds only what
# was heard up to the cut, when the call has live text).
FINISH_COMPLETED = "completed"
FINISH_INTERRUPTED = "interrupted"


@dataclass
class VoiceTurnSegment:
    """One request/response pair, segmented on the provider's
    response.created -> response.done boundary (RFC §4.12)."""

    request_text: str
    response_text: str
    started_at: datetime
    ended_at: datetime
    finish_reason: str = FINISH_COMPLETED


def _transcript_lines(segment: VoiceTurnSegment) -> str:
    return f"\nUser: {segment.request_text}\nLelik: {segment.response_text}"


@dataclass
class VoiceCallBuffer:
    """Call-scoped accumulator held by VoiceSessionService, flushed once via
    CallControlPlanePort.submit_transcript at call end (RFC §4.5)."""

    call_id: str
    turns: List[VoiceTurnSegment] = field(default_factory=list)
    usage_by_model: Dict[str, Dict[str, int]] = field(default_factory=dict)
    transcript_text: str = ""

    def add_turn(self, segment: VoiceTurnSegment) -> None:
        self.turns.append(segment)
        self.transcript_text += _transcript_lines(segment)

    def cut_reply(self, segment: VoiceTurnSegment, shown: Optional[str]) -> None:
        """A recorded turn whose reply the caller cut after it was recorded: it now says `interrupted` and, when the
        call has live text (`shown` is not None), holds only what was shown up to the cut; the transcript follows."""
        segment.finish_reason = FINISH_INTERRUPTED
        if shown is None or shown == segment.response_text:
            return
        segment.response_text = shown
        self.transcript_text = "".join(_transcript_lines(turn) for turn in self.turns)

    def recent_exchanges(self, limit: int) -> List[Dict[str, str]]:
        """The last `limit` turns as spoken lines, for a delegation's call_context (RFC §4.7)."""
        exchanges: List[Dict[str, str]] = []
        for turn in self.turns[-limit:]:
            if turn.request_text:
                exchanges.append({"role": "user", "text": turn.request_text})
            if turn.response_text:
                exchanges.append({"role": "lelik", "text": turn.response_text})
        return exchanges

    def add_usage(self, model: str, **token_kwargs: int) -> None:
        bucket = self.usage_by_model.setdefault(model, {})
        for key, value in token_kwargs.items():
            bucket[key] = bucket.get(key, 0) + value
