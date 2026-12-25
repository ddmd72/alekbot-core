"""The delegate tool of a project type with a room of its own (decisions/course_own_room.md): the same tool Smart has
everywhere, `delegate_to_specialist` with `intent`, `query` and `context`, told in far fewer words.

Smart's ordinary declaration (`BaseAgent._build_delegate_tool_declaration`) carries every intent's whole description and
every context field, and the prompt beside it the rules of wording a brief. In a course no lesson hands work over, so
here the tool names each specialist once: what is ready to call with the line it has here, and, for the rest, the
hand-over text (a skill, `src/skills/smart/hand-over-*`) that holds the specialist's own description, its fields and how
to word its brief. Only `context` fields of the ready ones are declared; the others are named in those texts.

The text comes from the project's type and the intents the user is offered, never from who runs the turn: the tool list
is part of the generation's cached prefix. An intent that is not offered leaves its line; a family with none left goes
whole. The coordinator stays the enforcement, so a text that still describes a turned-off intent opens nothing.

Public interface:
    HAND_OVER_SKILLS                                the texts the tool names, which the catalogue does not list again
    hand_over_intents() -> tuple of intent names    every intent the tool can offer, in its order, each once
    build_hand_over_tool_declaration(offered) -> dict
"""
from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Collection, Dict, FrozenSet, Tuple

from ..domain.intent_access_texts import no_intents_line


def _intent(head: str) -> str:
    return head.split(" ", 1)[0]


def _named(heads: Tuple[str, ...], offered: Collection[str]) -> str:
    return ", ".join(head for head in heads if _intent(head) in offered)


@dataclass(frozen=True)
class _Line:
    """Specialists that need no text before their first call, with what the model must know of them."""

    heads: Tuple[str, ...]      # each an intent's name, with a few words on it where the name alone says too little
    text: str


@dataclass(frozen=True)
class _Family:
    """Specialists whose briefing one hand-over text holds."""

    skill: str
    heads: Tuple[str, ...]      # as `_Line.heads`


_INTRO = (
    "Hands a piece of work to a specialist: another model that sees only what you write here and gives its result "
    "back to you. No lesson needs one. They are here because the learner may ask in this room for something of their "
    "own, and because a plan may need a fact you must not invent. `intent` names the specialist, exactly as written "
    "below. `query` is the whole brief in words, with everything it needs from this talk, in English unless its line "
    "or text says otherwise. `context` holds the fields a line or a text names. A result is material for you: what "
    "it means for the learner you say yourself."
)

_BRIEFED_HEAD = (
    "Briefed by a text: load it with use_skill before the first hand-over of its kind, unless it stands in the talk "
    "above. It says what each specialist needs and which `context` fields it takes. A brief written without it tends "
    "to come back with a question, and the learner waits twice."
)

_READY: Tuple[_Line, ...] = (
    _Line(("search_memory",),
          "what the learner has told the assistant outside this course: their life, people, places, plans, past. The "
          "search reads `context.queries` alone. Nothing found means nothing is stored; it is no error."),
    _Line(("search_web",),
          "the open web as it is now: news, prices, places near by, routes, documentation. One clear question that "
          "stands on its own, with nothing personal about the learner in it."),
    _Line(("fetch_url",),
          "one page, its address in `context.url`; `query` says what to find on it."),
    _Line(("compute_datetime",),
          "dates, weekdays, ages, time zones, days until something. It knows the present moment, but no holidays or "
          "events."),
    _Line(("compute_math", "compute_finance", "compute (statistics, scores, any other numbers)"),
          "exact working out of what you give them; they look nothing up, no rates or prices either."),
    _Line(("open_file",),
          "a file from this talk or this project, brought to you to read, not sent to the learner: "
          "`context.file_ref`, the name its [File: …] label shows, or workspace:projects/<project>/files/<name>."),
    _Line(("manage_self_reminders",),
          "sets, changes, lists and stops reminders that fire on their own. Their request in words, the whole "
          "schedule in one, however it repeats. A reminder about the course takes `context.about_this_project` true "
          "and comes back to this room; one about anything else goes in a call of its own, without it. If its run "
          "works from a file, `context.workspace_file` is the path."),
    _Line(("manage_user_tasks",),
          "the learner's own to-do list. The brief in the language you speak with them, with every date and time as "
          "they said it."),
    _Line(("user_guide",),
          "everything this assistant can do and how to set it up, a very long text; for when they ask about that."),
)

