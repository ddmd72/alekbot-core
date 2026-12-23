"""The type descriptor (COACHING_PLATFORM_RFC §5.5.1): the one value a type's domain package builds
(`descriptor(data)`, over the package's own data files: `type_data.py`) with its first seven extension points; point
8, `services`, is the type's I/O half, registered beside it. Pure.

`package` is the package id, the `type:` of the type's `template.yaml`; the kernel maps it to `ProjectType` only at
the host edge, so a test-only type is no enum member. A predicate or rule that data names (a milestone's `when`) is a
pure function the descriptor exports under that name in `predicates`; startup refuses a name with no function.
`policies` is the type's `POLICY_OVERRIDES`, applied to the kernel's switches once at startup.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Optional, Tuple

from .extension.boxes import Box, NamedThings
from .extension.dues import DuesSpec
from .extension.pack import PackSpec
from .extension.steps import StepsSpec
from .extension.views import Views
from .extension.vocabulary import Vocabulary
from .facts import Facts


@dataclass(frozen=True)
class TypeDescriptor:
    package: str
    vocabulary: Vocabulary
    steps: StepsSpec
    dues: DuesSpec
    boxes: Tuple[Box, ...]
    views: Views
    policies: Mapping[str, Any] = field(default_factory=dict)
    pack: PackSpec = PackSpec()
    predicates: Mapping[str, Callable[[Facts], bool]] = field(default_factory=dict)

    def box(self, box_id: str) -> Box:
        found = next((b for b in self.boxes if b.id == box_id), None)
        if found is None:
            raise KeyError(f"no box {box_id!r} in {self.package}")
        return found

    @property
    def named(self) -> NamedThings:
        """The things the lines of its unit plans name: those of the box that makes sittings."""
        return self.sitting_box.named if self.sitting_box is not None else NamedThings()

    @property
    def sitting_box(self) -> Optional[Box]:
        """The box that makes sittings."""
        return next((b for b in self.boxes if b.makes_sittings), None)
