"""What an upload of a language's pack may do to the ones stored, and what it changes (decisions/coaching_packs_in_firestore.md).
Pure; the command is put together in `src/composition/language_pack_setup.py`.

- `upload_problems`: why a new version is refused. Its ids are held against the **highest stored** version, not the one
  in force: courses' copies and evidence name ids, so one that was ever given out is never lost, after a step back to an
  earlier version too (a record is retired, never removed). `ids.lock` in the pack's folder says the same to its author;
  the store says it even when the lock was edited.
- `changes`: what a person is shown before it is written: records by kind, the ids that are new, those newly retired, and
  the ids whose link changed (the item of a mistake, what a can-do rests on). A link is looked up in the loaded pack, so a
  course in the middle of a level feels it before its next copy.

This module holds one concept, waiving the one-public-class rule.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Mapping, Optional, Sequence, Tuple

from ...coaching.api import PackPassport, StoredPack
from .pack import Pack


@dataclass(frozen=True)
class LinkChange:
    id: str
    link: str                       # `item` or `uses`
    was: Tuple[str, ...]
    now: Tuple[str, ...]


@dataclass(frozen=True)
class PackChanges:
    records: Mapping[str, int]
    added: Tuple[str, ...]
    retired: Tuple[str, ...]
    links: Tuple[LinkChange, ...]


def upload_problems(pack: StoredPack, passports: Sequence[PackPassport], highest: Optional[StoredPack]) -> Tuple[str, ...]:
    """Every reason not to store `pack` as a new version; `highest` is the highest version of its code, None for none."""
    problems: List[str] = []
    lost = [id_ for id_ in highest.ids if id_ not in set(pack.ids)] if highest is not None else []
    if highest is not None and lost:
        problems.append(f"version {highest.version} has ids this one lost: {', '.join(lost)}; a record is retired, never "
                        "removed or renumbered")
    for other in passports:
        shared = sorted(set(pack.names) & set(other.names)) if other.code != pack.code else []
        if shared:
            problems.append(f"{', '.join(shared)}: already a name of the pack {other.code}")
    return tuple(problems)


def _retired(pack: Pack) -> Tuple[str, ...]:
    return tuple(r.id for family in (pack.items, pack.can_dos, pack.errors, pack.checks) for r in family if r.retired)


def _links(pack: Pack) -> Dict[Tuple[str, str], Tuple[str, ...]]:
    links = {(error.id, "item"): (error.item,) if error.item else () for error in pack.errors}
    return {**links, **{(can_do.id, "uses"): can_do.uses for can_do in pack.can_dos}}


def _ids(pack: Pack) -> Tuple[str, ...]:
    return tuple(dict.fromkeys(r.id for family in (pack.items, pack.can_dos, pack.errors, pack.checks, pack.lists)
                               for r in family))


def changes(pack: Pack, before: Optional[Pack]) -> PackChanges:
    """What `pack` changes against `before`, the version courses copy now; None: there is none, and all of it is new."""
    records = {"items": len(pack.items), "can-dos": len(pack.can_dos), "errors": len(pack.errors),
               "check tasks": len(pack.checks), "list entries": len(pack.lists), "steps of the order": len(pack.order)}
    if before is None:
        return PackChanges(records, _ids(pack), (), ())
    old, was = set(_ids(before)), _links(before)
    retired_before = set(_retired(before))
    links = tuple(LinkChange(id_, link, was[id_, link], now) for (id_, link), now in _links(pack).items()
                  if (id_, link) in was and was[id_, link] != now)
    return PackChanges(records, tuple(id_ for id_ in _ids(pack) if id_ not in old),
                       tuple(id_ for id_ in _retired(pack) if id_ in old and id_ not in retired_before), links)
