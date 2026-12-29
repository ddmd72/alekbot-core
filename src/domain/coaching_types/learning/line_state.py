"""How each thing of the next line stands with this learner (COACHING_PLATFORM_RFC §5.3.4; `Views.line_state`). Pure.

Whoever plans a lesson decides of each thing its line names whether to teach it, bring it back, only use it, have it said aloud
or leave it out. The kernel's count under the line tells only what the line's own lessons brought, and the pages have to be opened;
planned from an id alone, a phrase missed in other lessons passes for one never tried (`decisions/learning_line_state.md`). So what is on
record of each thing stands here, by its id and the pack's name, as facts: no advice, no ranking, and nothing the line does not name.

| Of | It says |
|---|---|
| a form, phrase, sound or spelling rule | writing and speaking apart, always; another skill where something is on record. In each the label with the day it was last written, and the corner not seen of one held in part; the days it came right and wrong, the newest first, with the learner's words of the last wrong day |
| a can-do | its value with that day; the days it was managed alone, with help, and not, in the skill they were of |
| a check task | the days it was answered, and the last score |

- **An answer** is a verdict, an error, an attempt, a step of the unit's task, a check task, or a whole piece (`learning:sample`). It is of
  what its fields name, an error or a verdict also of the item its typical mistake belongs to; one whose fields name nothing is of what it is
  `about`, and so is an error whose typical mistake belongs to no item. Withdrawn and replaced records never reach this module (`projection.in_force`).
- **On one day both right and wrong**, in one skill: which came last is said. Answers of one message or one call
  share an instant, and their records are numbered as they were noted: there the place in the talk decides (`EvidenceSource.span`), and
  where that is not known nothing is said of the last. A whole piece is
  told apart, since the coach noted what it shows and judged nothing of the item: with help or not, and whether it was noted for the
  item's typical mistake, which is no use of it that went well.
- **What was not read** is said to be not computed: all of it when a read is missing or failed, a mark alone when only some
  documents of the marks could not be shown (`PageExtra.partly`), since nobody knows then which.
- **"nothing on record"** is said of a thing with no answer and no label in any skill. The answers are read `LOOKBACK_DAYS` back: in an older
  course the head says from which day, and the thing is said to have nothing since.
- **Its length.** At most `LINE_STATE_MAX` characters in the chat, its line end counted, whatever the line holds, since the kernel never
  cuts it and makes no more room than that: all things are
  shortened alike, step by step (`_STEPS`): fewer days, and how many more there are; then shorter words and names. Where that does
  not do, the things with nothing on record are named together, and those whose answers have no room by their ids. On `client/now.md` nothing is shortened.
- **Silent** in an intake, which finds out and teaches nothing, and in a course whose language has no pack.

Public interface:
    LINE_READS                                      the labels and can-do values of the next line and the whole pieces of the
                                                    look-back, beside a chat's other reads
    LineState(things)(facts, line, uncut) -> str    `line`: the fields of the plan's line
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Dict, Final, Iterable, List, Mapping, Optional, Sequence, Tuple

from ...code_signal import cut_at_word, signal_value
from ...coaching.api import LINE_STATE_MAX, LOOKBACK_DAYS, EvidenceRecord, Facts, PageExtra, PageRead, PageSource, ValueRecord
from .assessment import assessment_going_on
from .brick_label import CORNER
from .card_facts import whole
from .lesson_rule import IN_PART, LESSON_THINGS, CourseThings, item_labels
from .pages import CAN_DOS_PAGE, ITEMS_FOLDER, NO_CORNER
from .vocabulary import CAN_DO, CAN_DO_ATTEMPT, CHECK_TASK, ERROR, ITEM_LABEL, SAMPLE, SKILLS, TASK_STEP, VERDICT


def _item_keys(line: Mapping[str, Any]) -> Tuple[str, ...]:
    return tuple(key for item in line.get("items") or () for key in item_labels(item))


def _can_do_keys(line: Mapping[str, Any]) -> Tuple[str, ...]:
    return tuple(line.get("can_dos") or ())


LINE_READS: Final[Tuple[PageRead, ...]] = (PageRead(PageSource.LINE_VALUES, ITEM_LABEL, line_keys=_item_keys),
                                           PageRead(PageSource.LINE_VALUES, CAN_DO, line_keys=_can_do_keys),
                                           PageRead(PageSource.LINE_EVIDENCE, SAMPLE, days=LOOKBACK_DAYS))
_VALUES, _PIECES = LINE_READS[:2], LINE_READS[2]
# The kernel reads the answers back to the look-back in every chat; the whole pieces, which others read of two weeks, are read apart.
_ANSWERS: Final[Tuple[str, ...]] = (VERDICT, ERROR, CAN_DO_ATTEMPT, TASK_STEP, CHECK_TASK, _PIECES.answer)
_ALWAYS: Final[Tuple[str, ...]] = ("writing", "speaking")          # of an item: said also where there is nothing
_NO_SKILL: Final[str] = "skill not noted"
_RIGHT, _WRONG, _FAILED = "right", "wrong", "not managed"
_PIECES_SAID: Final[Mapping[Tuple[bool, bool], str]] = {        # (noted for its typical mistake, with help)
    (False, False): "in a whole piece", (False, True): "in a whole piece, with help",
    (True, False): "its typical mistake noted in a whole piece", (True, True): "its typical mistake noted in a whole piece, with help"}
_MARK_UNREAD: Final[str] = "mark not computed"
_A_CORNER: Final[str] = "a corner not seen yet"
_ATTEMPT: Final[Mapping[str, str]] = {"alone": "managed alone", "with_help": "managed with help", "not_done": _FAILED}
_ORDER: Final[Tuple[str, ...]] = (_RIGHT, _WRONG, *_ATTEMPT.values(), "answered", *_PIECES_SAID.values())
_YEAR_FROM: Final[int] = 300                # days back from which a day is said with its year
_HEAD: Final[str] = (
    "how each of these stands on record, from any lesson or call, newest days first (`wrong`: also when it came only with help, or as "
    "a typical mistake of the item; quoted: their words that day; a mark has the day it was last written; a whole piece only "
    "shows it, with no verdict on it){since}:")
_UNREAD: Final[str] = (f"how each of these stands on record: not computed; grep the id in client/{ITEMS_FOLDER}, client/{CAN_DOS_PAGE} "
                       "and client/evidence/")
_NAMED_ALONE: Final[str] = "on record, but not shown for want of room, look each up by its id: "


_Answer = Tuple[str, EvidenceRecord]          # how it went (`_how`), and the record


@dataclass(frozen=True)
class _Step:
    """How much of each thing is shown: days of one outcome, characters of the learner's words (0: none), of the corner not seen
    (0: only that there is one) and of the name."""

    days: int
    words: int
    corner: int
    name: int


_WHOLE: Final[_Step] = _Step(10_000, 400, 400, 400)
_STEPS: Final[Tuple[_Step, ...]] = (_Step(3, 80, 100, 60), _Step(2, 60, 80, 50), _Step(1, 60, 60, 40), _Step(1, 40, 40, 30),
                                    _Step(1, 0, 40, 30), _Step(1, 0, 0, 15))


def _short(text: str, cap: int) -> str:
    """`text` cut at a word, and marked as cut."""
    line = " ".join(text.split())
    return line if len(line) <= cap else f"{cut_at_word(line, cap - 2)} …"


def _day(day: date, today: date) -> str:
    return f"{day.day} {day:%b}{f' {day.year}' if (today - day).days >= _YEAR_FROM else ''}"


def _how(e: EvidenceRecord, by_mistake: bool) -> str:
    """How an answer went; `by_mistake`: it is about a typical mistake of the thing."""
    fields = e.fields
    if e.evidence_kind == ERROR:
        return _WRONG
    if e.evidence_kind == SAMPLE:
        return _PIECES_SAID[by_mistake, fields.get("help") == "with_help"]
    if e.evidence_kind == VERDICT:
        return {"right": _RIGHT, "wrong": _WRONG}.get(str(fields.get("verdict")), "answered")
    return _ATTEMPT.get(str(fields.get("help")), "answered")


def _score(answers: Sequence[EvidenceRecord]) -> str:
    """The score of the last answer that has one."""
    last = next((e.fields for e in reversed(answers) if e.fields.get("score") is not None), None)
    if last is None:
        return ""
    most = f" of {last['max']}" if last.get("max") is not None else ""
    return f" (the last {last['score']}{most})"


def _days(how: str, answers: Sequence[EvidenceRecord], step: _Step, today: date) -> str:
    """The days of one outcome, `answers` oldest first."""
    days = sorted({e.envelope.on for e in answers}, reverse=True)
    shown = [_day(d, today) for d in days[:step.days]]
    words = next((e.answer_text for e in reversed(answers) if e.envelope.on == days[0] and e.answer_text.strip()), "")
    if how in (_WRONG, _FAILED) and step.words and words:
        shown[0] += f" {signal_value(_short(words, step.words), step.words)}"
    more = len(days) - step.days
    return f"{how} {', '.join(shown)}" + (f" and {more} earlier day{'s' if more > 1 else ''}" if more > 0 else "") + _score(answers)


def _mark(value: Optional[ValueRecord], step: _Step, today: date, unsure: bool) -> str:
    """`unsure`: some of the marks could not be shown, so that one with no value is not known to be none."""
    if value is None and unsure:
        return _MARK_UNREAD
    fields = value.fields if value is not None else {}
    said = fields.get("value")
    parts = [f"marked {said} {_day(value.envelope.on, today)}" if value is not None and said else "no mark"]
    if said == IN_PART:
        corner = str(fields.get("check") or "").removeprefix(CORNER).strip()
        parts.append(NO_CORNER if not corner else f"{CORNER}{_short(corner, step.corner)}" if step.corner else _A_CORNER)
    return ", ".join([*parts, *(["excused"] if fields.get("excused") else [])])


def _source(e: EvidenceRecord) -> Tuple[str, ...]:
    """The call's file or the message an answer stands in; () when it is not known."""
    return ("file", e.source.file) if e.source.file else ("turn", *e.source.turn_ids) if e.source.turn_ids else ()


