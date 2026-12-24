"""How Lelik's manner follows a companion call (decisions/lelik_manner.md): after each finished turn a ranker grades every
tone and role of `voice_manner_texts.py` against the talk, and the best pair holds from the next reply on.

The main service decides and writes the texts; the relay only swaps them into the session's instructions. Between them:
- the ticket's config carries `MANNER_FIELD`: the two pieces of this call's own prompt that a manner replaces
  (`persona_slots`), so the default manner is always the caller's prompt word for word;
- after a turn the relay sends the talk, each reply with the manner it was said in, and gets the next manner with its `MannerTexts` back.

Public interface:
    MANNER_FIELD, Manner, DEFAULT_MANNER, MannerTurn, MannerSlots
    persona_slots(instructions) -> Optional[MannerSlots]
    apply_manner(instructions, slots, texts) -> str
    manner_texts(manner, slots) -> MannerTexts
    manner_request(turns, current) -> RankingRequest
    pick_manner(result, current) -> Manner
"""
import re
from dataclasses import dataclass
from typing import Any, Mapping, Optional, Sequence

from .ranking import (
    ContextSection, ConversationTurn, Decision, RankingInput, RankingItem, RankingRequest, RankingResult, RankingTable,
)
from .voice_manner_texts import DEFAULT_ROLE, DEFAULT_TONE, ROLES, TONES, identity_paragraphs, voice_paragraphs

MANNER_FIELD = "manner"
_TONE_TABLE = "tone"
_ROLE_TABLE = "role"
_GRADES = ("wrong for this moment", "possible", "fits", "fits best")

# The two places of the assembled prompt that hold the character. The voice section runs to the next block of the class
# body (`spoken_delivery {`), so a user's own voice tokens are taken whole, whatever they say.
_IDENTITY = re.compile(r"(?ms)^(?P<indent>[ \t]*)identity \{\n(?P<body>.*?)\n(?P=indent)\}")
_VOICE = re.compile(r"(?ms)^(?P<indent>[ \t]*)## Voice & Communication Style\n(?P<body>.*?)(?=\n\s*\n[ \t]*spoken_delivery \{)")


@dataclass(frozen=True)
class Manner:
    tone: str
    role: str

    def __post_init__(self) -> None:
        if self.tone not in TONES or self.role not in ROLES:
            raise ValueError("unknown tone or role")


DEFAULT_MANNER = Manner(DEFAULT_TONE, DEFAULT_ROLE)


@dataclass(frozen=True)
class MannerTurn:
    """One finished turn: the caller's words, Lelik's reply and the manner it was said in."""
    caller: str
    reply: str
    manner: Manner


@dataclass(frozen=True)
class MannerSlots:
    """The exact text of the call's own prompt a manner replaces."""
    identity: str
    voice: str

    def to_dict(self) -> dict[str, str]:
        return {"identity": self.identity, "voice": self.voice}

    @classmethod
    def from_dict(cls, data: Any) -> Optional["MannerSlots"]:
        if not isinstance(data, Mapping):
            return None
        identity, voice = data.get("identity"), data.get("voice")
        if not (isinstance(identity, str) and identity and isinstance(voice, str) and voice):
            return None
        return cls(identity, voice)


@dataclass(frozen=True)
class MannerTexts:
    """What replaces the slots; None = that slot keeps the call's own text."""
    identity: Optional[str]
    voice: Optional[str]


def persona_slots(instructions: str) -> Optional[MannerSlots]:
    """The two slots of an assembled prompt; None when it does not hold each exactly once (the call then keeps one
    manner)."""
    identities, voices = list(_IDENTITY.finditer(instructions)), list(_VOICE.finditer(instructions))
    if len(identities) != 1 or len(voices) != 1:
        return None
    slots = MannerSlots(identities[0].group(0), voices[0].group(0))
    if instructions.count(slots.identity) != 1 or instructions.count(slots.voice) != 1:
        return None
    return slots


def apply_manner(instructions: str, slots: MannerSlots, texts: MannerTexts) -> str:
    """The call's instructions with the slots replaced. Always built from the call's own instructions, never from an
    already changed text, so a manner never leaves a trace in the next one."""
    if texts.identity is not None:
        instructions = instructions.replace(slots.identity, texts.identity, 1)
    if texts.voice is not None:
        instructions = instructions.replace(slots.voice, texts.voice, 1)
    return instructions


def manner_texts(manner: Manner, slots: MannerSlots) -> MannerTexts:
    """The slots' new text in the prompt's own layout (same block name, same indentation)."""
    identity = identity_paragraphs(manner.tone, manner.role)
    voice = voice_paragraphs(manner.tone)
    pad = _indent(slots.identity)
    block = None if identity is None else "\n".join(
        [f"{pad}identity {{", *(f"{pad}    {line}" for line in identity), f"{pad}}}"])
    pad = _indent(slots.voice)
    section = None if voice is None else f"{pad}## Voice & Communication Style\n" + "\n\n".join(
        f"{pad}{line}" for line in voice)
    return MannerTexts(block, section)


def _indent(text: str) -> str:
    return text[:len(text) - len(text.lstrip(" \t"))]


_PURPOSE = (
    "A phone talk between a caller and Lelik, an AI friend. Lelik's tone and role may follow the talk, as a living "
    "person's do: they mostly stay, and move when the talk moves or the caller asks. A role changes when the caller asks "
    "for it. What the caller asked for holds until they let it go. In real trouble (loss, illness, grief) there are no "
    "jokes.\n"
    "The caller's own preference, the way they like Lelik to talk to them in general: {usual_tone}; {usual_role}. The talk "
    "leaves it for a reason, and comes back to it when the reason is gone.\n"
    "In the history below, the brackets before a reply hold the tone and role in which Lelik said it. "
    "In force now: {tone}; {role}.\n"
    "Judge how well each tone and role fits Lelik's next replies."
)


def manner_request(turns: Sequence[MannerTurn], current: Manner) -> RankingRequest:
    """The ranking of every tone and role after `turns` (non-empty, the last one with the caller's words). The last
    reply is left out: the judgement is about how to go on from what the caller said."""
    if not turns or not turns[-1].caller:
        raise ValueError("a manner is judged after words of the caller")
    history = tuple(
        ConversationTurn(turn.caller, f"({turn.manner.tone}; {turn.manner.role}) {turn.reply}") for turn in turns[:-1])
    return RankingRequest(
        context=(ContextSection("PURPOSE", _PURPOSE.format(
            usual_tone=DEFAULT_TONE, usual_role=DEFAULT_ROLE, tone=current.tone, role=current.role)),),
        history=history, open_turn="", input=RankingInput("the caller's words", turns[-1].caller),
        tables=(_table(_TONE_TABLE, "Does this TONE fit Lelik now:", {k: v.fits_when for k, v in TONES.items()}),
                _table(_ROLE_TABLE, "Does this ROLE fit Lelik now:", {k: v.fits_when for k, v in ROLES.items()})))


def _table(key: str, judgement: str, items: Mapping[str, str]) -> RankingTable:
    return RankingTable(key, judgement, Decision.GRADE_EACH, _GRADES,
                        tuple(RankingItem(name, name, fits_when) for name, fits_when in items.items()))


def pick_manner(result: RankingResult, current: Manner) -> Manner:
    """The best-graded tone and role; on an equal grade the one in force stays."""
    def best(table: str, now: str) -> str:
        judged = result.judgements[table]
        return max(judged, key=lambda name: (judged[name].expected, name == now))
    return Manner(best(_TONE_TABLE, current.tone), best(_ROLE_TABLE, current.role))
