"""The coaching registry (COACHING_PLATFORM_RFC §5.5.1, §4.1): the registered types keyed by package id, each with
its descriptor, its data half and its resolved switches, and every problem startup validation found. Pure.

Composition builds it once at startup from its `COACHING_TYPES` list and refuses to start when `problems()` is not
empty. The registry maps a package id to `ProjectType` only at the host edge, so a test-only type is no enum member.

This module holds the registry and its entry, one concept, waiving the one-public-class rule (RFC §4.1).

Public interface:
    TypeRegistration(descriptor, data, assets)    what composition hands in for one type
    RegisteredType(descriptor, data, switches)
    CoachingRegistry.build(registrations) -> CoachingRegistry
    registry.entry(package), registry.is_coaching(package), registry.problems(), registry.descriptors()
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Mapping, Tuple

from .descriptor import TypeDescriptor
from .switches import Switches, resolve
from .validation import TypeAssets, descriptor_problems


@dataclass(frozen=True)
class TypeRegistration:
    descriptor: TypeDescriptor
    data: Mapping[str, str] = field(default_factory=dict)   # the type package's coaching files, as text
    assets: TypeAssets = TypeAssets()


@dataclass(frozen=True)
class RegisteredType:
    descriptor: TypeDescriptor
    data: Mapping[str, str]
    switches: Switches


class CoachingRegistry:
    def __init__(self, entries: Mapping[str, RegisteredType], problems: Tuple[str, ...]) -> None:
        self._entries = dict(entries)
        self._problems = problems

    @classmethod
    def build(cls, registrations: Iterable[TypeRegistration]) -> "CoachingRegistry":
        entries: Dict[str, RegisteredType] = {}
        problems: List[str] = []
        for reg in registrations:
            package = reg.descriptor.package
            if package in entries:
                problems.append(f"{package}: registered twice")
                continue
            problems.extend(f"{package}: {p}" for p in descriptor_problems(reg.descriptor, reg.assets))
            try:
                switches = resolve(reg.descriptor.policies)
            except TypeError as exc:
                problems.append(f"{package}: policy override refused: {exc}")
                switches = Switches()
            entries[package] = RegisteredType(reg.descriptor, reg.data, switches)
        return cls(entries, tuple(problems))

    def entry(self, package: str) -> RegisteredType:
        return self._entries[package]

    def is_coaching(self, package: str) -> bool:
        return package in self._entries

    def problems(self) -> Tuple[str, ...]:
        return self._problems

    def descriptors(self) -> Tuple[TypeDescriptor, ...]:
        """Every registered type's descriptor, by package id (the store's schema is built over them, P10)."""
        return tuple(self._entries[package].descriptor for package in sorted(self._entries))
