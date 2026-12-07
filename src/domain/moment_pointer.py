"""What the main model receives for the cards (moments) code ranked (RFC D13). Pure: stdlib and domain.

Every ranked card carries its relevance in its ranking call (`relevance: N of M`, `relevance_labels`). Two forms, one
per place a ranking runs (owner, 2026-12-07: the leading model's attention):
- **run start** (`render_ranked_placement`): no pointer list. Each picked card's text is placed under
  `RANKED_PICKS_HEADER`, its relevance the first line inside its tag (`with_relevance`), then its `When:` line and its
  body. The fixed event cards keep their pointers and their placement (`domain/playbook.py`, `PLACED_ENTRIES_HEADER`).
- **in run** (`render_in_run_pointers`, on a tool result): a picked card is NOT placed. One short line per card,
  `IN_RUN_POINTED_LINE` (its relevance, its When line and its path), under `IN_RUN_PICKS_HEADER`, after the fixed event
  pointers; the owner's note and push close the block once.

Public interface:
    RANKED_PICKS_HEADER, IN_RUN_PICKS_HEADER, IN_RUN_POINTED_LINE, RELEVANCE_LABEL
    relevance_labels(chains) -> list[str]                `relevance: N of M` per chain, by its card's rank
    with_relevance(view, label) -> str                   a placed card's view with its relevance first inside the tag
    render_ranked_placement(views) -> str                the run-start text of the ranked cards; empty for none
    render_in_run_pointers(chains, fixed=()) -> str      the in-run block, one line per card; empty when there is
                                                         neither a chain nor a fixed file
"""
from __future__ import annotations

from typing import Sequence

from .moment_cut import Chain
from .playbook import POINTER_NOTE, POINTER_PUSH, PlaybookFile, render_pointer_lines


# The card's place in its ranking call (owner, 2026-12-07): its rank among the distinct cards the call kept, in ranking
# order, of how many it kept. "Relevance", not "priority": an order of execution must not be read into it.
RELEVANCE_LABEL = "relevance: {rank} of {total}"

# Said once above the run-start cards, the owner's words (2026-12-07); never above the fixed event cards, which no
# model picked.
RANKED_PICKS_HEADER = "Behaviour hints picked for this input, sorted by relevance. Weigh the top ones first."
# Said once above the cards ranked on a tool result inside the run (the result's guidance field), the owner's words
# (2026-12-07).
IN_RUN_PICKS_HEADER = "Behaviour hints matched to this result, sorted by relevance. Weigh the top ones first."
# One in-run card (owner, 2026-12-07): its relevance, its When line, its path.
IN_RUN_POINTED_LINE = "{relevance} — When: {when} — {path}"


def relevance_labels(chains: Sequence[Chain]) -> list[str]:
    """Each chain's `relevance: N of M`: N is its card's (moment file's) rank among the distinct cards of `chains` in
    their order (best first), M how many distinct cards there are. Chains of one card share its label."""
    order = list(dict.fromkeys(chain.moment.path for chain in chains))
    rank = {path: index + 1 for index, path in enumerate(order)}
    return [RELEVANCE_LABEL.format(rank=rank[chain.moment.path], total=len(order)) for chain in chains]


def with_relevance(view: str, label: str) -> str:
    """A placed card's view (`<tag>`, then the file: its `When:` line, a blank line, the body, then `</tag>`) with
    `label` as the first line inside the tag."""
    tag, _, rest = view.partition("\n")
    return f"{tag}\n{label}\n{rest}"


def render_ranked_placement(views: Sequence[str]) -> str:
    """The run-start text of the ranked cards: the header, then each card's view (relevance first, `with_relevance`),
    separated by blank lines; empty for none."""
    if not views:
        return ""
    return "\n\n".join([RANKED_PICKS_HEADER, *views])


def render_in_run_pointers(chains: Sequence[Chain], fixed: Sequence[PlaybookFile] = ()) -> str:
    """The in-run pointer block for the chains ranked on one tool result: the fixed event entries, then one line per
    card (chains of one card are one line) with its relevance in this call, its When line and its path, under
    `IN_RUN_PICKS_HEADER`; the note and the push close once. Empty when there is nothing to point."""
    lines = list(dict.fromkeys(
        IN_RUN_POINTED_LINE.format(relevance=label, when=chain.moment.when, path=chain.moment.path)
        for chain, label in zip(chains, relevance_labels(chains))))
    out = [*render_pointer_lines(fixed), *([IN_RUN_PICKS_HEADER] if lines else []), *lines]
    if not out:
        return ""
    return "\n".join([*out, POINTER_NOTE, POINTER_PUSH])
