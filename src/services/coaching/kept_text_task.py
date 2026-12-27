"""The `coaching_kept_text` `/worker` task (COACHING_PLATFORM_RFC §5.4.9): the look that gives a client the text a closed
sitting keeps for them (`domain/coaching/kept_text.py`), queued by `KeptTexts`. It calls no model: what the coach wrote is
posted as it stands.

1. **What it finds.** Nothing kept any more, or its field filled already, or a text taken for posting by an earlier delivery: 200, nothing done. The
   latter is never posted again, since nobody knows whether it arrived.
2. **Whether it may go out by itself at all.** Not for a locked client, a project that is no longer an open coaching
   programme with a channel, a programme on a break, while a sitting is open, after a later one was held, and once what the sitting owed is in: the text is
   then `left` to the coach, who sees it in the state of the course.
3. **When.** Five quiet minutes after it was written and after the client's last message; not while a message of theirs is
   being answered; one kept `by_day` in the programme's hours alone. Too early, the next look is queued for the instant
   the wait ends, so no look is lost: a queue that refuses answers 500, and this delivery comes again.
4. **The post.** Taken first (`posting`, in a transaction, so of two tasks one posts), then posted into the project's
   channel and stored as a background turn of its session, then put into its field on the record. The talk may have been
   folded meanwhile; neither the look nor the post depends on it.

| The post | The text |
|---|---|
| sent | given: on the record |
| no channel | `left` |
| failed before anything was sent | `waiting` again, 500: delivered again |
| broke off, or the process died | stays `posting`: at most once, and the coach is told that nobody knows |

Public interface:
    KeptTextTask(users, projects, store, registry, kept_texts, post, clock)
    __call__(payload, headers) -> (answer, status)
"""
from dataclasses import replace
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Awaitable, Callable, Dict, Mapping, Tuple, Union

from ...domain.coaching.breaks import registered_break_kinds, spans_of
from ...domain.coaching.client_day import client_day
from ...domain.coaching.extension.boxes import Box
from ...domain.coaching.kept_text import KeptState, KeptText, in_hours, kept_text_frame, quiet_from
from ...domain.coaching.line_rule import settled
from ...domain.coaching.names import AVAILABILITY, PAUSES
from ...domain.coaching.projection import DocName
from ...domain.coaching.records import SittingRecord
from ...domain.coaching.registry import CoachingRegistry
from ...domain.coaching.status import ProgrammeStatus, programme_status
from ...domain.project_post import ProjectPost
from ...ports.coaching_store_port import CoachingStorePort
from ...ports.project_store_port import ProjectStorePort
from ...ports.user_repository import UserRepository
from ...utils.logger import logger
from .day_tick_task import WINDOW_PART
from .kept_texts import KeptTexts
from .plan_run_queue import held_open
from .plan_run_task import TURN_STALE

