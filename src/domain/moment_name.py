"""The grammar of a moment's file name: the only source of a moment's attributes. Pure: stdlib and domain.

    <moment>[_by_<values>|_not-by_<values>][_for_<values>|_not-for_<values>].md

`<moment>` is hyphenated words (`[a-z0-9]+(-[a-z0-9]+)*`; it may itself hold `-or-`, as in `spawn-or-absorb-goal`:
only a value list splits on it). A dimension (input, then mode: `domain/moment_vocabulary.py`) is left out when the
moment is not restricted in it, or names an `only` list (`_by_`, `_for_`) or a `not` list (`_not-by_`, `_not-for_`) of
vocabulary values joined by `-or-`. In a mode list a contour type (`goal`, `area`, `learning`) stands for every mode of that
type a project is kept in, never for a mode of the run alone (`ModeValue.of_run`).

Every set of attributes has exactly one name, so two names never mean the same moment: the role order is fixed (by,
then for); a list holds no repeat and follows vocabulary order (a type sits where its first mode would); a list naming
every mode of a type names the type instead, and never a mode beside its own type; a list never names every value of
its dimension (an `only` list of everything is no restriction, a `not` list of everything is a moment that never
applies). `render_moment_name(parse_moment_name(n)) == n` for every name the parser accepts.

This module holds several small public classes on purpose (one grammar: the kind of a restriction, a restriction and a
parsed name), waiving the one-public-class rule: they are parsed and rendered together.

Public interface:
    RestrictionKind                                   ANY / ONLY / NOT
    Restriction(kind, values)                         .allows(value); values are concrete (a type expanded)
    MomentName(moment, input, mode)                   checked on construction (PlaybookError)
    parse_moment_name(file_name) -> MomentName        raises PlaybookError naming the file name
    render_moment_name(name) -> str                   the canonical file name
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum

from .exceptions import PlaybookError
from .moment_vocabulary import DIMENSIONS, INPUT_DIMENSION, MODE_DIMENSION, Dimension

MOMENT_EXTENSION = ".md"
_WORDS = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
_ROLE_SEPARATOR = "_"
_LIST_JOIN = "-or-"


class RestrictionKind(str, Enum):
    """How a moment is restricted in one dimension: not at all, to the listed values, or to every other value."""
    ANY = "any"
    ONLY = "only"
    NOT = "not"


@dataclass(frozen=True)
class Restriction:
    """A moment's restriction in one dimension. `values` are concrete vocabulary values (a contour type already expanded
    to its modes): empty for ANY, non-empty otherwise."""
    kind: RestrictionKind = RestrictionKind.ANY
    values: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        if (self.kind is RestrictionKind.ANY) != (not self.values):
            raise ValueError(f"a {self.kind.value} restriction with values {sorted(self.values)}")

    def allows(self, value: str) -> bool:
        """True when a moment so restricted applies at `value`."""
        if self.kind is RestrictionKind.ANY:
            return True
        return (value in self.values) is (self.kind is RestrictionKind.ONLY)


@dataclass(frozen=True)
class MomentName:
    """A parsed name: the moment part and its restriction per dimension. Construction refuses (PlaybookError) a moment
    part outside the word alphabet, a value outside the dimension's vocabulary, and a list naming every value."""
    moment: str
    input: Restriction = Restriction()
    mode: Restriction = Restriction()

    def __post_init__(self) -> None:
        if not _WORDS.fullmatch(self.moment):
            raise PlaybookError(f"the moment part {self.moment!r} is not hyphenated lowercase words")
        _check_restriction(INPUT_DIMENSION, self.input)
        _check_restriction(MODE_DIMENSION, self.mode)


