"""The `client/` pages (COACHING_PLATFORM_RFC §5.3.3): read-only pages generated from the programme's records on every
read. Pure: stdlib and domain.

- **Kernel pages:** `index.md` (what each page holds, attribute names and forms, the grep forms), `now.md` (the uncut
  summary, rendered by `summary.py`), `for-client.md` (plain words: their givens, goals, situations and what they can
  do now, the type's beliefs without standings; never engagement, notes, standings or the agenda), `about.md` (givens
  and direction), `programme.md` (phase, bound for, plans and unit in force, attempts, results, open triggers, breaks
  with their return marks), `sittings/<yyyy-mm>.md` (with a sitting's plan and how its parts stood),
  `evidence/<yyyy-mm>.md`, `notes.md` (newest last, a heading per
  month), `open-points.md` (of a type that declares open points: what was planned and not reached, `open_points.py`), and
  `plans/<kind>-<for>-v<n>.md`, one page per plan version (a version counts per kind and `for`, so the
  name carries both; P14): the version's record, whether it is in force (and under check), its prose, its outline line
  by line, and the findings of its plan check with the coach's answer to each.
- **Gate pages, paged:** the evidence of one unit's attempt (from the unit's value for that attempt to the next one),
  rendered from the fields a gate reads (typed fields, `answer_text`, ids; never `asked_text`), split by the type's
  `page_by` field as `evidence/unit-<u>-a<n>/<value>-<k>.md`, each window at most `VIEW_MAX_BYTES` with a code header
  "window k of m". The header names the attempt's conclusion (`unit_result`) and, per window, whether it cites any of
  the window's ids: an uncited window is what `uncited_conclusion` means, and the write service flags a conclusion
  that leaves a window uncited when it is written (`gate_window_ids`, P14). A unit's attempts are read from the log of
  `unit` and `unit_result` (`unit_attempts`).
- **Every physical line starts with its record's id and kind**; free text is collapsed to one line, the characters
  that could open a code span or a tag escaped (stored names, ids and words stay greppable as written), and wrapped at `WRAP` characters (each piece under the same id), so no id is lost to the view's
  2,000-character line cut.

A type's own page is written with the same two rules through `page_lines` and `type_page` (exported by `api.py`).

Public interface:
    WRAP, OTHER_PAGE_VALUE
    page_lines(id, kind, body) -> List[str], type_page(path, what, lines) -> str
    record_lines(record, descriptor, gate=False) -> List[str]
    index_page, about_page, for_client_page, programme_page, notes_page, sittings_page, evidence_page
    open_points_page(points, descriptor) -> str
    UnitAttempt(unit, attempt, since, until, conclusion), unit_attempts(units, results) -> tuple
    gate_windows(attempt, evidence, page_by) -> Dict[str, str]   path under `evidence/` -> page text
    gate_window_ids(attempt, evidence, page_by, descriptor) -> Dict[str, tuple]   path -> the window's ids
    versioned_page_name(kind, for_, version) -> str, plan_page_name(plan) -> str
    plan_page(plan, in_force, findings, answers, descriptor) -> str
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple, Union

from ..workspace import VIEW_MAX_BYTES
from . import summary_texts as texts
from .descriptor import TypeDescriptor
from .extension.vocabulary import Attribute, Layer
from .kernel_vocabulary import KERNEL_VOCABULARY, OPEN_POINTS_PAGE
from .names import ENGAGEMENT, PATTERNS, EntryStatus
from .names import UNCHECKED, UNDER_CHECK
from .open_points import Points, point_words, unit_words
from .records import EvidenceRecord, NoteRecord, PlanFinding, PlanRecord, ReturnMark, SittingRecord, ValueRecord
from .references import cited_ids
from .sitting_plan import plan_words
from .sitting_state import state_line
from .value_words import clock_words, value_words

WRAP = 1000                     # characters of text per physical line, under the view's 2,000-character cut
OTHER_PAGE_VALUE = "other"      # the gate page of evidence that has no `page_by` value
_MARKDOWN = re.compile(r"([\\`<>])")
Record = Union[ValueRecord, EvidenceRecord, NoteRecord, SittingRecord, ReturnMark, PlanRecord, PlanFinding]


def _plain(text: Any) -> str:
    return _MARKDOWN.sub(r"\\\1", " ".join(str(text).split()))


def _wrapped(head: str, body: str) -> List[str]:
    """A record's physical lines; `body` is never empty (it starts with the record's attribute, kind or name)."""
    return [f"{head} {body[i:i + WRAP]}" for i in range(0, len(body), WRAP)]


def page_lines(id_: str, kind: str, body: str) -> List[str]:
    """One record of a type's page as its physical lines: each starts with the record's id and kind, the text on one
    line, escaped and wrapped (module docstring)."""
    return _wrapped(f"{id_} {kind}", _plain(body) or "-")


def type_page(path: str, what: str, lines: Iterable[str]) -> str:
    """A type's page: the header every page has, `what` being one sentence on what it holds, then its lines."""
    return "\n".join([texts.page_header(path, what), *lines]) + "\n"


