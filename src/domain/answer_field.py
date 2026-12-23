"""A project type's own key in the answer object (decisions/project_type_answer_key.md). Pure: stdlib and domain.

Every reply of a project run is one JSON object: the reply's own keys, then the three of the turn note
(`domain/turn_note.py`). A project type may ask for keys of its own beside them, which code reads when the run ends.
The type declares each one as an `AnswerField` (a name and what the model is told of it), per type and never per
project: the answer's form is part of the generation's cached prefix, so it is one form for every run kind of every
project of the type (`ProjectRunHooks.answer_fields`, `domain/coaching_hooks.py`).

The key reaches the model twice, as the turn note's keys do: in the response schema (`answer_field_schema`, required
and never empty) and in the system prompt (`render_answer_fields`), because a provider that returns its answer as one
string once tools are in play never shows the model the schema. The text below is part of the prefix: the description
is in the schema, so changing it rebuilds a stored prefix by itself, while a change of the block's own wording raises
`PREFIX_VERSION` (`services/project_prefix_service.py`).

At the run's end the type's hook is told of each declared key what came of it (`FieldAnswer`):

| Outcome | When |
|---|---|
| `GIVEN` | the reply carried it: `value`, scrubbed of the turn's key as the note is |
| `MISSING` | a reply went out without it: absent, not a string, blank, or the answer's JSON could not be read |
| `NO_REPLY` | the run gave no reply: it ended silently, failed, only dispatched work, or another provider took it over |
| `NOT_ASKED` | the request the run sent did not ask for it: its generation's stored prefix predates the key |

The core stores the value nowhere of its own: what becomes of it is the hook's to decide. The model's own answer, kept
as it was sent in a turn's native items (NATIVE_TURN_HISTORY_RFC), holds the key as it holds the turn note.

The module holds the key, what came of it and its texts on purpose (one concept), waiving the one-public-class rule.

Public interface:
    ANSWER_OBJECT_KEYS                                  the names a type's key may not take
    AnswerField(name, description)                      raises ValueError on a name that cannot be used
    AnswerOutcome, FieldAnswer(outcome, value)
    check_answer_fields(fields)                         raises ValueError on a name declared twice
    answer_field_schema(field) -> dict
    render_answer_fields(fields) -> str                 the system prompt's block
    values_from_answer(answer, fields) -> {name: value}
    field_answers(fields, asked, values) -> {name: FieldAnswer}
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import Any, Collection, Dict, FrozenSet, Iterable, Mapping, Optional, Sequence

from .turn_note import NOTE_KEYS

# Every name the answer object, or the reader of it, already gives a meaning: the reply's own keys, the turn note's,
# and the two the parser knows besides (`utils/llm_response_parser.py`: `response` holds the whole answer on one
# provider, `history_summary` is an older name of the summary). A guard test compares them with the project schema.
ANSWER_OBJECT_KEYS: FrozenSet[str] = frozenset({
    "full_response", "response_summary", "rich_content", "link_list", "response", "history_summary", *NOTE_KEYS})
_NAME = re.compile(r"[a-z][a-z0-9_]*")


@dataclass(frozen=True)
class AnswerField:
    """One key a project type adds to the answer object: its name (lower case, digits and underscores) and its
    description, the text the model reads: what the value is for, how code uses it, what to write, and what to write
    when nothing is due, since the key is required in every answer. Refused when it is built, so at startup."""

    name: str
    description: str

    def __post_init__(self) -> None:
        if not _NAME.fullmatch(self.name):
            raise ValueError(f"answer key {self.name!r}: a name is lower-case letters, digits and underscores")
        if self.name in ANSWER_OBJECT_KEYS:
            raise ValueError(f"answer key {self.name!r} is already in use in the answer object")
        if not self.description.strip():
            raise ValueError(f"answer key {self.name!r} has no description")


class AnswerOutcome(str, Enum):
    """What came of a declared key in one run (module docstring)."""

    GIVEN = "given"
    MISSING = "missing"
    NO_REPLY = "no_reply"
    NOT_ASKED = "not_asked"


@dataclass(frozen=True)
class FieldAnswer:
    """One declared key at a run's end: its outcome, and its value when it was given ("" otherwise). The value is the
    model's text, of any length and form: the hook cuts it and checks it before it uses or stores it."""

    outcome: AnswerOutcome
    value: str = ""


def check_answer_fields(fields: Iterable[AnswerField]) -> None:
    """Refuse one type's keys when a name is declared twice (the kernel's part and the type's own, joined)."""
    seen = set()
    for field in fields:
        if field.name in seen:
            raise ValueError(f"answer key {field.name!r} is declared twice")
        seen.add(field.name)


def answer_field_schema(field: AnswerField) -> Dict[str, Any]:
    """The key's property in the response schema: the turn note's form, a string that is never empty."""
    return {"type": "string", "minLength": 1, "description": field.description}


_BLOCK_LEAD = f"""\
    // Your answer in this project has more keys than output_schema lists. output_schema describes the answer of any
    // project; the work of this one also needs what the keys below hold. Code reads them from your answer once your
    // turn has ended, and nothing else tells it what they say: a key you leave out is lost to that work. The owner does
    // not see them, so what the owner has to know belongs in full_response.
    // Put each key in the one answer object you send, as a key of its own beside {", ".join(NOTE_KEYS[:-1])}
    // and {NOTE_KEYS[-1]}: never outside that object and never as text inside another key. Each is a string, required
    // in every answer and never empty; its own text says what to write, also when nothing is due. Write its text
    // without double quotes: one inside it can break the object, and the owner is then sent the raw object instead of
    // your reply. When you end your turn with no reply, still send the whole object, with full_response empty, so that
    // code can tell a silence you chose from an answer that lost its text."""


def render_answer_fields(fields: Sequence[AnswerField]) -> str:
    """The system prompt's block for the type's keys, "" for none."""
    if not fields:
        return ""
    keys = "\n".join(f'    {f.name}: """{f.description.strip()}"""' for f in fields)
    return f"project_answer_keys {{\n{_BLOCK_LEAD}\n{keys}\n}}"


def values_from_answer(answer: Mapping[str, Any], fields: Iterable[AnswerField]) -> Dict[str, str]:
    """The declared keys a parsed answer object carries, as written; one that is absent, not a string or blank is left
    out. Each key is read alone: a missing one costs neither another key nor the turn note."""
    found = {f.name: answer.get(f.name) for f in fields}
    return {name: value for name, value in found.items() if isinstance(value, str) and value.strip()}


def field_answers(fields: Iterable[AnswerField], asked: Optional[Collection[str]],
                  values: Optional[Mapping[str, str]]) -> Dict[str, FieldAnswer]:
    """What came of each declared key. `asked`: the names the request the run sent asked for (None: the run ended
    before its request was known). `values`: the reply's keys, scrubbed; None: the run gave no reply."""
    def outcome(name: str) -> FieldAnswer:
        if asked is not None and name not in asked:
            return FieldAnswer(AnswerOutcome.NOT_ASKED)
        if values is None:
            return FieldAnswer(AnswerOutcome.NO_REPLY)
        value = values.get(name, "")
        return FieldAnswer(AnswerOutcome.GIVEN, value) if value.strip() else FieldAnswer(AnswerOutcome.MISSING)
    return {f.name: outcome(f.name) for f in fields}
