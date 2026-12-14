"""The owner inbox's digest: the one message that shows a run's proposed items and what the owner answers it (VOICE_NOTES_RFC
§9.6, §10.6).

Waived on purpose (one concept, several small types): `DigestEntry` / `DigestOption` / `InboxDigest` are the message's
content, `DigestReply` is what a reply to it means, `OutcomeKind` is how a shown entry ends.

The digest is literal: everything in it is plain text the platform adapters show without formatting, so a transcript's
`*`, `_` or `<@U1>` is shown, never formatted or obeyed. It is built by the digest service from strings in the owner's UI
language and carried as `RichContent.data` (`to_data` / `from_data`, plain JSON).

Rules kept here and nowhere else: the numbering (type, `occurred_at`, id), the plain-text layout that fits a platform's
length by cutting only render lines, the reply grammar, the Slack button binding (`owner_inbox:<item id>.<revision>`),
how a shown entry ends (`entry_outcome`) and which options the chat offers (`chat_options`: accept and defer effects only,
retry on a failed item; discarding is a Cabinet action).
"""
from dataclasses import dataclass
from enum import Enum
from typing import AbstractSet, Any, Dict, FrozenSet, List, Mapping, Optional, Sequence, Tuple

from pydantic import BaseModel, ConfigDict

from .interactive_binding import InteractiveBinding
from .interactive_selection import numbers_in_reply
from .chat_text import unwrapped
from .owner_inbox import OwnerInboxItem, OwnerInboxState
from .owner_inbox_policy import RETRY_OPTION, InboxInvariants, OptionEffect
from .ui_messages import UIMessage

OWNER_INBOX_KIND = "owner_inbox"
OWNER_INBOX_PICK_KIND = "owner_inbox_pick"
DIGEST_CONTENT_TYPE = "inbox_digest"
ELLIPSIS = "…"
# What a platform shows of a digest: Telegram's message length (the plain-text layout is fitted to it; pinned equal to the
# channel's `max_message_length` by a test) and Slack's section text length (`MAX_TEXT_CHARS` of its adapter).
PLATFORM_TEXT_LIMITS: Mapping[str, int] = {"telegram": 4096}
SLACK_SECTION_CHARS = 3000

# The type's name in the owner's UI language; an unlisted type shows its id.
TYPE_NAMES: Mapping[str, UIMessage] = {
    "voice_note": UIMessage.OWNER_INBOX_TYPE_VOICE_NOTE,
    "memory_submission": UIMessage.OWNER_INBOX_TYPE_MEMORY_SUBMISSION,
}

# The label of each decision's button, by the option's effect (and the inbox's own `retry`): UI strings in the owner's language.
OPTION_LABEL_MESSAGES: Mapping[str, UIMessage] = {
    OptionEffect.ACCEPT.value: UIMessage.OWNER_INBOX_OPTION_ACCEPT,
    OptionEffect.DEFER.value: UIMessage.OWNER_INBOX_OPTION_DEFER,
    RETRY_OPTION: UIMessage.OWNER_INBOX_OPTION_RETRY,
}


def item_binding(item_id: str, revision: int) -> InteractiveBinding:
    """What a digest button is about: the item and the proposal revision the digest showed."""
    return InteractiveBinding(kind=OWNER_INBOX_KIND, id=f"{item_id}.{revision}")


def parse_item_binding_id(binding_id: str) -> Optional[Tuple[str, int]]:
    """`(item id, revision)` of an `item_binding` id; None for anything else."""
    item_id, dot, revision = binding_id.rpartition(".")
    if not dot or not item_id or not (revision.isascii() and revision.isdigit()):
        return None
    return item_id, int(revision)


class OutcomeKind(str, Enum):
    ACCEPTED = "accepted"
    DEFERRED = "deferred"
    DISCARDED = "discarded"
    EXPIRED = "expired"
    REPLACED = "replaced"
    PROCESSING = "processing"
    GONE = "gone"


