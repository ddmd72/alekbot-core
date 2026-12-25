"""The command that keeps the language packs in the store (decisions/coaching_packs_in_firestore.md), put together here
because only composition may join Learning's code and an adapter; `scripts/coaching/language_pack.py` holds its arguments
and prints what it answers. The bot runs none of this.

`upload` reads a pack's folder with the bot's own parser and refuses what the start would refuse: a file or a line that
does not parse, a pack that does not come back from the stored shape as it was, a descriptor that does not build or
validate over the packs of this checkout with this one in its place. Then it judges against the store. A number already
stored is never written again: it is compared, and the answer says whether it is equal and whether it is in force. A
higher number is judged (`pack_upload`) and, with `apply`, added and put in force. An upload made meanwhile (`CONFLICT`)
is read and judged again before anything is written, `ROUNDS` times at most.

`use` puts a stored version in force, for a version that turned out bad. It is the way back in a hurry: a course that
already copied the later version keeps its copy, while what is looked up in the loaded pack knows only the earlier one's
ids. The usual way back is to upload the earlier content under a higher number.

The command never mends the store: a passport that is missing or cannot be read and a version that lacks a part are
refused by name. An error of the store while it writes is raised as it is, since what was written is then not known.

"In force" is said for the layouts this checkout reads (`PackPassport.version_for`).
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, List, Mapping, Optional, Tuple

from ..adapters.filesystem_project_template_loader import (PROJECT_PACKAGES_ROOT, load_project_packages, load_text_folder,
                                                           load_yaml_text)
from ..adapters.firestore_coaching_pack_store import FirestoreCoachingPackStore
from ..config.environment import EnvironmentConfig
from ..domain.coaching.stored_pack import AddOutcome, PackNotStored, PackNotWhole, PassportBroken, StoredPack, moved
from ..domain.coaching_types.learning.course_pack import parse_packs
from ..domain.coaching_types.learning.pack import Pack
from ..domain.coaching_types.learning.pack_parse import PACK_FILE
from ..domain.coaching_types.learning.pack_stored import PACK_LAYOUT, pack_of, stored_of
from ..domain.coaching_types.learning.pack_upload import changes, upload_problems
from ..domain.project_template import ProjectType, TemplateError
from ..ports.coaching_pack_store_port import CoachingPackStorePort
from .coaching_setup import build_coaching_kernel

COMMAND = "python -m scripts.coaching.language_pack"
ROUNDS = 3
DRY_RUN = "dry run: nothing written; pass --apply to write"


@dataclass(frozen=True)
class PackAnswer:
    """What the command says; `ok` when the version asked for is in force, or would be with `--apply`."""

    ok: bool
    lines: Tuple[str, ...]


@dataclass(frozen=True)
class _Judged:
    """`highest` is the version the judgement was made against, None when there is nothing to write."""

    answer: PackAnswer
    highest: Optional[int] = None


def build_language_pack_store(db_client: Any, env_config: EnvironmentConfig) -> FirestoreCoachingPackStore:
    return FirestoreCoachingPackStore(db_client, env_config.language_packs_collection)


def target(db_client: Any, env_config: EnvironmentConfig) -> str:
    """Where the command reads and writes, for the person to see before he applies."""
    return (f"target: project {db_client.project}, database {env_config.firestore_database_id}, collection "
            f"{env_config.language_packs_collection}")


def _refused(*why: str) -> PackAnswer:
    return PackAnswer(False, tuple(f"refused: {line}" for line in why) + ("nothing written",))


def _read(folder: Path) -> Pack:
    """The folder's pack, proven as the start would prove it (module docstring); ValueError naming what does not fit."""
    files = load_text_folder(folder)
    manifest = load_yaml_text(files.get(PACK_FILE, ""), PACK_FILE)
    code = manifest.get("code") if isinstance(manifest, Mapping) else None
    if not isinstance(code, str):
        raise TemplateError(f"{folder / PACK_FILE}: names no code of a language")
    placed = {f"{code}/{name}": text for name, text in files.items()}
    pack, = (parsed for parsed in parse_packs(placed, load_yaml_text) if isinstance(parsed, Pack))
    if pack_of(stored_of(pack)) != pack:
        raise ValueError(f"{code}: the pack does not come back from its stored shape as it was")
    packages = load_project_packages(PROJECT_PACKAGES_ROOT)
    learning = packages.types[ProjectType.LEARNING]
    others = {path: text for path, text in learning.pack_files.items() if not path.startswith(f"{code}/")}
    build_coaching_kernel(replace(packages, types={
        **packages.types, ProjectType.LEARNING: replace(learning, pack_files={**others, **placed})}))
    return pack