def _fields(values: Mapping[str, Any]) -> str:
    return " · ".join(f"{k}: {', '.join(map(str, v)) if isinstance(v, (list, tuple)) else v}"
                      for k, v in values.items() if v is not None)


def _shown(values: Mapping[str, Any], box: str, descriptor: TypeDescriptor) -> Mapping[str, Any]:
    """The fields of a sitting's record without those its box keeps for its own use (`Box.by_code`): of these, only what the
    sitting still owes is shown, since its outcome rests on it."""
    spec = next((b for b in descriptor.boxes if b.id == box), None)
    if spec is None:
        return values
    owed = spec.rule.by_line.owes if spec.rule is not None and spec.rule.by_line is not None else None
    return {name: value for name, value in values.items() if name not in spec.by_code or (name, value) == owed}


def record_lines(record: Record, descriptor: TypeDescriptor, gate: bool = False, zone: str = "UTC") -> List[str]:
    """A record's physical lines (module docstring); `gate` renders evidence from what a gate reads alone, `zone` is the
    client's, for the times of a sitting's plan."""
    env = record.envelope
    head = f"{env.id} {env.kind}"
    if isinstance(record, ValueRecord):
        parts = [record.attribute + (f":{record.key}" if record.key else ""), value_words(record, descriptor, True)]
        parts += [f"status {record.status}"] if record.status else []
        parts += [f"epoch {record.epoch}"] if record.epoch else []
        parts += [f"supersedes {record.supersedes}"] if record.supersedes else []
        parts += [f"cites {', '.join(record.cites)}"] if record.cites else []
        parts += [f"by {env.by} on {env.on.isoformat()}", f"why: {env.why}"] if not gate else []
    elif isinstance(record, EvidenceRecord):
        parts = [record.evidence_kind, _fields(record.fields)]
        parts += [f"about {', '.join(record.about)}"] if record.about else []
        parts += [f"answer: {record.answer_text}"] if record.answer_text else []
        if not gate:
            parts += [f"asked: {record.asked_text}"] if record.asked_text else []
            parts += [f"note: {record.note}"] if record.note else []
            parts += [f"source {record.source.kind}" + (f" {record.source.modality}" if record.source.modality else ""),
                      f"by {env.by} on {env.on.isoformat()}"]
    elif isinstance(record, NoteRecord):
        parts = [f"topic {record.topic}", record.text] + ([f"about {', '.join(record.about)}"] if record.about else [])
    elif isinstance(record, SittingRecord):
        line = record.line if isinstance(record.line, str) else f"{record.line.line} (unit {record.line.unit} " \
                                                                f"attempt {record.line.attempt})"
        parts = [f"box {record.box}", f"line {line}", f"origin {record.origin}", f"status {record.status.value}"]
        parts += [f"outcome {record.outcome.value}", f"closed by {record.closed_by}"] if record.outcome else []
        if record.plan is not None:
            parts += [f"plan of {clock_words(record.plan.at, zone)}",
                      *plan_words(record.plan, str, lambda at: clock_words(at, zone)),
                      state_line(record.plan, record.state)]
        held = _shown(record.record, record.box, descriptor)
        parts += [f"record: {_fields(held)}"] if held else []
        parts += [f"amended {a.on.isoformat()}: {_fields(_shown(a.record, record.box, descriptor))}" for a in record.amendments]
        kept = record.to_be_given
        parts += [f"{kept.field} written to be given ({kept.state.value}): {kept.text}"] if kept is not None else []
    elif isinstance(record, PlanRecord):
        parts = [record.plan_kind, f"for {record.for_}", f"version {record.version}"]
        parts += [f"derived from {record.derived_from}"] if record.derived_from else []
        parts += [f"cites {', '.join(record.cites)}"] if record.cites else []
        parts += [f"by {env.by} on {env.on.isoformat()}", f"why: {env.why}"]
    elif isinstance(record, PlanFinding):
        parts = [f"of {record.plan} version {record.version}", f"milestone {record.milestone}",
                 f"part {record.part}", f"criterion {record.criterion}", record.text]
    else:
        parts = [f"entry {record.entry}", f"days away {record.days_away}", f"band {record.band}"]
    if env.flags:
        parts.append(f"flags {', '.join(env.flags)}")
    return _wrapped(head, _plain(" · ".join(p for p in parts if p)))


