"""The behaviour hints block the main model receives for the cards code chose (RFC D13). Pure: stdlib and domain.

One Markdown block (owner, 2026-12-07: no XML mixed with Markdown), opened by a rule and a `## Behaviour hints for …`
heading naming what the block follows, then the event cards, then the order line directly above the ranked cards
(only when ranked cards are in it), then the ranked cards:
- **run start** (the pilot's `place`), after the run's input: the event cards first, `### <path>` and their full text;
  then the ranked cards, `### N of M · <path>` and their full text. The heading names the input, one noun phrase per
  start-piece shape (`RUN_START_INPUT_NOUNS`, `run_start_what`).
- **in run** (the pilot's `result_guidance`), in a tool result's guidance field: the heading names the tool and its
  main argument (`in_run_what`); the event card first, its full text when this call placed it, else one line; then one
  line per ranked card, `- N of M · When: … · <path>`, never its text.

A card's text is its When line, a blank line and its body, without a leading `# title` line and with any other heading
line of the body demoted to plain text, so no card opens a heading of the block's own levels (`card_text`); the `Rank:`
line never reaches here (the served tree drops it, `moment_playbook.bot_text`). Values put in a heading or a line are
made single-line (`single_line`).

Public interface:
    BLOCK_RULE, HEADING, RUN_START_ORDER, IN_RUN_ORDER, IN_RUN_WHAT, IN_RUN_WHAT_BARE, ARGUMENT_CHARS, RELEVANCE_LABEL
    RUN_START_INPUT_NOUNS, WORKER_RESULT_NOUN, EVENT_NOUN
    relevance_labels(chains) -> list[str]             `N of M` per chain, by its card's rank in its call
    single_line(text, limit=None) -> str              newlines and backticks out, cut with "…" past `limit`
    run_start_what(shapes, run_origin) -> str         what the run-start block follows
    in_run_what(tool, argument) -> str                what the in-run block follows
    card_text(text) -> str                            a served card's text as a hint shows it
    card_when(text) -> str                            a served card's When line
    full_card(path, text, relevance=None) -> str      a card with its text under its `###` heading
    short_card(path, when, relevance=None) -> str     a card as one list line
    ranked_short_cards(chains) -> tuple[str, ...]     an in-run call's cards, one line each, with relevance
    hints_block(what, events, ranked, order) -> str   the block; the order line above the ranked cards; empty for none
"""
from __future__ import annotations

import re
from typing import Optional, Sequence, Tuple

from .moment_cut import Chain
from .playbook import WORKER_RESULT_RUN_ORIGIN
from .run_inputs import InputShape

# The card's place in its ranking call (owner, 2026-12-07): its rank among the distinct cards the call kept, in ranking
# order, of how many it kept. "Relevance", not "priority": an order of execution must not be read into it.
RELEVANCE_LABEL = "{rank} of {total}"

# The block's frame (the owner's words, 2026-12-07). The order line stands only when ranked cards are in the block: a
# block of event cards alone has no order to weigh.
BLOCK_RULE = "---"
HEADING = "## Behaviour hints for {what}"
RUN_START_ORDER = "Sorted by relevance; weigh the top ones first."
IN_RUN_ORDER = ("Sorted by relevance; weigh the top ones first. Read a hint's file with workspace view when its When "
                "fits.")
IN_RUN_WHAT = 'the {tool} result "{argument}"'
IN_RUN_WHAT_BARE = "the {tool} result"
ARGUMENT_CHARS = 60

# What the run-start block follows, by the shape of the run's start pieces; several kinds are joined with "and".
RUN_START_INPUT_NOUNS = {
    InputShape.OWNER_TEXT: "the owner's message that opened this turn",
    InputShape.RELAYED_WORDS: "the inbox items this turn shows",
    InputShape.SENDER_NOTE: "the inbox items this turn shows",
    InputShape.CHECKPOINT: "the reminder that started this run",
    InputShape.DRAFT_PRESS: "the button the owner pressed",
    InputShape.DRAFT_PRESS_REFUSED: "the button the owner pressed",
    InputShape.DRAFT_COMMAND: "the owner's command",
    InputShape.DRAFT_COMMAND_REFUSED: "the owner's command",
    InputShape.EMAIL_BATCH: "the emails brought for review",
}
# A run with no start piece: a worker's result delivered, or another event that started the run (its header).
WORKER_RESULT_NOUN = "the worker's result that started this run"
EVENT_NOUN = "the event that started this run"

_TITLE = "# "
_HEADING_LINE = re.compile(r"^#{1,6} +")


