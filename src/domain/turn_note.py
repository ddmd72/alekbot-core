"""The bot's note on its own reply in a project (alek-ops `designs/learning_state_layer.md` v0.3 §3, widened to every
project by the owner). Pure: stdlib and pydantic only.

Every reply of a project run carries three required, never-empty strings in its answer object, beside
`full_response`: what this reply did and why, what answer it expects from the owner and what that will show, and what
comes next from it (`NOTE_KEYS`, described to the model by `NOTE_DESCRIPTIONS`; the answer token that carries the keys
holds the same text, and a guard test checks that the token names the three keys and keeps its structure). The descriptions are generic: a type's own text (the
Learning type's) adds what the note means in its work. Code keeps only the latest note, on the project's record
(`Project.turn_note`; a type whose hints stay in the talk keeps each one beside its turn too, `turn_note_render.kept_note`),
and shows it to the bot at its next run, so a piece of work that spans several of the owner's
messages keeps its reason and its next step across turns and folds. The turn's plain-text history (own words, answer)
goes without it; a turn's native items hold the model's answer as sent, the note in it (NATIVE_TURN_HISTORY_RFC).

- `ReplyNote`: the three strings as one reply carried them; `note_from_answer` reads them from a parsed answer object
  (None when any is missing, not a string or blank after trimming: the reply carried no note).
- `TurnNote`: the stored latest note: the reply's three strings, the start mark of the run that wrote it
  (`run_started_at`), and `missed_at`, the start mark of the latest later run whose reply was stored with no note (None
  once a newer note is stored). No turn seq: which turns a fold keeps verbatim is the fold model's choice, never forced by the
  note.
- `note_after_silence`: a run that may end with no reply and did (a reminder, the day's message of a programme) also
  wrote a note: why it stayed silent. It is kept apart (`ProjectStorePort.keep_silent_note`), since the owner has seen
  nothing of that run: the note on the reply they may still answer stays as it is. `standing_silence`: it stands until a
  run that started later has a reply stored, or the owner's `$new`. That is told when it is read, from what the record
  holds anyway, so storing a reply does nothing for it. The record speaks of a reply that carried no note only as one
  that missed its note (`missed_at`): in a project that holds no turn note such a reply ends no silence.
- `note_after_reply`: what a stored reply does to the stored note, decided in the store's append transaction on the
  record it read (the run that started later keeps the latest note: two quick messages, or a background run racing an
  owner turn, never let an older run's note replace a newer one). It never raises: the note is never a reason to fail
  the turn. Each part is cut to `NOTE_PART_MAX_CHARS`, between words; a note that does not validate (a blank part)
  counts as no note, so the stored one is marked missed.

The module holds the note's keys, the note as a reply carried it and as stored on purpose (one concept), waiving the
one-public-class rule.

Public interface:
    NOTE_KEYS, NOTE_DESCRIPTIONS, NOTE_PART_MAX_CHARS
    ReplyNote(reply_purpose, expected_answer, next_step)
    TurnNote(ReplyNote + run_started_at, missed_at)
    note_from_answer(answer) -> Optional[ReplyNote]
    note_after_reply(stored, note, run_started_at) -> Optional[TurnNote]
    note_after_silence(reply, silent, note, run_started_at) -> Optional[TurnNote]
    standing_silence(silent, reply, cleared_at) -> Optional[TurnNote]
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Final, Mapping, Optional, Tuple

from pydantic import BaseModel, ConfigDict, ValidationError, field_validator

from .code_signal import cut_at_word

REPLY_PURPOSE: Final[str] = "reply_purpose"
EXPECTED_ANSWER: Final[str] = "expected_answer"
NEXT_STEP: Final[str] = "next_step"
NOTE_KEYS: Final[Tuple[str, str, str]] = (REPLY_PURPOSE, EXPECTED_ANSWER, NEXT_STEP)
# The most characters of one part the record keeps (alek-ops `designs/learning_state_layer.md` §2.1: the state renders
# each part on one line of at most this many). A longer part is cut to it, between words, where the note is stored, never
# refused. The model is told a length it can keep to, in words: as many as usually fit.
NOTE_PART_MAX_CHARS: Final[int] = 400

# What the model reads for each key, for any project (owner 2026-12-19): each part speaks only of this reply, what it
# did and why, what answer it expects and what that will show, what comes next from it; never a list of the project's
# work in progress. Built from the probed Learning text (alek-ops `designs/learning_state_layer.md` §3.1). The answer
# token that carries the keys holds the same three lines, and a guard test checks that the token names the three keys
# and keeps its structure; a change here is a change of the model's contract and goes to the token too.
_NOTE_LEAD: Final[str] = (
    "Your own note on this reply, one of three parts. Code keeps the three parts of your latest answer and shows them "
    "to you at your next turn in this project, so you know why you sent this reply and what you meant to do next: the "
    "history before it may have been condensed. When you end the turn with no reply, the note says why. The owner does not see the note. ")
_NOTE_END: Final[str] = "Up to 50 words: the rest is cut off. Required on every turn and never empty."
NOTE_DESCRIPTIONS: Final[Mapping[str, str]] = {
    REPLY_PURPOSE: _NOTE_LEAD + (
        "This part says what this reply did and why. Write it from what the reply actually does, not from what you "
        "meant to do. " + _NOTE_END),
    EXPECTED_ANSWER: _NOTE_LEAD + (
        "This part says what answer you expect from the owner to this reply and what that answer will show you. When "
        "the reply asks for nothing, say so and what you expect the owner to do instead. " + _NOTE_END),
    NEXT_STEP: _NOTE_LEAD + (
        "This part says what comes next from this reply: what you will do once the owner answers it. When nothing comes "
        "next from it, say so. " + _NOTE_END),
}


class ReplyNote(BaseModel):
    """The three parts of the note one reply carried, each a non-blank string (`note_from_answer` is the check)."""
    model_config = ConfigDict(extra="forbid", frozen=True)
    reply_purpose: str
    expected_answer: str
    next_step: str

    @field_validator(REPLY_PURPOSE, EXPECTED_ANSWER, NEXT_STEP)
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("a note part is never blank")
        return value


class TurnNote(ReplyNote):
    """The latest note kept on a project's record (module docstring). Written by the store's append transaction
    (`ProjectStorePort.append_turn`), as one map; removed only by the owner's `$new` (`clear_turn_note`)."""
    run_started_at: datetime
    missed_at: Optional[datetime] = None

    @property
    def latest_reply_at(self) -> datetime:
        """The start mark of the latest run whose reply this record speaks of: the run that missed its note when one
        did since, else the run that wrote the note."""
        return self.missed_at if self.missed_at is not None and _utc(self.missed_at) > _utc(self.run_started_at) \
            else self.run_started_at