TURN_WAIT = timedelta(seconds=60)       # between two looks while a message of the client's is being answered
Answer = Tuple[Dict[str, Any], int]
Post = Callable[..., Awaitable[ProjectPost]]


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class KeptTextTask:
    def __init__(self, users: UserRepository, projects: ProjectStorePort, store: CoachingStorePort,
                 registry: CoachingRegistry, kept_texts: KeptTexts, post: Post,
                 clock: Callable[[], datetime] = _utc_now) -> None:
        self._users = users
        self._projects = projects
        self._store = store
        self._registry = registry
        self._kept_texts = kept_texts
        self._post = post
        self._clock = clock

    async def __call__(self, payload: Dict[str, Any], headers: Mapping[str, Any]) -> Answer:
        try:
            user_id, slug, key = str(payload["user_id"]), str(payload["slug"]), str(payload["sitting"])
            held_on = date.fromisoformat(key[:10])          # a sitting's key begins with its client day
        except (KeyError, ValueError) as e:
            logger.error("[KeptText] malformed payload: %s: %s", type(e).__name__, e)
            return {"error": "malformed payload"}, 400
        if not self._registry.descriptors():
            return {"skipped": "no_coaching_type"}, 200
        try:
            answer = await self._look(user_id, slug, key, held_on)
        except Exception as e:          # the store or the queue: delivered again
            logger.error("[KeptText] %s:%s %s not looked at: %s: %s", user_id[:8], slug, key, type(e).__name__, e,
                         exc_info=True)
            return {"error": "look_failed"}, 500
        logger.info("[KeptText] %s:%s %s: %s", user_id[:8], slug, key, answer[0])
        return answer

    async def _look(self, user_id: str, slug: str, key: str, held_on: date) -> Answer:
        sittings = (await self._store.sittings_since(user_id, slug, held_on)).records
        sitting = next((s for s in sittings if s.envelope.id == key), None)
        kept = sitting.to_be_given if sitting is not None else None
        if sitting is None or kept is None:
            return {"skipped": "nothing_kept"}, 200
        if kept.state is not KeptState.WAITING:
            return {"skipped": kept.state.value}, 200
        found = await self._ready(user_id, slug, sitting, kept, sittings)
        if isinstance(found, str):
            await self._kept_texts.move(user_id, slug, key, kept, replace(kept, state=KeptState.LEFT, at=self._clock()))
            return {"left": found}, 200
        if isinstance(found, datetime):
            await self._kept_texts.look_at(user_id, slug, key, found)
            return {"waits": found.isoformat()}, 200
        return await self._give(user_id, slug, sitting, kept, *found)

    async def _ready(self, user_id: str, slug: str, sitting: SittingRecord, kept: KeptText,
                     sittings: Tuple[SittingRecord, ...]) -> Union[Tuple[Box, date], datetime, str]:
        """The sitting's box and the client day when the text may go out now; the instant to look again; or why code does
        not give it."""
        user = await self._users.get_user(user_id)
        if user is None or not user.is_active:
            return "user_inactive"
        project = await self._projects.get_project(user_id, slug)
        if (project is None or not self._registry.is_coaching(project.template) or project.archived is not None
                or not project.bound_channel):
            return "not_a_running_programme"
        entry = self._registry.entry(project.template)
        if settled(entry.descriptor.box(sitting.box), sitting.record):
            return "nothing_owed"
        now = self._clock()
        day = client_day(now, user.config.timezone, entry.switches.day_cutoff_hour)
        read = await self._store.read_projection(user_id, slug, (PAUSES, AVAILABILITY))
        breaks = read.docs.get(DocName(PAUSES))
        if programme_status(spans_of(breaks.values if breaks is not None else (), registered_break_kinds(
                entry.descriptor.vocabulary)), day) is not ProgrammeStatus.ACTIVE:
            return "not_active"
        if held_open((await self._store.open_sittings(user_id, slug)).records) or held_open(
                s for s in sittings if s.box == sitting.box
                and (s.performed_on, s.opened_at) > (sitting.performed_on, sitting.opened_at)):
            return "a_later_sitting"
        quiet = quiet_from(kept, project.session.last_owner_turn_started_at)
        if now < quiet:
            return quiet
        if project.session.owner_turn_in_progress(now, TURN_STALE):
            return now + TURN_WAIT
        if kept.by_day:
            hours = read.docs.get(DocName(AVAILABILITY))
            window = hours.value(WINDOW_PART) if hours is not None else None
            opens = window.fields.get("value") if window is not None else None
            if not isinstance(opens, time):
                return "no_day_window"
            goes = in_hours(now, user.config.timezone, opens, entry.switches.day_latest_hour, entry.switches.day_cutoff_hour)
            if goes > now:
                return goes
        return entry.descriptor.box(sitting.box), day

    async def _give(self, user_id: str, slug: str, sitting: SittingRecord, kept: KeptText, box: Box, day: date) -> Answer:
        key, taken = sitting.envelope.id, replace(kept, state=KeptState.POSTING, at=self._clock())
        if not await self._kept_texts.move(user_id, slug, key, kept, taken):
            return {"skipped": "changed_meanwhile"}, 200
        word = box.plan.word if box.plan is not None else "sitting"
        try:
            came = await self._post(user_id, slug, kept.text, turn_id=f"kept_text:{key}:{int(kept.at.timestamp())}",
                                    frame=kept_text_frame(word, sitting.performed_on))
        except Exception as e:
            logger.error("[KeptText] %s:%s %s: the post raised: %s: %s", user_id[:8], slug, key, type(e).__name__, e,
                         exc_info=True)
            came = ProjectPost.UNSURE
        if came is ProjectPost.NOT_STARTED:
            await self._kept_texts.move(user_id, slug, key, taken, kept)
            return {"error": "not_posted"}, 500
        if came is ProjectPost.NO_ROOM:
            await self._kept_texts.move(user_id, slug, key, taken, replace(kept, state=KeptState.LEFT, at=self._clock()))
            return {"left": came.value}, 200
        if came is ProjectPost.UNSURE:
            logger.error("[KeptText] %s:%s %s: nobody knows whether it arrived; it is not posted again", user_id[:8], slug, key)
            return {"unsure": True}, 200
        try:
            marked = await self._kept_texts.given(user_id, slug, key, box, day)
        except Exception as e:          # posted: a second delivery must not post again, and the text stands as unsure
            logger.error("[KeptText] %s:%s %s: posted, and not on the record: %s: %s", user_id[:8], slug, key,
                         type(e).__name__, e, exc_info=True)
            marked = False
        return {"posted": True, "on_record": marked}, 200