_FAMILIES: Tuple[_Family, ...] = (
    _Family("hand-over-files",
            ("work_with_drive_files (their own drive: find, read, keep, move, delete files)",
             "send_file_to_user (send them a file here)", "delete_file (a file of this chat)")),
    _Family("hand-over-mail", ("search_emails", "get_email_details", "open_email_attachment")),
    _Family("hand-over-making",
            ("create_document", "create_pdf", "create_html_page", "generate_image", "edit_image", "generate_video",
             "edit_video")),
    _Family("hand-over-projects",
            ("manage_project (their projects, this one's setup included)",
             "work_with_external_tasks (work given to a program outside this chat)")),
)

_PARAMETERS: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "intent": {
            "type": "string",
            "description": (
                "Which specialist takes the work: a name copied exactly from this tool's description. The "
                "`hand-over-…` names are texts to load, not specialists."
            ),
        },
        "query": {
            "type": "string",
            "description": (
                "The brief itself, in words. Never a JSON object of arguments."
            ),
        },
        "context": {
            "type": "object",
            "description": (
                "The fields the specialist takes beside the brief. Those of the ones ready to call are named here; "
                "any other field is given by the name and in the form its text says."
            ),
            "properties": {
                "queries": {
                    "type": "array",
                    "items": {
                        "type": "string",
                    },
                    "description": (
                        "search_memory only, and required there: one to four phrases in English, the most important "
                        "first. A record is one short statement about one matter, so write each phrase like such a "
                        "statement, about one person, one action, one place or time; several matters, or several "
                        "sides of one, take a phrase each. The search never sees this talk: write the person, place "
                        'or date and not "he", "there" or "last time", say "the user" for the learner, and put in '
                        "only what you know, since a guessed detail leads to the wrong records. Asked for more on "
                        "the same matter, send phrases for the sides the first results left out."
                    ),
                },
                "url": {
                    "type": "string",
                    "description": "fetch_url: the full address of the page.",
                },
                "file_ref": {
                    "type": "string",
                    "description": (
                        "The ref exactly as its label shows it: a [File: …] name, email:…, drive:…, skill:…, "
                        "workspace:…"
                    ),
                },
                "about_this_project": {
                    "type": "boolean",
                    "description": (
                        "manage_self_reminders, when it creates one: true makes every reminder of this call the "
                        "course's own, firing in this room. Left out, it fires in the learner's main chat."
                    ),
                },
                "workspace_file": {
                    "type": "string",
                    "description": (
                        "manage_self_reminders: the workspace path of the file the reminder's run works from; for a "
                        "reminder of this course, in this project's folder. \"remove\" takes it off."
                    ),
                },
            },
        },
    },
    "required": ["intent", "query"],
}

HAND_OVER_SKILLS: FrozenSet[str] = frozenset(family.skill for family in _FAMILIES)


def hand_over_intents() -> Tuple[str, ...]:
    """Every intent the tool can offer, in its order."""
    return tuple(_intent(head) for part in (*_READY, *_FAMILIES) for head in part.heads)


def build_hand_over_tool_declaration(offered: Collection[str]) -> Dict[str, Any]:
    """The declaration for the intents named in `offered` (`SmartResponseAgent._offered_intents`)."""
    ready = [f"- {_named(line.heads, offered)}: {line.text}" for line in _READY if _named(line.heads, offered)]
    briefed = [f"- `{f.skill}`: {_named(f.heads, offered)}" for f in _FAMILIES if _named(f.heads, offered)]
    parts = [_INTRO]
    if ready:
        parts.append("\n".join(["Ready to call:", *ready]))
    if briefed:
        parts.append("\n".join([_BRIEFED_HEAD, *briefed]))
    if not ready and not briefed:
        parts.append(no_intents_line())
    return {"name": "delegate_to_specialist", "description": "\n\n".join(parts),
            "parameters": copy.deepcopy(_PARAMETERS)}
