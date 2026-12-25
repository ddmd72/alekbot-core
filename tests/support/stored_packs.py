"""Language packs in the store of a test's database (decisions/coaching_packs_in_firestore.md), written by the real adapter.

Public interface:
    COLLECTION                       where the development environment keeps them
    shipped_pack() -> StoredPack     the Spanish pack of the repository's folder
    seed_packs(db, *packs)           puts `packs` (default the shipped one) in the store of `db`, each in force in turn;
                                     for the fake database, from sync code or inside a running loop
"""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from typing import Any

from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_text_folder, load_yaml_text
from src.adapters.firestore_coaching_pack_store import FirestoreCoachingPackStore
from src.domain.coaching.stored_pack import AddOutcome, StoredPack
from src.domain.coaching_types.learning.course_pack import parse_packs
from src.domain.coaching_types.learning.pack_stored import stored_of

COLLECTION = "development_language_packs"


@lru_cache(maxsize=1)
def shipped_pack() -> StoredPack:
    pack, = parse_packs(load_text_folder(PROJECT_PACKAGES_ROOT / "types" / "learning" / "packs"), load_yaml_text)
    return stored_of(pack)


def seed_packs(db: Any, *packs: StoredPack) -> None:
    async def add() -> None:
        store = FirestoreCoachingPackStore(db, COLLECTION)
        for pack in packs or (shipped_pack(),):
            passport = await store.passport(pack.code)
            assert await store.add(pack, passport.highest if passport else 0) is AddOutcome.ADDED

    with ThreadPoolExecutor(1) as pool:         # a loop of its own: the caller may be inside one
        pool.submit(asyncio.run, add()).result()
