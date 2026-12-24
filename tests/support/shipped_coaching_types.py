"""The coaching types the repository ships, found and never named, so a test of the kernel can cover them: every project
type package that says `coaching: true` and has a `coaching/vocabulary.yaml`, with the descriptor its domain package
builds from the package's own data, as composition builds it at startup. Registered or not: a type is shipped before the
switch registers it.

Public interface:
    shipped_descriptors() -> tuple of TypeDescriptor, by package id
    stored_name_lines(descriptor) -> set of golden-file lines (`<namespace> <token>`)
    take_registration_back(monkeypatch) -> None: what composition builds next has no registered type
"""
import importlib
from functools import lru_cache
from typing import Iterable, Set, Tuple

import pytest

from src.adapters.filesystem_project_template_loader import (PROJECT_PACKAGES_ROOT, load_project_packages,
                                                             load_yaml_text)
from src.composition import coaching_setup, project_setup
from src.domain.coaching.descriptor import TypeDescriptor
from src.domain.coaching.extension.vocabulary import FieldKind, FieldSpec
from src.domain.coaching.type_data import TypeData


def take_registration_back(monkeypatch: pytest.MonkeyPatch) -> None:
    """The state before the switch, and after its way back (COACHING_PLATFORM_RFC §8.2): no coaching type registered."""
    monkeypatch.setattr(coaching_setup, "COACHING_TYPES", ())
    monkeypatch.setattr(project_setup, "COACHING_TYPES", ())
    monkeypatch.setattr(project_setup, "REGISTERED_COACHING_TYPES", frozenset())


@lru_cache(maxsize=1)
def shipped_descriptors() -> Tuple[TypeDescriptor, ...]:
    packages = load_project_packages(PROJECT_PACKAGES_ROOT)
    found = []
    for project_type, package in sorted(packages.types.items(), key=lambda item: item[0].value):
        if package.pack.coaching and "vocabulary.yaml" in package.coaching_files:
            module = importlib.import_module(f"src.domain.coaching_types.{project_type.value}.descriptor")
            found.append(module.descriptor(TypeData(package.coaching_files, package.pack_files, load_yaml_text)))
    return tuple(found)


def _field_lines(owner: str, specs: Iterable[FieldSpec]) -> Set[str]:
    lines = {f"field:{owner} {spec.name}" for spec in specs}
    for spec in specs:
        if spec.kind in (FieldKind.ENUM, FieldKind.IDS):
            lines |= {f"value:{owner}.{spec.name} {value}" for value in spec.values}
    return lines


def stored_name_lines(d: TypeDescriptor) -> Set[str]:
    """Every name `d` declares beside its attributes and evidence kinds, which the golden test walks by vocabulary."""
    v, lines = d.vocabulary, set()

    def add(namespace: str, tokens: Iterable[str]) -> None:
        lines.update(f"{namespace} {token}" for token in tokens)

    add("step", (step.id for step in d.steps.type_steps))
    add("milestone", (m.id for m in d.steps.milestones))
    add("due_kind", (k.id for k in d.dues.due_kinds))
    add("card", (c.id for c in d.dues.cards))
    add("source", v.sources)
    add("origin", (o.id for o in v.origins))
    add("break_kind", (k.id for k in v.break_kinds))
    add("type_fact", (f.name for f in v.type_facts))
    add("pack_part", d.pack.parts)
    for box in d.boxes:
        add("box", [box.id])
        add("closer", box.closers)
        lines.update(_field_lines(box.id, box.record_fields))
    for kind in v.evidence_kinds:
        lines.update(_field_lines(kind.id, kind.fields))
    lines.update(_field_lines("line", v.plan_fields.line_fields))
    # The type's values of the kernel's own enumerations (`frame`, `setting`, a unit's kind) and its size unit.
    add(f"value:frame.value:{d.package}", v.frame_values)
    add(f"value:setting.value:{d.package}", v.setting_values)
    add(f"value:unit.kind:{d.package}", v.plan_fields.unit_kinds)
    add(f"value:size_unit:{d.package}", [v.plan_fields.size_unit])
    return lines