def _attributes(descriptor: TypeDescriptor) -> Tuple[Attribute, ...]:
    return descriptor.attributes


def _page(path: str, body: Iterable[str]) -> str:
    lines = list(body)
    return "\n".join([texts.page_header(path, texts.PAGE_WHAT[path]), *lines]) + "\n"


def _values(values: Mapping[str, Tuple[ValueRecord, ...]], names: Iterable[str], descriptor: TypeDescriptor,
            ) -> List[str]:
    out: List[str] = []
    for name in names:
        for value in values.get(name, ()):
            out.extend(record_lines(value, descriptor))
    return out


def index_page(descriptor: TypeDescriptor, type_pages: Sequence[str]) -> str:
    body = [texts.INDEX_INTRO, "", *(f"- {name}: {what}" for name, what in texts.PAGE_WHAT.items()
                                    if name.endswith(".md") and (name != OPEN_POINTS_PAGE
                                                                 or descriptor.open_points is not None)),
            "- sittings/<yyyy-mm>.md, evidence/<yyyy-mm>.md: one month each; evidence/unit-<unit>-a<attempt>/: "
            "the gate pages of a unit's attempt",
            "- plans/<kind>-<for>-v<version>.md: one plan version each, with its state and its plan check's findings",
            *(f"- {name}: {texts.PAGE_WHAT['type']}" for name in type_pages), "", texts.INDEX_FORMS]
    for attribute in _attributes(descriptor):
        form = attribute.key_kind.value + (f", entries {attribute.id_prefix}-<n>" if attribute.id_prefix else "")
        body.append(texts.index_attribute(attribute.key, attribute.page or "-", form))
    return _page("index.md", body)


def _on_page(descriptor: TypeDescriptor, page: str) -> List[str]:
    return [a.key for a in _attributes(descriptor) if a.page == page]


def about_page(values: Mapping[str, Tuple[ValueRecord, ...]], descriptor: TypeDescriptor) -> str:
    return _page("about.md", _values(values, _on_page(descriptor, "about.md"), descriptor))