def relevance_labels(chains: Sequence[Chain]) -> list[str]:
    """Each chain's `N of M`: N is its card's (moment file's) rank among the distinct cards of `chains` in their order
    (best first), M how many distinct cards there are. Chains of one card share its label."""
    order = list(dict.fromkeys(chain.moment.path for chain in chains))
    rank = {path: index + 1 for index, path in enumerate(order)}
    return [RELEVANCE_LABEL.format(rank=rank[chain.moment.path], total=len(order)) for chain in chains]


def single_line(text: str, limit: Optional[int] = None) -> str:
    """`text` on one line: newlines become spaces, backticks go, runs of spaces collapse; past `limit` characters it is
    cut and ends with "…"."""
    flat = " ".join(text.replace("`", "").split())
    if limit is not None and len(flat) > limit:
        return flat[:limit - 1].rstrip() + "…"
    return flat


def run_start_what(shapes: Sequence[InputShape], run_origin: str) -> str:
    """What the run-start block follows: the distinct noun phrases of the start pieces' shapes in order, joined with
    "and"; with no piece, the worker's result or the event that started the run."""
    nouns = list(dict.fromkeys(RUN_START_INPUT_NOUNS[s] for s in shapes if s in RUN_START_INPUT_NOUNS))
    if not nouns:
        nouns = [WORKER_RESULT_NOUN if run_origin == WORKER_RESULT_RUN_ORIGIN else EVENT_NOUN]
    return " and ".join(nouns)


def in_run_what(tool: str, argument: str) -> str:
    """What the in-run block follows: the tool and its main argument, single-line and cut to `ARGUMENT_CHARS`; the
    tool alone when the argument is empty."""
    argument = single_line(argument, ARGUMENT_CHARS)
    if not argument:
        return IN_RUN_WHAT_BARE.format(tool=single_line(tool))
    return IN_RUN_WHAT.format(tool=single_line(tool), argument=argument)


def card_text(text: str) -> str:
    """A served card's text (`When: …`, a blank line, the body) as a hint shows it: a leading `# title` line of the
    body is dropped with the blank line after it, every other heading line of the body is demoted to plain text (its
    `#` marks dropped), and trailing newlines are trimmed."""
    when, sep, body = text.partition("\n\n")
    if body.startswith(_TITLE):
        _, _, body = body.partition("\n")
        body = body.lstrip("\n")
    body = "\n".join(_HEADING_LINE.sub("", line) for line in body.split("\n"))
    return f"{when}{sep}{body}".rstrip("\n")


def card_when(text: str) -> str:
    """A served card's When line, without the `When: ` prefix (the first line of a moment card)."""
    first = text.partition("\n")[0]
    return first[len("When: "):] if first.startswith("When: ") else first


def full_card(path: str, text: str, relevance: Optional[str] = None) -> str:
    """One card under its `###` heading (`N of M · <path>`, or the path alone for an event card), then its text."""
    head = f"### {relevance} · {single_line(path)}" if relevance is not None else f"### {single_line(path)}"
    return f"{head}\n{card_text(text)}"


def short_card(path: str, when: str, relevance: Optional[str] = None) -> str:
    """One card as one list line: its relevance (when ranked), its When line and its path."""
    lead = f"{relevance} · " if relevance is not None else ""
    return f"- {lead}When: {single_line(when)} · {single_line(path)}"


def ranked_short_cards(chains: Sequence[Chain]) -> Tuple[str, ...]:
    """One line per card of an in-run ranking call (chains of one card are one line), with its relevance."""
    return tuple(dict.fromkeys(short_card(chain.moment.path, chain.moment.when, label)
                               for chain, label in zip(chains, relevance_labels(chains))))


def _chunks(cards: Sequence[str]) -> list[str]:
    """The cards as blank-line separated chunks: consecutive one-line cards (`- …`) form one list."""
    chunks: list[str] = []
    for card in cards:
        if chunks and card.startswith("- ") and chunks[-1].startswith("- "):
            chunks[-1] += "\n" + card
        else:
            chunks.append(card)
    return chunks


def hints_block(what: str, events: Sequence[str], ranked: Sequence[str], order: Optional[str]) -> str:
    """The block: the rule and the heading for `what`, the event cards, then the order line directly above the ranked
    cards (only when there is a ranked card: event cards alone have no order to weigh), then the ranked cards; chunks
    are separated by blank lines, consecutive one-line cards form one list. Empty when there is no card."""
    if not events and not ranked:
        return ""
    head = "\n".join([BLOCK_RULE, HEADING.format(what=single_line(what))])
    order_line = [order] if order and ranked else []
    return "\n\n".join([head, *_chunks(events), *order_line, *_chunks(ranked)])
