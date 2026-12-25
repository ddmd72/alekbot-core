"""Firestore `CoachingPackStorePort`: the packs coaching types teach from (decisions/coaching_packs_in_firestore.md).

Layout, under the collection handed in (`EnvironmentConfig.language_packs_collection` for Learning's):

| Path | Holds |
|---|---|
| `{code}` | the passport: `code`, `names`, `highest`, `in_force` (a map, the layout as text -> the version), `updated_at` |
| `{code}/versions/{n}` | `version`, `layout`, `about` (the type's map), `ids`, `parts` (the parts' names, in order), `created_at`; create-only |
| `{code}/versions/{n}/parts/{part}` | `part`, `records` (maps, as a programme's copy of the pack holds them); create-only |

A version and the pointer that puts it in force are one transaction, a document per part and two more: far
below what a commit takes (500 writes, 10 MiB), and a larger one fails whole. Nothing here deletes, and
no field is an expiry. No composite index: the passports are listed whole, and a version's parts are its own
subcollection.
"""
from __future__ import annotations

import asyncio
from typing import Any, Dict, Mapping, Optional, Tuple

from google.cloud import firestore

from ..domain.coaching.stored_pack import (AddOutcome, PackNotStored, PackNotWhole, PackPassport, PassportBroken,
                                           StoredPack, moved)
from ..ports.coaching_pack_store_port import CoachingPackStorePort
from ..utils.firestore_transaction import run_transaction
from ..utils.logger import logger

VERSIONS, PARTS = "versions", "parts"


def _passport(snap: Any) -> PackPassport:
    data = snap.to_dict()
    try:
        return PackPassport(code=data["code"], names=tuple(data["names"]), highest=int(data["highest"]),
                            in_force={int(layout): int(version) for layout, version in data["in_force"].items()})
    except (KeyError, TypeError, ValueError, AttributeError) as e:
        raise PassportBroken(f"{snap.id}: its passport cannot be read: {e!r}") from e


def _pointers(in_force: Mapping[int, int]) -> Dict[str, int]:
    return {str(layout): version for layout, version in in_force.items()}


class FirestoreCoachingPackStore(CoachingPackStorePort):

    def __init__(self, db: Any, collection: str) -> None:
        self._db = db
        self._packs = db.collection(collection)

    def _version(self, code: str, number: int) -> Any:
        return self._packs.document(code).collection(VERSIONS).document(str(number))

    async def passports(self) -> Tuple[PackPassport, ...]:
        found = []
        async for snap in self._packs.stream():
            try:
                found.append(_passport(snap))
            except PassportBroken as e:
                logger.error("[Packs] a pack is left out: %s", e)
        return tuple(sorted(found, key=lambda passport: passport.code))

    async def passport(self, code: str) -> Optional[PackPassport]:
        ref = self._packs.document(code)
        snap = await ref.get()
        if snap.exists:
            return _passport(snap)
        if await ref.collection(VERSIONS).limit(1).get():
            raise PassportBroken(f"{code}: versions are stored, their passport is missing")
        return None

    async def version(self, code: str, number: int) -> StoredPack:
        ref = self._version(code, number)
        passport, snap, parts = await asyncio.gather(self._packs.document(code).get(), ref.get(),
                                                     ref.collection(PARTS).get())
        if not passport.exists or not snap.exists:
            raise PackNotStored(f"{code}: version {number} is not stored")
        data = snap.to_dict()
        held = {part.id: part.to_dict() for part in parts}
        missing = [name for name in data["parts"] if name not in held]
        if missing:
            raise PackNotWhole(f"{code}: version {number} is not whole, its part {missing[0]} is missing")
        return StoredPack(code=code, version=data["version"], names=_passport(passport).names,
                          layout=data["layout"], about=data["about"], ids=tuple(data["ids"]),
                          parts={name: tuple(held[name]["records"]) for name in data["parts"]})

    async def versions(self, code: str) -> Tuple[int, ...]:
        stored = [snap.id async for snap in self._packs.document(code).collection(VERSIONS).stream()]
        return tuple(sorted(int(number) for number in stored if number.isdecimal()))

    async def add(self, pack: StoredPack, expected_highest: int) -> AddOutcome:
        if pack.version <= expected_highest:
            raise ValueError(f"{pack.code}: version {pack.version} is not above {expected_highest}, the highest stored")
        passport_ref, version_ref = self._packs.document(pack.code), self._version(pack.code, pack.version)

        async def body(txn: Any) -> AddOutcome:
            snap = await passport_ref.get(transaction=txn)
            stored = await version_ref.get(transaction=txn)
            if stored.exists:
                return AddOutcome.ALREADY_THERE
            passport = _passport(snap) if snap.exists else PackPassport(pack.code, (), 0)
            if passport.highest != expected_highest:
                return AddOutcome.CONFLICT
            txn.create(version_ref, {"version": pack.version, "layout": pack.layout, "about": dict(pack.about),
                                     "ids": list(pack.ids), "parts": list(pack.parts),
                                     "created_at": firestore.SERVER_TIMESTAMP})
            for name, records in pack.parts.items():
                txn.create(version_ref.collection(PARTS).document(name),
                           {"part": name, "records": [dict(record) for record in records]})
            txn.set(passport_ref, {"code": pack.code, "names": list(pack.names), "highest": pack.version,
                                   "in_force": _pointers(moved(passport.in_force, pack.layout, pack.version)),
                                   "updated_at": firestore.SERVER_TIMESTAMP})
            return AddOutcome.ADDED

        return await run_transaction(self._db, body, what="coaching pack add")

    async def put_in_force(self, code: str, number: int) -> None:
        passport_ref, version_ref = self._packs.document(code), self._version(code, number)

        async def body(txn: Any) -> None:
            snap = await passport_ref.get(transaction=txn)
            stored = await version_ref.get(transaction=txn)
            if not snap.exists or not stored.exists:
                raise PackNotStored(f"{code}: version {number} is not stored")
            in_force = moved(_passport(snap).in_force, stored.to_dict()["layout"], number)
            txn.update(passport_ref, {"in_force": _pointers(in_force), "updated_at": firestore.SERVER_TIMESTAMP})

        await run_transaction(self._db, body, what="coaching pack in force")