def _order(e: EvidenceRecord) -> Tuple[Any, ...]:
    return e.envelope.on, e.envelope.at, _source(e), e.source.span or (-1, -1), len(e.envelope.id), e.envelope.id


def _last(answers: Sequence[_Answer]) -> str:
    """How the last of a day's `answers`, in `_order`, went; "" when nothing tells which of them that is."""
    end = answers[-1][1]
    newest = [(how, e) for how, e in answers if e.envelope.at == end.envelope.at]
    if len({how for how, _ in newest}) > 1:
        if not _source(end) or any(_source(e) != _source(end) or e.source.span is None for _, e in newest):
            return ""
        newest = [(how, e) for how, e in newest if e.source.span == end.source.span]
    return newest[-1][0] if len({how for how, _ in newest}) == 1 else ""


def _answers(answers: Sequence[_Answer], step: _Step, today: date) -> List[str]:
    by_how: Dict[str, List[EvidenceRecord]] = {}
    for how, e in answers:
        by_how.setdefault(how, []).append(e)
    said = [_days(how, by_how[how], step, today) for how in _ORDER if how in by_how]
    judged = [(how, e) for how, e in answers if how not in _PIECES_SAID.values()]
    of_day = [(how, e) for how, e in judged if e.envelope.on == judged[-1][1].envelope.on]
    last = _last(of_day) if len({how for how, _ in of_day}) > 1 else ""
    return [*said, *([f"last on {_day(of_day[-1][1].envelope.on, today)}: {last}"] if last else [])]


