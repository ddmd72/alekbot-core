"""The pointers the main model receives for the chains code chose (RFC D13). Pure: stdlib and domain.

One line per chain: the chain phrase (`domain/moment_cut.py`) with the input kind the chain was read on, then the anchor
in the owner's form naming the moment's tag and workspace path; then the owner's note and push once. A pointer is
written for every chain, even when two contours hit the same moment (placing the moment's text once is the caller's
work). The fixed event entries (`domain/playbook.py` `render_pointer_lines`) come first, when given.

The anchor, the note and the push are the owner's sentences of the pilot (`domain/playbook.py`), imported unchanged:
one source of the owner's form.

Public interface:
    RANKED_PICKS_HEADER, RANKED_PICKS_FOR_EACH
    part_name(contour, subproject_id) -> str                the plain-title name of a part: the project or a subproject
    names_phrase(names) -> str                              `A`, `A and B`, `A, B and C`
    render_chain_pointers(chains, kinds, fixed=(), *, part_names=None) -> str
                                                            empty when there is neither a chain nor a fixed file
    render_moment_pointers(chains, input_value) -> str      every chain read on one input value; empty when no chain
"""
from __future__ import annotations

from typing import Dict, List, Mapping, Optional, Sequence, Tuple

from .moment_cut import Chain, Contour, chain_phrase_with, contour_kind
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
# Said right after RANKED_PICKS_HEADER in the card form: a card names the parts it was picked for, and one that names
# several is one instruction for each (owner, 2026-12-07).
RANKED_PICKS_FOR_EACH = (
    "Each entry below names the parts it was picked for. A subproject's situation is in its own state file, named in "
    "the subprojects index, not in the project's state, so an entry is held against the state of the part it names. "
    "An entry that names several parts is one instruction for each named part, applied in each on its own."
)


def part_name(contour: Contour, subproject_id: Optional[str]) -> str:
    """The name a card gives a part, by its plain title (the contour's last path part), never by a code alone: `the
    project Home at 12 Oak Street (area, standard)`; a subproject (`subproject_id` given) `the subproject Garden shed
    [S1] (goal, dispatcher)`, its id following its title."""
    title = contour.path[-1]
    kind = contour_kind(contour)
    if subproject_id is None:
        return f"the project {title} ({kind})"
    return f"the subproject {title} [{subproject_id}] ({kind})"


def names_phrase(names: Sequence[str]) -> str:
    """One name as is; two `A and B`; more `A, B and C`."""
    if len(names) <= 1:
        return "".join(names)
    return f"{', '.join(names[:-1])} and {names[-1]}"


def _card_lines(chains: Sequence[Chain], kinds: Sequence[str], part_names: Mapping[Tuple[str, ...], str]) -> List[str]:
    """One line per card (one moment file), in the order of the card's first chain: `For <names>: <moment words>, on
    <input kinds> — <pointer line>`. Names in the order of `part_names` (parent first, then the record's order), the
    kinds each once in chain order."""
    order = {path: i for i, path in enumerate(part_names)}
    cards: Dict[str, List[Tuple[Chain, str]]] = {}
    for chain, kind in zip(chains, kinds):
        cards.setdefault(chain.moment.path, []).append((chain, kind))
    lines = []
    for group in cards.values():
        paths = sorted({c.contour.path for c, _ in group}, key=lambda p: order.get(p, len(order)))
        names = [part_names.get(p) or " → ".join(p) for p in paths]
        kind_list = list(dict.fromkeys(k for _, k in group))
        first = group[0][0]
        words = first.moment.name.moment.replace("-", " ")
        lines.append(f"For {names_phrase(names)}: {words}, on {' and '.join(kind_list)} — "
                     f"{POINTER_LINE.format(tag=first.moment.tag, path=first.moment.path)}")
    return lines


def render_chain_pointers(chains: Sequence[Chain], kinds: Sequence[str], fixed: Sequence[PlaybookFile] = (), *,
                          part_names: Optional[Mapping[Tuple[str, ...], str]] = None, cards: bool = False) -> str:
    """The pointer block: the fixed event entries, then a line per chain read on its own kind (`kinds` parallel to
    `chains`), then the note and the push once. The ranked-picks header stands once above the chain lines, after the
    fixed ones, and only when there is a chain.

    The card form: with `part_names` (contour path -> `part_name`, parent first, then the record's order) and at least
    one chain on a subproject contour (a path of two parts), or `cards` (the run already showed a card in that form, so
    every later batch keeps it), one line per card instead (`_card_lines`), the header followed by
    `RANKED_PICKS_FOR_EACH`. Otherwise the text above, byte for byte."""
    if len(kinds) != len(chains):
        raise ValueError("one input kind per chain")
    if part_names and chains and (cards or any(len(c.contour.path) > 1 for c in chains)):
        card_lines = _card_lines(chains, kinds, part_names)
        return "\n".join([*render_pointer_lines(fixed), f"{RANKED_PICKS_HEADER} {RANKED_PICKS_FOR_EACH}", *card_lines,
                          POINTER_NOTE, POINTER_PUSH])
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
