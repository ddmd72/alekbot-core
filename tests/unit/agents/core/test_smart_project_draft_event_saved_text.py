"""The turn after the owner's save of a rules or Brief draft carries the saved text in its stored frame, so the model
reads it at once while the project block keeps the text the session began with (owner rule 2026-12-04: the prefix
never changes mid-session; `domain.project_draft_event`).

The real `ProjectDraftEventTask` runs the event over the prefix world (`project_prefix_world.py`: the real notify, the
real project session target, a real Smart over a scripted model): the turn is sent on the generation's prefix, its own
words are the frame with the saved text, the project session stores those words exactly as sent, and the next owner
turn re-sends them byte for byte."""
from src.adapters.firestore_dedup_store import FirestoreDedupStore
from src.domain.project_draft import DraftOrigin, ProjectDraft, ProjectDraftKind
from src.domain.project_draft_event import DraftEventResult, draft_event, draft_event_frame
from src.domain.project_owner_text import OwnerTextPayload
from src.domain.user import UserProfile
from src.services.background_empty_answer_reporter import BackgroundEmptyAnswerReporter
from src.services.project_draft_event_task import ProjectDraftEventTask
from tests.unit.agents.core.project_prefix_world import ACCOUNT, OWN, SLUG, USER, PrefixWorld
from tests.unit.agents.core.test_smart_project_prefix import _assert_resends, _assert_same_prefix, _own

SAVED_RULES = "Name the shed's door before its roof.\nPrice every board in the notes."
SAVED_BRIEF = "Purpose: a dry shed by the first rain.\nDone when: the roof holds through one storm."


class _Users:
    async def get_user(self, user_id: str):
        return UserProfile(user_id=USER, account_id=ACCOUNT) if user_id == USER else None


async def _no_agents(user_id: str) -> None:
    return None


def _task(world: PrefixWorld) -> ProjectDraftEventTask:
    return ProjectDraftEventTask(
        store=world.store, marks=FirestoreDedupStore(db_client=world.db, collection_name="marks", ttl_seconds=60),
        users=_Users(), notification_service=world.notifier, ensure_agents=_no_agents,
        empty_answer_reporter=BackgroundEmptyAnswerReporter(alert_sink=None))


def _saved(kind: ProjectDraftKind, text: str, code: str):
    draft = ProjectDraft(user_id=USER, slug=SLUG, kind=kind, origin=DraftOrigin.MODEL, reason="He asked for it.",
                         generation=0, payload=OwnerTextPayload(text=text, base="0", heading="Brief"))
    return draft_event(draft, code, DraftEventResult.DONE, "saved", "")


async def test_the_turn_after_a_save_quotes_the_saved_text_stored_as_sent_on_the_unchanged_prefix():
    world = await PrefixWorld().create()
    first = await world.owner_turn(OWN[0])
    event = _saved(ProjectDraftKind.RULES, SAVED_RULES, "d-1")

    assert await _task(world)({"task_type": "project_draft_event", **event.model_dump(mode="json")}, {}) == (
        {"status": "told"}, 200)
    run = world.requests[-1]
    frame = draft_event_frame(SLUG, "d-1", ProjectDraftKind.RULES, DraftEventResult.DONE, SAVED_RULES)
    [own] = _own(run.messages[-1])
    assert own.endswith(f"] {frame}")                                 # the frame after the run's time stamp
    assert all(line in frame for line in SAVED_RULES.split("\n"))
    await _assert_same_prefix("claude", first, run)                  # the save did not move the prefix
    assert SAVED_RULES.split("\n")[0] not in run.system_instruction

    session = await world.store.load_session(USER, SLUG)
    stored = session.turns[-1]
    assert (stored.text, stored.sent_text) == (frame, frame)

    nxt = await world.owner_turn(OWN[1])
    _assert_resends(run, nxt)                                        # every later request re-sends the same bytes
    await _assert_same_prefix("claude", first, nxt)