def for_client_page(values: Mapping[str, Tuple[ValueRecord, ...]], descriptor: TypeDescriptor) -> str:
    """Plain words: no standing, no engagement, no coach's beliefs about patterns, no notes, no agenda."""
    names = [a.key for a in KERNEL_VOCABULARY.attributes if a.layer is Layer.GIVEN]
    names += [a.key for a in descriptor.vocabulary.attributes if a.layer in (Layer.GIVEN, Layer.BELIEF)
              and a.key not in (ENGAGEMENT, PATTERNS)]
    body = []
    for name in names:
        for value in values.get(name, ()):
            plain = ValueRecord(envelope=value.envelope, attribute=value.attribute, fields=value.fields,
                                key=value.key)
            words = value_words(plain, descriptor, True)
            over = " · ended" if value.status == EntryStatus.ENDED.value else ""
            body.extend(_wrapped(f"{value.envelope.id} {value.envelope.kind}",
                                 _plain(f"{name}{':' + value.key if value.key else ''} · {words}{over}")))
    return _page("for-client.md", body)


def programme_page(values: Mapping[str, Tuple[ValueRecord, ...]], descriptor: TypeDescriptor,
                   marks: Sequence[ReturnMark]) -> str:
    body = _values(values, _on_page(descriptor, "programme.md"), descriptor)
    for mark in marks:
        body.extend(record_lines(mark, descriptor))
    return _page("programme.md", body)


def notes_page(notes: Sequence[NoteRecord], descriptor: TypeDescriptor) -> str:
    body: List[str] = []
    month = ""
    for note in sorted(notes, key=lambda n: (n.envelope.on, n.envelope.at)):
        this = note.envelope.on.strftime("%Y-%m")
        if this != month:
            month = this
            body += ["", f"## {month}"]
        body.extend(record_lines(note, descriptor))
    return _page("notes.md", body)


def open_points_page(points: Optional[Points], descriptor: TypeDescriptor) -> str:
    """Every open point, whole, by unit, the one in progress first; then those let go, with the reason; then the units not
    read whole, each with the page of its plan."""
    if points is None:
        return _page(OPEN_POINTS_PAGE, [texts.OPEN_POINTS_NOT_READ])
    body: List[str] = []
    unit = None
    for point in (*points.here, *sorted(points.earlier, key=lambda p: (p.unit, p.attempt) != points.running)):
        if (point.unit, point.attempt) != unit:
            unit = point.unit, point.attempt
            body.append(texts.open_points_unit(unit_words(*unit, points.running), unit == points.running,
                                               points.since.isoformat()))
        months_ = dict.fromkeys(f"client/evidence/{e.envelope.on:%Y-%m}.md" for e in point.answers)
        body.extend(page_lines(point.thing, "open point", " · ".join((
            *point_words(point, points.since), *([f"the {'unit' if point.given else 'line'}: {point.words}"] if point.words else []),
            *([f"answers {', '.join(e.envelope.id for e in point.answers)} → {', '.join(months_)}"] if months_ else [])))))
    if points.let_go:
        body.append(texts.OPEN_POINTS_LET_GO)
        for value in points.let_go:
            body.extend(record_lines(value, descriptor))
    if points.left_out:
        body.append(texts.open_points_not_whole(points.since.isoformat()))
        for left in points.left_out:
            body.append(f"{unit_words(left.unit, left.attempt, points.running)} unit begun on {left.begun.isoformat()} → "
                        f"client/plans/{plan_page_name(left.plan)}")
    return _page(OPEN_POINTS_PAGE, body if points.here or points.earlier else [texts.NO_OPEN_POINTS, *body])


def _month_page(path: str, what: str, records: Sequence[Record], descriptor: TypeDescriptor,
                zone: str = "UTC") -> str:
    lines = [texts.page_header(path, texts.PAGE_WHAT[what])]
    for record in records:
        lines.extend(record_lines(record, descriptor, zone=zone))
    return "\n".join(lines) + "\n"


def sittings_page(month: str, sittings: Sequence[SittingRecord], descriptor: TypeDescriptor, zone: str = "UTC") -> str:
    chosen = sorted((s for s in sittings if s.performed_on.strftime("%Y-%m") == month), key=lambda s: s.opened_at)
    return _month_page(f"sittings/{month}.md", "sittings", chosen, descriptor, zone)


def evidence_page(month: str, evidence: Sequence[EvidenceRecord], descriptor: TypeDescriptor) -> str:
    chosen = [e for e in evidence if e.envelope.on.strftime("%Y-%m") == month]
    return _month_page(f"evidence/{month}.md", "evidence", chosen, descriptor)


