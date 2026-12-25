"""LessonCallItemType — the owner inbox's lesson call (decisions/lesson_calls_in_owner_inbox.md,
`domain/coaching_types/learning/lesson_call`): a
tutor call bound to a Learning project, kept a week, sent to its project only on the owner's press.

- `prepare`: the card's title, written by the existing tutor summarizer (`CallTextFileService.call_title`, the
  `lelik_summarizer_tutor` profile) after receipt. A failed or slow summary leaves no title and the item is prepared all
  the same: the card then shows its code line ("Lesson call · 09:32 · 6 min", made by the page in the UI language). The
  title is the Cabinet's only: it never enters the file sent to the project, and a send never waits for it. An item that
  already has one keeps it (a redelivered task asks no second model call).
- `hand`: each item sent exactly as the call page's button always sent a call: its `CallTextRequest` (the turns verbatim,
  the opening, the start) through `CallTextFileService.save` to `TutorCallService.send_call` (kept first, then posted,
  to the project the call opened with). A call that went is handed (`done`); one that did not is left out with the
  save's reason (`no_project`, `failed`), and stays new. The hand-over always says it started: a press that tried is
  answered, never retried later (the type is press-only, `send_one`).
- `sent_again`: a press on a call that already went: one whose review failed and that is still unread gets a new try
  (`again`, composition's `CallTextFileService.send_again`); nothing is posted twice, and a call that was read stays as it is.
- `render`: the title (empty until it is written), the call's lines (who spoke and what was said), its length and the
  name of the course the call opened with (`course_name`), where a press sends it; a name that cannot be read leaves the
  card without one.
- `on_final`: nothing (the payload goes with the item's purge).

Logs carry ids and counts, never the call's text or title.
"""
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Dict, Mapping, Optional, Sequence, Union

from ....domain.coaching_types.learning.lesson_call import (
    LESSON_CALL_POLICY,
    LESSON_CALL_TYPE_ID,
    LessonCall,
    with_title,
)
from ....domain.call_text_file import CallTextRequest
from ....domain.owner_inbox import HandOutcome, InboxRunContext, OwnerInboxItem, PrepareDiscard
from ....domain.owner_inbox_cabinet_view import InboxCard, card_title
from ....domain.owner_inbox_policy import InboxTypePolicy
from ....ports.owner_inbox_item_type_port import InboxItemTypePort
from ....utils.logger import logger

if TYPE_CHECKING:
    from ...call_text_file_service import CallTextFileService

# (user_id, the project's slug) -> what the course is called on a screen; None: no such project any more
CourseName = Callable[[str, str], Awaitable[Optional[str]]]


class LessonCallItemType(InboxItemTypePort):

    def __init__(self, *, files: "CallTextFileService",
                 again: Optional[Callable[[str, CallTextRequest], Awaitable[bool]]] = None,
                 course_name: Optional[CourseName] = None) -> None:
        self._files = files
        self._again = again
        self._course_name = course_name

    @property
    def type_id(self) -> str:
        return LESSON_CALL_TYPE_ID

    @property
    def policy(self) -> InboxTypePolicy:
        return LESSON_CALL_POLICY

    async def prepare(self, item: OwnerInboxItem) -> Union[Mapping[str, Any], PrepareDiscard]:
        call = LessonCall.from_payload(item.payload)
        if call.title is not None:
            return dict(item.payload)
        title = await self._files.call_title(item.user_id, item.account_id, call.request())
        logger.info(f"[LessonCall] id={item.label} title={'written' if title else 'none'}")
        return with_title(item.payload, title)

    async def hand(self, items: Sequence[OwnerInboxItem], context: InboxRunContext) -> HandOutcome:
        refs: Dict[str, Optional[str]] = {}
        left: Dict[str, str] = {}
        for item in items:
            try:
                call = LessonCall.from_payload(item.payload)
            except ValueError:
                logger.error(f"❌ [LessonCall] id={item.label} the stored call is unreadable; not sent")
                left[item.item_id] = "failed"
                continue
            outcome = await self._files.save(item.user_id, item.account_id, call.request())
            if outcome.saved:
                refs[item.item_id] = outcome.path or None
            else:
                left[item.item_id] = outcome.reason or "failed"
            logger.info(f"[LessonCall] id={item.label} send: {'sent' if outcome.saved else outcome.reason}")
        return HandOutcome.handed(refs, left=left)

    async def sent_again(self, item: OwnerInboxItem) -> bool:
        if self._again is None:
            return True
        try:
            call = LessonCall.from_payload(item.payload)
        except ValueError:
            logger.error(f"❌ [LessonCall] id={item.label} the stored call is unreadable; no new try")
            return False
        return await self._again(item.user_id, call.request())

    async def render(self, item: OwnerInboxItem) -> InboxCard:
        call = LessonCall.from_payload(item.payload)
        return InboxCard(title=card_title(call.title) if call.title else "", lines=call.lines(),
                         duration_s=call.duration_s, course=await self._course(item, call.opening.slug))

    async def _course(self, item: OwnerInboxItem, slug: str) -> Optional[str]:
        if self._course_name is None:
            return None
        try:
            return await self._course_name(item.user_id, slug)
        except Exception:
            logger.warning(f"⚠️ [LessonCall] id={item.label} the course's name could not be read", exc_info=True)
            return None

    async def on_final(self, item: OwnerInboxItem) -> None:
        return None

