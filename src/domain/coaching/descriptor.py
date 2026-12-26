"""The type descriptor (COACHING_PLATFORM_RFC §5.5.1): the one value a type's domain package builds
(`descriptor(data)`, over the package's own data files: `type_data.py`) with its first seven extension points; point
8, `services`, is the type's I/O half, registered beside it. Pure.

`package` is the package id, the `type:` of the type's `template.yaml`; the kernel maps it to `ProjectType` only at
the host edge, so a test-only type is no enum member. A predicate or rule that data names (a milestone's `when`) is a
pure function the descriptor exports under that name in `predicates`; startup refuses a name with no function.
`value_sets` are the sets of ids only the type's data knows, by the name a field's `values_from` gives: such a field
takes one of them alone, and a refusal names the closest.
`unit_plan_rule` is what the type asks of the lines of a unit's plan beyond their fields: `(outline, cited, standing) ->
problems`, over the lines as they would be stored, what the plan cites by name (`<attribute>:<key>`, the references that
resolved) and the numbers of the lines it takes over unchanged from the plan in force. A problem refuses the plan, whichever
step writes it; a plan saved before is never judged again, so a type asks nothing new of the standing lines.
`value_rule` is what the type asks of a value beyond its fields, where only its own data can tell (`ValueRule`).
`policies` is the type's `POLICY_OVERRIDES`, applied to the kernel's switches once at startup.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import AbstractSet, Any, Callable, Mapping, Optional, Sequence, Tuple

from .extension.boxes import Box, NamedThings, OpenPoints
from .extension.dues import DuesSpec
from .extension.pack import PackSpec
from .extension.steps import StepsSpec
from .extension.views import Views
from .extension.vocabulary import Attribute, Vocabulary
from .facts import Facts
from .kernel_vocabulary import KERNEL_VOCABULARY
from .names import LET_GO

UnitPlanRule = Callable[[Sequence[Mapping[str, Any]], Sequence[str], AbstractSet[int]], Tuple[str, ...]]


@dataclass(frozen=True)
class ValueRule:
    """`problem(attribute, fields, facts)`: why the value of `attribute` is refused, "" when it stands. It is asked of the
    attributes `reads` names, over the fields as they would be stored and the values in force of the attributes named
    beside each, read in the write's own transaction; a value stored before is never judged again."""

    reads: Mapping[str, Tuple[str, ...]]
    problem: Callable[[str, Mapping[str, Any], Facts], str]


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
    value_sets: Mapping[str, Tuple[str, ...]] = field(default_factory=dict)
    # Whether the hints of a run stay in the talk beside their turn until the fold (`domain/turn_hints.py`), and the
    # current turn's say so in their heading. False: a hint lives in the request of its run alone.
    hints_stay: bool = False
    # Whether the fold of a project's talk may write to the type's records (`extension/fold.py`), and a stored turn keeps
    # for it whether the client's words were typed. False: the fold writes files alone.
    writes_at_fold: bool = False
    # The attributes such a fold may set or add to, beside evidence: what a talk shows and its reader may judge. Where the
    # programme stands, its plans and what was agreed are never among them.
    fold_sets: Tuple[str, ...] = ()
    # Whether the type's runs are a room of their own: Smart then sends the short start prompt, one for every run of the
    # type, in which nothing of the ordinary project's stands (`ProjectRunHooks.own_room`). False: Smart's as for any project.
    own_room: bool = False
    unit_plan_rule: Optional[UnitPlanRule] = None
    value_rule: Optional[ValueRule] = None

    def box(self, box_id: str) -> Box:
        found = next((b for b in self.boxes if b.id == box_id), None)
        if found is None:
            raise KeyError(f"no box {box_id!r} in {self.package}")
        return found

    @property
    def attributes(self) -> Tuple[Attribute, ...]:
        """The attributes a programme of the type holds: the kernel's, then its own. What an open point is let go by is
        only of a type that declares open points."""
        kernel = (a for a in KERNEL_VOCABULARY.attributes if a.key != LET_GO or self.open_points is not None)
        return (*kernel, *self.vocabulary.attributes)

    @property
    def open_points(self) -> Optional[OpenPoints]:
        """What it declares of its open points (`open_points.py`); None: it has none."""
        return self.named.open_points

    @property
    def named(self) -> NamedThings:
        """The things the lines of its unit plans name: those of the box that makes sittings."""
        return self.sitting_box.named if self.sitting_box is not None else NamedThings()

    @property
    def sitting_box(self) -> Optional[Box]:
        """The box that makes sittings."""
        return next((b for b in self.boxes if b.makes_sittings), None)
