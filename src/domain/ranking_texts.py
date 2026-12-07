"""Model-facing text of a ranking request, shared by every ranking engine (the Decisions API adapter in S1, the LLM
adapter in S2). Pure: stdlib and domain.

An engine judges items against one new input read in a conversation. What it reads is this one rendering, so two
engines judge the same words: the caller's context sections, the items (each once, with the line saying when it
fits), the finished turns, the last bot reply, the user's words of the turn being answered when the input arrived
inside it, the other new inputs of the same run when there are any (context only, never judged), and the input itself. The input, the open turn and the history are other people's words or a past
conversation: each is fenced (`'''`) and passed through `own_text`, so it cannot end its fence or claim the system's
voice. The caller's own context sections are not fenced.

The headings below are the words the ranking's ROLE text refers to (`chain_ranking_texts.py`): both come from these
constants.

Public interface:
    ITEMS_HEADING, HISTORY_HEADING, LAST_REPLY_HEADING, OPEN_TURN_HEADING, ALONGSIDE_HEADING, INPUT_HEADING, NONE_YET
    item_question(table, item) -> str
    render_ranking_input(request) -> str
"""
from __future__ import annotations

from .project_prompt import own_text
from .ranking import RankingItem, RankingRequest, RankingTable

# a ContextSection's own `title` is its heading (no constant)
ITEMS_HEADING = "ITEMS"
HISTORY_HEADING = "CONVERSATION HISTORY"
LAST_REPLY_HEADING = "LAST BOT REPLY"
OPEN_TURN_HEADING = "OWNER MESSAGE OF THIS TURN"
ALONGSIDE_HEADING = "OTHER NEW INPUT OF THIS RUN"
INPUT_HEADING = "CURRENT TURN INPUT"
NONE_YET = "(none yet)"

_FENCE = "'''"


def item_question(table: RankingTable, item: RankingItem) -> str:
    """The one sentence an engine answers per item: the table's judgement, then the item's name in double quotes."""
    return f'{table.judgement} "{item.name}".'


def render_ranking_input(request: RankingRequest) -> str:
    """The shared input both engines read, sections in this order, separated by one blank line: the context sections,
    ITEMS, CONVERSATION HISTORY, LAST BOT REPLY, OWNER MESSAGE OF THIS TURN (only when non-empty), OTHER NEW INPUT OF THIS RUN
    (only when the request has any), CURRENT TURN INPUT."""
    sections = [f"{section.title}\n{section.text}" for section in request.context]
    sections.append(f"{ITEMS_HEADING}\n{_items(request)}")
    sections.append(f"{HISTORY_HEADING}\n{_history(request)}")
    last = _fenced(request.history[-1].reply) if request.history else NONE_YET
    sections.append(f"{LAST_REPLY_HEADING}\n{last}")
    if request.open_turn != "":
        sections.append(f"{OPEN_TURN_HEADING}\n{_fenced(request.open_turn)}")
    if request.alongside:
        sections.append(f"{ALONGSIDE_HEADING}\n" + "\n\n".join(
            f"(kind: {other.kind})\n{_fenced(other.text)}" for other in request.alongside))
    sections.append(f"{INPUT_HEADING} (kind: {request.input.kind})\n{_fenced(request.input.text)}")
    return "\n\n".join(sections)


def _items(request: RankingRequest) -> str:
    seen: dict[tuple[str, str], None] = {}
    for table in request.tables:
        for item in table.items:
            seen.setdefault((item.name, item.fits_when), None)
    return "\n".join(f'- "{name}" — {fits_when}' for name, fits_when in seen)


def _history(request: RankingRequest) -> str:
    if not request.history:
        return NONE_YET
    lines: list[str] = []
    for turn in request.history:
        if turn.user != "":
            lines.append(f"owner:\n{_fenced(turn.user)}")
        lines.append(f"bot:\n{_fenced(turn.reply)}")
    return "\n".join(lines)


def _fenced(text: str) -> str:
    return f"{_FENCE}\n{own_text(text)}\n{_FENCE}"