def months(first: date, last: date) -> Tuple[str, ...]:
    """Every `yyyy-mm` from `first`'s month to `last`'s."""
    out, y, m = [], first.year, first.month
    while (y, m) <= (last.year, last.month):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return tuple(out)


@dataclass(frozen=True)
class UnitAttempt:
    """One attempt of a unit: its id and attempt, the instant its unit value was written and the next one's (None:
    still running), and its conclusion (`unit_result` of that unit and attempt), when written."""

    unit: str
    attempt: int
    since: Tuple[date, datetime]
    until: Optional[Tuple[date, datetime]] = None
    conclusion: Optional[ValueRecord] = None

    @property
    def folder(self) -> str:
        return f"unit-{self.unit}-a{self.attempt}"


def _within(record: Union[ValueRecord, EvidenceRecord], since: Tuple[date, datetime],
            until: Optional[Tuple[date, datetime]]) -> bool:
    at = (record.envelope.on, record.envelope.at)
    return at >= since and (until is None or at < until)


def unit_attempts(units: Sequence[ValueRecord], results: Sequence[ValueRecord]) -> Tuple[UnitAttempt, ...]:
    """Every attempt of every unit, oldest first, from the log of `unit` and of `unit_result` (any order): an attempt
    starts at its first `unit` value (a unit value rewritten within one attempt opens no new attempt) and runs to the
    next attempt's start; its conclusion is the latest `unit_result` stamped with it and written while it ran."""
    ordered = sorted(units, key=lambda v: (v.envelope.on, v.envelope.at))
    starts: List[Tuple[str, int, Tuple[date, datetime]]] = []
    for value in ordered:
        unit, attempt = str(value.fields.get("id")), int(value.fields.get("attempt") or 1)
        if not starts or starts[-1][:2] != (unit, attempt):
            starts.append((unit, attempt, (value.envelope.on, value.envelope.at)))
    newest = sorted(results, key=lambda v: (v.envelope.on, v.envelope.at), reverse=True)
    attempts = []
    for i, (unit, attempt, since) in enumerate(starts):
        until = starts[i + 1][2] if i + 1 < len(starts) else None
        conclusion = next((r for r in newest if (r.fields.get("unit"), r.fields.get("attempt")) == (unit, attempt)
                           and _within(r, since, until)), None)
        attempts.append(UnitAttempt(unit, attempt, since, until, conclusion))
    return tuple(attempts)


def _in(attempt: UnitAttempt, record: EvidenceRecord) -> bool:
    return _within(record, attempt.since, attempt.until)


def _windows(attempt: UnitAttempt, evidence: Sequence[EvidenceRecord], page_by: Optional[str],
             descriptor: TypeDescriptor) -> List[Tuple[str, List[Tuple[List[str], List[str]]]]]:
    """The attempt's evidence by `page_by` value, each value's windows as (lines, ids), at most `VIEW_MAX_BYTES`."""
    groups: Dict[str, List[EvidenceRecord]] = {}
    for record in evidence:
        if _in(attempt, record):
            value = record.fields.get(page_by) if page_by else None
            groups.setdefault(str(value) if value is not None else OTHER_PAGE_VALUE, []).append(record)
    out = []
    for value, records in sorted(groups.items()):
        windows: List[Tuple[List[str], List[str]]] = [([], [])]
        size = 0
        for record in records:
            lines = record_lines(record, descriptor, gate=True)
            weight = sum(len(line.encode("utf-8")) + 1 for line in lines)
            if windows[-1][0] and size + weight > VIEW_MAX_BYTES - 2048:
                windows.append(([], []))
                size = 0
            windows[-1][0].extend(lines)
            windows[-1][1].append(record.envelope.id)
            size += weight
        out.append((value, windows))
    return out


def _window_path(attempt: UnitAttempt, value: str, k: int) -> str:
    return f"{attempt.folder}/{_plain(value)}-{k}.md"


