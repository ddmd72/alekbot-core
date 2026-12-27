"""What Smart needs from a project to build its prompt (docs/10_rfcs/PROJECT_CHANNELS_RFC.md §5.3): the project's
provenance key, its execution setting and the project block.

The block holds the template skill, the owner's `rules.md`, the state snapshot of the current generation and the
newest part of `log.md` (`recent_log_tail`), rendered as they are when the block is built. Its stamp, the key it is
held by, is the session generation alone (decisions/project_prefix_frozen_per_generation.md, owner rule 2026-12-04: a
project session's prefix never changes mid-session, every change reaches it at the fold). So nothing saved between
folds rebuilds it: a saved `rules.md` or Brief, a module attach or detach, a rename. Each reaches the model at once
another way (the saved owner text is quoted in the stored turn after the save, `project_draft_event`), and the block
at the next generation, built at the fold's cut or at `$new`. A turn costs one project record read; the files are read
only when a generation's block is built. The generation's prefix is the stored frame (`ProjectPrefixService`): a
process that builds the block later in the generation (a restart, a second instance) may read newer files, and its
candidate is still answered with the frame stored first, of the same key.

The template skill text is an optional input: `skill_source(project)` returns `(version, body)` or None. Composition
passes the project's type `SKILL.md` followed by its attached modules' `AGENT.md` (PROJECT_CHANNELS_RFC §5.7
"Composition"). Without a source the block holds the rules and the snapshot.

The registries the project's record tools write (its catalogues, Learning's files) are an optional input too:
`registries(project)` returns their declarations from the composed template, and Smart declares the `catalogue` and
`learning` tools from them (decision `project_catalogue_tool.md`). They are read with the block and held with it, so
they are frozen per generation like the block: a module attached mid-generation reaches the tools at the next one. A
template that does not compose (None) gives no tools and no procedure, so a module text naming a tool never ships
without it.

What the project's type shows of its own records is an optional input as well (`prompt_parts`, hook 7 of
`domain/coaching_hooks.py`: a coaching programme's unit plan in force, and what its type adds). It is read when the
block is built and at no other time, and what it says the block holds (`PromptParts.holds`) goes with the context into
the stored prefix. A project with none renders byte for byte as without the hook. When the hook fails, the turn still
gets a block, without those keys: it is `incomplete`, held by nobody (the next load asks again), and Smart never stores a
prefix made from it, so a failed read neither costs the client an answer nor freezes a generation without its plan.

The nonce that marks the block's file bodies (`state_snapshot`, `recent_log`) is derived, never drawn: it is the keyed
digest (`keyed_digest`, purpose `PROJECT_BLOCK_NONCE_PURPOSE`) of what the block is held by (the user, the project's
slug and creation instant, and the stamp: the generation), under the server's digest key, cut to 16 hex characters. So
every process (a deploy, a second instance) builds the same nonce for the same generation, and every request of one
generation sends the same system prompt, whoever runs it (PROJECT_CHANNELS_RFC §5.3). A random nonce per process broke
the prompt cache of every project on each new instance.

Why the marking keeps its strength: the nonce exists so text inside a marked body cannot forge its closing tag. The
texts it wraps are written before the generation they are shown in exists — the snapshot and the log tail by the fold
that starts it (nothing replaces the snapshot between folds but the close's code-written status line) — and the key
the digest is taken under is server-only (never `project.current_key` or anything else a model sees), so no writer of
those texts could know the nonce they would be wrapped in. Within one generation the nonce is as stable as the
in-memory block of a single process always was.
"""
import asyncio
import json
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Callable, Dict, Optional, Tuple

from ..domain.coaching_hooks import PromptParts, PromptPartsHook, no_prompt_parts
from ..domain.project import Project, ProjectExecutionSetting
from ..domain.project_prompt import project_log_path, project_rules_path, recent_log_tail, render_project_block
from ..domain.project_template import LedgerFile
from ..domain.secret_digest import keyed_digest
from ..domain.subproject import Subproject
from ..domain.turn_note import TurnNote, standing_silence
from ..ports.project_store_port import ProjectStorePort
from ..ports.workspace_store_port import WorkspaceStorePort
from ..utils.logger import logger

if TYPE_CHECKING:
    from .project_prefix_service import ProjectPrefixService

SkillSource = Callable[[Project], Optional[Tuple[str, str]]]
# None: the project's template does not compose, and the block then carries no procedure either.
RegistrySource = Callable[[Project], Optional[Tuple[LedgerFile, ...]]]
NonceSource = Callable[[], str]

