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
    ANSWER_TITLE
    item_question(table, item) -> str
    render_ranking_input(request) -> str
    answer_instruction(request, wire_ids) -> str
"""
from __future__ import annotations

from collections.abc import Mapping

from .project_prompt import own_text
from .ranking import Decision, RankingItem, RankingRequest, RankingTable

# a ContextSection's own `title` is its heading (no constant)
ITEMS_HEADING = "ITEMS"
HISTORY_HEADING = "CONVERSATION HISTORY"
LAST_REPLY_HEADING = "LAST BOT REPLY"
OPEN_TURN_HEADING = "OWNER MESSAGE OF THIS TURN"
ALONGSIDE_HEADING = "OTHER NEW INPUT OF THIS RUN"
INPUT_HEADING = "CURRENT TURN INPUT"
NONE_YET = "(none yet)"
NOTE_LEAD = "the bot's own note on this reply: "
ANSWER_TITLE = "ANSWER"

_FENCE = "'''"


def item_question(table: RankingTable, item: RankingItem) -> str:
    """The one sentence an engine answers per item: the table's judgement, then the item's name in double quotes; an
    item with a question of its own is asked that."""
    return item.question or f'{table.judgement} "{item.name}".'


def render_ranking_input(request: RankingRequest) -> str:
    """The shared input both engines read, sections in this order, separated by one blank line: the context sections,
    ITEMS, CONVERSATION HISTORY, LAST BOT REPLY, OWNER MESSAGE OF THIS TURN (only when non-empty), OTHER NEW INPUT OF THIS RUN
    (only when the request has any), CURRENT TURN INPUT. ITEMS is left out when every item has a question of its own."""
    sections = [f"{section.title}\n{section.text}" for section in request.context]
    if _listed(request):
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


def _listed(request: RankingRequest) -> bool:
    return any(not item.question for table in request.tables for item in table.items)


def _items(request: RankingRequest) -> str:
    seen: dict[tuple[str, str], None] = {}
    for table in request.tables:
        for item in (i for i in table.items if not i.question):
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
        if turn.note:
            lines.append(f"{NOTE_LEAD}{own_text(turn.note)}")
    return "\n".join(lines)


def _fenced(text: str) -> str:
    return f"{_FENCE}\n{own_text(text)}\n{_FENCE}"


_ANSWER_INTRO = (
    "{title}\n"
    "Your answer is read by code, not by a person. For every id listed below code takes one number, keeps the items "
    "whose number is high enough, and passes those on for the purpose the sections before `{items}` describe. "
    "Only the numbers are used.\n"
    "\n"
    "Each id stands for one item of the `{items}` list and carries the question asked of that item about "
    "`{input}`. Each table below gives its scale: what each whole number means, from the lowest. Answer each id with "
    "the number of the grade that answers its question; a number between two whole numbers says the input lies between "
    "those two grades, nearer the closer one. Judge every item on its own: several may be high, and every one may be 0."
)
# The same for a request whose items each have a question of their own, and so stand in no list.
_ANSWER_INTRO_ASKED = (
    "{title}\n"
    "Your answer is read by code, not by a person. For every id listed below code takes one number, keeps the ids "
    "whose number is high enough, and passes those on for the purpose the sections above describe. Only the numbers "
    "are used.\n"
    "\n"
    "Each id carries one question. Each table below gives its scale: what each whole number means, from the lowest. "
    "Answer each id with the number of the grade that answers its question; a number between two whole numbers lies "
    "between those two grades, nearer the closer one. Judge every id on its own: several may be high, and every one may "
    "be 0."
)


def answer_instruction(request: RankingRequest, wire_ids: Mapping[tuple[str, str], str]) -> str:
    """The instruction an engine that writes its answer reads beside `render_ranking_input(request)`: what the answer
    is for, how to grade, then per table its scale and the ids to answer, each with `item_question(table, item)`.
    `wire_ids`: (table key, item key) -> the id the answer uses. Every item of every table must have an id.
    Raises ValueError for an item without an id or a table that does not grade each item."""
    intro = _ANSWER_INTRO if _listed(request) else _ANSWER_INTRO_ASKED
    blocks = [intro.format(title=ANSWER_TITLE, items=ITEMS_HEADING, input=INPUT_HEADING)]
    for position, table in enumerate(request.tables, start=1):
        if table.decision is not Decision.GRADE_EACH:
            raise ValueError(f"table {table.key!r} does not grade each item; it has no scale to answer on")
        lines = [f"TABLE {position}: a number from 0 to {len(table.grades) - 1}"]
        lines.extend(f"{number}: {grade}" for number, grade in enumerate(table.grades))
        lines.append("Ids:")
        for item in table.items:
            wire_id = wire_ids.get((table.key, item.key))
            if wire_id is None:
                raise ValueError(f"item {item.key!r} of table {table.key!r} has no answer id")
            lines.append(f"- {wire_id}: {item_question(table, item)}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)
