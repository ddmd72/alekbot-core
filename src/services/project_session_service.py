"""The project session (docs/10_rfcs/PROJECT_CHANNELS_RFC.md §4, §5.2, §5.3, §5.5): create a project, load the current
generation, append owner, member and background turns, mark an owner turn's start, read the project's provenance key,
keep and read the request frame of the last owner turn.

A project whose type keeps its hints in the talk (`hints_stay`): the hints a turn's request carried are stored with the
turn, apart from it, and every load of the generation puts them on the turns they came with, keyed with the generation's
key (`domain/turn_hints.py`), so that Smart, the fold and the keep-alive send the same bytes. Only a turn the generation
stored itself shows them: a turn a fold kept came from a talk that ended. No other project's load reads anything more.

The provenance key is drawn when the project is created and again at every cut (§5.3, one key per generation); the
drawing function is injected
(composition passes the turn-key source of `src/infrastructure/turn_key.py`, which services may not import).
"""
from datetime import datetime, timezone
from typing import Awaitable, Callable, Dict, FrozenSet, Optional, Sequence

from ..domain.turn_note import ReplyNote
from ..domain.llm import NativeItems
from ..domain.project import (
    AttachedModule,
    Project,
    ProjectExecutionSetting,
    ProjectSession,
    ProjectSessionState,
    ProjectTurn,
    GenerationHistory,
    ProjectTurnDraft,
    RequestFrame,
    TurnKind,
    generation_history,
    parse_project_session_id,
)
from ..domain.project_mode import ProjectModeEntry
from ..domain.project_tool_activity import build_turn_prompt_text
from ..domain.turn_hints import keyed_hints, storable_hints
from ..ports.project_inbox_port import ProjectInboxPort
from ..ports.project_store_port import ProjectStorePort
from ..utils.logger import logger


def _now() -> datetime:
    return datetime.now(timezone.utc)


