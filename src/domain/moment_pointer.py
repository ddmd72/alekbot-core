"""The pointers the main model receives for the chains code chose (RFC D13). Pure: stdlib and domain.

One line per chain: the chain phrase (`domain/moment_cut.py`) with the input kind the chain was read on and the card's
relevance in its ranking call (`relevance: N of M`, `relevance_labels`), then what the model is to do with the card. A
pointer is written for every chain, even when two contours hit the same moment (placing the moment's text once is the
caller's work). The fixed event entries (`domain/playbook.py` `render_pointer_lines`) come first, when given; the
owner's note and push close the block once.

Two blocks, one per place a ranking runs (owner, 2026-12-07: the leading model's attention):
- **run start** (`render_chain_pointers`): every picked card's text is placed in the run, so a line carries the owner's
  anchor (`POINTER_LINE`) naming the card's tag and path, under `RANKED_PICKS_HEADER`;
- **in run** (`render_in_run_pointers`, on a tool result): a picked card is NOT placed. A card whose text the run has
  not placed is pointed by its When line and its path (`IN_RUN_POINTED_LINE`, explained once by
  `IN_RUN_POINTED_SENTENCE`); a card whose text the run placed earlier keeps the owner's anchor. `IN_RUN_PICKS_HEADER`
  stands above both.

The anchor, the note and the push are the owner's sentences of the pilot (`domain/playbook.py`), imported unchanged:
one source of the owner's form.

Public interface:
    RANKED_PICKS_HEADER, IN_RUN_PICKS_HEADER, IN_RUN_POINTED_SENTENCE, IN_RUN_POINTED_LINE, RELEVANCE_LABEL
    relevance_labels(chains) -> list[str]                    `relevance: N of M` per chain, by its card's rank
    render_chain_pointers(chains, kinds, fixed=()) -> str    the run-start block; empty when there is neither a chain
                                                             nor a fixed file
    render_in_run_pointers(chains, kinds, placed, fixed=()) -> str   the in-run block; `placed`: the card paths the
                                                             run placed already
    render_moment_pointers(chains, input_value) -> str       every chain read on one input value; empty when no chain
"""
from __future__ import annotations

from typing import Collection, Sequence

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
# Said once above the picks ranked on a tool result inside the run, which is where it stands (the result's guidance
# field). It holds only what is true of both in-run line forms: the pointed one and the owner's anchor.
IN_RUN_PICKS_HEADER = (
    "A separate ranking model read this tool result against every moment of every part of the project and picked the "
    "playbook entries pointed to below as the few most likely to matter now, ordered by relevance, but it does not see "
    "all you see and some picks, more often the lower ones, are near misses. Each entry is written for the situation "
    "its When line names. Hold an entry's When line against this turn — this result, the conversation and the "
    "project's state — and use only the entries whose When line fits, for each part of the project its pointer names; "
    "an entry that does not fit is left aside without mention in your reply."
)
# Said after the in-run header only when a line in the pointed form follows: what that line is and what to do with it.
IN_RUN_POINTED_SENTENCE = (
    "So that a pick made inside the run does not crowd what you are working on, the text of an entry pointed to by its "
    "When line and its path is not placed in this run: when that When line fits, read the entry with the workspace "
    "tool's view of that path and apply it."
)
# The pointed form of an in-run pick whose text the run has not placed: its When line, then its path.
IN_RUN_POINTED_LINE = "When: {when} — {path}"


def relevance_labels(chains: Sequence[Chain]) -> list[str]:
    """Each chain's `relevance: N of M`: N is its card's (moment file's) rank among the distinct cards of `chains` in
    their order (best first), M how many distinct cards there are. Chains of one card share its label."""
    order = list(dict.fromkeys(chain.moment.path for chain in chains))
    rank = {path: index + 1 for index, path in enumerate(order)}
    return [RELEVANCE_LABEL.format(rank=rank[chain.moment.path], total=len(order)) for chain in chains]


def _anchor(chain: Chain) -> str:
    return POINTER_LINE.format(tag=chain.moment.tag, path=chain.moment.path)


def _pointed(chain: Chain) -> str:
    return IN_RUN_POINTED_LINE.format(when=chain.moment.when, path=chain.moment.path)


def _block(fixed: Sequence[PlaybookFile], header: Sequence[str], lines: Sequence[str]) -> str:
    """The fixed event pointers, then the header (only when a chain line follows) and the chain lines, then the note
    and the push once; empty when there is nothing to point."""
    out = [*render_pointer_lines(fixed), *(header if lines else ()), *lines]
    if not out:
        return ""
    return "\n".join([*out, POINTER_NOTE, POINTER_PUSH])


def _check(chains: Sequence[Chain], kinds: Sequence[str]) -> None:
    if len(kinds) != len(chains):
        raise ValueError("one input kind per chain")


def render_chain_pointers(chains: Sequence[Chain], kinds: Sequence[str], fixed: Sequence[PlaybookFile] = ()) -> str:
    """The run-start pointer block: the fixed event entries, then a line per chain read on its own kind (`kinds`
    parallel to `chains`) with its relevance and the owner's anchor, then the note and the push once. The ranked-picks
    header stands once above the chain lines, after the fixed ones, and only when there is a chain."""
    _check(chains, kinds)
    lines = [f"{chain_phrase_with(chain, kind)} · {label} — {_anchor(chain)}"
             for chain, kind, label in zip(chains, kinds, relevance_labels(chains))]
    return _block(fixed, [RANKED_PICKS_HEADER], lines)


def render_in_run_pointers(chains: Sequence[Chain], kinds: Sequence[str], placed: Collection[str],
                           fixed: Sequence[PlaybookFile] = ()) -> str:
    """The in-run pointer block for the chains ranked on one tool result: the fixed event entries, then a line per
    chain with its relevance in this call; a chain whose card the run has placed already (`placed`) keeps the owner's
    anchor, any other is pointed by its When line and path. `IN_RUN_PICKS_HEADER` stands once above the chain lines,
    followed by `IN_RUN_POINTED_SENTENCE` only when a pointed line is among them; the note and the push close once."""
    _check(chains, kinds)
    lines, pointed = [], False
    for chain, kind, label in zip(chains, kinds, relevance_labels(chains)):
        if chain.moment.path in placed:
            lines.append(f"{chain_phrase_with(chain, kind)} · {label} — {_anchor(chain)}")
        else:
            pointed = True
            lines.append(f"{chain_phrase_with(chain, kind)} · {label} — {_pointed(chain)}")
    return _block(fixed, [IN_RUN_PICKS_HEADER, *([IN_RUN_POINTED_SENTENCE] if pointed else [])], lines)


def render_moment_pointers(chains: Sequence[Chain], input_value: str) -> str:
    """The run-start pointer block for `chains` read on `input_value`: a line per chain, then the note and the push."""
    return render_chain_pointers(chains, [INPUTS[input_value].phrase] * len(chains))
