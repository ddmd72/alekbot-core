"""Learning's descriptor (COACHING_PLATFORM_RFC §5.5.1, §5.6.1): the one value the kernel runs a Learning course by,
built from the package's data (`vocabulary.py`) and its pure modules (`steps.py`, `boxes.py`). Composition registers it
at the switch (P18); until then nothing calls it outside the tests.

What is declared here and not filled yet, each with the change that brings it: the dues and cards, the pages and
summary sections, the pack's parsing and choice, and the lesson's rule. `POLICY_OVERRIDES` is empty: every switch of the
kernel has the value a course needs. A pack is copied into a course part by part (`PACK_PARTS`): the grammar and the
can-dos by half-level, the transfer errors by first-language layer and half-level, and the rest whole.

Public interface:
    descriptor(data) -> TypeDescriptor      ValueError naming what in the package's data does not fit
    POLICY_OVERRIDES, PACK_PARTS
"""
from __future__ import annotations

from typing import Any, Final, Mapping, Tuple

from ...coaching.api import DuesSpec, PackSpec, TypeData, TypeDescriptor, Views
from .boxes import BOXES
from .steps import PREDICATES, STEPS
from .vocabulary import PACKAGE, learning_vocabulary

POLICY_OVERRIDES: Mapping[str, Any] = {}
PACK_PARTS: Final[Tuple[str, ...]] = ("grammar-<half>", "sounds", "phrases", "cando-<half>", "errors-<layer>-<half>",
                                      "checks", "lists")


def descriptor(data: TypeData) -> TypeDescriptor:
    return TypeDescriptor(package=PACKAGE, vocabulary=learning_vocabulary(data), steps=STEPS, dues=DuesSpec(),
                          boxes=BOXES, views=Views(page_by="skill"), policies=POLICY_OVERRIDES,
                          pack=PackSpec(parts=PACK_PARTS), predicates=PREDICATES)
