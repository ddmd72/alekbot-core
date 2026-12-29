"""The kernel's public API for types (COACHING_PLATFORM_RFC §4.1, §7.1 rules 2 and 5): a type package imports from
the kernel only this module, and only the names in `__all__`. It imports nothing outside the kernel.

What a type needs to build its descriptor (the data composition hands its factory, the eight extension points' shapes,
and the parser of its vocabulary's data), to read the facts its due kinds, cards, boxes and views receive, to open and
close its sittings (`SittingInterface`, for the `CoachingRun` its handler is bound to), the programme a run is bound to
(`BoundProgramme`: its run and the coaching tool's write), and the kernel's stored names it
may refer to.
"""
from .bound_programme import BoundProgramme
from .breaks import covers, span_end
from .coaching_tool_texts import modality_refusals
from .descriptor import TypeDescriptor, ValueRule
from .extension.boxes import (NEXT_LINE_FIELD, Answer, Box, KnownMark, LineRule, NamedThings, NamelessLine, Opener, OpenPoints,
                              SittingEvidence, SittingRule, SittingView, Verdict)
from .extension.dues import CardKind, CardsFound, DueKind, DueLine, DuesSpec, RankedCard
from .extension.fold import FoldItem, FoldResult, FoldTalk, FoldTurn, FoldWrite, Gap, TalkReading, TalkRequest, TypeFold, result_of
from .extension.pack import PackContent, PackRecords, PackSpec, PlanCount
from .extension.services import ProgrammeRef, TypeServices
from .extension.steps import (ChecklistItem, ChecklistKind, ClientWait, ExitWrite, Held, Milestone, Rests, StepsSpec, StepUse,
                              TypeStep, TypeStepKind)
from .extension.views import (LINE_STATE_MAX, FeedRender, Page, PageExtra, PageRead, PageSource, StateView,
                              SummarySection, Views)
from .extension.vocabulary import (Attribute, BreakKind, EvidenceKind, FieldKind, FieldSpec, KeyKind, Layer,
                                   MergeRule, Origin, PlanFields, StandingScheme, TypeFact, TypeFactKind, Vocabulary)
from .day_message import DayMessage
from .day_plan import DayLine, DayPlan, DayRow
from .facts import LOOKBACK_DAYS, RECENT_DAYS, Facts, TypeFacts
from .kept_text import KeptState, KeptText
from .ladder import silence
from .line_rule import missing_things, owes, owes_alone, with_line_rule
from .line_versions import same_line
from .nameable import nameable
from .names import (COMMON_TEXT, MAX_EVIDENCE_NOTE, PACK_COPY_AT_FRAME, PACK_COPY_AT_START, PACK_VERSION, RAN, RAN_FIELD,
                    STOPPED, STOPPED_FIELD, STOPPED_WORDS_FIELD, TRIAL_LINE, CheckProgress, EntryStatus, Flag, Outcome,
                    PartStands, Practice)
from .pages import page_lines, type_page
from .quote import find_quote
from .records import EvidenceRecord, PlanRecord, SittingLine, SittingRecord, ValueRecord
from .run import CoachingRun
from .run_kind import RunKind
from .sitting_day import agreed_days, agreed_on
from .sitting_interface import SittingAnswer, SittingInterface, SittingStanding
from .sitting_plan import Planned, PlanPart, SittingPlan, plan_schema
from .standing import Standing
from .stored_pack import PackPassport, StoredPack
from .talk_read import sitting_numbers
from .type_data import TypeData
from .vocabulary_parse import parse_vocabulary
from .write_call import WriteAnswer

__all__ = [
    "Answer",
    "Attribute", "BoundProgramme", "Box", "BreakKind", "COMMON_TEXT", "CardKind", "CardsFound", "CheckProgress",
    "ChecklistItem", "ChecklistKind", "ClientWait", "CoachingRun", "DayLine", "DayMessage", "DayPlan", "DayRow", "DueKind", "DueLine", "DuesSpec", "EntryStatus",
    "EvidenceKind", "EvidenceRecord", "ExitWrite",
    "Facts", "FeedRender", "FieldKind", "FieldSpec", "Flag", "FoldItem", "FoldResult", "FoldTalk", "FoldTurn", "FoldWrite", "Gap", "Held", "KeptState", "KeptText", "KeyKind", "KnownMark", "LINE_STATE_MAX", "LOOKBACK_DAYS", "Layer", "LineRule", "MAX_EVIDENCE_NOTE",
    "MergeRule", "Milestone",
    "NEXT_LINE_FIELD", "NamedThings", "NamelessLine", "OpenPoints", "Opener", "Origin", "Outcome", "PACK_COPY_AT_FRAME", "PACK_COPY_AT_START", "PACK_VERSION",
    "PackContent", "PackPassport", "PackRecords", "PackSpec", "Page", "PageExtra", "PageRead", "PageSource", "PartStands", "PlanCount", "PlanFields", "PlanPart", "PlanRecord", "Planned", "Practice", "ProgrammeRef", "Rests",
    "RAN", "RAN_FIELD", "RECENT_DAYS", "RankedCard", "RunKind", "STOPPED", "STOPPED_FIELD", "STOPPED_WORDS_FIELD", "SittingAnswer", "SittingEvidence",
    "SittingInterface", "SittingLine", "SittingPlan", "SittingRecord", "SittingRule", "SittingStanding", "SittingView", "Standing", "StandingScheme",
    "StateView", "StepUse", "StepsSpec", "StoredPack",
    "SummarySection", "TRIAL_LINE", "TalkReading", "TalkRequest", "TypeData", "TypeDescriptor", "TypeFact", "TypeFactKind", "TypeFacts", "TypeFold",
    "TypeServices", "TypeStep", "TypeStepKind", "ValueRecord", "ValueRule", "Verdict", "Views", "Vocabulary", "WriteAnswer",
    "agreed_days", "agreed_on", "covers", "find_quote", "missing_things", "modality_refusals", "nameable", "owes", "owes_alone", "page_lines", "parse_vocabulary", "plan_schema", "result_of", "same_line", "silence", "sitting_numbers", "span_end", "type_page", "with_line_rule",
]
