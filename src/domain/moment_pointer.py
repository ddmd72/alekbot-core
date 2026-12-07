"""The pointers the main model receives for the chains code chose (RFC D13). Pure: stdlib and domain.

One line per chain: the chain phrase (`domain/moment_cut.py`), then the anchor in the owner's form naming the moment's
tag and workspace path; then the owner's note and push once. A pointer is written for every chain, even when two
contours hit the same moment (placing the moment's text once is the caller's work).

The anchor, the note and the push are the owner's sentences of the pilot (`domain/playbook.py`), imported unchanged:
one source of the owner's form.

Public interface:
    render_moment_pointers(chains, input_value) -> str     empty when there is no chain
"""
from __future__ import annotations

from typing import Sequence

from .moment_cut import Chain, chain_phrase
from .playbook import POINTER_LINE, POINTER_NOTE, POINTER_PUSH


def render_moment_pointers(chains: Sequence[Chain], input_value: str) -> str:
    """The pointer block for `chains` read on `input_value`: a line per chain, then the note and the push."""
    if not chains:
        return ""
    lines = [
        f"{chain_phrase(chain, input_value)} — {POINTER_LINE.format(tag=chain.moment.tag, path=chain.moment.path)}"
        for chain in chains
    ]
    return "\n".join([*lines, POINTER_NOTE, POINTER_PUSH])
