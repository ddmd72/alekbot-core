"""The language packs the bot runs on, read from the store once, at start (decisions/coaching_packs_in_firestore.md).

`main()` awaits `load_language_packs` before it builds the application graph and hands the graph what came back; nothing
reads the store after that, so a version uploaded meanwhile is taken at the next start.

Each language is taken by itself, all of them at once, so that a bad pack stops neither the bot nor another language:
- the version in force for the layouts this code reads. A passport with none is skipped with one line;
- when that version does not load, or the type over it alone is refused, by Learning (`descriptor_alone`) or by
  the validation every type passes at start (`coaching_setup.descriptor_check`), the reason goes to the log at ERROR, and
  the newest version before it that loads is taken;
- a language none of whose versions loads is left out. The start is then refused only when `vocabulary.yaml` declares the
  language, by Learning's own check when its descriptor is built (`learning_vocabulary`).
A read that fails is not a bad pack: it propagates, and the start fails with it, for an older version taken then would be
the wrong one with nothing wrong in the store.

Each pack taken gives one line (`stored_pack.told`), the one the upload command prints for the same content.
"""
from __future__ import annotations

import asyncio
from typing import Any, Callable, Final, Optional, Tuple

from ..adapters.filesystem_project_template_loader import (PROJECT_PACKAGES_ROOT, load_project_packages,
                                                           load_yaml_text)
from ..adapters.firestore_coaching_pack_store import FirestoreCoachingPackStore
from ..config.environment import EnvironmentConfig
from ..domain.coaching.stored_pack import PackNotStored, PackPassport, PassportBroken, StoredPack, told
from ..domain.coaching.type_data import TypeData
from ..domain.coaching_types.learning.descriptor import descriptor_alone
from ..domain.coaching_types.learning.pack_stored import PACK_LAYOUT
from ..domain.coaching_types.learning.vocabulary import PACKAGE
from ..domain.project_template import ProjectType
from ..ports.coaching_pack_store_port import CoachingPackStorePort
from ..utils.logger import logger
from . import coaching_setup
from .coaching_setup import StoredPacks

# What a version that is there and cannot be used raises: a part is missing, or its content has not the shape. An error of
# the store itself is none of these.
_UNUSABLE: Final = (PackNotStored, PassportBroken, ValueError, KeyError, TypeError, AttributeError)
_Check = Callable[[StoredPack], None]


def build_language_pack_store(db_client: Any, env_config: EnvironmentConfig) -> FirestoreCoachingPackStore:
    return FirestoreCoachingPackStore(db_client, env_config.language_packs_collection)


async def load_language_packs(db_client: Any, env_config: EnvironmentConfig) -> StoredPacks:
    """Learning's packs by its package id (module docstring); nothing is read while Learning is not registered."""
    if not any(entry.package == PACKAGE for entry in coaching_setup.COACHING_TYPES):
        return {}
    store = build_language_pack_store(db_client, env_config)
    packages = load_project_packages(PROJECT_PACKAGES_ROOT)
    data = TypeData(coaching=packages.types[ProjectType.LEARNING].coaching_files, packs=(), load=load_yaml_text)
    problems = coaching_setup.descriptor_check(packages, PACKAGE)

    def check(pack: StoredPack) -> None:
        """ValueError when the start would refuse Learning over this pack alone."""
        found = problems(descriptor_alone(data, pack))
        if found:
            raise ValueError(f"{len(found)} problem(s), the first: {found[0]}")

    taken = await asyncio.gather(*(_taken(store, passport, check) for passport in await store.passports()))
    return {PACKAGE: tuple(pack for pack in taken if pack is not None)}


async def _taken(store: CoachingPackStorePort, passport: PackPassport, check: _Check) -> Optional[StoredPack]:
    """The version of one language the bot runs on, None for none (module docstring)."""
    code, in_force = passport.code, passport.version_for(PACK_LAYOUT)
    if in_force is None:
        logger.warning("[Packs] %s: skipped, no version is in force for the layouts up to %d", code, PACK_LAYOUT)
        return None
    found = await _loaded(store, code, in_force, check)
    if found is None:
        for number in reversed([n for n in await store.versions(code) if n < in_force]):
            found = await _loaded(store, code, number, check)
            if found is not None:
                break
    if found is None:
        logger.error("[Packs] %s: left out, neither version %d, in force, nor an earlier one loads", code, in_force)
        return None
    pack, line = found
    logger.info("[Packs] %s%s", line, f", in place of version {in_force}" if pack.version != in_force else "")
    return pack


async def _loaded(store: CoachingPackStorePort, code: str, number: int,
                  check: _Check) -> Optional[Tuple[StoredPack, str]]:
    """The version and its line, or None with the reason in the log."""
    try:
        pack = await store.version(code, number)
        check(pack)
        return pack, told(pack)
    except _UNUSABLE as e:
        logger.error("[Packs] %s: version %d is not used: %s", code, number, e if isinstance(e, ValueError) else repr(e))
        return None
