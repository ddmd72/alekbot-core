"""KeptCallScenes: the scenes the calls a learner has not sent opened with (COACHING_PLATFORM_RFC §5.6.2), so that a call
with the same scene is told it is played again.

A call not sent reaches no record of the course. It is kept in the owner inbox for a week with what it opened with
(`domain/coaching_types/learning/lesson_call.py`), and that is read here: the task's words of every such call of the
project in which the learner said something. A call older than that, or one that ended before they said a word, is not
known. A failed read is logged and answers none: the call then runs without that one value.

Public interface:
    KeptCallScenes(items)
        .of(user_id, slug) -> tuple of the tasks' words       never raises
"""
from typing import Optional, Tuple

from ....domain.coaching_types.learning.lesson_call import LESSON_CALL_TYPE_ID, LessonCall
from ....domain.owner_inbox import OPEN_STATES, OwnerInboxItem
from ....ports.owner_inbox_repository import OwnerInboxRepository
from ....utils.logger import logger


def _scene(item: OwnerInboxItem, slug: str) -> Optional[str]:
    try:
        call = LessonCall.from_payload(item.payload)
    except ValueError:
        logger.warning("[TutorCall] a kept call %s does not read; its scene is not known", item.label)
        return None
    if call.opening.slug != slug or call.opening.task is None:
        return None
    return call.opening.task.text if any(entry.source.strip() for entry in call.request().entries) else None


class KeptCallScenes:
    def __init__(self, items: OwnerInboxRepository) -> None:
        self._items = items

    async def of(self, user_id: str, slug: str) -> Tuple[str, ...]:
        try:
            held = await self._items.list_items(user_id, OPEN_STATES, LESSON_CALL_TYPE_ID)
        except Exception:
            logger.error("[TutorCall] %s: the kept calls could not be read; no scene is told as played before", user_id[:8],
                         exc_info=True)
            return ()
        return tuple(scene for item in held if (scene := _scene(item, slug)) is not None)
