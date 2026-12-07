"""The pointers the main model receives for the chains code chose (RFC D13). Pure: stdlib and domain.

Every ranked pointer carries its card's relevance in its ranking call (`relevance: N of M`, `relevance_labels`). The
fixed event entries (`domain/playbook.py` `render_pointer_lines`) come first, when given; the owner's note and push
close the block once.

Two blocks, one per place a ranking runs (owner, 2026-12-07: the leading model's attention):
- **run start** (`render_chain_pointers`): every picked card's text is placed in the run. One line per chain: the chain
  phrase (`domain/moment_cut.py`) with the input kind the chain was read on, the relevance, then the owner's anchor
  (`POINTER_LINE`) naming the card's tag and path, under `RANKED_PICKS_HEADER`. A pointer is written for every chain,
  even when two contours hit the same moment (placing the moment's text once is the caller's work);
- **in run** (`render_in_run_pointers`, on a tool result): a picked card is NOT placed. One short line per card,
  `IN_RUN_POINTED_LINE` (its relevance, its When line and its path), under `IN_RUN_PICKS_HEADER`. A card whose text
  the run placed earlier gets the same line: the header's rule (view it only if its When line fits) holds for it too.

The anchor, the note and the push are the owner's sentences of the pilot (`domain/playbook.py`), imported unchanged:
one source of the owner's form.

Public interface:
    RANKED_PICKS_HEADER, IN_RUN_PICKS_HEADER, IN_RUN_POINTED_LINE, RELEVANCE_LABEL
    relevance_labels(chains) -> list[str]                    `relevance: N of M` per chain, by its card's rank
    render_chain_pointers(chains, kinds, fixed=()) -> str    the run-start block; empty when there is neither a chain
                                                             nor a fixed file
    render_in_run_pointers(chains, fixed=()) -> str          the in-run block, one line per card; empty likewise
    render_moment_pointers(chains, input_value) -> str       every chain read on one input value; empty when no chain
"""
from __future__ import annotations

from typing import Sequence

from .moment_cut import Chain, chain_phrase_with
from .moment_vocabulary import INPUTS
from .playbook import POINTER_LINE, POINTER_NOTE, POINTER_PUSH, PlaybookFile, render_pointer_lines


# The card's place in its ranking call (owner, 2026-12-07): its rank among the distinct cards the call kept, in ranking
# order, of how many it kept. "Relevance", not "priority": an order of execution must not be read into it.
RELEVANCE_LABEL = "relevance: {rank} of {total}"

# Said once above the run-start picks (owner, 2026-12-07); never above fixed event pointers, which no model picked.
RANKED_PICKS_HEADER = (
    "A separate ranking model picked the playbook entries pointed to below: it reads the new input against every "
    "moment of every part of the project and passes the few most likely to matter, ordered by relevance, but it does "
    "not see all you see and some picks, more often the lower ones, are near misses. Each entry opens with a When line "
    "naming the situation it was written for. Before using an entry, hold its When line against this turn — the new "
    "input, the conversation and the project's state — and use only the entries whose When line fits, for each part "
    "of the project its pointer names; an entry that does not fit is left aside without mention in your reply."
)
# Said once above the cards ranked on a tool result inside the run (the result's guidance field), the owner's words
# (2026-12-07).
IN_RUN_PICKS_HEADER = (
    "Playbook entries matched to this result, by relevance (lower ones are more often misses). Read an entry with "
    "workspace view only if its When line fits; ignore the rest."
)
# One in-run card (owner, 2026-12-07): its relevance, its When line, its path.
IN_RUN_POINTED_LINE = "{relevance} — When: {when} — {path}"


def relevance_labels(chains: Sequence[Chain]) -> list[str]:
    """Each chain's `relevance: N of M`: N is its card's (moment file's) rank among the distinct cards of `chains` in
    their order (best first), M how many distinct cards there are. Chains of one card share its label."""
    order = list(dict.fromkeys(chain.moment.path for chain in chains))
    rank = {path: index + 1 for index, path in enumerate(order)}
    return [RELEVANCE_LABEL.format(rank=rank[chain.moment.path], total=len(order)) for chain in chains]


def _block(fixed: Sequence[PlaybookFile], header: str, lines: Sequence[str]) -> str:
    """The fixed event pointers, then the header (only when a chain line follows) and the chain lines, then the note
    and the push once; empty when there is nothing to point."""
    out = [*render_pointer_lines(fixed), *([header] if lines else []), *lines]
    if not out:
        return ""
    return "\n".join([*out, POINTER_NOTE, POINTER_PUSH])


def render_chain_pointers(chains: Sequence[Chain], kinds: Sequence[str], fixed: Sequence[PlaybookFile] = ()) -> str:
    """The run-start pointer block: the fixed event entries, then a line per chain read on its own kind (`kinds`
    parallel to `chains`) with its relevance and the owner's anchor, then the note and the push once. The ranked-picks
    header stands once above the chain lines, after the fixed ones, and only when there is a chain."""
    if len(kinds) != len(chains):
        raise ValueError("one input kind per chain")
    lines = [f"{chain_phrase_with(chain, kind)} · {label} — "
             f"{POINTER_LINE.format(tag=chain.moment.tag, path=chain.moment.path)}"
             for chain, kind, label in zip(chains, kinds, relevance_labels(chains))]
    return _block(fixed, RANKED_PICKS_HEADER, lines)


def render_in_run_pointers(chains: Sequence[Chain], fixed: Sequence[PlaybookFile] = ()) -> str:
    """The in-run pointer block for the chains ranked on one tool result: the fixed event entries, then one line per
    card (chains of one card are one line) with its relevance in this call, its When line and its path, under
    `IN_RUN_PICKS_HEADER`; the note and the push close once."""
    lines = list(dict.fromkeys(
        IN_RUN_POINTED_LINE.format(relevance=label, when=chain.moment.when, path=chain.moment.path)
        for chain, label in zip(chains, relevance_labels(chains))))
    return _block(fixed, IN_RUN_PICKS_HEADER, lines)


def render_moment_pointers(chains: Sequence[Chain], input_value: str) -> str:
    """The run-start pointer block for `chains` read on `input_value`: a line per chain, then the note and the push."""
    return render_chain_pointers(chains, [INPUTS[input_value].phrase] * len(chains))
