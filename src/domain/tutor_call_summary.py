"""What a bound tutor call's summarizer returns, checked by code, and the inbox text it becomes (alek-ops
`designs/learning_type_build_plan.md` §4). Pure: stdlib and domain.

The summarizer (profile `lelik_summarizer_tutor_project`) reads the call and returns one object with required fields:
active minutes by part; per word `used`, `prompted` or `failed`; the learner's lines of step 2 and step 10 verbatim and
the task given in step 10; what the learner could not say. A model's output is not trusted to be whole: code checks each
field and a field that is missing or malformed marks the item `incomplete: <field>`; nothing is dropped and nothing is
filled in. The project's own run later records the results with `learner_record`; this text only reports.

The item is the sender's judgement, never the owner's words: the summarizer is a model reading a transcript. The inbox
shows an item's text inside its untrusted wrapper, and the learner's lines are quoted in it as heard.

Public interface:
    TUTOR_SUMMARY_FIELDS, WORD_STATES, INCOMPLETE
    TUTOR_SUMMARY_HEADER                                         model text: what the item is and what to do with it
    TutorCallSummary(minutes, words, step_2, step_10, task, could_not_say, incomplete)
    check_tutor_summary(raw) -> TutorCallSummary
    render_summary_text(summary, max_chars) -> str
"""
from dataclasses import dataclass
from typing import Any, List, Mapping, Optional, Tuple

# Short on purpose: the header is part of the item's text and its length cap (the fields must fit after it); how the
# results are recorded is the Learning type's SKILL.md.
TUTOR_SUMMARY_HEADER = (
    "Report of a tutor call with Lelik, written by a model from the call's transcript: an account of the call, not the "
    "learner's own words, with their lines as heard. Record its results with learner_record on this turn.")
INCOMPLETE = "incomplete"
WORD_STATES = ("used", "prompted", "failed")
F_MINUTES, F_WORDS, F_STEP_2, F_STEP_10, F_TASK, F_COULD_NOT = (
    "active_minutes", "words", "step_2_verbatim", "step_10_verbatim", "task", "could_not_say")
TUTOR_SUMMARY_FIELDS = (F_MINUTES, F_WORDS, F_STEP_2, F_STEP_10, F_TASK, F_COULD_NOT)
_VERBATIM_MAX = 400


@dataclass(frozen=True)
class TutorCallSummary:
    """The checked result. A field that was missing or malformed is None (a list: empty) and named in `incomplete`;
    a word entry that was malformed is named there as `words[<position>]` and left out of `words`."""
    minutes: Optional[Mapping[str, float]]
    words: Tuple[Tuple[str, str], ...]          # (word, state)
    step_2: Optional[str]
    step_10: Optional[str]
    task: Optional[str]
    could_not_say: Tuple[str, ...]
    incomplete: Tuple[str, ...]


def _text(value: Any) -> Optional[str]:
    return value.strip() if isinstance(value, str) and value.strip() else None


def check_tutor_summary(raw: Any) -> TutorCallSummary:
    data = raw if isinstance(raw, Mapping) else {}
    missing: List[str] = []

    minutes: Optional[Mapping[str, float]] = None
    given = data.get(F_MINUTES)
    if isinstance(given, Mapping) and given and all(
            isinstance(k, str) and isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0
            for k, v in given.items()):
        minutes = dict(given)
    else:
        missing.append(F_MINUTES)

    words: List[Tuple[str, str]] = []
    listed = data.get(F_WORDS)
    if isinstance(listed, list):
        for position, entry in enumerate(listed):
            word = _text(entry.get("word")) if isinstance(entry, Mapping) else None
            state = _text(entry.get("state")) if isinstance(entry, Mapping) else None
            if word is not None and state in WORD_STATES:
                words.append((word, state))
            else:
                missing.append(f"{F_WORDS}[{position}]")
    else:
        missing.append(F_WORDS)

    texts = {name: _text(data.get(name)) for name in (F_STEP_2, F_STEP_10, F_TASK)}
    missing += [name for name, value in texts.items() if value is None]

    could: List[str] = []
    said = data.get(F_COULD_NOT)
    if isinstance(said, list) and all(isinstance(item, str) for item in said):
        could = [item.strip() for item in said if item.strip()]
    else:
        missing.append(F_COULD_NOT)

    return TutorCallSummary(minutes=minutes, words=tuple(words), step_2=texts[F_STEP_2], step_10=texts[F_STEP_10],
                            task=texts[F_TASK], could_not_say=tuple(could), incomplete=tuple(missing))


def _cut(text: str) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= _VERBATIM_MAX else flat[:_VERBATIM_MAX].rstrip() + "..."


def _minutes(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else f"{value:.1f}"


def render_summary_text(summary: TutorCallSummary, max_chars: int) -> str:
    """The item's text: one line per field, an unreadable field as `<field>: incomplete`, the whole within `max_chars`
    (the incomplete line is written first, so a cut takes the tail, never the mark)."""
    lines = [TUTOR_SUMMARY_HEADER]
    if summary.incomplete:
        lines.append(f"{INCOMPLETE}: {', '.join(summary.incomplete)}")
    lines.append("active_minutes: " + (", ".join(f"{part} {_minutes(v)}" for part, v in summary.minutes.items())
                                       if summary.minutes is not None else INCOMPLETE))
    for state in WORD_STATES:
        names = [word for word, got in summary.words if got == state]
        if names:
            lines.append(f"{state}: " + ", ".join(names))
    for name, value in ((F_STEP_2, summary.step_2), (F_STEP_10, summary.step_10), (F_TASK, summary.task)):
        lines.append(f"{name}: " + (_cut(value) if value is not None else INCOMPLETE))
    if F_COULD_NOT in summary.incomplete:
        lines.append(f"{F_COULD_NOT}: {INCOMPLETE}")
    else:
        lines.append(f"{F_COULD_NOT}: " + (", ".join(summary.could_not_say) if summary.could_not_say else "none"))
    text = "\n".join(lines)
    return text if len(text) <= max_chars else text[:max_chars - 3].rstrip() + "..."
