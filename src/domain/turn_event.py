"""The event that started a code-started turn, as the orchestrator is told it (SYSTEM_TURN_FINGERPRINT_RFC: code-written
text of the current turn speaks with the turn's key; `docs/05_building_blocks/system_voice/README.md`).

A background run starts with a bare `[System: …]` frame, which history keeps (bare on purpose: the key is never stored,
and the prefix is how the fact review and the consolidator know the line is not the owner's words). When code has more
to say about the event than that frame — what happened, what it means for this turn — it hands it over as a
`TurnEvent` under `TURN_EVENT_KEY` of the run's context: `header` is the code's own text and is wrapped with the
turn's key by the orchestrator (only it holds the key); `lines` are material the header introduces (a reply text,
identifiers a model chose) and stay outside the key, look-alikes neutralised. The part is turn-local: it is added to
the request in memory and never stored. Only background paths set the key (`UserNotificationService.notify`); a chat
turn never does.

`outside`: the lines hold text from outside the system (a call's own words), so an adapter with a per-turn developer
channel keeps the part a user item (`MessagePart.third_party`). Written to the context only when true.

Public interface:
    TURN_EVENT_KEY             the run context's key
    TurnEvent                  header + lines + outside; `to_context()`, `TurnEvent.from_context(context)`
"""
from dataclasses import dataclass
from typing import Any, Dict, Final, Mapping, Optional, Tuple

TURN_EVENT_KEY: Final[str] = "turn_event"


@dataclass(frozen=True)
class TurnEvent:
    """`header`: code-written, keyed by the orchestrator; `lines`: what it introduces, never keyed."""
    header: str
    lines: Tuple[str, ...] = ()
    outside: bool = False

    def to_context(self) -> Dict[str, Any]:
        return {"header": self.header, "lines": list(self.lines), **({"outside": True} if self.outside else {})}

    @classmethod
    def from_context(cls, context: Mapping[str, Any]) -> Optional["TurnEvent"]:
        """The event a run's context carries, or None (absent, or not the shape `to_context` writes)."""
        value = context.get(TURN_EVENT_KEY)
        if not isinstance(value, dict):
            return None
        header, lines = value.get("header"), value.get("lines")
        if not isinstance(header, str) or not header.strip() or not isinstance(lines, list):
            return None
        if not all(isinstance(line, str) for line in lines):
            return None
        return cls(header=header, lines=tuple(lines), outside=value.get("outside") is True)