def _same(stored: StoredPack, pack: Pack, highest: int) -> bool:
    """Whether the stored version is this pack. The names are the passport's, so only its highest version is held to them."""
    held = pack_of(stored)
    return (held if stored.version == highest else replace(held, names=pack.names)) == pack


def _told(pack: Pack, before: Optional[Pack]) -> List[str]:
    """What the new version changes, for a person to read."""
    found = changes(pack, before)
    lines = ["records: " + ", ".join(f"{count} {kind}" for kind, count in found.records.items())]
    if before is None:
        return lines + [f"ids: {len(found.added)}, all new"]
    for title, ids in (("added", found.added), ("newly retired", found.retired)):
        lines.append(f"ids {title}: {len(ids)}" + (f" ({', '.join(ids)})" if ids else ""))
    lines.append(f"links changed: {len(found.links)}")
    return lines + [f"  {c.id} {c.link}: {', '.join(c.was) or 'none'} -> {', '.join(c.now) or 'none'}" for c in found.links]


async def _judge(store: CoachingPackStorePort, pack: Pack) -> _Judged:
    code, number = pack.code, pack.version
    passports = await store.passports()
    passport = await store.passport(code)
    highest = passport.highest if passport is not None else 0
    now = passport.version_for(PACK_LAYOUT) if passport is not None else None
    in_force = f"version {now} is in force" if now is not None else "none is in force"
    if number <= highest:
        try:
            held = await store.version(code, number)
        except PackNotWhole:
            raise
        except PackNotStored as e:
            return _Judged(_refused(f"{e}; raise `version` above {highest}, the highest stored"))
        try:
            same = _same(held, pack, highest)
        except ValueError as e:
            return _Judged(_refused(str(e)))
        if not same:
            return _Judged(_refused(f"{code}: version {number} is stored with other content; raise `version` above {highest}"))
        if number == now:
            return _Judged(PackAnswer(True, (f"{code}: version {number} is stored, equal, in force",)))
        return _Judged(PackAnswer(False, (f"{code}: version {number} is stored, equal, NOT in force: {in_force}",
                                          f"to put it in force: {COMMAND} use {code} {number} --apply")))
    top = await store.version(code, highest) if highest else None
    stored = stored_of(pack)
    problems = upload_problems(stored, passports, top)
    if problems:
        return _Judged(_refused(*problems))
    lines = [f"{code}: version {number} is new, {sum(map(len, stored.parts.values()))} records in {len(stored.parts)} "
             f"parts; {in_force}"]
    before = None
    if now is not None and top is not None:
        current = top if now == highest else await store.version(code, now)
        try:
            before = pack_of(current)
        except ValueError as e:         # a version that does not load is what this upload may be mending
            lines.append(f"not compared: {e}")
    return _Judged(PackAnswer(True, (*lines, *_told(pack, before))), highest)


async def upload(store: CoachingPackStorePort, folder: Path, *, apply: bool) -> PackAnswer:
    try:
        pack = _read(folder)
    except ValueError as e:
        return _refused(str(e))
    outcome, highest = AddOutcome.CONFLICT, 0
    for _ in range(ROUNDS):
        try:
            judged = await _judge(store, pack)
        except (PackNotStored, PassportBroken) as e:
            return _refused(str(e))
        if judged.highest is None:
            return judged.answer
        if not apply:
            return replace(judged.answer, lines=(*judged.answer.lines, DRY_RUN))
        highest = judged.highest
        outcome = await store.add(stored_of(pack), highest)
        if outcome is AddOutcome.ADDED:
            return replace(judged.answer, lines=(*judged.answer.lines, f"written: version {pack.version} is in force"))
    if outcome is AddOutcome.ALREADY_THERE:
        return _refused(f"{pack.code}: version {pack.version} is stored, but the passport counts none above {highest}")
    return _refused(f"{pack.code}: other uploads kept coming in between; run it again")


async def use(store: CoachingPackStorePort, code: str, number: int, *, apply: bool) -> PackAnswer:
    try:
        passport = await store.passport(code)
        if passport is None:
            return _refused(f"{code}: no such pack is stored")
        stored = await store.version(code, number)
    except (PackNotStored, PassportBroken) as e:
        return _refused(str(e))
    try:
        pack_of(stored)             # a version this checkout cannot read is not put in force from it
    except ValueError as e:
        return _refused(str(e))
    after = moved(passport.in_force, stored.layout, number)
    if after == passport.in_force:
        return PackAnswer(True, (f"{code}: version {number} is in force already",))
    replaced = sorted({version for layout, version in passport.in_force.items() if after[layout] != version})
    lines = (f"{code}: version {number} in place of {', '.join(map(str, replaced)) or 'none'}",)
    if not apply:
        return PackAnswer(True, (*lines, DRY_RUN))
    await store.put_in_force(code, number)
    return PackAnswer(True, (*lines, f"written: version {number} is in force"))
