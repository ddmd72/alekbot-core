"""A project's inbox (docs/10_rfcs/PROJECT_INBOX_RFC.md §4.3, §4.6): what other places hand to a project without writing
its files, waiting for the owner's next message in the project's own channel.

Waived on purpose (one concept, several small types): `InboxItem` is one handed-over item with its code-set provenance
(`InboxAddressee`, `InboxSource`, `InboxWhose`) and its state (`InboxState`, `InboxDropReason`); `InboxShown` is what
Smart returns about the items one owner turn showed, so the handler can mark them taken once the turn is stored.

Why the shape. Only a project's own channel writes its files, so that the project's conversation and its fold stay the
one account of the work (RFC §2). Anything else that wants to reach a project becomes an item here: nothing runs when it
arrives (no wake-up), and the owner's next turn in the project shows it as a turn-local part after his own words and
records it in that turn's model message (§4.6). Every provenance field is set by code, never by a model: the source from
the sending run's context, `whose` from whether the quoted words were found in the owner's own message (§4.3). The item
already has the shape of a later general bus (an addressee, a source, a body, a state, §4.8).

Lifecycle: `new` (waiting; `purge_after` unset, so the TTL policy never removes a waiting item) → `taken` (shown by a
stored owner turn, or a long turn's late pair: `taken_seq`, `taken_generation`) or `dropped` (withdrawn by the owner, or
the project was closed). Both end states carry `purge_after` = then + `RETAIN_FOR`: the stored turn, and later the
archive, keep what was shown. Never `expires_at` (the repository's TTL trap).

Holding. Two concurrent owner turns of one project must not show one item twice: a turn holds the `new` items it reads
(`held_by` = its turn id, `held_at`), a second live turn skips them, and a hold older than `HOLD_LIVE_FOR` is no longer
live, so a turn that died frees its items (§4.6). The transitions below are pure, so every store applies the same rule.

Public interface:
    TEXT_MAX_CHARS, SHOW_MAX, MAX_OPEN_ITEMS, HOLD_LIVE_FOR, RETAIN_FOR
    PROJECT_INBOX_KEY, OWNER_TEXT_KEY, INBOX_SHOWN_METADATA_KEY
    InboxState, InboxSourceKind, InboxWhose, InboxDropReason, InboxAddressee, InboxSource, InboxItem, InboxShown
    inbox_item_id(sender_turn_id, slug, quoted_owner_words, text) -> str
    item_label(item_id) -> str
    hold_is_live(item, now) -> bool;  holdable(item, turn_id, now) -> bool
    held(item, turn_id, now) / released(item) / taken(item, seq, generation, now) / dropped(item, reason, now)
    in_order(items) -> List[InboxItem]
    items_to_context(items) -> List[dict];  items_from_context(context) -> List[InboxItem]
"""
import hashlib
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from typing import Any, Dict, List, Literal, Mapping, Optional, Sequence, Tuple

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from .project_fold import plain_quote

TEXT_MAX_CHARS = 1_500                  # one item's text: at most 8 items x 1,500 characters reach one turn (§4.7)
SHOW_MAX = 8                            # items shown in one owner turn; the rest wait for the next message
MAX_OPEN_ITEMS = 30                     # sending stops here: the owner has not been to the project since (§4.4)
HOLD_LIVE_FOR = timedelta(minutes=30)   # the stale-turn bound of PROJECT_CHANNELS_RFC §5.2: a turn older is dead
RETAIN_FOR = timedelta(days=30)         # a taken or dropped item is purged this long after it left `new`
_LABEL_LENGTH = 8                       # the characters of an item's id a model and the owner read as its label

# Context key of an owner turn in a workroom: the items the handler held for it, as `items_to_context` writes them.
# Dropped from every specialist message and Cloud Task body (`AgentCoordinator`'s `_specialist_context`).
PROJECT_INBOX_KEY = "project_inbox"
# Context key of the owner's interactive chat turn: his own message (`MessageContext.text`), set by the chat handler.
# The inbox checks a quote of his words against it alone, never against `current_message_parts`, whose code-written
# parts (an attachment label, a geo note) would let a quote of a label pass as his words (§4.3).
OWNER_TEXT_KEY = "owner_text"
# Response metadata key: the `InboxShown` of the items Smart showed in the turn (set by Smart, read by the handler).
INBOX_SHOWN_METADATA_KEY = "project_inbox_shown"