OUTCOME_MESSAGES: Mapping[OutcomeKind, UIMessage] = {
    OutcomeKind.ACCEPTED: UIMessage.OWNER_INBOX_OUTCOME_ACCEPTED,
    OutcomeKind.DEFERRED: UIMessage.OWNER_INBOX_OUTCOME_DEFERRED,
    OutcomeKind.DISCARDED: UIMessage.OWNER_INBOX_OUTCOME_DISCARDED,
    OutcomeKind.EXPIRED: UIMessage.OWNER_INBOX_OUTCOME_EXPIRED,
    OutcomeKind.REPLACED: UIMessage.OWNER_INBOX_OUTCOME_REPLACED,
    OutcomeKind.PROCESSING: UIMessage.OWNER_INBOX_OUTCOME_PROCESSING,
    OutcomeKind.GONE: UIMessage.OWNER_INBOX_OUTCOME_GONE,
}   # what an entry shows once it was decided or replaced


def entry_outcome(state: Optional[OwnerInboxState], item_revision: int, shown_revision: int) -> Optional[OutcomeKind]:
    """How a shown entry stands now, None while its options stay: the item is still `proposed` (or `failed`) at the
    revision the digest showed. `state` None is an item that is gone (purged)."""
    if state is None:
        return OutcomeKind.GONE
    if item_revision > shown_revision:
        return OutcomeKind.REPLACED
    if state in (OwnerInboxState.PROPOSED, OwnerInboxState.FAILED):
        return None
    if state in (OwnerInboxState.ACCEPTED, OwnerInboxState.DONE):
        return OutcomeKind.ACCEPTED
    if state is OwnerInboxState.DEFERRED:
        return OutcomeKind.DEFERRED
    if state is OwnerInboxState.DISCARDED:
        return OutcomeKind.DISCARDED
    if state is OwnerInboxState.EXPIRED:
        return OutcomeKind.EXPIRED
    return OutcomeKind.PROCESSING       # pending, received


def chat_options(item: OwnerInboxItem, invariants: InboxInvariants) -> Tuple[str, ...]:
    """The decisions the chat offers on `item`: its proposal's options that accept, then those that defer; a failed item
    offers retry only; an item in any other state offers none. Discarding is never offered in chat (a Cabinet action)."""
    if item.state is OwnerInboxState.FAILED:
        return (RETRY_OPTION,)
    if item.proposal is None or item.state is not OwnerInboxState.PROPOSED:
        return ()
    def effect(name: str) -> Optional[OptionEffect]:
        option = invariants.option(name)
        return option.effect if option is not None else None

    accepting = [name for name in item.proposal.options if effect(name) is OptionEffect.ACCEPT]
    deferring = [name for name in item.proposal.options if effect(name) is OptionEffect.DEFER]
    return tuple(accepting + deferring)


def number_entries(items: Sequence[OwnerInboxItem]) -> List[Tuple[int, OwnerInboxItem]]:
    """The items numbered 1 up in the digest's order: type, then when the thing happened, then id."""
    ordered = sorted(items, key=lambda item: (item.type_id, item.occurred_at, item.item_id))
    return list(enumerate(ordered, start=1))


class DigestOption(BaseModel):
    model_config = ConfigDict(frozen=True)
    name: str
    label: str
    accepts: bool = False       # the option accepts the item (executes its stored payload): never offered on a cut entry


class DigestEntry(BaseModel):
    """One numbered item. A non-empty `outcome` is the line that replaces its options once it was decided or replaced."""
    model_config = ConfigDict(frozen=True)
    number: int
    item_id: str
    revision: int
    type_id: str
    type_name: str
    time_label: str
    lines: Tuple[str, ...] = ()
    options: Tuple[DigestOption, ...] = ()
    outcome: str = ""
    cut: bool = False       # its render lines do not fit the platform in full: it offers no accepting option

    def heading(self) -> str:
        return " · ".join(part for part in (str(self.number), self.type_name, self.time_label) if part)