def gate_window_ids(attempt: UnitAttempt, evidence: Sequence[EvidenceRecord], page_by: Optional[str],
                    descriptor: TypeDescriptor) -> Dict[str, Tuple[str, ...]]:
    """Each gate window's path under `evidence/` and the ids it shows: what a conclusion must cite one of."""
    return {_window_path(attempt, value, k): tuple(ids)
            for value, windows in _windows(attempt, evidence, page_by, descriptor)
            for k, (_, ids) in enumerate(windows, start=1)}


def gate_windows(attempt: UnitAttempt, evidence: Sequence[EvidenceRecord], page_by: Optional[str],
                 descriptor: TypeDescriptor) -> Dict[str, str]:
    """The gate pages of one attempt, by path under `evidence/` (module docstring)."""
    cited = set(cited_ids(attempt.conclusion.cites)) if attempt.conclusion is not None else set()
    pages: Dict[str, str] = {}
    for value, windows in _windows(attempt, evidence, page_by, descriptor):
        for k, (lines, ids) in enumerate(windows, start=1):
            path = _window_path(attempt, value, k)
            conclusion = attempt.conclusion
            head = [texts.page_header(f"evidence/{path}", texts.PAGE_WHAT["gate"]),
                    f"{texts.window_header(k, len(windows))} · unit {attempt.unit} attempt {attempt.attempt}"]
            if conclusion is not None:
                head += record_lines(conclusion, descriptor)
                head.append(f"cited by {conclusion.envelope.id}: {'yes' if cited & set(ids) else 'no'}")
            pages[path] = "\n".join(head + lines) + "\n"
    return pages


# ----------------------------------------------------------------------------- the plan pages (P14)


def versioned_page_name(kind: str, for_: str, version: Any) -> str:
    """A plan version's page under `plans/`: its kind, what it is for and its version."""
    return f"{kind}-{_plain(for_)}-v{version}.md"


def plan_page_name(plan: PlanRecord) -> str:
    return versioned_page_name(plan.plan_kind, plan.for_, plan.version)


def plan_page(plan: PlanRecord, in_force: Optional[ValueRecord], findings: Sequence[PlanFinding],
              answers: Mapping[str, ValueRecord], descriptor: TypeDescriptor) -> str:
    """One plan version's page (module docstring). `in_force` is its kind's value in force, `findings` the findings
    of a check of this version, `answers` the coach's answer in force per finding id."""
    head = f"{plan.envelope.id} {plan.envelope.kind}"
    body = record_lines(plan, descriptor)
    if in_force is not None and in_force.fields.get("plan") == plan.envelope.id:
        state = f"in force ({in_force.envelope.id})"
        if in_force.fields.get(UNDER_CHECK):
            state += f", under the check of the programme plan's version {in_force.fields[UNDER_CHECK]}"
        if in_force.fields.get(UNCHECKED):
            state += ", unchecked: its plan check failed and is still owed"
    else:
        state = "not in force"
    body.extend(_wrapped(head, _plain(f"state: {state}")))
    if plan.text:
        body.extend(_wrapped(head, _plain(f"text: {plan.text}")))
    for n, line in enumerate(plan.outline, start=1):
        name = f"line {plan.for_}:l{n}" if plan.plan_kind == "unit_plan" else f"unit {n}"
        body.extend(_wrapped(head, _plain(f"{name} · {_fields(line)}")))
    for finding in findings:
        lines = record_lines(finding, descriptor)
        answer = answers.get(finding.envelope.id)
        words = (f"answer {answer.fields.get('status')} ({answer.envelope.id}, why: {answer.envelope.why})"
                 if answer is not None else "answer: none yet")
        body.extend(lines + _wrapped(f"{finding.envelope.id} {finding.envelope.kind}", _plain(words)))
    path = f"plans/{plan_page_name(plan)}"
    return "\n".join([texts.page_header(path, texts.PAGE_WHAT["plan"]), *body]) + "\n"
