"""The event that started a code-started turn, as the orchestrator is told it (SYSTEM_TURN_FINGERPRINT_RFC: code-written
text of the current turn speaks with the turn's key; `docs/05_building_blocks/system_voice/README.md`).

A background run starts with a bare `[System: …]` frame, which history keeps (bare on purpose: the key is never stored,
and the prefix is how the fact review and the consolidator know the line is not the owner's words). When code has more
to say about the event than that frame — what happened, what it means for this turn — it hands it over as a
`TurnEvent` under `TURN_EVENT_KEY` of the run's context: `header` is the code's own text and is wrapped with the
turn's key by the orchestrator (only it holds the key); `lines` are material the header introduces (a reply text,
identifiers a model chose) and stay outside the key, look-alikes neutralised. `signals` are the Learning code signals
code itself found (`learning_signal.CodeSignal.line`), kept apart from `lines` on purpose: `lines` may hold text a
model or the learner wrote (a call file, a reply), so a `signal …` look-alike there must never place a card; only
`signals` is read as a code fact (`run_start_pieces`, `PlaybookPilot._signal_pointers`). The orchestrator shows the
model `signals` then `lines`, both outside the key. The part is turn-local: it is added to the request in memory and
never stored. Only background paths set the key (`UserNotificationService.notify`); a chat turn never does.

Public interface:
    TURN_EVENT_KEY             the run context's key
    TurnEvent                  header + lines + signals; `to_context()`, `TurnEvent.from_context(context)`
"""
from dataclasses import dataclass
from typing import Any, Dict, Final, Mapping, Optional, Tuple

TURN_EVENT_KEY: Final[str] = "turn_event"


@dataclass(frozen=True)
class TurnEvent:
    """`header`: code-written, keyed by the orchestrator; `lines`: what it introduces, never keyed; `signals`: the code
    signal lines code found, the only ones read as code facts (module docstring)."""
    header: str
    lines: Tuple[str, ...] = ()
    signals: Tuple[str, ...] = ()

    def to_context(self) -> Dict[str, Any]:
        written: Dict[str, Any] = {"header": self.header, "lines": list(self.lines)}
        if self.signals:
            written["signals"] = list(self.signals)
        return written

    @classmethod
    def from_context(cls, context: Mapping[str, Any]) -> Optional["TurnEvent"]:
        """The event a run's context carries, or None (absent, or not the shape `to_context` writes)."""
        value = context.get(TURN_EVENT_KEY)
        if not isinstance(value, dict):
            return None
        header, lines, signals = value.get("header"), value.get("lines"), value.get("signals", [])
        if not isinstance(header, str) or not header.strip() or not isinstance(lines, list):
            return None
        if not isinstance(signals, list) or not all(isinstance(line, str) for line in [*lines, *signals]):
            return None
        return cls(header=header, lines=tuple(lines), signals=tuple(signals))