class ProjectSessionService:
    """The session operations the turn path, notify and the fold use, over `ProjectStorePort`."""

    def __init__(self, store: ProjectStorePort, draw_key: Callable[[], str],
                 owner_allowed: Optional[Callable[[str], Awaitable[bool]]] = None,
                 inbox: Optional[ProjectInboxPort] = None, hints_stay: FrozenSet[str] = frozenset()) -> None:
        """`owner_allowed`: whether a project's owner is still active and whitelisted (`ProjectOwnerAccess.allowed`);
        a member's message is stored only then. None: no check. `inbox`: the projects' inbox (PROJECT_INBOX_RFC), which
        the owner's turn path and the `$project` service reach through this service; None: no inbox. `hints_stay`: the
        project types whose hints stay in the talk (the coaching registry's; module docstring)."""
        self._store = store
        self._draw_key = draw_key
        self._owner_allowed = owner_allowed
        self._inbox = inbox
        self._hints_stay = hints_stay

    @property
    def inbox(self) -> Optional[ProjectInboxPort]:
        """The projects' inbox (PROJECT_INBOX_RFC §4.6): held at an owner turn's read, taken once the turn is stored,
        counted by `$project` status, cleared when the project closes. None when none is wired."""
        return self._inbox

    async def create_project(self, user_id: str, slug: str, template: str, execution: ProjectExecutionSetting,
                             state_snapshot: str = "", modules: Sequence[AttachedModule] = (),
                             title: Optional[str] = None, aliases: Sequence[str] = (),
                             description: Optional[str] = None,
                             modes: Sequence[ProjectModeEntry] = ()) -> Project:
        """The user's project `slug`, created with a freshly drawn provenance key (generation 0's), the first
        generation's state snapshot, the attached `modules` (in attach order) and the owner's `title`, `aliases` and
        `description` and the `modes` history it starts with when it does not exist yet; an existing project is returned as stored (its key is never drawn again; the store
        draws the next generation's key at each cut)."""
        return await self.store_new_project(
            self.new_project(user_id, slug, template, execution, modules=modules, title=title, aliases=aliases,
                             description=description, modes=modes), state_snapshot)

    def new_project(self, user_id: str, slug: str, template: str, execution: ProjectExecutionSetting,
                    modules: Sequence[AttachedModule] = (), title: Optional[str] = None, aliases: Sequence[str] = (),
                    description: Optional[str] = None, modes: Sequence[ProjectModeEntry] = ()) -> Project:
        """The record `create_project` stores, built and not stored, with its provenance key drawn: what a create tells
        the project's type before the record exists (hook 5, COACHING_PLATFORM_RFC §5.7)."""
        key = self._draw_key()
        return Project(user_id=user_id, slug=slug, template=template, created_at=_now(), execution=execution,
                       provenance_key=key, session=ProjectSessionState(generation_key=key), modules=list(modules),
                       title=title, aliases=list(aliases), description=description,
                       modes=list(modes))

    async def store_new_project(self, project: Project, state_snapshot: str = "") -> Project:
        """`project` (from `new_project`) stored with the first generation's state snapshot when the project does not
        exist yet; an existing project is returned as stored."""
        user_id, slug, template = project.user_id, project.slug, project.template
        if await self._store.create_project(project, state_snapshot):
            logger.info("[ProjectSession] created %s (template %s)", project.record_id, template)
            return project
        existing = await self._store.get_project(user_id, slug)
        if existing is None:    # created and deleted between the two calls: nothing to return but a failure
            raise RuntimeError(f"project {project.record_id} neither created nor found")
        return existing

    @property
    def hints_stay(self) -> FrozenSet[str]:
        """The project types whose hints this service stores and reads: the fold deletes theirs and looks for no other."""
        return self._hints_stay

    async def get_project(self, user_id: str, slug: str) -> Optional[Project]:
        return await self._store.get_project(user_id, slug)

    async def load_session(self, user_id: str, slug: str) -> Optional[ProjectSession]:
        """The project and the turns of its current generation, in order, each with the hints that stay beside it in a
        project whose type keeps them (module docstring); None when there is no such project."""
        session = await self._store.load_session(user_id, slug)
        if session is None or session.project.template not in self._hints_stay:
            return session
        return await self._with_hints(session)

    async def _with_hints(self, session: ProjectSession) -> ProjectSession:
        project = session.project
        own = [turn.seq for turn in session.turns
               if turn.seq >= project.session.active_from_seq and turn.kind is not TurnKind.MEMBER]
        if not own:
            return session
        try:
            stored = await self._store.load_turn_hints(project.user_id, project.slug, own)
        except Exception as e:      # hints are never a reason to fail a turn: this request goes without the earlier ones
            logger.warning("[ProjectSession] the hints of %s were not read; sent without them: %s: %s",
                           project.record_id, type(e).__name__, e)
            return session
        if not stored:
            return session
        return session.model_copy(update={"turns": [
            turn.model_copy(update={"hints": keyed_hints(stored[turn.seq], project.current_key)})
            if turn.seq in stored else turn for turn in session.turns]})

    async def load_history(self, session_id: str) -> Optional[GenerationHistory]:
        """The current generation of a `project:` history id as conversation messages, opened by the generation's note
        on where the conversation stopped when it has one (`generation_history`), with the seq the store would give the
        next turn, read with these turns (`GenerationHistory.next_seq`); None for any other id or a project that does
        not exist."""
        parsed = parse_project_session_id(session_id)
        if parsed is None:
            return None
        session = await self.load_session(*parsed)
        if session is None:
            return None
        return GenerationHistory(generation_history(session.project.session.thread, session.turns),
                                 next_seq=session.project.session.next_seq)

    async def provenance_key(self, user_id: str, slug: str) -> Optional[str]:
        """The provenance key of the project's current generation; None when there is no such project."""
        project = await self._store.get_project(user_id, slug)
        return None if project is None else project.current_key

    async def mark_owner_turn_start(self, user_id: str, slug: str) -> datetime:
        """Record that an owner turn starts now and return the mark; the turn carries it to `append_owner_turn`."""
        started_at = _now()
        if not await self._store.mark_owner_turn_started(user_id, slug, started_at):
            logger.warning("[ProjectSession] owner turn start on missing project %s:%s", user_id, slug)
        return started_at

    async def append_owner_turn(self, user_id: str, slug: str, *, turn_id: str, started_at: datetime, text: str,
                                tool_activity: str, answer: str, prompt_tokens: Optional[int],
                                message_at: Optional[datetime] = None,
                                text_parts: Sequence[str] = (),
                                history_mark: Optional[int] = None,
                                native: Optional[NativeItems] = None,
                                note: Optional[ReplyNote] = None,
                                run_started_at: Optional[datetime] = None, hints: str = "",
                                spoken: Optional[bool] = None) -> Optional[ProjectTurn]:
        """Store an owner turn once per `turn_id` (the chat turn's id). Its `prompt_text` is the tool activity
        followed by the answer; `native` the turn's native items when its run kept them (NATIVE_TURN_HISTORY_RFC
        §4.2: the store keeps the text alone when they do not fit); `message_at` is the instant the turn's live user message was stamped with (None:
        unknown, the history then stamps the message with the turn's `created_at`); `text_parts` are the own words as
        the live message's parts when there were several, `text` being them joined (`owner_words`); `history_mark` is
        the next seq its request's history was read at (`history_order` places the turn by it). A turn one store
        commit cannot hold raises `ProjectContentTooLarge` (the turn path trims tool results and stores again — later
        slice). A run that keeps the turn note passes `run_started_at` and the reply's `note` (None: it carried none):
        the store updates the latest note in the same transaction (`ProjectStorePort.append_turn`). `hints`: what the
        turn's request carried of hints, in a type that keeps them (module docstring); "" for none. `spoken`: whether the words came as a voice note, in a type
        that writes to its records at the fold (`ProjectTurnDraft.spoken`); None for any other."""
        return await self._append(user_id, slug, turn_id, ProjectTurnDraft(
            kind=TurnKind.OWNER, created_at=_now(), started_at=started_at, text=text, tool_activity=tool_activity,
            answer=answer, prompt_tokens=prompt_tokens, message_at=message_at, text_parts=list(text_parts),
            history_mark=history_mark, prompt_text=build_turn_prompt_text(tool_activity, answer), native=native,
            spoken=spoken),
            note, run_started_at, hints)

    async def append_unanswered_owner_turn(self, user_id: str, slug: str, *, turn_id: str, started_at: datetime,
                                           text: str, reason: str,
                                           text_parts: Sequence[str] = (),
                                           run_started_at: Optional[datetime] = None) -> Optional[ProjectTurn]:
        """Store an owner turn that has no assistant part (its reply was the fallback's, `reason` one of
        `UNANSWERED_REASONS`) once per `turn_id`. It is an owner turn like any other: it ends the start mark it carries and
        the history shows the owner's message alone (`text_parts` as in `append_owner_turn`). `run_started_at` (the
        turn's run start, as in `append_owner_turn`) leaves the turn note as it is, since no reply was stored and none
        missed its note, and moves a Learning project's open session's last learner turn: the learner was there."""
        return await self._append(user_id, slug, turn_id, ProjectTurnDraft(
            kind=TurnKind.OWNER, created_at=_now(), started_at=started_at, text=text, unanswered=reason,
            text_parts=list(text_parts)), None, run_started_at)

    async def clear_turn_note(self, user_id: str, slug: str) -> bool:
        """The owner's `$new`: the project's turn note is removed now, and a run that started before this instant
        writes none after it (`ProjectStorePort.clear_turn_note`). False when there is no such project."""
        return await self._store.clear_turn_note(user_id, slug, _now())

    async def keep_silent_note(self, user_id: str, slug: str, note: ReplyNote, run_started_at: datetime) -> bool:
        """Keep the note of a run that ended with no reply; no turn is stored (`ProjectStorePort.keep_silent_note`)."""
        return await self._store.keep_silent_note(user_id, slug, note, run_started_at)

    async def append_member_turn(self, user_id: str, slug: str, *, turn_id: str, author_user_id: str,
                                 author_display_name: str, text: str, prompt_text: str) -> Optional[ProjectTurn]:
        """Store another member's message (never answered) once per `turn_id` (the platform message's id).
        `prompt_text` is the labelled text the history sends; the label is the caller's (model-facing wording). Not stored
        (None) when the owner is no longer active and whitelisted."""
        if self._owner_allowed is not None and not await self._owner_allowed(user_id):
            logger.warning("[ProjectSession] member turn for %s:%s dropped: the owner is not active and whitelisted",
                           user_id[:8], slug)
            return None
        return await self._append(user_id, slug, turn_id, ProjectTurnDraft(
            kind=TurnKind.MEMBER, created_at=_now(), author_user_id=author_user_id,
            author_display_name=author_display_name, text=text, prompt_text=prompt_text))

    async def append_background_turn(self, user_id: str, slug: str, *, turn_id: str, text: str, tool_activity: str,
                                     answer: str, prompt_tokens: Optional[int], sent_text: str = "",
                                     message_at: Optional[datetime] = None, note: Optional[ReplyNote] = None,
                                     run_started_at: Optional[datetime] = None,
                                     hints: str = "") -> Optional[ProjectTurn]:
        """Store a background run into the project session (a reminder) once per `turn_id` (the run's fire key);
        not owner activity. `sent_text` is the user message exactly as the run sent it and `message_at` the instant it
        was stamped with: the history re-sends both, so the next owner turn's prefix holds through this turn (§5.3);
        "" / None: the bare `text`, stamped with the turn's `created_at`. `note`, `run_started_at` and `hints` as in
        `append_owner_turn` (a background run never moves the session's last learner turn)."""
        return await self._append(user_id, slug, turn_id, ProjectTurnDraft(
            kind=TurnKind.BACKGROUND, created_at=_now(), text=text, tool_activity=tool_activity, answer=answer,
            prompt_tokens=prompt_tokens, sent_text=sent_text, message_at=message_at,
            prompt_text=build_turn_prompt_text(tool_activity, answer)), note, run_started_at, hints)

    async def save_request_frame(self, user_id: str, slug: str, frame: RequestFrame) -> bool:
        """Keep the request frame of an owner turn (§5.5); `frame.owner_seq` is the stored turn's seq. A frame of an
        earlier owner turn than the one kept is not stored (False), nor is one for a missing project."""
        return await self._store.save_request_frame(user_id, slug, frame)

    async def get_request_frame(self, user_id: str, slug: str) -> Optional[RequestFrame]:
        """The request frame of the project's last owner turn, or None."""
        return await self._store.get_request_frame(user_id, slug)

    async def _append(self, user_id: str, slug: str, turn_id: str, draft: ProjectTurnDraft,
                      note: Optional[ReplyNote] = None,
                      run_started_at: Optional[datetime] = None, hints: str = "") -> Optional[ProjectTurn]:
        kept: Dict[str, str] = {"hints": storable_hints(hints)} if hints else {}
        turn = await self._store.append_turn(user_id, slug, draft, turn_id, note=note, run_started_at=run_started_at,
                                             **kept)
        if turn is None:
            logger.error("[ProjectSession] %s turn for missing project %s:%s not stored", draft.kind.value, user_id,
                         slug)
        return turn
