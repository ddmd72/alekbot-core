"""Sending to a project's inbox: who sends and whose words an item rests on (docs/10_rfcs/PROJECT_INBOX_RFC.md §4.3, §4.4).

Every provenance field of an item is set by code from the sending run's context, never by a model: the send tool has
no field naming the source or whose words it carries. This module reads them, purely:

- `inbox_sender(place_kind, context, user_id, fallback_turn_id)`: where the item comes from. The place kind is the one
  the projects specialist resolved in code (its gate decides a voice call and a background run before anything else):
  the owner's primary chat (`main_chat`), another project's channel (`project`, its slug), a voice call (`voice`), or a
  run `notify` started (`background`, its `run_origin`; a background run in a project's workroom, or a project's own
  reminder, is `project` with that slug). `room` is the project whose run this is (the slug of `history_session_id`
  when it is a project session of this user, else `project_run_slug`): it may not send to itself.
- `provenance(sender, quoted)`: `owner_words` only when the quote Smart passed in the delegation payload, normalised
  as the fold normalises a decision quote (`plain_quote`), is found in the owner's own message (`OWNER_TEXT_KEY`,
  never the code-written parts of the turn); a voice request is the owner's words with his own lines on the call as
  the quote (A2: `CALL_OWNER_WORDS_KEY`, set by the Alek gateway from the structured call context, never from the
  commission text or a model's argument); a background run's item is always the sender's judgement (A4). A quote not found makes the item the
  sender's judgement, never a refusal: a paraphrase must not lose the owner's item.
- `file_ref_problem(ref)`: the shape check of a handed-over file's ref (A6): a workspace, drive or chat-file ref, one
  line. A drive or chat-file ref is kept as given; a workspace file outside the target project's folder is copied into
  it by the sending service (decision `workspace_cases_root.md`).

Public interface:
    QUOTED_OWNER_WORDS_FIELD, FILE_REF_MAX_CHARS
    InboxSender
    is_background_run(context) -> bool
    project_room(context, user_id) -> Optional[str]
    inbox_sender(place_kind, context, user_id, fallback_turn_id) -> InboxSender
    provenance(sender, quoted) -> InboxProvenance
    file_ref_problem(ref) -> Optional[str]

Waived on purpose (one concept): `InboxSender` and `InboxProvenance` are the two small values of one send.
"""
import re
from dataclasses import dataclass
from typing import Any, Mapping, Optional

from .file_ref import FileRefKind, classify_ref
from .project import HISTORY_SESSION_ID_KEY, PROJECT_RUN_SLUG_KEY, is_valid_slug, parse_project_session_id
from .project_fold import plain_quote
from .project_inbox import OWNER_TEXT_KEY, InboxSourceKind, InboxWhose
from .project_proposal import ProjectPlaceKind
from .turn_identity import TURN_ID_CONTEXT_KEY
from .voice_errand import CALL_OWNER_WORDS_KEY

# A quote of fewer words (a lone "yes", "the") sits in nearly any message and proves no request.
QUOTE_MIN_WORDS = 3

# The `manage_project` context field Smart quotes the owner's words in; read by code from the delegation payload.
QUOTED_OWNER_WORDS_FIELD = "quoted_owner_words"
FILE_REF_MAX_CHARS = 500
_BACKGROUND_ORIGIN = "background:"
_HANDED_OVER_KINDS = frozenset({FileRefKind.WORKSPACE, FileRefKind.DRIVE, FileRefKind.CHAT})


@dataclass(frozen=True)
class InboxSender:
    """Where an item comes from (`kind`, `ref`, `turn_id` become its `InboxSource`); `room` is the project whose run
    this is, if any; `owner_text` what a quote is checked against (the owner's own message), or on a call his own
    lines; `judgement_only` for a background run, whose items are never the owner's words; `quote_is_call` for a
    voice request, whose quote is his own lines on the call."""
    kind: InboxSourceKind
    ref: str
    turn_id: str
    room: Optional[str]
    owner_text: str
    judgement_only: bool = False
    quote_is_call: bool = False


@dataclass(frozen=True)
class InboxProvenance:
    """Whose words the item rests on, the quote stored with it (empty for the sender's judgement), and why, as the
    sending specialist's result says it."""
    whose: InboxWhose
    quote: str
    why: str


def is_background_run(context: Mapping[str, Any]) -> bool:
    """A run `notify` started: its `run_origin` starts with `background:` and it is no owner's chat turn."""
    origin = context.get("run_origin")
    return (isinstance(origin, str) and origin.startswith(_BACKGROUND_ORIGIN)
            and not context.get("interactive_delivery"))


