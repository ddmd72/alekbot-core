"""The mode of a project: its append-only history entry and the one rule every entry point calls.

Waived on purpose (one concept, a few small pieces): `ProjectModeEntry` is one line of `Project.modes` (the history a
project keeps of the mode it was run in; the last entry is the current mode), and the functions beside it are the rule
creation, the set-mode change and the `$project` command all share, so a mode is checked in one place.

A mode says how the work on a project is run now and which playbook moments (`_for_<mode>`) the leading model gets. It
belongs to a type (`PROJECT_MODES` of `moment_vocabulary`; each value starts with its type's name), so the type word and the
mode can arrive as one word (`split_type_word`). A type that has modes requires one; a type without modes takes none.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional, Sequence

from pydantic import BaseModel, ConfigDict, field_validator

from .moment_vocabulary import MODE_DIMENSION, PROJECT_MODES


class ProjectModeEntry(BaseModel):
    """One entry of a project's mode history: the mode, the instant and session generation it took effect, and the
    code of the draft whose save confirmed it (None: the owner's own `$project` command)."""
    model_config = ConfigDict(extra="forbid", frozen=True)
    mode: str
    since: datetime
    generation: int
    proposal: Optional[str] = None

    @field_validator("mode")
    @classmethod
    def _mode(cls, value: str) -> str:
        if value not in PROJECT_MODES:
            raise ValueError(f"{value!r} is not a mode")
        return value

    @field_validator("generation")
    @classmethod
    def _generation(cls, value: int) -> int:
        if value < 0:
            raise ValueError("a generation is not negative")
        return value


def modes_of(project_type: str) -> tuple[str, ...]:
    """The modes of a type in vocabulary order; `()` for a type without modes or an unknown value."""
    return MODE_DIMENSION.groups.get(project_type, ())


def _a(word: str) -> str:
    """The word with its indefinite article: `an area`, `a goal`."""
    return f"{'an' if word[:1] in 'aeiou' else 'a'} {word}"


def mode_problem(project_type: str, mode: Optional[str]) -> Optional[str]:
    """The one-line refusal of a type and mode pair, or None when the pair is valid."""
    own = modes_of(project_type)
    listed = ", ".join(own or tuple(PROJECT_MODES))
    if mode is None:
        return f"{_a(project_type)} needs its mode: one of {listed}" if own else None
    if mode not in PROJECT_MODES:
        return f"{mode!r} is not a mode; one of {listed}"
    if not own:
        return f"{_a(project_type)} has no modes"
    if mode not in own:
        return f"{mode} is a mode of {_a(PROJECT_MODES[mode].type.value)}, not of {_a(project_type)}"
    return None


def modes_problem(project_type: str, modes: Sequence[ProjectModeEntry]) -> Optional[str]:
    """The one-line refusal of a mode history for a type, or None: every entry is a mode of the type, and the
    generations never decrease. A project's record and a subproject's entry both call it."""
    for entry in modes:
        if PROJECT_MODES[entry.mode].type.value != project_type:
            return f"mode {entry.mode} is not a mode of a {project_type}"
    generations = [entry.generation for entry in modes]
    if generations != sorted(generations):
        return "the generations of the mode history never decrease"
    return None


def split_type_word(word: str) -> tuple[str, Optional[str]]:
    """A `$project` type-position word: a mode value carries its type too, anything else is a type word alone."""
    if word in PROJECT_MODES:
        return PROJECT_MODES[word].type.value, word
    return word, None


def mode_line(entry: ProjectModeEntry, previous: Optional[str]) -> str:
    """The text of the fold's `[mode]` log line for a confirmed change: no draft code, since the owner may be quoted the
    line; one text per value of `previous` (None: the project's first mode)."""
    how = "the owner's press of a proposal" if entry.proposal else "the owner's command"
    was = f"was {previous}" if previous else "the project's first mode"
    return f"{entry.mode} ({was}), confirmed by {how}"
