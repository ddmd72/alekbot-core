"""The `client/` pages (COACHING_PLATFORM_RFC §5.3.3): read-only pages generated from the programme's records on every
read. Pure: stdlib and domain.

- **Kernel pages:** `index.md` (what each page holds, attribute names and forms, the grep forms), `now.md` (the uncut
  summary, rendered by `summary.py`), `for-client.md` (plain words: their givens, goals, situations and what they can
  do now, the type's beliefs without standings; never engagement, notes, standings or the agenda), `about.md` (givens
  and direction), `programme.md` (phase, bound for, plans and unit in force, attempts, results, open triggers, breaks
  with their return marks), `sittings/<yyyy-mm>.md`, `evidence/<yyyy-mm>.md`, `notes.md` (newest last, a heading per
  month).
- **Gate pages, paged:** the evidence of one unit's attempt (from the unit's value for that attempt to the next one),
  rendered from the fields a gate reads (typed fields, `answer_text`, ids; never `asked_text`), split by the type's
  `page_by` field as `evidence/unit-<u>-a<n>/<value>-<k>.md`, each window at most `VIEW_MAX_BYTES` with a code header
  "window k of m". The header names the attempt's conclusion (`unit_result`) and, per window, whether it cites any of
  the window's ids: an uncited window is what `uncited_conclusion` means.
- **Every physical line starts with its record's id and kind**; free text is collapsed to one line, the characters
  that could open a code span or a tag escaped (stored names, ids and words stay greppable as written), and wrapped at `WRAP` characters (each piece under the same id), so no id is lost to the view's
  2,000-character line cut.

Public interface:
    WRAP, OTHER_PAGE_VALUE
    record_lines(record, descriptor, gate=False) -> List[str]
    index_page, about_page, for_client_page, programme_page, notes_page, sittings_page, evidence_page
    UnitAttempt(unit, attempt, since, until, conclusion)
    gate_windows(attempt, evidence, page_by) -> Dict[str, str]   path under `evidence/` -> page text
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
from .kernel_vocabulary import KERNEL_VOCABULARY
from .names import ENGAGEMENT, PATTERNS
from .records import EvidenceRecord, NoteRecord, ReturnMark, SittingRecord, ValueRecord
from .value_words import value_words

WRAP = 1000                     # characters of text per physical line, under the view's 2,000-character cut
OTHER_PAGE_VALUE = "other"      # the gate page of evidence that has no `page_by` value
_MARKDOWN = re.compile(r"([\\`<>])")
Record = Union[ValueRecord, EvidenceRecord, NoteRecord, SittingRecord, ReturnMark]


def _plain(text: Any) -> str:
    return _MARKDOWN.sub(r"\\\1", " ".join(str(text).split()))


def _wrapped(head: str, body: str) -> List[str]:
    """A record's physical lines; `body` is never empty (it starts with the record's attribute, kind or name)."""
    return [f"{head} {body[i:i + WRAP]}" for i in range(0, len(body), WRAP)]


def _fields(values: Mapping[str, Any]) -> str:
    return " · ".join(f"{k}: {', '.join(map(str, v)) if isinstance(v, (list, tuple)) else v}"
                      for k, v in values.items() if v is not None)


def record_lines(record: Record, descriptor: TypeDescriptor, gate: bool = False) -> List[str]:
    """A record's physical lines (module docstring); `gate` renders evidence from what a gate reads alone."""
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
        parts += [f"record: {_fields(record.record)}"] if record.record else []
        parts += [f"amended {a.on.isoformat()}: {_fields(a.record)}" for a in record.amendments]
    else:
        parts = [f"entry {record.entry}", f"days away {record.days_away}", f"band {record.band}"]
    if env.flags:
        parts.append(f"flags {', '.join(env.flags)}")
    return _wrapped(head, _plain(" · ".join(p for p in parts if p)))


def _attributes(descriptor: TypeDescriptor) -> Tuple[Attribute, ...]:
    return KERNEL_VOCABULARY.attributes + descriptor.vocabulary.attributes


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
                                    if name.endswith(".md")),
            "- sittings/<yyyy-mm>.md, evidence/<yyyy-mm>.md: one month each; evidence/unit-<unit>-a<attempt>/: "
            "the gate pages of a unit's attempt",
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
            body.extend(_wrapped(f"{value.envelope.id} {value.envelope.kind}",
                                 _plain(f"{name}{':' + value.key if value.key else ''} · {words}")))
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


def _month_page(path: str, what: str, records: Sequence[Record], descriptor: TypeDescriptor) -> str:
    lines = [texts.page_header(path, texts.PAGE_WHAT[what])]
    for record in records:
        lines.extend(record_lines(record, descriptor))
    return "\n".join(lines) + "\n"


def sittings_page(month: str, sittings: Sequence[SittingRecord], descriptor: TypeDescriptor) -> str:
    chosen = sorted((s for s in sittings if s.performed_on.strftime("%Y-%m") == month), key=lambda s: s.opened_at)
    return _month_page(f"sittings/{month}.md", "sittings", chosen, descriptor)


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


def _in(attempt: UnitAttempt, record: EvidenceRecord) -> bool:
    at = (record.envelope.on, record.envelope.at)
    return at >= attempt.since and (attempt.until is None or at < attempt.until)


def gate_windows(attempt: UnitAttempt, evidence: Sequence[EvidenceRecord], page_by: Optional[str],
                 descriptor: TypeDescriptor) -> Dict[str, str]:
    """The gate pages of one attempt, by path under `evidence/` (module docstring)."""
    groups: Dict[str, List[EvidenceRecord]] = {}
    for record in evidence:
        if _in(attempt, record):
            value = record.fields.get(page_by) if page_by else None
            groups.setdefault(str(value) if value is not None else OTHER_PAGE_VALUE, []).append(record)
    cited = set(attempt.conclusion.cites) if attempt.conclusion is not None else set()
    pages: Dict[str, str] = {}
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
        for k, (lines, ids) in enumerate(windows, start=1):
            path = f"{attempt.folder}/{_plain(value)}-{k}.md"
            conclusion = attempt.conclusion
            head = [texts.page_header(f"evidence/{path}", texts.PAGE_WHAT["gate"]),
                    f"{texts.window_header(k, len(windows))} · unit {attempt.unit} attempt {attempt.attempt}"]
            if conclusion is not None:
                head += record_lines(conclusion, descriptor)
                head.append(f"cited by {conclusion.envelope.id}: {'yes' if cited & set(ids) else 'no'}")
            pages[path] = "\n".join(head + lines) + "\n"
    return pages
