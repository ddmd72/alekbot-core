"""The store of the packs coaching types teach from (decisions/coaching_packs_in_firestore.md): one port for one boundary.

`CoachingStorePort` is not it: each of its methods is about one user's programme, and a pack belongs to no user. A
programme works from its own copy of a pack (`src/domain/coaching/pack_copies.py`), kept by that other port.

What the store promises, whatever the backend:
- **A version is immutable.** It is created once, whole, and no method changes or deletes it; its number is never used
  again.
- **What is read is whole.** `version` gives every part the version names, or raises; half a pack is never answered.
- **The pointer.** Which version is in force is kept per layout. `add` and `put_in_force` both move the pointer of the
  version's own layout and of every higher one, never of a lower one (`stored_pack.moved`).
- **Compare and set.** `add` takes the highest version the caller judged against and writes only while it still is the
  highest. What an upload may change is the caller's to judge: the store never judges content.

Errors: a failed read or write propagates. Every method about one pack raises PassportBroken for a passport it cannot read;
only `passports`, which a start reads, leaves such a pack out.
"""
from abc import ABC, abstractmethod
from typing import Optional, Tuple

from ..domain.coaching.stored_pack import AddOutcome, PackPassport, StoredPack


class CoachingPackStorePort(ABC):

    @abstractmethod
    async def passports(self) -> Tuple[PackPassport, ...]:
        """Every pack's passport, by code. One that cannot be read is logged at ERROR and left out, so that it never
        takes the other packs with it."""

    @abstractmethod
    async def passport(self, code: str) -> Optional[PackPassport]:
        """One pack's passport, None for a pack of which nothing is stored. PassportBroken when it cannot be read, or is
        missing while versions are stored: who writes must not take such a pack for a new one."""

    @abstractmethod
    async def version(self, code: str, number: int) -> StoredPack:
        """The version, whole, its parts read in one query. `names` are the passport's: a pack goes by one set of
        names, whatever its version. PackNotStored when it is not there, PackNotWhole when a part it names is missing."""

    @abstractmethod
    async def versions(self, code: str) -> Tuple[int, ...]:
        """The numbers of the pack's stored versions, lowest first; whether each is whole only `version` tells."""

    @abstractmethod
    async def add(self, pack: StoredPack, expected_highest: int) -> AddOutcome:
        """In one transaction, creates the version with its parts, makes its number the highest and its names the
        passport's, and puts it in force. Nothing is written when a version of that number is there (ALREADY_THERE, its
        content not compared), or when the highest stored is no longer `expected_highest`, 0 for a pack not stored yet
        (CONFLICT): the caller then reads and judges again. ValueError for a number not above `expected_highest`."""

    @abstractmethod
    async def put_in_force(self, code: str, number: int) -> None:
        """In one transaction, puts a stored version in force. PackNotStored when it is not there."""
