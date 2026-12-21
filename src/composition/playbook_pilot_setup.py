"""The project pilot's playbook engine (alek-ops design `project_pm_concept.md`, "Pilot"; build plan "Decisions").

`PROJECT_PLAYBOOK_PILOT` is read once, here. Off (the default): `install_playbook_pilot` returns None and touches
nothing, the project texts keep their skill source, every user's Smart gets no pilot: every path runs as without it.
On: the playbook tree is loaded (a broken tree fails startup), the container's workspace service is replaced by the same
service serving the read-only `playbook/` root, the container hands the shared `PlaybookPilot` to the agent factory,
the project block carries no template skill (`no_template_skill`: the playbook replaces it) except an own-cards-only type's own text, and each user's Smart gets
the pilot with that user's selector (`user_playbook_pilot`). The selector reads the generation's earlier turns through `project_history_reader`.
With the ranking on and a template source given, the ranked pilot gets the Learning signal reader
(`LearningSignalReader` over the container's workspace store): a Learning run's code signals are worked out from the
project's files at its start, and with them whether the latest lesson is open (`LearningSignalReader.run_start`). The
ranked pilot also gets the container's one silence reader (`learning_silence`): a Learning run's return is measured by
the learner's silent days, counted from their last owner turn or call. With the fold scheduler's delay rule
(`idle_delay`, `ProjectFoldScheduler.idle_delay_s`) its pause reader (`project_lesson_pause_reader`) gives the idle
fold's delay after the previous owner turn: an open lesson lapses with the same pause that folds the session.
"""
import functools
from dataclasses import dataclass
from pathlib import Path
from datetime import timedelta
from typing import Any, Callable, List, Optional, Sequence, Tuple

from ..adapters.filesystem_moment_playbook_loader import MOMENT_PLAYBOOK_PACKAGE_ROOT, load_moment_files
from ..adapters.gemini_decision_ranker_adapter import GeminiDecisionRankerAdapter
from ..adapters.filesystem_playbook_loader import PLAYBOOK_PACKAGE_ROOT, load_playbook
from ..agents.agent_runtime import AgentRuntime
from ..agents.playbook_selector_agent import AGENT_TYPE as SELECTOR_AGENT_TYPE, PlaybookSelectorAgent
from ..domain.agent import AgentConfig
from ..domain.chain_selection import Cutoff
from ..domain.code_signal import SignalCards
from ..domain.learning_signal import SIGNAL_CARDS
from ..domain.moment_index import MOMENT_EVENT_OVERRIDES, MOMENT_EVENT_POINTERS, moment_tree
from ..domain.moment_vocabulary import OWN_CARDS_ONLY, ContourType
from ..domain.moment_playbook import load_moment_playbook
from ..domain.playbook import Playbook, PlaybookGeneration, PlaybookHistoryTurn
from ..domain.project import Project, RequestFrame, TurnKind, history_order
from ..domain.project_packages import ProjectPackages
from ..domain.project_template import ProjectType, TemplateError
from ..domain.user import PerformanceTier
from ..infrastructure.agent_config import PLAYBOOK_SELECTOR
from ..infrastructure.agent_manifest import ALL_DESCRIPTORS
from ..domain.lesson_pause import LessonPause
from ..infrastructure.playbook_pilot import GenerationReader, HistoryReader, PauseReader, PlaybookPilot, StageLevel
from ..infrastructure.playbook_tool_inputs import result_natures_by_intent
from ..infrastructure.project_flags import playbook_pilot_enabled, playbook_ranking_enabled
from ..ports.llm_port import LLMPort
from ..ports.prompt_builder_port import PromptBuilderPort
from ..services.chain_ranking_service import ChainRankingService
from ..services.learning_signal_reader import LearningSignalReader, TemplateOf
from ..services.llm_ranker import LlmRanker
from ..services.project_prompt_service import SkillSource, no_template_skill
from ..utils.logger import logger
from .project_setup import project_skill_source

