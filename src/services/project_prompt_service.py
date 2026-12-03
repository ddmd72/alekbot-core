"""What Smart needs from a project to build its prompt (docs/10_rfcs/PROJECT_CHANNELS_RFC.md §5.3): the project's
provenance key, its execution setting and the project block.

The block holds the template skill, the owner's `rules.md`, the state snapshot of the current generation and the
newest part of `log.md` (`recent_log_tail`). The log has one writer, the fold (a model command is refused on it, the
module attach writes `state.md` only), and the fold ends by starting a new generation, so the log's tail changes only
with a generation, which is already part of the key the block is held by. It is
rebuilt only when one of them changes: a turn costs one project record read and one workspace metadata read (the
generation of `rules.md`), and the file texts are read again only on a change. A change to `state.md` between folds
(a module attach) never reaches the block (the snapshot is a copy, refreshed at the next fold), except the owner's save
of the Brief, which replaces the snapshot's Brief too and bumps the record's `snapshot_revision`, part of the key the
block is held by; so a saved Brief or rules text is in the block from the next message. The project's title and
aliases (a saved rename) are part of that key too.

The template skill text is an optional input: `skill_source(project)` returns `(version, body)` or None. Composition
passes the project's type `SKILL.md` followed by its attached modules' `AGENT.md` (PROJECT_CHANNELS_RFC §5.7
"Composition"); the version is the text itself, so attaching a module rebuilds the block at the next turn. Without a
source the block holds the rules and the snapshot.
"""
import asyncio
import secrets
from dataclasses import dataclass, field
from typing import Callable, Dict, Optional, Tuple

from ..domain.project import Project, ProjectExecutionSetting
from ..domain.project_prompt import project_log_path, project_rules_path, recent_log_tail, render_project_block
from ..ports.project_store_port import ProjectStorePort
from ..ports.workspace_store_port import WorkspaceStorePort
from ..utils.logger import logger

SkillSource = Callable[[Project], Optional[Tuple[str, str]]]


def no_template_skill(project: Project) -> Optional[Tuple[str, str]]:
    """The skill source when none is wired: no skill text."""
    return None


def _nonce() -> str:
    return secrets.token_hex(8)


@dataclass(frozen=True)
class ProjectPromptContext:
    """One project's turn inputs: the current generation's provenance key (never in a repr or a log) and the setting
    from the record, the block for `extra_static_blocks`, whether the block holds the template skill, and the generation
    the key belongs to (read from the same record; the turn's request frame records it, §5.5)."""
    slug: str
    provenance_key: str = field(repr=False)
    execution: ProjectExecutionSetting
    block: str
    has_skill: bool
    generation: int = 0
    project_type: str = ""     # the project's type (a type package's name): its owner-only heading for the tools


class ProjectPromptService:
    """Reads a project's prompt inputs; keeps one built block per project, keyed by what it was built from."""

    def __init__(self, store: ProjectStorePort, workspace: WorkspaceStorePort,
                 skill_source: SkillSource = no_template_skill, nonce_source: Callable[[], str] = _nonce) -> None:
        self._store = store
        self._workspace = workspace
        self._skill_source = skill_source
        self._nonce_source = nonce_source
        self._lock = asyncio.Lock()
        self._built: Dict[Tuple[str, str], Tuple[tuple, str, bool]] = {}

    async def load(self, user_id: str, slug: str) -> Optional[ProjectPromptContext]:
        """The project's prompt inputs; None when there is no such project."""
        project = await self._store.get_project(user_id, slug)
        if project is None:
            return None
        rules_path = project_rules_path(slug)
        entries = await self._workspace.list(user_id, rules_path)
        rules_generation = max((e.generation for e in entries if e.live), default=0)
        skill = self._skill_source(project)
        stamp = (project.session.generation, project.session.snapshot_revision, rules_generation,
                 skill[0] if skill else "", project.title or "", tuple(project.aliases))
        async with self._lock:
            held = self._built.get((user_id, slug))
            if held is not None and held[0] == stamp:
                return ProjectPromptContext(slug, project.current_key, project.execution, held[1], held[2],
                                            project.session.generation, project.template)
            rules = await self._read_rules(user_id, rules_path) if rules_generation else ""
            log_tail = recent_log_tail(await self._read_text(user_id, project_log_path(slug)))
            snapshot = await self._store.get_state_snapshot(user_id, slug) or ""
            skill_text = skill[1] if skill else ""
            block = render_project_block(slug, skill_text, rules, snapshot, self._nonce_source(),
                                         generation=project.session.generation, recent_log=log_tail,
                                         title=project.title, aliases=project.aliases)
            has_skill = bool(skill_text.strip())
            self._built[(user_id, slug)] = (stamp, block, has_skill)
            logger.info("[ProjectPrompt] block rebuilt project=%s generation=%s rules_generation=%s",
                        project.record_id, stamp[0], rules_generation)
        return ProjectPromptContext(slug, project.current_key, project.execution, block, has_skill,
                                    project.session.generation, project.template)

    async def _read_rules(self, user_id: str, path: str) -> str:
        return await self._read_text(user_id, path)

    async def _read_text(self, user_id: str, path: str) -> str:
        try:
            blob = await self._workspace.read(user_id, path)
        except FileNotFoundError:   # deleted between the listing and the read: none this turn
            return ""
        return blob.data.decode("utf-8", errors="replace")
