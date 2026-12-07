"""The project pilot's playbook engine (alek-ops design `project_pm_concept.md`, "Pilot"; build plan "Decisions").

`PROJECT_PLAYBOOK_PILOT` is read once, here. Off (the default): `install_playbook_pilot` returns None and touches
nothing, the project texts keep their skill source, every user's Smart gets no pilot: every path runs as without it.
On: the playbook tree is loaded (a broken tree fails startup), the container's workspace service is replaced by the same
service serving the read-only `playbook/` root, the container hands the shared `PlaybookPilot` to the agent factory,
the project block carries no template skill (`no_template_skill`: the playbook replaces it), and each user's Smart gets
the pilot with that user's selector (`user_playbook_pilot`). The selector reads the generation's earlier turns through `project_history_reader`.
"""
import functools
from dataclasses import dataclass
from pathlib import Path
from typing import Any, List, Optional, Sequence

from ..adapters.filesystem_moment_playbook_loader import MOMENT_PLAYBOOK_PACKAGE_ROOT, load_moment_files
from ..adapters.gemini_decision_ranker_adapter import GeminiDecisionRankerAdapter
from ..adapters.filesystem_playbook_loader import PLAYBOOK_PACKAGE_ROOT, load_playbook
from ..agents.agent_runtime import AgentRuntime
from ..agents.playbook_selector_agent import AGENT_TYPE as SELECTOR_AGENT_TYPE, PlaybookSelectorAgent
from ..domain.agent import AgentConfig
from ..domain.chain_selection import Cutoff
from ..domain.moment_index import MOMENT_EVENT_POINTERS, moment_tree
from ..domain.moment_playbook import load_moment_playbook
from ..domain.playbook import Playbook, PlaybookGeneration, PlaybookHistoryTurn
from ..domain.project import TurnKind, history_order
from ..domain.project_packages import ProjectPackages
from ..infrastructure.agent_config import PLAYBOOK_SELECTOR
from ..infrastructure.agent_manifest import ALL_DESCRIPTORS
from ..infrastructure.playbook_pilot import GenerationReader, HistoryReader, PlaybookPilot
from ..infrastructure.playbook_tool_inputs import result_natures_by_intent
from ..infrastructure.project_flags import playbook_pilot_enabled, playbook_ranking_enabled
from ..ports.prompt_builder_port import PromptBuilderPort
from ..services.chain_ranking_service import ChainRankingService
from ..services.project_prompt_service import SkillSource, no_template_skill
from ..utils.logger import logger
from .project_setup import project_skill_source

# The turn-start cutoff (a chain is kept when its judgement puts at least half its mass on grade 2 and above; three
# chains at most) and the ranker call's deadline.
_TURN_START_CUTOFF = Cutoff(outcome=2, min_mass=0.5, max_chains=3)
# The in-run cutoff, for a tool result's ranking (the same values as the turn start's).
_IN_RUN_CUTOFF = Cutoff(outcome=2, min_mass=0.5, max_chains=3)
_RANKER_TIMEOUT_S = 10.0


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
    None when the project is gone."""
    async def read(user_id: str, slug: str) -> Optional[PlaybookGeneration]:
        session = await sessions.load_session(user_id, slug)
        if session is None:
            return None
        state = session.project.session
        own = any(t.seq >= state.active_from_seq and t.kind in (TurnKind.OWNER, TurnKind.BACKGROUND)
                  for t in session.turns)
        return PlaybookGeneration(turns=tuple(_history_turns(session.turns)),
                                  after_fold=state.generation > 0 and not own)
    return read


def install_playbook_pilot(container: Any, root: Path = PLAYBOOK_PACKAGE_ROOT, sessions: Any = None, *,
                           moment_root: Path = MOMENT_PLAYBOOK_PACKAGE_ROOT,
                           gemini_api_key: str = "") -> Optional[PlaybookPilotBundle]:
    """The pilot when `PROJECT_PLAYBOOK_PILOT` is on, installed on the container (its `workspace_service` and
    `playbook_pilot`, both read by everything built after it); None, and nothing touched, when it is off. With
    `PROJECT_PLAYBOOK_RANKING` also on, the pilot serves the moment tree and ranks the owner's turn through
    `ChainRankingService` (a missing Gemini key fails startup: never a silent selector); the workspace then serves the
    full moment tree, and each turn the project's slice of it."""
    if not playbook_pilot_enabled():
        return None
    history_reader = project_history_reader(sessions) if sessions is not None else None
    generation_reader = project_generation_reader(sessions) if sessions is not None else None
    if playbook_ranking_enabled():
        if not gemini_api_key:
            raise ValueError("PROJECT_PLAYBOOK_RANKING is on but GEMINI_API_KEY is empty")
        files, updated = load_moment_files(moment_root)
        tree = moment_tree(files, updated)
        service = ChainRankingService(
            GeminiDecisionRankerAdapter(gemini_api_key, prompt_content_store=container.prompt_content_store,
                                        timeout_s=_RANKER_TIMEOUT_S),
            load_moment_playbook(files), _TURN_START_CUTOFF, _IN_RUN_CUTOFF)
        ranked = PlaybookPilot(tree, ranker=service.rank_run_start, result_ranker=service.rank_in_run,
                               result_natures=result_natures_by_intent(ALL_DESCRIPTORS), slicer=functools.partial(moment_tree, files, updated),
                               event_pointers=MOMENT_EVENT_POINTERS, history_reader=history_reader,
                               generation_reader=generation_reader)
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
    """The project block's procedure: none under the pilot (the playbook and the standing rules replace the template
    texts), else the packages' text as before."""
    return no_template_skill if bundle is not None else project_skill_source(packages)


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