def note_from_answer(answer: Mapping[str, Any]) -> Optional[ReplyNote]:
    """The note a parsed answer object carries, or None when it carries none: a key missing, not a string, or blank
    after trimming. The strings are kept as written."""
    values = [answer.get(key) for key in NOTE_KEYS]
    if not all(isinstance(value, str) and value.strip() for value in values):
        return None
    return ReplyNote(reply_purpose=values[0], expected_answer=values[1], next_step=values[2])


def note_after_reply(stored: Optional[TurnNote], note: Optional[ReplyNote],
                     run_started_at: datetime) -> Optional[TurnNote]:
    """The stored note after a run's reply was stored, or None when the record keeps what it holds. Only a run that
    started no earlier than the latest reply the record speaks of (`latest_reply_at`) changes it: a reply with a note
    replaces the record (no miss), each part cut to `NOTE_PART_MAX_CHARS`; a reply without one, or with one that does
    not validate (a blank part), marks the stored note missed from this run (`missed_at`). With no stored note, a reply
    without one leaves nothing to mark. Every value is built by the validating constructor; nothing here raises."""
    if stored is not None and _utc(run_started_at) < _utc(stored.latest_reply_at):
        return None
    if note is not None:
        built = _built(**{key: _cut(getattr(note, key, None)) for key in NOTE_KEYS}, run_started_at=run_started_at)
        if built is not None:
            return built
    if stored is None:
        return None
    return _built(**{**stored.model_dump(), "missed_at": run_started_at})


def note_after_silence(reply: Optional[TurnNote], silent: Optional[TurnNote], note: ReplyNote,
                       run_started_at: datetime) -> Optional[TurnNote]:
    """The note to keep of a run that ended with no reply, or None when the record keeps what it holds: a run that
    started later has a reply stored (`reply`) or stayed silent too (`silent`), or the note does not validate. A silent
    run without a note leaves what stands: it is no reply that missed one."""
    later = [n.latest_reply_at for n in (reply, silent) if n is not None]
    if any(_utc(run_started_at) < _utc(at) for at in later):
        return None
    return _built(**{key: _cut(getattr(note, key, None)) for key in NOTE_KEYS}, run_started_at=run_started_at)


def standing_silence(silent: Optional[TurnNote], reply: Optional[TurnNote],
                     cleared_at: Optional[datetime]) -> Optional[TurnNote]:
    """`silent` while it stands: None once a run that started no earlier has a reply on record (`reply`), or the owner's
    `$new` came after it (`cleared_at`)."""
    if silent is None:
        return None
    since = [at for at in (reply.latest_reply_at if reply is not None else None, cleared_at) if at is not None]
    return None if any(_utc(at) >= _utc(silent.run_started_at) for at in since) else silent


def _cut(part: Any) -> Any:
    """A string part over `NOTE_PART_MAX_CHARS` cut to it between words; anything else as it is (the constructor refuses
    what is no string)."""
    return cut_at_word(part, NOTE_PART_MAX_CHARS) if isinstance(part, str) and len(part) > NOTE_PART_MAX_CHARS else part


def _built(**fields: Any) -> Optional[TurnNote]:
    """`TurnNote(**fields)`, or None when the fields do not validate."""
    try:
        return TurnNote(**fields)
    except ValidationError:
        return None


def _utc(at: datetime) -> datetime:
    """A naive instant read as UTC (a stored mark is UTC), so an aware and a naive one compare."""
    return at.replace(tzinfo=timezone.utc) if at.tzinfo is None else at
