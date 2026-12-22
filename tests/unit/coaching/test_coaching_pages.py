"""The `client/` pages, pure (COACHING_PLATFORM_RFC §5.3.3): every physical line starts with its record's id and kind,
free text is wrapped under the view's line cut, and an attempt's gate pages are split by the type's `page_by` field
into windows of at most `VIEW_MAX_BYTES`, each headed "window k of m" and saying whether the attempt's conclusion
cites one of its records. Records are invented; free text is "toy …"."""
from dataclasses import replace

from src.domain.coaching import summary_texts as texts
from src.domain.coaching.names import UNIT_RESULT
from src.domain.coaching.pages import (OTHER_PAGE_VALUE, WRAP, UnitAttempt, gate_windows, months, notes_page,
                                       record_lines)
from src.domain.coaching.records import EvidenceRecord, ValueRecord
from src.domain.workspace import VIEW_MAX_BYTES, VIEW_MAX_LINE_CHARS
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import DAY, at, drill, env, note
from src.domain.coaching.names import RecordKind

D = toy.descriptor()


def _evidence(id: str, minute: int, side: object = "left", answer: str = "toy answer one") -> EvidenceRecord:
    record = drill(id, minute=minute)
    fields = {"reps": 3} if side is None else {"reps": 3, "side": side}
    return replace(record, fields=fields, answer_text=answer)


def _conclusion(*cites: str) -> ValueRecord:
    return ValueRecord(envelope=env("val-9", RecordKind.VALUE, minute=900, by="toy:retest_check"),
                       attribute=UNIT_RESULT, fields={"unit": "u1", "attempt": 1, "result": "met"}, cites=cites)


ATTEMPT = UnitAttempt("u1", 1, (DAY, at(DAY, 0)))


def test_a_long_free_text_wraps_under_the_view_cut_and_every_piece_keeps_the_id():
    long = replace(note("note-1"), text="toy " * 700)
    lines = record_lines(long, D)
    assert len(lines) > 1 and all(line.startswith("note-1 note ") for line in lines)
    assert all(len(line) < VIEW_MAX_LINE_CHARS for line in lines) and WRAP < VIEW_MAX_LINE_CHARS


def test_free_text_cannot_open_a_code_span_or_a_tag_and_stored_names_stay_greppable():
    [line] = record_lines(replace(note("note-1"), text="toy `code` <tag> toy_name"), D)
    assert "\\`code\\`" in line and "\\<tag\\>" in line and "toy_name" in line


def test_a_gate_line_shows_what_a_gate_reads_and_never_the_question():
    [line] = record_lines(_evidence("ev-1", 0), D, gate=True)
    assert line.startswith("ev-1 evidence toy:drill") and "answer: toy answer one" in line
    assert "toy question one" not in line
    assert "toy question one" in record_lines(_evidence("ev-1", 0), D)[0]


def test_gate_pages_split_by_the_page_by_field_and_an_unset_value_goes_to_other():
    evidence = [_evidence("ev-1", 1, "left"), _evidence("ev-2", 2, "right"), _evidence("ev-3", 3, None)]
    pages = gate_windows(ATTEMPT, evidence, D.views.page_by, D)
    assert sorted(pages) == [f"unit-u1-a1/{v}-1.md" for v in ("left", OTHER_PAGE_VALUE, "right")]
    assert texts.window_header(1, 1) in pages["unit-u1-a1/left-1.md"]
    assert "ev-1 " in pages["unit-u1-a1/left-1.md"] and "ev-2 " not in pages["unit-u1-a1/left-1.md"]


def test_evidence_outside_the_attempt_is_not_on_its_pages():
    attempt = UnitAttempt("u1", 2, (DAY, at(DAY, 10)), until=(DAY, at(DAY, 20)))
    evidence = [_evidence("ev-1", 5), _evidence("ev-2", 15), _evidence("ev-3", 25)]
    [page] = gate_windows(attempt, evidence, D.views.page_by, D).values()
    assert "ev-2 " in page and "ev-1 " not in page and "ev-3 " not in page


def test_a_large_group_is_paged_into_windows_under_the_view_cap_each_saying_k_of_m():
    answer = "toy " * 240
    evidence = [_evidence(f"ev-{n}", n, "left", answer) for n in range(1, 260)]
    pages = gate_windows(replace(ATTEMPT, conclusion=_conclusion("ev-3")), evidence, D.views.page_by, D)
    names = sorted(pages, key=lambda p: int(p.rsplit("-", 1)[1][:-3]))
    m = len(names)
    assert m >= 2
    for k, name in enumerate(names, start=1):
        assert len(pages[name].encode("utf-8")) <= VIEW_MAX_BYTES
        assert texts.window_header(k, m) in pages[name]
    per_window = [list(dict.fromkeys(line.split(" ")[0] for line in pages[name].split("\n")
                                     if line.startswith("ev-"))) for name in names]
    assert [i for ids in per_window for i in ids] == [f"ev-{n}" for n in range(1, 260)]   # once, in order, whole
    assert "cited by val-9: yes" in pages[names[0]] and "cited by val-9: no" in pages[names[-1]]


def test_without_a_conclusion_a_window_names_none():
    [page] = gate_windows(ATTEMPT, [_evidence("ev-1", 1)], D.views.page_by, D).values()
    assert "cited by" not in page


def test_notes_are_newest_last_under_a_heading_per_month():
    later = replace(note("note-2"), envelope=env("note-2", RecordKind.NOTE, on=DAY.replace(month=4)))
    text = notes_page([later, note("note-1")], D)
    assert text.index("## 2027-03") < text.index("note-1 ") < text.index("## 2027-04") < text.index("note-2 ")


def test_months_run_from_the_first_days_month_to_the_lasts():
    assert months(DAY, DAY.replace(year=2028, month=1, day=2)) == tuple(
        [f"2027-{m:02d}" for m in range(3, 13)] + ["2028-01"])
    assert months(DAY, DAY.replace(month=1)) == ()


def test_the_three_year_fixtures_evidence_as_one_attempt_pages_under_the_cap():
    """The three-year fixture (§5.2.5) holds no unit; its eight drills a day for three years, as one attempt (larger
    than any unit of it), page into windows under the cap with every record on exactly one page."""
    from datetime import timedelta
    first = DAY.replace(year=2024, month=3, day=4)
    evidence = [drill(f"ev-{d * 8 + m + 1}", first + timedelta(days=d), 30 + m, reps=m + 1)
                for d in range(3 * 365) for m in range(8)]
    attempt = UnitAttempt("u1", 1, (first, at(first, 0)))
    pages = gate_windows(attempt, evidence, D.views.page_by, D)
    assert all(len(text.encode("utf-8")) <= VIEW_MAX_BYTES for text in pages.values())
    ids = [line.split(" ")[0] for text in pages.values() for line in text.split("\n") if line.startswith("ev-")]
    assert sorted(ids) == sorted(e.envelope.id for e in evidence) and len(pages) > 1