# The turn-start cutoff and the ranker call's deadline. A chain passes when its judgement puts at least half its mass
# on grade 2 and above; then the rank cut (owner, 2026-12-08) over the distinct moment files, by their best chain's
# mass: the 1st is kept only at 0.70 or more (else nothing is); the 2nd only when it is at most 0.10 below the 1st
# (two cards really compete); the 3rd only when it is at most 0.05 below the 2nd (it really props up the 2nd); never
# more than 3. A kept file keeps all its passing chains.
_TURN_START_CUTOFF = Cutoff(outcome=2, min_mass=0.5, max_moments=3, top_min=0.70, gaps=(0.10, 0.05))
# The in-run cutoff, for a tool result's ranking (the same values as the turn start's), applied per call.
_IN_RUN_CUTOFF = Cutoff(outcome=2, min_mass=0.5, max_moments=3, top_min=0.70, gaps=(0.10, 0.05))
_RANKER_TIMEOUT_S = 10.0
# The fallback engine scores a point per chain, not a distribution: point >= 2.0 ("an applicable secondary effect")
# is kept, which cuts its 1.0-1.5 mid-table noise (RFC 5). Its kept chains all have mass 1.0, so the owner's rank cut
# by mass gaps cannot apply to it: it stays on the absolute threshold with five distinct moment files at most.
_FALLBACK_CUTOFF = Cutoff(outcome=2, min_mass=1.0, max_moments=5)
# The in-run twin of the fallback cutoff (own constant: the in-run ranking may diverge).
_FALLBACK_IN_RUN_CUTOFF = Cutoff(outcome=2, min_mass=1.0, max_moments=5)
_FALLBACK_TIER = PerformanceTier.ECO   # Haiku 5.5 on the Claude adapter's tier table
_FALLBACK_THINKING = "low"             # adaptive thinking at the lowest effort: the tested payload
_FALLBACK_MAX_TOKENS = 8192            # adaptive thinking spends from it
_FALLBACK_TIMEOUT_S = 12.0             # worst case per piece: the primary's 10 s plus this
_FALLBACK_PROVIDER = "claude"          # labels the prompt_content row and the span


@dataclass(frozen=True)
class PlaybookPilotBundle:
    """The loaded tree and the shared engine (its per-user copies come from `user_playbook_pilot`)."""
    playbook: Playbook
    pilot: PlaybookPilot


def _history_turns(turns: Sequence[Any]) -> List[PlaybookHistoryTurn]:
    """The generation's owner and background turns in history order, as the pilot reads them."""
    out: List[PlaybookHistoryTurn] = []
    for turn in history_order(turns):
        if turn.kind is TurnKind.OWNER:
            out.append(PlaybookHistoryTurn(owner_text=turn.text, answer=turn.answer))
        elif turn.kind is TurnKind.BACKGROUND:
            out.append(PlaybookHistoryTurn(owner_text="", answer=turn.answer))
    return out


def project_history_reader(sessions: Any) -> HistoryReader:
    """The selector's history: the project's current generation (`ProjectSessionService.load_session`: the turns the
    generation holds, kept ones included) in history order. An owner turn gives its words and its answer, a background
    turn its answer only; a member turn and every turn's tool activity are left out."""
    async def read(user_id: str, slug: str) -> List[PlaybookHistoryTurn]:
        session = await sessions.load_session(user_id, slug)
        if session is None:
            return []
        return _history_turns(session.turns)
    return read


def project_generation_reader(sessions: Any) -> GenerationReader:
    """The ranked pilot's one read of the stored session per run: the generation's turns (as `project_history_reader`
    maps them) and whether this is the first run after a fold, from storage so a restart or a second instance does not
    lose it: the generation is above 0 and holds no stored owner or background turn of its own (a turn from
    `active_from_seq` on; the kept turns of earlier generations sit below it, and a member turn is no Smart run).
    None when the project is gone. The state is the snapshot of a generation above 0 only (generation 0's is the
    `$project` skeleton, no fold's); `kept_lead`: kept turns of earlier generations open the history.
    `owner_turn_stored`: the generation holds a stored owner turn; `last_owner_turn_at`: the record's start mark of the
    latest-started stored owner turn, which only an owner turn's append moves and no cut resets (the events of
    `run_events`)."""
    async def read(user_id: str, slug: str) -> Optional[PlaybookGeneration]:
        session = await sessions.load_session(user_id, slug)
        if session is None:
            return None
        state = session.project.session
        own = any(t.seq >= state.active_from_seq and t.kind in (TurnKind.OWNER, TurnKind.BACKGROUND)
                  for t in session.turns)
        return PlaybookGeneration(turns=tuple(_history_turns(session.turns)),
                                  after_fold=state.generation > 0 and not own,
                                  state_text=session.state_snapshot if state.generation > 0 else "",
                                  folded_at=state.folded_at,
                                  child_states=dict(session.subproject_snapshots) if state.generation > 0 else {},
                                  kept_lead=any(t.seq < state.active_from_seq and t.kind in (
                                      TurnKind.OWNER, TurnKind.BACKGROUND) for t in session.turns),
                                  owner_turn_stored=any(t.kind is TurnKind.OWNER for t in session.turns),
                                  last_owner_turn_at=state.last_finished_owner_turn_started_at)
    return read


# The fold scheduler's delay rule: the idle fold's delay in seconds after an owner turn whose stored frame is the
# argument (`ProjectFoldScheduler.idle_delay_s`).
IdleDelay = Callable[[Optional[RequestFrame]], int]


