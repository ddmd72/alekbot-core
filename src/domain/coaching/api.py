"""The kernel's public API for types (COACHING_PLATFORM_RFC §4.1, §7.1 rules 2 and 5): a type package imports from
the kernel only this module, and only the names in `__all__`. It imports nothing outside the kernel.

What a type needs to build its descriptor (the data composition hands its factory, the eight extension points' shapes,
and the parser of its vocabulary's data), to read the facts its due kinds, cards, boxes and views receive, and the
kernel's stored names it may refer to.
"""
from .descriptor import TypeDescriptor
from .extension.boxes import Box, Opener, SittingRule
from .extension.dues import CardKind, DueKind, DueLine, DuesSpec, RankedCard
from .extension.pack import PackContent, PackSpec
from .extension.services import TypeServices
from .extension.steps import (ChecklistItem, ChecklistKind, ClientWait, ExitWrite, Milestone, StepsSpec, StepUse,
                              TypeStep, TypeStepKind)
from .extension.views import FeedRender, Page, SummarySection, Views
from .extension.vocabulary import (Attribute, BreakKind, EvidenceKind, FieldKind, FieldSpec, KeyKind, Layer,
                                   MergeRule, Origin, PlanFields, StandingScheme, TypeFact, TypeFactKind, Vocabulary)
from .day_plan import DayPlan, DayRow
from .facts import Facts, TypeFacts
from .names import COMMON_TEXT, PACK_COPY_AT_FRAME, PACK_COPY_AT_START, CheckProgress, Outcome, Practice
from .records import SittingLine, SittingRecord, ValueRecord
from .type_data import TypeData
from .vocabulary_parse import parse_vocabulary

__all__ = [
    "Attribute", "Box", "BreakKind", "COMMON_TEXT", "CardKind", "CheckProgress", "ChecklistItem", "ChecklistKind",
    "ClientWait", "DayPlan", "DayRow", "DueKind", "DueLine", "DuesSpec", "EvidenceKind", "ExitWrite", "Facts",
    "FeedRender", "FieldKind", "FieldSpec", "KeyKind", "Layer", "MergeRule", "Milestone", "Opener", "Origin",
    "Outcome", "PACK_COPY_AT_FRAME", "PACK_COPY_AT_START", "PackContent", "PackSpec", "Page", "PlanFields", "Practice", "RankedCard", "SittingLine", "SittingRecord",
    "SittingRule", "StandingScheme", "StepUse", "StepsSpec", "SummarySection", "TypeData", "TypeDescriptor", "TypeFact",
    "TypeFactKind", "TypeFacts", "TypeServices", "TypeStep", "TypeStepKind", "ValueRecord", "Views", "Vocabulary",
    "parse_vocabulary",
]
