"""The behaviour hints block the main model receives for the cards code chose (RFC D13). Pure: stdlib and domain.

One block form, `<behaviour_hints note="…">` around one `<hint file="…" relevance="…">` per card (owner, 2026-12-07):
- **run start** (the pilot's `place`), after the run's input: the event cards first, full text, no relevance; then the
  ranked cards, full text, each with its relevance in the run-start ranking. The note names the input the block
  follows, one phrase per input kind (`RUN_START_INPUT_NOUNS`, `run_start_note`).
- **in run** (the pilot's `result_guidance`), in a tool result's guidance field: the event card first, full text when
  this call placed it, else its When line; then one short hint per ranked card (`ranked_short_hints`), never its text.

A card's text is shown as its When line, a blank line and its body, without a leading `# title` line (`card_text`);
the `Rank:` line never reaches here (the served tree drops it, `moment_playbook.bot_text`). Attribute values are
escaped.

Public interface:
    HINTS_TAG, HINT_TAG, RELEVANCE_LABEL, RUN_START_NOTE, RUN_START_EVENTS_NOTE, IN_RUN_NOTE, IN_RUN_EVENTS_NOTE
    RUN_START_INPUT_NOUNS, WORKER_RESULT_NOUN, EVENT_NOUN
    relevance_labels(chains) -> list[str]                 `N of M` per chain, by its card's rank in its call
    run_start_note(shapes, run_origin, ranked) -> str     the run-start note for the input the block follows
    card_text(text) -> str                                a served card's text as a hint shows it
    full_hint(path, text, relevance=None) -> str          a card with its text
    short_hint(path, when, relevance=None) -> str         a card by its When line only
    hints_block(note, hints) -> str                       the block; empty for no hint
    card_when(text) -> str                                a served card's When line
    ranked_short_hints(chains) -> tuple[str, ...]         an in-run call's cards, one short hint each, with relevance
"""
from __future__ import annotations

from html import escape
from typing import Optional, Sequence, Tuple

from .moment_cut import Chain
from .playbook import WORKER_RESULT_RUN_ORIGIN
from .run_inputs import InputShape

HINTS_TAG = "behaviour_hints"
HINT_TAG = "hint"
# The card's place in its ranking call (owner, 2026-12-07): its rank among the distinct cards the call kept, in ranking
# order, of how many it kept. "Relevance", not "priority": an order of execution must not be read into it.
RELEVANCE_LABEL = "{rank} of {total}"

# The notes (the owner's words, 2026-12-07), one per case: with ranked cards the order is said; a block of event cards
# alone has no order to weigh.
RUN_START_NOTE = "Picked for {what} above, sorted by relevance. Weigh the top ones first."
RUN_START_EVENTS_NOTE = "Picked for {what} above."
IN_RUN_NOTE = "Matched to this tool result, sorted by relevance. Weigh the top ones first."
IN_RUN_EVENTS_NOTE = "Matched to this tool result."

# What the run-start block follows, by the shape of the run's start pieces; several kinds are joined with "and".
RUN_START_INPUT_NOUNS = {
    InputShape.OWNER_TEXT: "the message",
    InputShape.RELAYED_WORDS: "the inbox items",
    InputShape.SENDER_NOTE: "the inbox items",
    InputShape.CHECKPOINT: "the reminder",
    InputShape.DRAFT_PRESS: "the pressed button",
    InputShape.DRAFT_PRESS_REFUSED: "the pressed button",
    InputShape.DRAFT_COMMAND: "the command",
    InputShape.DRAFT_COMMAND_REFUSED: "the command",
    InputShape.EMAIL_BATCH: "the emails",
}
# A run with no start piece: a worker's result delivered, or another event that started the run (its header).
WORKER_RESULT_NOUN = "the worker's result"
EVENT_NOUN = "the event"

_TITLE = "# "


def relevance_labels(chains: Sequence[Chain]) -> list[str]:
    """Each chain's `N of M`: N is its card's (moment file's) rank among the distinct cards of `chains` in their order
    (best first), M how many distinct cards there are. Chains of one card share its label."""
    order = list(dict.fromkeys(chain.moment.path for chain in chains))
    rank = {path: index + 1 for index, path in enumerate(order)}
    return [RELEVANCE_LABEL.format(rank=rank[chain.moment.path], total=len(order)) for chain in chains]


def run_start_note(shapes: Sequence[InputShape], run_origin: str, ranked: bool) -> str:
    """The note of the run-start block: what it follows (the distinct nouns of the start pieces' shapes in order, or,
    with no piece, the worker's result or the event that started the run), with the order said when `ranked`."""
    nouns = list(dict.fromkeys(RUN_START_INPUT_NOUNS[s] for s in shapes if s in RUN_START_INPUT_NOUNS))
    if not nouns:
        nouns = [WORKER_RESULT_NOUN if run_origin == WORKER_RESULT_RUN_ORIGIN else EVENT_NOUN]
    return (RUN_START_NOTE if ranked else RUN_START_EVENTS_NOTE).format(what=" and ".join(nouns))


def card_text(text: str) -> str:
    """A served card's text (`When: …`, a blank line, the body) as a hint shows it: a leading `# title` line of the
    body is dropped with the blank line after it; trailing newlines are trimmed."""
    when, sep, body = text.partition("\n\n")
    if body.startswith(_TITLE):
        _, _, body = body.partition("\n")
        body = body.lstrip("\n")
    return f"{when}{sep}{body}".rstrip("\n")


def _open(path: str, relevance: Optional[str]) -> str:
    attrs = f' file="{escape(path, quote=True)}"'
    if relevance is not None:
        attrs += f' relevance="{escape(relevance, quote=True)}"'
    return f"<{HINT_TAG}{attrs}>"


def full_hint(path: str, text: str, relevance: Optional[str] = None) -> str:
    """One card with its text (`card_text`) inside `<hint>`."""
    return f"{_open(path, relevance)}\n{card_text(text)}\n</{HINT_TAG}>"


def short_hint(path: str, when: str, relevance: Optional[str] = None) -> str:
    """One card by its When line only, on one line."""
    return f"{_open(path, relevance)}When: {when}</{HINT_TAG}>"


def hints_block(note: str, hints: Sequence[str]) -> str:
    """The `<behaviour_hints>` block around `hints` with its note; empty when there is no hint."""
    if not hints:
        return ""
    return "\n".join([f'<{HINTS_TAG} note="{escape(note, quote=True)}">', *hints, f"</{HINTS_TAG}>"])


def card_when(text: str) -> str:
    """A served card's When line, without the `When: ` prefix (the first line of a moment card)."""
    first = text.partition("\n")[0]
    return first[len("When: "):] if first.startswith("When: ") else first


def ranked_short_hints(chains: Sequence[Chain]) -> Tuple[str, ...]:
    """One short hint per card of an in-run ranking call (chains of one card are one hint), with its relevance."""
    return tuple(dict.fromkeys(short_hint(chain.moment.path, chain.moment.when, label)
                               for chain, label in zip(chains, relevance_labels(chains))))