class InboxState(str, Enum):
    NEW = "new"
    TAKEN = "taken"
    DROPPED = "dropped"


class InboxSourceKind(str, Enum):
    """Where an item came from, read by code from the sending run's context (§4.3)."""
    MAIN_CHAT = "main_chat"       # the owner's primary chat
    PROJECT = "project"           # another project's channel (or a background run in it)
    VOICE = "voice"               # a request the owner made on a call, relayed
    BACKGROUND = "background"     # a run `notify` started (a reminder, the daily email review)


class InboxWhose(str, Enum):
    """Whose words the item rests on: the owner's (a quote found in his own message, or a voice relay), or the
    sender's judgement (anything else), which the project puts to the owner before acting on it."""
    OWNER_WORDS = "owner_words"
    SENDER_JUDGEMENT = "sender_judgement"


class InboxDropReason(str, Enum):
    OWNER = "owner"                     # withdrawn from the sending chat on the owner's request
    PROJECT_CLOSED = "project_closed"   # the project was closed: a closed project takes nothing (A5)


class InboxAddressee(BaseModel):
    """Who the item is for; a project today, other kinds with a later bus (§4.8). An item sent to a child lands in its
    parent's inbox, labelled with the child's id (`subproject`; None: the project itself)."""
    model_config = ConfigDict(extra="forbid")
    kind: Literal["project"] = "project"
    ref: str
    subproject: Optional[str] = None


class InboxSource(BaseModel):
    """Where the item was sent from: `ref` is the sending project's slug (kind `project`) or the run's `run_origin`
    (kind `background`), empty otherwise; `turn_id` the sending turn."""
    model_config = ConfigDict(extra="forbid")
    kind: InboxSourceKind
    ref: str = ""
    turn_id: str


class InboxItem(BaseModel):
    """One item of a project's inbox (§4.3). Every field but `text` and `file_ref` is set by code."""
    model_config = ConfigDict(extra="forbid")
    item_id: str
    user_id: str
    account_id: str
    addressee: InboxAddressee
    source: InboxSource
    whose: InboxWhose
    # The owner's own words the item rests on, verbatim; empty for the sender's judgement. Named apart from
    # `project.owner_words` (the stored form of an owner turn's message).
    quoted_owner_words: str = ""
    text: str = Field(min_length=1, max_length=TEXT_MAX_CHARS)
    file_ref: Optional[str] = None     # a workspace, drive or chat-file ref, kept as given; may be gone by delivery (A6)
    created_at: datetime
    state: InboxState = InboxState.NEW
    held_by: Optional[str] = None
    held_at: Optional[datetime] = None
    taken_seq: Optional[int] = None
    taken_generation: Optional[int] = None
    taken_at: Optional[datetime] = None
    dropped_at: Optional[datetime] = None
    drop_reason: Optional[InboxDropReason] = None
    purge_after: Optional[datetime] = None

    @model_validator(mode="after")
    def _consistent(self) -> "InboxItem":
        if not self.text.strip():
            raise ValueError("an inbox item carries text")
        if self.whose is InboxWhose.OWNER_WORDS and not self.quoted_owner_words.strip():
            raise ValueError("an item marked as the owner's words carries the words")
        if self.source.kind is InboxSourceKind.BACKGROUND and self.whose is not InboxWhose.SENDER_JUDGEMENT:
            raise ValueError("a background run's item is always the sender's judgement")
        if (self.state is InboxState.NEW) != (self.purge_after is None):
            raise ValueError("purge_after is set exactly when the item left `new`")
        if self.state is InboxState.TAKEN and (self.taken_seq is None or self.taken_at is None):
            raise ValueError("a taken item names the stored turn that showed it")
        if self.state is InboxState.DROPPED and (self.drop_reason is None or self.dropped_at is None):
            raise ValueError("a dropped item says why and when")
        return self

    @property
    def slug(self) -> str:
        return self.addressee.ref

    @property
    def label(self) -> str:
        return item_label(self.item_id)