@dataclass(frozen=True)
class _Thing:
    """One thing of the line, an item, a can-do, or a check task, which is neither and gets no mark: its answers, oldest first,
    and its values by skill ("" for a can-do's, which has none); `unsure`: its marks may be more than these (`_mark`)."""

    id: str
    name: str
    item: bool
    can_do: bool
    answers: Tuple[_Answer, ...]
    values: Mapping[str, ValueRecord]
    unsure: bool

    @property
    def untouched(self) -> bool:
        return not self.answers and not self.values and not self.unsure

    def row(self, step: _Step, today: date, nothing: str) -> str:
        title = f"  {self.id}{f' {_short(self.name, step.name)}' if self.name else ''}"
        if self.untouched:
            return f"{title} · {nothing}"
        of: Dict[str, List[_Answer]] = {}
        for how, e in self.answers:
            of.setdefault(str(e.fields.get("skill") or ""), []).append((how, e))
        said = [_mark(self.values.get(""), step, today, self.unsure)] if self.can_do else []
        order = [*(_ALWAYS if self.item else ()), *(s for s in SKILLS if not self.item or s not in _ALWAYS), ""]
        for skill in order:
            held, value = of.get(skill, []), self.values.get(skill) if skill else None
            if held or value is not None:
                marked = [_mark(value, step, today, self.unsure)] if self.item and skill else []
                said.append(f"{skill or _NO_SKILL}: {'; '.join([*marked, *_answers(held, step, today)])}")
            elif skill in _ALWAYS and self.item:
                said.append(f"{skill}: {_MARK_UNREAD if self.unsure else 'nothing'}")
        return f"{title} · {' | '.join(said)}"


