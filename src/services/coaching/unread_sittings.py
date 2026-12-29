"""Whether a sitting the programme plan rests on is still to be read, which the fold of its talk does (COACHING_PLATFORM_RFC §5.4.8, §5.7;
`domain/coaching/talk_read.py` `unread`, `extension/fold.py` `plan_awaits`). Asked by the plan run's queue before a plan, and once
more after a fold, of the generation it cut.

Public interface:
    UnreadSittings(store, folds)
    unread(user_id, slug, package, generation, day, begins=0) -> bool            a failed read raises
"""
from datetime import date
from typing import Mapping

from ...domain.coaching.extension.fold import ReadsTalk, TypeFold, plan_awaits
from ...domain.coaching.talk_read import AWAITED_FOR, unread
from ...ports.coaching_store_port import CoachingStorePort


class UnreadSittings:
    def __init__(self, store: CoachingStorePort, folds: Mapping[str, TypeFold]) -> None:
        self._store = store
        self._folds = folds

    async def unread(self, user_id: str, slug: str, package: str, generation: int, day: date, begins: int = 0) -> bool:
        half = self._folds.get(package)
        if not isinstance(half, ReadsTalk):
            return False
        page = await self._store.sittings_since(user_id, slug, day - AWAITED_FOR)
        return unread((s for s in page.records if plan_awaits(half, s)), generation, day, begins)
