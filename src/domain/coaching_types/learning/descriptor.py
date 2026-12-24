"""Learning's descriptor (COACHING_PLATFORM_RFC §5.5.1, §5.6.1): the one value the kernel runs a Learning course by,
built from the package's data (`vocabulary.py`) and its pure modules (`steps.py`, `boxes.py`, `views.py`). Composition registers it
at the switch (P18); until then nothing calls it outside the tests.

What is declared here and not filled yet: the due kinds; the cards are `cards.py`'s. `POLICY_OVERRIDES` is empty: every switch of the kernel
has the value a course needs. The pack point is `pack_use.pack_spec` over the package's packs. The languages `learning:first_language` may take
are those the packs' first-language layers serve, and `other`: a language with no value could never be told and a value
with no layer would never show an error, so a difference is refused (packs of the first layout have no layers to compare).

Public interface:
    descriptor(data) -> TypeDescriptor      ValueError naming what in the package's data does not fit
    POLICY_OVERRIDES, PACK_PARTS (the names of a copy's parts, `pack.py`)
"""
from __future__ import annotations

from dataclasses import replace
from typing import Any, Callable, Mapping, Tuple

from ...coaching.api import Box, DuesSpec, Facts, KnownMark, TypeData, TypeDescriptor, Vocabulary
from .boxes import BOXES
from .cards import cards
from .course_pack import AnyPack, parse_packs
from .lesson_rule import KNOWN, CourseThings, LabelOf
from .pack import PACK_PARTS, Pack
from .pack_use import pack_spec
from .plan_scenes import scene_problems
from .steps import PREDICATES, STEPS
from .typical_mistakes import TYPICAL_MISTAKES, addresses
from .views import views
from .vocabulary import FIRST_LANGUAGE, ITEM_LABEL, LANGUAGE, OTHER, PACKAGE, learning_vocabulary

POLICY_OVERRIDES: Mapping[str, Any] = {}
__all__ = ["PACK_PARTS", "POLICY_OVERRIDES", "descriptor"]


def _check_first_languages(vocabulary: Vocabulary, packs: Tuple[AnyPack, ...]) -> None:
    records = [pack for pack in packs if isinstance(pack, Pack)]
    served = {language for pack in records for layer in pack.layers for language in layer.languages}
    attribute = vocabulary.attribute(FIRST_LANGUAGE)
    values = {value for spec in (attribute.fields if attribute else ()) for value in spec.values} - {OTHER}
    if records and values != served:
        raise ValueError(f"{FIRST_LANGUAGE} takes {sorted(values)}, the packs' layers serve {sorted(served)}")


def _completed(box: Box, addresses_: Callable[[Facts], str], things: CourseThings) -> Box:
    named = box.named
    points = replace(named.open_points, rests_on=things) if named.open_points is not None else None
    return replace(box, named=replace(named, addresses=addresses_, open_points=points,
                                      known=KnownMark(ITEM_LABEL, KNOWN, LabelOf(things), reads=(LANGUAGE,))))


def descriptor(data: TypeData) -> TypeDescriptor:
    vocabulary = learning_vocabulary(data)
    packs = parse_packs(data.packs, data.load)
    _check_first_languages(vocabulary, packs)
    covers = tuple((pack.code, language, layer.name) for pack in packs if isinstance(pack, Pack)
                   for layer in pack.layers for language in layer.languages)
    # Which page explains an id, what a can-do needs and which item a mistake belongs to depend on the packs, so what the
    # lesson's box says of its things is completed here, and so is the card that asks for a new form.
    things = CourseThings(tuple(pack for pack in packs if isinstance(pack, Pack)))
    boxes = tuple(_completed(box, addresses(covers), things) if box.makes_sittings else box for box in BOXES)
    return TypeDescriptor(package=PACKAGE, vocabulary=vocabulary, steps=STEPS, dues=DuesSpec(cards=cards(things)), boxes=boxes,
                          views=views(dict.fromkeys(layer for _, _, layer in covers), covers, things), policies=POLICY_OVERRIDES, pack=pack_spec(packs),
                          predicates=PREDICATES, value_sets={TYPICAL_MISTAKES: things.mistakes},
                          hints_stay=True, writes_at_fold=True, unit_plan_rule=scene_problems)