def project_room(context: Mapping[str, Any], user_id: str) -> Optional[str]:
    """The project whose run this is: the slug of `history_session_id` when it is a project session of `user_id`,
    else the `project_run_slug` `notify` set for a project's own background work; None otherwise."""
    parsed = parse_project_session_id(context.get(HISTORY_SESSION_ID_KEY))
    if parsed is not None and parsed[0] == user_id:
        return parsed[1]
    slug = context.get(PROJECT_RUN_SLUG_KEY)
    return slug if is_valid_slug(slug) else None


def inbox_sender(place_kind: ProjectPlaceKind, context: Mapping[str, Any], user_id: str,
                 fallback_turn_id: str, place_slug: Optional[str] = None) -> InboxSender:
    """Where an item sent from this run comes from (module docstring). `turn_id` is the run's turn id, else a
    reminder's fire key, else `fallback_turn_id` (one run of the specialist). `place_slug`: the project of a project
    channel as the place read it, the room when the context names none. `ValueError` for a place that sends nothing
    (a channel bound to nothing, a project's channel with no project)."""
    turn_id = str(context.get(TURN_ID_CONTEXT_KEY) or context.get("run_fire_key") or fallback_turn_id)
    room = project_room(context, user_id)
    if room is None and place_kind is ProjectPlaceKind.PROJECT:
        room = place_slug
    owner_text = context.get(OWNER_TEXT_KEY)
    owner_text = owner_text if isinstance(owner_text, str) else ""
    if place_kind is ProjectPlaceKind.VOICE:
        words = context.get(CALL_OWNER_WORDS_KEY)
        return InboxSender(InboxSourceKind.VOICE, "", turn_id, room, words if isinstance(words, str) else "",
                           quote_is_call=True)
    if place_kind is ProjectPlaceKind.BACKGROUND:
        if room is not None:
            return InboxSender(InboxSourceKind.PROJECT, room, turn_id, room, "", judgement_only=True)
        return InboxSender(InboxSourceKind.BACKGROUND, str(context.get("run_origin") or ""), turn_id, None, "",
                           judgement_only=True)
    if place_kind is ProjectPlaceKind.PRIMARY:
        return InboxSender(InboxSourceKind.MAIN_CHAT, "", turn_id, room, owner_text)
    if place_kind is ProjectPlaceKind.PROJECT and room is not None:
        return InboxSender(InboxSourceKind.PROJECT, room, turn_id, room, owner_text)
    raise ValueError(f"nothing is sent to a project's inbox from a place of kind {place_kind.value}")


def _quote_carries_request(quote: str, owner_text: str) -> bool:
    """The quote has at least `QUOTE_MIN_WORDS` words and sits in the owner's text on word boundaries."""
    plain = plain_quote(quote)
    if len(plain.split()) < QUOTE_MIN_WORDS:
        return False
    return re.search(rf"(?<!\w){re.escape(plain)}(?!\w)", plain_quote(owner_text)) is not None


def provenance(sender: InboxSender, quoted: str) -> InboxProvenance:
    """Whose words an item from `sender` rests on, given the quote Smart passed (module docstring)."""
    if sender.judgement_only:
        return InboxProvenance(InboxWhose.SENDER_JUDGEMENT, "",
                               "a background run sends only its own judgement, never the owner's words")
    if sender.quote_is_call:
        said = sender.owner_text.strip()
        if said:
            return InboxProvenance(InboxWhose.OWNER_WORDS, said,
                                   "a request the owner made on a call is his words; his last lines on the call (the "
                                   "request that started this errand, and his answer to Lelik's offer, if there was "
                                   "one) are the quote")
        return InboxProvenance(InboxWhose.SENDER_JUDGEMENT, "", "the call passed none of his own words to quote")
    words = quoted.strip()
    if not words:
        return InboxProvenance(InboxWhose.SENDER_JUDGEMENT, "", "no words of the owner were quoted")
    if _quote_carries_request(words, sender.owner_text):
        return InboxProvenance(InboxWhose.OWNER_WORDS, words, "the quoted words were found in his message")
    return InboxProvenance(InboxWhose.SENDER_JUDGEMENT, "",
                           "the quoted words are not in his message as he wrote them")


def file_ref_problem(ref: str) -> Optional[str]:
    """Why `ref` cannot be handed over (not a workspace, drive or chat-file ref of one line), or None."""
    if not ref.strip() or "\n" in ref or len(ref) > FILE_REF_MAX_CHARS:
        return f"file_ref must be one ref on one line, at most {FILE_REF_MAX_CHARS} characters"
    if classify_ref(ref.strip()) not in _HANDED_OVER_KINDS:
        return "file_ref must name a workspace file, a drive file or a file from a chat"
    return None