def _named(e: EvidenceRecord, mistaken: Mapping[str, str]) -> Iterable[str]:
    """What an answer is of (module docstring)."""
    told = [*LESSON_THINGS.told(e.fields), mistaken.get(str(e.fields.get("mistake") or ""), "")]
    return {i for i in told if i} or {mistaken.get(i, i) for i in e.about}


@dataclass(frozen=True)
class LineState:
    """A class, so that two descriptors built from one package are equal."""

    things: CourseThings

    def __call__(self, facts: Facts, line: Mapping[str, Any], uncut: bool) -> str:
        names, ids, standing = self.things.names(facts), LESSON_THINGS.ids(line), facts.standing
        if not ids or not names or standing is None or assessment_going_on(facts):
            return ""
        extra = standing.extra
        if extra is None or not self._read(extra, line):
            return _UNREAD
        mistaken = self.things.mistaken_items(facts)
        answers: Dict[str, List[_Answer]] = {i: [] for i in ids}
        for e in sorted((e for kind in _ANSWERS for e in extra.evidence[kind]), key=_order):
            for i in _named(e, mistaken):
                if i in answers:
                    answers[i].append((_how(e, any(mistaken.get(a) == i for a in e.about)), e))
        values: Dict[str, Dict[str, ValueRecord]] = {i: {} for i in ids}
        for value in (v for read in _VALUES for v in extra.values.get(read.answer, ())):
            thing, _, skill = (value.key or "").partition(":")
            if thing in values:
                values[thing][skill] = value
        items, can_dos = set(line.get("items") or ()), set(line.get("can_dos") or ())
        labels, attempts = (read.answer in extra.partly for read in _VALUES)
        things = [_Thing(i, names.get(i, ""), i in items, i in can_dos, tuple(answers[i]), values[i],
                         labels if i in items else attempts and i in can_dos) for i in ids]
        since = "" if whole(facts) or standing.points is None else _day(standing.points.since, facts.day)
        head = _HEAD.format(since=f"; answers since {since} alone, older ones stand in client/evidence/" if since else "")
        nothing = f"nothing since {since}, and no mark" if since else "nothing on record"

        def shown(step: _Step) -> List[str]:
            return [head, *(t.row(step, facts.day, nothing) for t in things)]

        if uncut:
            return "\n".join(shown(_WHOLE))
        for step in _STEPS:
            text = "\n".join(shown(step))
            if len(text) < LINE_STATE_MAX:
                return text
        return _some(head, things, _STEPS[-1], facts.day, nothing)

    @staticmethod
    def _read(extra: PageExtra, line: Mapping[str, Any]) -> bool:
        """Whether all of it was read: a read of values is asked for only when the line makes keys (`strands.state_reads`)."""
        return not {*_ANSWERS, *(r.answer for r in _VALUES)} & set(extra.unread) and set(_ANSWERS) <= set(extra.evidence) and all(
            r.answer in extra.values for r in _VALUES if r.line_keys is not None and r.line_keys(line))


def _some(head: str, things: Sequence[_Thing], step: _Step, today: date, nothing: str) -> str:
    """The head, as many things with something on record as fit, the ids of the others of these, and those of the untouched."""
    held, bare = [t for t in things if not t.untouched], [t.id for t in things if t.untouched]
    rows = [t.row(step, today, nothing) for t in held]
    end = [f"  {nothing}: {', '.join(bare)}"] if bare else []
    for n in range(len(held), 0, -1):
        left = [f"  {_NAMED_ALONE}{', '.join(t.id for t in held[n:])}"] if n < len(held) else []
        text = "\n".join([head, *rows[:n], *left, *end])
        if len(text) < LINE_STATE_MAX:
            return text
    return "\n".join([head, *([f"  {_NAMED_ALONE}{', '.join(t.id for t in held)}"] if held else []), *end])
