"""The pointers the main model receives for the chains code chose (RFC D13). Pure: stdlib and domain.

One line per chain: the chain phrase (`domain/moment_cut.py`) with the input kind the chain was read on, then the anchor
in the owner's form naming the moment's tag and workspace path; then the owner's note and push once. A pointer is
written for every chain, even when two contours hit the same moment (placing the moment's text once is the caller's
work). The fixed event entries (`domain/playbook.py` `render_pointer_lines`) come first, when given.

The anchor, the note and the push are the owner's sentences of the pilot (`domain/playbook.py`), imported unchanged:
one source of the owner's form.

Public interface:
    RANKED_PICKS_HEADER
    render_chain_pointers(chains, kinds, fixed=()) -> str   empty when there is neither a chain nor a fixed file
    render_moment_pointers(chains, input_value) -> str      every chain read on one input value; empty when no chain
"""
from __future__ import annotations

from typing import Sequence

from .moment_cut import Chain, chain_phrase_with
from .moment_vocabulary import INPUTS
from .playbook import POINTER_LINE, POINTER_NOTE, POINTER_PUSH, PlaybookFile, render_pointer_lines


# Said once above the ranked picks (owner, 2026-12-07); never above fixed event pointers, which no model picked.
RANKED_PICKS_HEADER = (
    "A separate ranking model picked the playbook entries pointed to below: it reads the new input against every "
    "moment of every part of the project and passes the few most likely to matter, but it does not see all you see "
    "and some picks are near misses. Each entry opens with a When line naming the situation it was written for. "
    "Before using an entry, hold its When line against this turn — the new input, the conversation and the project's "
    "state — and use only the entries whose When line fits, for each part of the project its pointer names; an entry "
    "that does not fit is left aside without mention in your reply."
)


def render_chain_pointers(chains: Sequence[Chain], kinds: Sequence[str], fixed: Sequence[PlaybookFile] = ()) -> str:
    """The pointer block: the fixed event entries, then a line per chain read on its own kind (`kinds` parallel to
    `chains`), then the note and the push once. The ranked-picks header stands once above the chain lines, after the
    fixed ones, and only when there is a chain."""
    if len(kinds) != len(chains):
        raise ValueError("one input kind per chain")
    lines = [
        f"{chain_phrase_with(chain, kind)} — {POINTER_LINE.format(tag=chain.moment.tag, path=chain.moment.path)}"
        for chain, kind in zip(chains, kinds)
    ]
    lines = [*render_pointer_lines(fixed), *([RANKED_PICKS_HEADER] if lines else []), *lines]
    if not lines:
        return ""
    return "\n".join([*lines, POINTER_NOTE, POINTER_PUSH])


def render_moment_pointers(chains: Sequence[Chain], input_value: str) -> str:
    """The pointer block for `chains` read on `input_value`: a line per chain, then the note and the push."""
    return render_chain_pointers(chains, [INPUTS[input_value].phrase] * len(chains))