PROJECT_BLOCK_NONCE_PURPOSE = "project_block_nonce"
_NONCE_HEX = 16


def no_template_skill(project: Project) -> Optional[Tuple[str, str]]:
    """The skill source when none is wired: no skill text."""
    return None


def no_registries(project: Project) -> Optional[Tuple[LedgerFile, ...]]:
    """The registry source when none is wired: no record tools."""
    return ()


def _stamp_text(stamp: tuple) -> str:
    return json.dumps(list(stamp), ensure_ascii=False)


def block_nonce(key: bytes, user_id: str, project: Project, stamp: tuple) -> str:
    """The block's nonce for `stamp` (16 hex characters): the keyed digest of the project's identity and the stamp
    under the server's digest key. The same inputs give the same nonce in any process; another key, another nonce."""
    value = json.dumps([user_id, project.slug, project.created_at.isoformat(), list(stamp)],
                       ensure_ascii=False)
    return keyed_digest(key, PROJECT_BLOCK_NONCE_PURPOSE, value)[:_NONCE_HEX]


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
    # What the block is held by (`ProjectPromptService.load`'s stamp, as JSON: the generation alone): part of the
    # prefix's key, so a new generation builds the next prefix and nothing saved between folds does (§5.3).
    stamp: str = ""
    # The generation's one prefix (`ProjectPrefixService`): Smart sends its system prompt, tools and schema on every
    # run of the project. None (a prompt service built without it): Smart sends what it assembled.
    prefixes: Optional["ProjectPrefixService"] = field(default=None, repr=False, compare=False)
    # The owner-saved title and one-line purpose, read from the record on every load (not part of the cached block nor
    # its stamp): a renamed or re-described project shows at the next turn without a new generation.
    title: Optional[str] = None
    description: Optional[str] = None
    # The mode in force now, read from the record on every load and never part of the stamp: a mode change starts no
    # generation, so the pilot's contour sees it on the next run (the cached block shows the mode of its build).
    mode: Optional[str] = None
    # The open children, read from the record on every load and never part of the stamp (for the pilot): a child opened
    # or closed later in the generation shows here at the next load, while the cached block lists the children as the
    # generation began.
    subprojects: Tuple[Subproject, ...] = ()
    # The registries the project's record tools write (`catalogue`, `learning`), read with the block and held with it:
    # Smart declares the tools from them. Empty: no record tool.
    registries: Tuple[LedgerFile, ...] = ()
    # The project's latest turn note, read from the record on every load (both paths) and never part of the stamp: a
    # note stored after the block was built shows at the next run (`domain/turn_note.py`).
    turn_note: Optional[TurnNote] = None
    silent_note: Optional[TurnNote] = None      # of a run since then that ended with no reply, read the same way
    # What the block holds of the type's records (`PromptParts.holds`), held with it: Smart puts it on the prefix's
    # candidate, and reads it back from the prefix the request sends.
    block_holds: Tuple[str, ...] = ()
    begins: int = 0                 # the first own turn of the generation (`ProjectSessionState.active_from_seq`; 0: unknown)
    # The type's keys could not be read and the block lacks them: Smart sends the generation's stored prefix, or this
    # block for one request, and stores nothing.
    incomplete: bool = False