def parse_moment_name(file_name: str) -> MomentName:
    """The attributes a moment's file name states; raises PlaybookError naming the file name and what is wrong."""
    if not file_name.endswith(MOMENT_EXTENSION):
        raise _refused(file_name, "a moment is a .md file")
    moment, *roles = file_name[:-len(MOMENT_EXTENSION)].split(_ROLE_SEPARATOR)
    if not _WORDS.fullmatch(moment):
        raise _refused(file_name, f"the moment part {moment!r} is not hyphenated lowercase words")
    restrictions: dict[str, Restriction] = {}
    last = -1
    for i in range(0, len(roles), 2):
        role = roles[i]
        found = _ROLES.get(role)
        if found is None:
            raise _refused(file_name, f"{role!r} is not a role word")
        dimension, kind = found
        position = DIMENSIONS.index(dimension)
        if dimension.name in restrictions:
            raise _refused(file_name, f"the {dimension.name} dimension is restricted twice")
        if position < last:
            raise _refused(file_name, f"{role!r} comes after a later role word (the order is by, then for)")
        last = position
        text = roles[i + 1] if i + 1 < len(roles) else ""
        try:
            restrictions[dimension.name] = Restriction(kind, _parse_list(dimension, text))
        except PlaybookError as error:
            raise _refused(file_name, f"{role!r}: {error}") from None
    try:
        return MomentName(moment, **restrictions)
    except PlaybookError as error:
        raise _refused(file_name, str(error)) from None


def render_moment_name(name: MomentName) -> str:
    """The canonical file name of `name` (a full contour type collapsed to its name)."""
    return (name.moment + _render(INPUT_DIMENSION, name.input) + _render(MODE_DIMENSION, name.mode)
            + MOMENT_EXTENSION)


_ROLES: dict[str, tuple[Dimension, RestrictionKind]] = {
    word: (dimension, kind)
    for dimension in DIMENSIONS
    for word, kind in ((dimension.only_word, RestrictionKind.ONLY), (dimension.not_word, RestrictionKind.NOT))
}


def _refused(file_name: str, reason: str) -> PlaybookError:
    return PlaybookError(f"moment name {file_name!r}: {reason}")


def _order(dimension: Dimension, item: str) -> int:
    """An item's place in vocabulary order: a value's own, a group's that of its first value."""
    return dimension.values.index(dimension.groups[item][0] if item in dimension.groups else item)


def _parse_list(dimension: Dimension, text: str) -> frozenset[str]:
    """The concrete values a list names, a group expanded; refuses every form that is not the canonical one."""
    if not text:
        raise PlaybookError("the value list is empty")
    items = text.split(_LIST_JOIN)
    for item in items:
        if item not in dimension.values and item not in dimension.groups:
            raise PlaybookError(f"{item!r} is not a value of the {dimension.name} dimension")
    if len(set(items)) != len(items):
        raise PlaybookError("a value is repeated")
    for group, members in dimension.groups.items():
        if group in items and any(member in items for member in members):
            raise PlaybookError(f"a {group} mode is listed beside {group!r}, which already holds it")
        if group not in items and all(member in items for member in members):
            raise PlaybookError(f"every {group} mode is listed: write {group!r}")
    keys = [_order(dimension, item) for item in items]
    if keys != sorted(keys):
        raise PlaybookError("the values are out of vocabulary order")
    return frozenset(value for item in items for value in dimension.groups.get(item, (item,)))


def _check_restriction(dimension: Dimension, restriction: Restriction) -> None:
    if restriction.kind is RestrictionKind.ANY:
        return
    if unknown := restriction.values - set(dimension.values):
        raise PlaybookError(f"{sorted(unknown)} are not values of the {dimension.name} dimension")
    if restriction.values == set(dimension.values):
        if restriction.kind is RestrictionKind.NOT:
            raise PlaybookError(f"the not list excludes every {dimension.name} value: the moment never applies")
        raise PlaybookError(f"the only list names every {dimension.name} value: leave the {dimension.name} out")


def _render(dimension: Dimension, restriction: Restriction) -> str:
    if restriction.kind is RestrictionKind.ANY:
        return ""
    items: list[str] = []
    covered: set[str] = set()
    for group, members in dimension.groups.items():
        if restriction.values.issuperset(members):
            items.append(group)
            covered.update(members)
    items.extend(restriction.values - covered)
    word = dimension.only_word if restriction.kind is RestrictionKind.ONLY else dimension.not_word
    listed = _LIST_JOIN.join(sorted(items, key=lambda item: _order(dimension, item)))
    return f"{_ROLE_SEPARATOR}{word}{_ROLE_SEPARATOR}{listed}"
