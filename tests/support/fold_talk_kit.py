"""Builders for the tests of what a course's fold writes: a folded talk and the items it asks for. Every word is a
marker, in no language; the pack is a stand-in with one item and one typical mistake.

    THINGS                                              the stand-in pack: item T1, spelling rule OR1, mistake TX1
    row(line, use="say", meaning="") -> dict            a line of words.md as the facts carry it
    talk(*turns, rows=(), since=None, held=None, gone=(), calls=(), **over) -> FoldTalk
        a turn: (his words, the answer[, day, typed, tools]); DAY and typed unless said; numbered from 1
        held: {turn number: its evidence}; gone: the numbers of the turns the talk lacks; calls: what quotes a file;
        over: fields of the facts
    evidence(id, kind, words, turn, **fields) -> EvidenceRecord
    item(talk, number, kind, quote, **fields) -> FoldItem          as the kernel lets one through
"""
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

from src.domain.coaching.api import FoldItem, FoldTalk, FoldTurn, FoldWrite, ProgrammeRef
from src.domain.coaching.extension.views import PageExtra
from src.domain.coaching.facts import TypeFacts
from src.domain.coaching.records import EvidenceSource
from src.domain.coaching.standing import Standing
from src.domain.coaching_types.learning.lesson_rule import CourseThings
from src.domain.project_registry import read_registry
from tests.support.coaching_store_kit import SLUG, USER, at, drill, value
from tests.support.learning_kit import DAY, WORDS, facts, words_file

THINGS = CourseThings((SimpleNamespace(
    code="toy", items=(SimpleNamespace(id="T1", retired=""), SimpleNamespace(id="T2", retired="gone")),
    lists=(SimpleNamespace(id="OR1"), SimpleNamespace(id="ZZ1")),
    errors=(SimpleNamespace(id="TX1", item="T1", retired=""),), can_dos=(), checks=()),))


def row(line, use="say", meaning=""):
    [record] = read_registry(words_file(line), WORDS)
    return {"id": record.record_id, **record.fields, "use": use, "meaning": meaning}


def talk(*turns, rows=(), since=None, held=None, gone=(), calls=(), **over):
    told, days = [], {}
    for number, (words, answer, *more) in enumerate(turns, start=1):
        days[number] = more[0] if more else DAY
        told.append(FoldTurn(number, f"t-{number}", at(days[number], number), more[1] if len(more) > 1 else bool(words),
                             words, answer, more[2] if len(more) > 2 else ""))
    known = replace(facts(value("v1", "learning:language", {"value": "toy"})),
                    standing=Standing(since=DAY - timedelta(days=14), extra=PageExtra()))
    known = replace(known, type_facts=TypeFacts(ledgers={"words": tuple(rows)}), **over)
    return FoldTalk(ProgrammeRef(USER, SLUG), known, "Europe/Berlin", tuple(t for t in told if t.number not in gone), days,
                    held or {}, since, tuple(calls))


def evidence(id_, kind, words, turn=1, **fields):
    return replace(drill(id_, DAY), evidence_kind=f"learning:{kind}", fields=fields, answer_text=words,
                   source=EvidenceSource(kind="turn_quote", modality="typed", turn_ids=(f"t-{turn}",)))


def item(of, number, kind, quote, programme=None, **fields):
    turn = next(t for t in of.turns if t.number == number)
    return FoldItem(FoldWrite(1, number, kind, quote, "toy reason", fields), turn, quote, of.days[number], of, programme)