def project_lesson_pause_reader(sessions: Any, idle_delay: Optional[IdleDelay]) -> PauseReader:
    """What an open lesson's lapse reads from the project's record (`lesson_pause`): the previous owner turn's start
    mark, whether the owner cut the session since it (`ProjectSessionState.restarted_since_owner_turn`), and the idle
    fold's delay after it by the scheduler's own rule over the frame it was given: the stored request frame when it is
    that turn's (its `owner_seq` is the turn's seq), else None, which is what the scheduler got when that turn's frame
    was not stored (`ConversationHandler._schedule_folds`). Without `idle_delay` the delay is not known. None when the
    project is gone."""
    async def read(user_id: str, slug: str) -> Optional[LessonPause]:
        project = await sessions.get_project(user_id, slug)
        if project is None:
            return None
        state = project.session
        delay: Optional[timedelta] = None
        if idle_delay is not None and state.last_finished_owner_turn_started_at is not None:
            frame = await sessions.get_request_frame(user_id, slug)
            delay = timedelta(seconds=idle_delay(
                frame if frame is not None and frame.owner_seq == state.last_owner_seq else None))
        return LessonPause(previous_owner_turn_at=state.last_finished_owner_turn_started_at, idle_delay=delay,
                           restarted=state.restarted_since_owner_turn())
    return read


def stage_level_reader(packages: ProjectPackages) -> StageLevel:
    """The level a Learning project's mode corrects up to: the Learning type's `stage_corrects` table
    (`ProjectPackages.type_package("learning").pack`), None for a mode it does not list."""
    table = packages.type_package(ProjectType.LEARNING.value).pack.stage_corrects
    return lambda mode: table.get(mode)


def install_playbook_pilot(container: Any, root: Path = PLAYBOOK_PACKAGE_ROOT, sessions: Any = None, *,
                           moment_root: Path = MOMENT_PLAYBOOK_PACKAGE_ROOT,
                           gemini_api_key: str = "",
                           fallback_llm: Optional[LLMPort] = None,
                           template_of: Optional[TemplateOf] = None,
                           idle_delay: Optional[IdleDelay] = None,
                           stage_level: Optional[StageLevel] = None) -> Optional[PlaybookPilotBundle]:
    """The pilot when `PROJECT_PLAYBOOK_PILOT` is on, installed on the container (its `workspace_service` and
    `playbook_pilot`, both read by everything built after it); None, and nothing touched, when it is off. With
    `PROJECT_PLAYBOOK_RANKING` also on, the pilot serves the moment tree and ranks the owner's turn through
    `ChainRankingService` (a missing Gemini key fails startup: never a silent selector); the workspace then serves the
    full moment tree, and each turn the project's slice of it. `fallback_llm` (the Claude adapter) becomes the
    service's fallback engine for a piece the primary cannot rank; without it a failed ranking places nothing.
    `template_of` (the registry guard's template source) and the container's workspace store give the ranked pilot its
    Learning signal reader; without either, a Learning run reads no code signal. The container's `learning_silence`
    gives it the Learning return's silent days; without it no Learning return fires. With `sessions` an open lesson
    lapses by the owner's cut, and with `idle_delay` (the fold scheduler's `idle_delay_s`) also after the idle fold's
    pause; without `sessions` it never lapses. `stage_level` (`stage_level_reader`) gives the Learning state the level a mode
    corrects up to."""
    if not playbook_pilot_enabled():
        return None
    history_reader = project_history_reader(sessions) if sessions is not None else None
    generation_reader = project_generation_reader(sessions) if sessions is not None else None
    if playbook_ranking_enabled():
        if not gemini_api_key:
            raise ValueError("PROJECT_PLAYBOOK_RANKING is on but GEMINI_API_KEY is empty")
        files, updated = load_moment_files(moment_root)
        tree = moment_tree(files, updated)
        primary = GeminiDecisionRankerAdapter(gemini_api_key, prompt_content_store=container.prompt_content_store,
                                              timeout_s=_RANKER_TIMEOUT_S)
        # The open code-signal card registry (`code_signal.SignalCards`): Learning's kinds and cards, registered here.
        signal_cards = SignalCards(SIGNAL_CARDS.items())
        if fallback_llm is None:
            logger.warning("[PlaybookPilot] chain ranking has no fallback engine (no Anthropic key): "
                           "a failed ranking places nothing")
            service = ChainRankingService(primary, load_moment_playbook(files), _TURN_START_CUTOFF, _IN_RUN_CUTOFF,
                                          signal_cards=signal_cards)
        else:
            fallback = LlmRanker(fallback_llm, tier=_FALLBACK_TIER, thinking=_FALLBACK_THINKING,
                                 max_tokens=_FALLBACK_MAX_TOKENS, timeout_s=_FALLBACK_TIMEOUT_S,
                                 provider=_FALLBACK_PROVIDER, prompt_content_store=container.prompt_content_store)
            service = ChainRankingService(primary, load_moment_playbook(files), _TURN_START_CUTOFF, _IN_RUN_CUTOFF,
                                          fallback=fallback, fallback_cutoff=_FALLBACK_CUTOFF,
                                          fallback_in_run_cutoff=_FALLBACK_IN_RUN_CUTOFF, signal_cards=signal_cards)
        store = getattr(container, "workspace_store", None)
        reader = (LearningSignalReader(template_of, store, sessions, getattr(container, "learning_journal_writer", None))
                  if template_of is not None and store is not None else None)
        silence = getattr(container, "learning_silence", None)
        ranked = PlaybookPilot(tree, ranker=service.rank_run_start, result_ranker=service.rank_in_run,
                               result_natures=result_natures_by_intent(ALL_DESCRIPTORS), slicer=functools.partial(moment_tree, files, updated),
                               event_pointers=MOMENT_EVENT_POINTERS, event_overrides=MOMENT_EVENT_OVERRIDES,
                               history_reader=history_reader,
                               generation_reader=generation_reader,
                               start_reader=reader.run_start if reader is not None else None,
                               quiet_reader=silence.quiet_days if silence is not None else None,
                               pause_reader=(project_lesson_pause_reader(sessions, idle_delay)
                                             if sessions is not None else None),
                               stage_level=stage_level)
        if container.workspace_service is not None:
            container.workspace_service = container.workspace_service.with_playbook(tree)
        container.playbook_pilot = ranked
        logger.warning("[PlaybookPilot] PROJECT_PLAYBOOK_PILOT is on, mode ranking: %d playbook files from %s",
                       len(tree.files), moment_root)
        return PlaybookPilotBundle(playbook=tree, pilot=ranked)
    playbook = load_playbook(root)
    pilot = PlaybookPilot(playbook, history_reader=history_reader)
    if container.workspace_service is not None:
        container.workspace_service = container.workspace_service.with_playbook(playbook)
    container.playbook_pilot = pilot
    logger.warning("[PlaybookPilot] PROJECT_PLAYBOOK_PILOT is on, mode selector: %d playbook files from %s",
                   len(playbook.files), root)
    return PlaybookPilotBundle(playbook=playbook, pilot=pilot)