class ProjectPromptService:
    """Reads a project's prompt inputs; keeps one built block per project, keyed by what it was built from."""

    def __init__(self, store: ProjectStorePort, workspace: WorkspaceStorePort,
                 skill_source: SkillSource = no_template_skill, nonce_source: Optional[NonceSource] = None, *,
                 nonce_key: Optional[bytes] = None, prefixes: Optional["ProjectPrefixService"] = None,
                 registries: RegistrySource = no_registries, prompt_parts: PromptPartsHook = no_prompt_parts,
                 keeps_mode: Callable[[str], bool] = lambda project_type: False) -> None:
        """`nonce_key` is the server's digest key (`SECRET_DIGEST_KEY`), the default nonce's key (`block_nonce`).
        `nonce_source` replaces that nonce with a fixed one (tests that pin the block's bytes). One of the two is
        required: a block with no nonce is never built. `prefixes` is handed to every context this service loads
        (`ProjectPromptContext.prefixes`); composition always passes it. `keeps_mode`: whether a type's programme
        keeps the project's mode (`ProjectPackages.keeps_mode`)."""
        if nonce_source is not None:
            fixed = nonce_source
            self._nonce: Callable[[str, Project, tuple], str] = lambda user_id, project, stamp: fixed()
        elif nonce_key:
            key = nonce_key
            self._nonce = lambda user_id, project, stamp: block_nonce(key, user_id, project, stamp)
        else:
            raise ValueError("ProjectPromptService needs the digest key for the block's nonce")
        self._store = store
        self._workspace = workspace
        self._skill_source = skill_source
        self._prefixes = prefixes
        self._registries = registries
        self._prompt_parts = prompt_parts
        self._keeps_mode = keeps_mode
        self._lock = asyncio.Lock()
        self._built: Dict[Tuple[str, str], Tuple[tuple, str, bool, Tuple[LedgerFile, ...], Tuple[str, ...]]] = {}

    async def load(self, user_id: str, slug: str) -> Optional[ProjectPromptContext]:
        """The project's prompt inputs; None when there is no such project."""
        project, kept = await asyncio.gather(self._store.get_project(user_id, slug), self._silent_note(user_id, slug))
        if project is None:
            return None
        silent_note = standing_silence(kept, project.turn_note, project.session.note_cleared_at)
        stamp = (project.session.generation,)
        async with self._lock:
            held = self._built.get((user_id, slug))
            if held is not None and held[0] == stamp:
                return ProjectPromptContext(slug, project.current_key, project.execution, held[1], held[2],
                                            project.session.generation, project.template, _stamp_text(stamp),
                                            self._prefixes, title=project.title, description=project.description,
                                            mode=project.mode, subprojects=tuple(project.open_subprojects),
                                            registries=held[3], turn_note=project.turn_note,
                                            silent_note=silent_note, block_holds=held[4],
                                            begins=project.session.active_from_seq)
            rules_path = project_rules_path(slug)
            entries = await self._workspace.list(user_id, rules_path)
            rules_generation = max((e.generation for e in entries if e.live), default=0)
            registries = self._registries(project)
            # A template that does not compose has no record tools; its procedure would tell the agent to use them.
            skill = self._skill_source(project) if registries is not None else None
            rules = await self._read_rules(user_id, rules_path) if rules_generation else ""
            log_tail = recent_log_tail(await self._read_text(user_id, project_log_path(slug)))
            snapshot = await self._store.get_state_snapshot(user_id, slug) or ""
            typed, incomplete = await self._typed_parts(user_id, project)
            skill_text = skill[1] if skill else ""
            block = render_project_block(slug, skill_text, rules, snapshot, self._nonce(user_id, project, stamp),
                                         generation=project.session.generation, recent_log=log_tail,
                                         title=project.title, aliases=project.aliases, mode=project.mode,
                                         subprojects=project.subprojects, structure=project.structure,
                                         structure_logged=project.session.structure_logged, parts=typed.parts,
                                         programme_mode=self._keeps_mode(project.template), read_root=typed.read_root)
            has_skill = bool(skill_text.strip())
            if not incomplete:
                self._built[(user_id, slug)] = (stamp, block, has_skill, registries or (), typed.holds)
            logger.info("[ProjectPrompt] block rebuilt project=%s generation=%s rules_generation=%s incomplete=%s",
                        project.record_id, stamp[0], rules_generation, incomplete)
        return ProjectPromptContext(slug, project.current_key, project.execution, block, has_skill,
                                    project.session.generation, project.template, _stamp_text(stamp), self._prefixes,
                                    title=project.title, description=project.description, mode=project.mode,
                                    subprojects=tuple(project.open_subprojects),
                                    registries=registries or (), turn_note=project.turn_note, silent_note=silent_note,
                                    block_holds=typed.holds, incomplete=incomplete, begins=project.session.active_from_seq)

    async def _silent_note(self, user_id: str, slug: str) -> Optional[TurnNote]:
        """What the latest silent run noted; None when it could not be read: a hint never stops a turn."""
        try:
            return await self._store.silent_note(user_id, slug)
        except Exception as exc:
            logger.warning("[ProjectPrompt] the note of a silent run in project=%s was not read: %s", slug, exc)
            return None

    async def _typed_parts(self, user_id: str, project: Project) -> Tuple[PromptParts, bool]:
        """The type's keys, and whether they are missing because the hook failed (module docstring)."""
        try:
            return await self._prompt_parts(user_id, project), False
        except Exception:
            logger.error("[ProjectPrompt] the type's parts of project=%s were not read; this turn's block goes without "
                         "them", project.record_id, exc_info=True)
            return PromptParts(), True

    async def _read_rules(self, user_id: str, path: str) -> str:
        return await self._read_text(user_id, path)

    async def _read_text(self, user_id: str, path: str) -> str:
        try:
            blob = await self._workspace.read(user_id, path)
        except FileNotFoundError:   # deleted between the listing and the read: none this turn
            return ""
        return blob.data.decode("utf-8", errors="replace")
