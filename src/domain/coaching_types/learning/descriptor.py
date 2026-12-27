"""Learning's descriptor (COACHING_PLATFORM_RFC §5.5.1, §5.6.1): the one value the kernel runs a Learning course by,
built from the package's data (`vocabulary.py`) and its pure modules (`steps.py`, `boxes.py`, `views.py`). Composition registers it
(`coaching_setup.COACHING_TYPES`).

What is declared here and not filled yet: the due kinds; the cards are `cards.py`'s. `POLICY_OVERRIDES` is empty: every switch of the kernel
has the value a course needs. The pack point is `pack_use.pack_spec` over the packs held (`TypeData.packs`). The languages `learning:first_language` may take
are those the packs' first-language layers serve, and `other`. A layer's language with no value could never be told: such a pack is
refused. A value with no layer would never show an error: this too is refused of the folder's text, where an author can mend
it before it is uploaded; of the stored packs it is not, since a language that did not load must not stop the others (packs of
the first layout have no layers to compare).

Public interface:
    descriptor(data, lessons_read=False) -> TypeDescriptor      ValueError naming what in the package's data does not fit;
                                            `lessons_read`: whether this process has lessons read once more after their fold
                                            (`COACHING_TALK_READ`), which a section and a card go by
    descriptor_alone(data, pack) -> TypeDescriptor      over one stored pack, whatever the others: ValueError when the type
                                            refuses it. The start asks this of each pack before it takes it
    POLICY_OVERRIDES, PACK_PARTS (the names of a copy's parts, `pack.py`)
"""
from __future__ import annotations

from dataclasses import replace
from typing import Any, Mapping, Tuple

from ...coaching.api import Box, DuesSpec, KnownMark, StoredPack, TypeData, TypeDescriptor, Vocabulary
from .assessment import mode_now
from .boxes import BOXES
from .cards import cards
from .course_pack import AnyPack, parse_packs
from .fold_amends import FOLD_SETS
from .lesson_rule import KNOWN, CourseThings, LabelOf
from .pack import PACK_PARTS, Pack
from .pack_stored import pack_of
from .pack_use import pack_spec
from .steps import PREDICATES, STEPS
from .value_rule import value_rule
from .typical_mistakes import TYPICAL_MISTAKES
from .views import views
from .vocabulary import FIRST_LANGUAGE, ITEM_LABEL, LANGUAGE, OTHER, PACKAGE, learning_vocabulary, vocabulary_with

POLICY_OVERRIDES: Mapping[str, Any] = {}
__all__ = ["PACK_PARTS", "POLICY_OVERRIDES", "descriptor", "descriptor_alone"]


def _check_first_languages(vocabulary: Vocabulary, packs: Tuple[AnyPack, ...], *, every_value: bool) -> None:
    """Every layer's language has a value; with `every_value`, every value has a layer too (module docstring)."""
    records = [pack for pack in packs if isinstance(pack, Pack)]
    served = {language for pack in records for layer in pack.layers for language in layer.languages}
    attribute = vocabulary.attribute(FIRST_LANGUAGE)
    values = {value for spec in (attribute.fields if attribute else ()) for value in spec.values} - {OTHER}
    if records and (served - values or (every_value and values - served)):
        raise ValueError(f"{FIRST_LANGUAGE} takes {sorted(values)}, the packs' layers serve {sorted(served)}")


def _completed(box: Box, things: CourseThings) -> Box:
    named = box.named
    points = replace(named.open_points, rests_on=things) if named.open_points is not None else None
    return replace(box, named=replace(named, open_points=points,
                                      known=KnownMark(ITEM_LABEL, KNOWN, LabelOf(things), reads=(LANGUAGE,))))


def descriptor(data: TypeData, lessons_read: bool = False) -> TypeDescriptor:
    vocabulary = learning_vocabulary(data)
    if isinstance(data.packs, Mapping):
        return _over(vocabulary, parse_packs(data.packs, data.load), every_value=True, lessons_read=lessons_read)
    return _over(vocabulary, tuple(map(pack_of, data.packs)), every_value=False, lessons_read=lessons_read)


def descriptor_alone(data: TypeData, pack: StoredPack) -> TypeDescriptor:
    return _over(vocabulary_with(data, (pack.code,)), (pack_of(pack),), every_value=False)


def _over(vocabulary: Vocabulary, packs: Tuple[AnyPack, ...], *, every_value: bool, lessons_read: bool = False) -> TypeDescriptor:
    _check_first_languages(vocabulary, packs, every_value=every_value)
    covers = tuple((pack.code, language, layer.name) for pack in packs if isinstance(pack, Pack)
                   for layer in pack.layers for language in layer.languages)
    # What a can-do needs and which item a mistake belongs to depend on the packs, so what the lesson's box says
    # of its things is completed here, and so is the card that asks for a new form.
    things = CourseThings(tuple(pack for pack in packs if isinstance(pack, Pack)))
    boxes = tuple(_completed(box, things) if box.makes_sittings else box for box in BOXES)
    return TypeDescriptor(package=PACKAGE, vocabulary=vocabulary, steps=STEPS, dues=DuesSpec(cards=cards(things, lessons_read)), boxes=boxes,
                          views=views(dict.fromkeys(layer for _, _, layer in covers), covers, things, lessons_read), policies=POLICY_OVERRIDES, pack=pack_spec(packs),
                          predicates=PREDICATES, value_sets={TYPICAL_MISTAKES: things.mistakes},
                          hints_stay=True, writes_at_fold=True, fold_sets=FOLD_SETS, own_room=True,
                          value_rule=value_rule(things.packs), mode_now=mode_now)