def playbook_skill_source(bundle: Optional[PlaybookPilotBundle], packages: ProjectPackages) -> SkillSource:
    """The project block's procedure under the pilot: none for a project-manager type (the playbook and the standing
    rules replace its template texts), but a type in `OWN_CARDS_ONLY` (Learning) is no such type, its own cards do not
    replace its main instruction, so it keeps its type text alone (not the common text, not the modules' texts). Pilot
    off: the packages' text as before. A TemplateError is logged at ERROR and gives None, as `project_skill_source`."""
    if bundle is None:
        return project_skill_source(packages)

    def source(project: Project) -> Optional[Tuple[str, str]]:
        try:
            own = ContourType(project.template) in OWN_CARDS_ONLY
        except ValueError:   # a type outside ContourType: no contour, no own text
            return no_template_skill(project)
        if not own:
            return no_template_skill(project)
        try:
            text = packages.type_skill_text(project.template)
        except TemplateError as e:
            logger.error("[ProjectPrompt] no procedure for %s: %s", project.record_id, e)
            return None
        return (text, text) if text.strip() else None
    return source


def user_playbook_pilot(pilot: Optional[PlaybookPilot], context_builder: Any, effective: Any,
                        prompt_builder: PromptBuilderPort, user_id: str,
                        runtime: AgentRuntime) -> Optional[PlaybookPilot]:
    """One user's copy of the pilot, with that user's selector (ECO, `STRATEGIES["playbook_selector"]`); None when the
    pilot is off. The selector is bound to the factory's runtime like its other unrouted agents, so its calls write
    their prompt-content rows; it bills nothing itself (`select()` runs inside Smart's ledger, without `process()`)."""
    if pilot is None:
        return None
    if pilot.ranked:   # the ranking service replaces the selector: no selector agent is built
        return pilot
    selector = PlaybookSelectorAgent(
        AgentConfig(agent_id=f"playbook_selector_{user_id}", agent_type=SELECTOR_AGENT_TYPE,
                    timeout_ms=PLAYBOOK_SELECTOR.timeout_ms),
        execution_context=context_builder.build(SELECTOR_AGENT_TYPE, effective), prompt_builder=prompt_builder)
    selector.bind_runtime(runtime)
    return pilot.with_selector(selector.select)