async def test_a_brief_save_quotes_the_brief_under_its_sections_name():
    world = await PrefixWorld().create()
    await world.owner_turn(OWN[0])
    event = _saved(ProjectDraftKind.BRIEF, SAVED_BRIEF, "d-2")
    await _task(world)({"task_type": "project_draft_event", **event.model_dump(mode="json")}, {})
    [own] = _own(world.requests[-1].messages[-1])
    assert own.endswith("] " + draft_event_frame(SLUG, "d-2", ProjectDraftKind.BRIEF, DraftEventResult.DONE,
                                                 SAVED_BRIEF, "Brief"))
    assert "the project's Brief (its section of state.md)" in own and SAVED_BRIEF in own


async def test_the_turn_after_an_attach_quotes_the_modules_procedure_on_the_unchanged_prefix():
    """A module attached mid-generation changes the record, never the block; the turn after the press quotes the
    procedure the module adds, stored as sent, so the model follows it now and the block takes it at the fold."""
    from src.domain.project import AttachedModule
    from src.domain.project_proposal import ModulePayload
    from tests.support.project_text_world import PACKAGES
    from tests.unit.agents.core.project_prefix_world import ROOM

    world = await PrefixWorld().create()
    first = await world.owner_turn(OWN[0])
    learning = AttachedModule(name="learning")
    await world.store.attach_module(USER, SLUG, learning, expected_count=0)
    draft = ProjectDraft(user_id=USER, slug=SLUG, kind=ProjectDraftKind.ATTACH, origin=DraftOrigin.MODEL,
                         reason="He asked for it.", generation=0,
                         payload=ModulePayload(module=learning, expected=[], channel_id=ROOM, origin=f"slack:{ROOM}"))
    event = draft_event(draft, "d-3", DraftEventResult.DONE, "applied", "", PACKAGES)

    assert await _task(world)({"task_type": "project_draft_event", **event.model_dump(mode="json")}, {}) == (
        {"status": "told"}, 200)
    run = world.requests[-1]
    [own] = _own(run.messages[-1])
    assert own.endswith("] " + event.frame()) and "The procedure module learning adds" in own
    await _assert_same_prefix("claude", first, run)
    stored = (await world.store.load_session(USER, SLUG)).turns[-1]
    assert (stored.text, stored.sent_text) == (event.frame(), event.frame())
    _assert_resends(run, await world.owner_turn(OWN[1]))


async def test_the_turn_after_a_project_add_command_quotes_the_procedure_under_the_commands_line():
    """A module the owner attaches with `$project add` gets the same turn (`command_event`): the frame names his
    command, quotes the procedure, is stored as sent, and the prefix stays the generation's."""
    from src.domain.project import AttachedModule
    from src.domain.project_draft_event import command_event
    from tests.support.project_text_world import PACKAGES
    from tests.unit.agents.core.project_prefix_world import ROOM

    world = await PrefixWorld().create()
    first = await world.owner_turn(OWN[0])
    learning = AttachedModule(name="learning")
    await world.store.attach_module(USER, SLUG, learning, expected_count=0)
    event = command_event(USER, "n-1", SLUG, f"slack:{ROOM}", learning, [], "`$project add learning`",
                          "Module `learning` is attached.", PACKAGES)

    assert await _task(world)({"task_type": "project_draft_event", **event.model_dump(mode="json")}, {}) == (
        {"status": "told"}, 200)
    run = world.requests[-1]
    [own] = _own(run.messages[-1])
    assert own.endswith("] " + event.frame())
    assert "the owner ran the command `$project add learning`: done" in own
    assert "The procedure module learning adds" in own
    assert "The owner has just run the command `$project add learning`" in run.system_instruction + "".join(
        part.text or "" for message in run.messages for part in message.parts)
    await _assert_same_prefix("claude", first, run)
    stored = (await world.store.load_session(USER, SLUG)).turns[-1]
    assert (stored.text, stored.sent_text) == (event.frame(), event.frame())
    _assert_resends(run, await world.owner_turn(OWN[1]))