class InboxDigest(BaseModel):
    model_config = ConfigDict(frozen=True)
    header: str
    entries: Tuple[DigestEntry, ...]
    summary_lines: Tuple[str, ...] = ()
    more_line: str = ""
    reply_hint: str = ""

    def to_data(self) -> Dict[str, Any]:
        return self.model_dump(mode="json")

    @classmethod
    def from_data(cls, data: Mapping[str, Any]) -> "InboxDigest":
        return cls.model_validate(data)

    def plain_text(self, max_length: int) -> str:
        """The digest as text for a platform without controls (and the Slack fallback): the header; per entry
        `N · type · time`, its lines, then the outcome or `— ` and its option labels; the summary lines; the more line; the
        reply hint last. It fits `max_length` by cutting the entries' render lines to one common length (with an
        ellipsis, or dropping them); numbers, options, outcomes, summary, more and hint are never cut."""
        return self._layout(self._fit_cap(max_length))

    def _fit_cap(self, max_length: int) -> Optional[int]:
        """None when the layout fits `max_length` whole, else the largest common length of a render line that fits (0:
        the lines are dropped)."""
        if len(self._layout(None)) <= max_length:
            return None
        low, high = 0, max((len(line) for entry in self.entries for line in entry.lines), default=0)
        while low < high:           # the layout only grows with the cap
            middle = (low + high + 1) // 2
            if len(self._layout(middle)) <= max_length:
                low = middle
            else:
                high = middle - 1
        return low

    def cut_numbers(self, platform: str) -> FrozenSet[int]:
        """The entries whose render lines `platform` shows cut or dropped: on Telegram those the plain-text layout cuts
        to fit a message, on Slack those whose section text exceeds a section. An owner never accepts what he was not shown
        in full (accepting executes the whole stored payload), so such an entry offers only the Cabinet (`with_cut`). Other
        platforms: none."""
        if platform == "telegram":
            cap = self._fit_cap(PLATFORM_TEXT_LIMITS[platform])
            return frozenset(e.number for e in self.entries if cap is not None and any(len(line) > cap for line in e.lines))
        if platform == "slack":
            return frozenset(e.number for e in self.entries
                             if len("\n".join([e.heading(), *e.lines])) > SLACK_SECTION_CHARS)
        return frozenset()

    def with_cut(self, numbers: AbstractSet[int]) -> "InboxDigest":
        """The digest with the entries `numbers` marked cut and stripped of their accepting options."""
        entries = tuple(e.model_copy(update={"cut": True, "options": tuple(o for o in e.options if not o.accepts)})
                        if e.number in numbers or e.cut else e for e in self.entries)
        return self.model_copy(update={"entries": entries})

    def _layout(self, cap: Optional[int]) -> str:
        sections: List[str] = [self.header]
        for entry in self.entries:
            lines = [entry.heading()]
            for line in entry.lines:
                shown = self._cut(line, cap)
                if shown:
                    lines.append(shown)
            lines.append(entry.outcome or "— " + "  ".join(option.label for option in entry.options))
            sections.append("\n".join(lines))
        if self.summary_lines:
            sections.append("\n".join(self.summary_lines))
        if self.more_line:
            sections.append(self.more_line)
        if self.reply_hint:
            sections.append(self.reply_hint)
        return "\n\n".join(sections)

    @staticmethod
    def _cut(line: str, cap: Optional[int]) -> str:
        if cap is None or len(line) <= cap:
            return line
        if cap <= 0:
            return ""
        return line[: cap - 1].rstrip() + ELLIPSIS


class ReplyKind(str, Enum):
    ACCEPT = "accept"
    DEFER = "defer"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class DigestReply:
    """What a reply to a digest means: `numbers` are the entries it names (1-based, first-seen order)."""
    kind: ReplyKind
    numbers: Tuple[int, ...] = ()


_UNKNOWN = DigestReply(ReplyKind.UNKNOWN)


def parse_digest_reply(text: str, *, count: int, cabinet_word: str) -> DigestReply:
    """The meaning of a reply to a digest of `count` entries: numbers alone accept those entries; the `cabinet_word`
    (any case) then numbers defers them; a digest of one entry also takes the cabinet word alone (defer it). Anything else
    is UNKNOWN. On a failed entry a number means retry: the service maps that, the parser knows no states."""
    numbers = numbers_in_reply(text, count)
    if numbers is not None:
        return DigestReply(ReplyKind.ACCEPT, numbers)
    reply = unwrapped(text)
    if reply.endswith("."):
        reply = reply[:-1].rstrip()
    word = cabinet_word.strip().lower()
    lowered = reply.lower()
    if not word or not lowered.startswith(word):
        return _UNKNOWN
    rest = reply[len(word):]
    if not rest.strip():
        return DigestReply(ReplyKind.DEFER, (1,)) if count == 1 else _UNKNOWN
    if rest[0] not in " \t\n,:":
        return _UNKNOWN
    deferred = numbers_in_reply(rest.lstrip(" \t\n,:"), count)
    return DigestReply(ReplyKind.DEFER, deferred) if deferred is not None else _UNKNOWN
