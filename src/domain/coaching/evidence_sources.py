"""Where one record of evidence may come from (COACHING_PLATFORM_RFC §5.5.2, §5.3.1, §5.3.7 item 5). Pure.

Why a kind says more than a list. One kind of evidence can hold two sorts of proof: something shown in typed words, and
something only a recording can show. A list of sources alone would let the first stand in for the second, and a
judgement would then rest on evidence of another thing. So a kind declares `sources`, what it may come from at all;
`modalities`, how the client's words of a turn may have come; and `sources_by`, for one of its fields, the sources each
value of that field narrows it to. The write tool refuses what does not fit, and the checklist counts by the same rule.

| Rule | The record | Answer |
|---|---|---|
| `sources` | a source the kind does not list | refused |
| `modalities` | a turn's words (`turn`, `turn_quote`) in a modality the kind does not list | refused |
| `modalities` | any other source (a file's quote, code): it records no modality of a turn | not asked |
| `modalities` | none declared | any modality |
| `sources_by` | the field holds a value that has its own sources | refused unless the source is one of them |
| `sources_by` | the field holds another value | the kind's `sources` hold |
| `sources_by` | the field is not given | refused: what the record proves cannot be told |

Public interface:
    source_taken(kind, source) -> bool
    modality_taken(kind, source, modality) -> bool
    sources_for(kind, fields) -> tuple of sources        empty when the field `sources_by` names is not given
    counts(kind, source, modality, fields) -> bool       every rule at once
"""
from __future__ import annotations

from typing import Any, Mapping, Optional, Tuple

from .extension.vocabulary import EvidenceKind
from .names import TURN_SOURCES


def source_taken(kind: EvidenceKind, source: str) -> bool:
    return source in kind.sources


def modality_taken(kind: EvidenceKind, source: str, modality: Optional[str]) -> bool:
    return not kind.modalities or source not in TURN_SOURCES or modality in kind.modalities


def sources_for(kind: EvidenceKind, fields: Mapping[str, Any]) -> Tuple[str, ...]:
    """The sources a record with `fields` may come from, by the table's `sources_by` rows."""
    by = kind.sources_by
    if by is None:
        return kind.sources
    value = fields.get(by.field)
    if value is None:
        return ()
    return dict(by.sources).get(str(value), kind.sources)


def counts(kind: EvidenceKind, source: str, modality: Optional[str], fields: Mapping[str, Any]) -> bool:
    return (source_taken(kind, source) and modality_taken(kind, source, modality)
            and source in sources_for(kind, fields))