@dataclass(frozen=True)
class InboxShown:
    """What one owner turn showed (set by Smart, which cuts the list at `SHOW_MAX`): the item ids, the session
    generation the turn ran in, and the `Inbox note:` text Smart put at the head of the turn's tool activity. The
    handler takes the ids once the turn is stored; a long turn's late pair carries `note` as its model text's head."""
    item_ids: Tuple[str, ...]
    generation: Optional[int]
    note: str


def inbox_item_id(sender_turn_id: str, slug: str, quoted_owner_words: str, text: str) -> str:
    """The item's document id: one item per sending turn, project and content, so a retried send (the engine's, the
    coordinator's, the specialist calling again) stores one item (§4.3 Dedup). The content is the item's text,
    normalised as the fold compares a decision quote, and the checked quote beside it when there is one: two different
    items resting on one quote stay two items, and the same text sent twice in a turn is one."""
    content = plain_quote(text)
    if quoted_owner_words.strip():
        content = f"{plain_quote(quoted_owner_words)}\x1f{content}"
    joined = "\x1f".join((sender_turn_id, slug, content))
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()[:32]


def item_label(item_id: str) -> str:
    """The short label of an item that the project's model and the owner read (its id's first characters)."""
    return item_id[:_LABEL_LENGTH]


def hold_is_live(item: InboxItem, now: datetime) -> bool:
    """True while a turn holds the item and that turn may still be running."""
    return item.held_by is not None and item.held_at is not None and now - item.held_at < HOLD_LIVE_FOR


def holdable(item: InboxItem, turn_id: str, now: datetime) -> bool:
    """A `new` item this turn may show: not held by another live turn (a retry of the same turn keeps its hold)."""
    return item.state is InboxState.NEW and (item.held_by == turn_id or not hold_is_live(item, now))


def held(item: InboxItem, turn_id: str, now: datetime) -> InboxItem:
    return item.model_copy(update={"held_by": turn_id, "held_at": now})


def released(item: InboxItem) -> InboxItem:
    """A held item the turn did not show (past the cap): free for the owner's next message at once."""
    return item.model_copy(update={"held_by": None, "held_at": None})


def taken(item: InboxItem, seq: int, generation: Optional[int], now: datetime) -> InboxItem:
    return item.model_copy(update={"state": InboxState.TAKEN, "taken_seq": seq, "taken_generation": generation,
                                   "taken_at": now, "purge_after": now + RETAIN_FOR})


def dropped(item: InboxItem, reason: InboxDropReason, now: datetime) -> InboxItem:
    return item.model_copy(update={"state": InboxState.DROPPED, "drop_reason": reason, "dropped_at": now,
                                   "held_by": None, "held_at": None, "purge_after": now + RETAIN_FOR})


def in_order(items: Sequence[InboxItem]) -> List[InboxItem]:
    """Oldest first (the id breaks a tie), the order the owner is shown them in."""
    return sorted(items, key=lambda item: (item.created_at, item.item_id))


def items_to_context(items: Sequence[InboxItem]) -> List[Dict[str, Any]]:
    """The held items as a turn's context carries them: plain JSON, so nothing in the context needs a custom encoder."""
    return [item.model_dump(mode="json") for item in items]


def items_from_context(context: Mapping[str, Any]) -> List[InboxItem]:
    """The items a turn's context carries under `PROJECT_INBOX_KEY`, oldest first; a value that is not an item is left
    out (only the handler writes the key)."""
    raw = context.get(PROJECT_INBOX_KEY)
    if not isinstance(raw, list):
        return []
    items: List[InboxItem] = []
    for value in raw:
        if not isinstance(value, dict):
            continue
        try:
            items.append(InboxItem(**value))
        except (TypeError, ValidationError):
            continue
    return in_order(items)


def shown_from_metadata(metadata: Optional[Mapping[str, Any]]) -> Optional[InboxShown]:
    """The `InboxShown` a turn's response metadata carries, or None (no item shown, or not Smart's answer)."""
    value = (metadata or {}).get(INBOX_SHOWN_METADATA_KEY)
    return value if isinstance(value, InboxShown) and value.item_ids else None
