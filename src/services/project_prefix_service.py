"""One prefix per project generation (PROJECT_CHANNELS_RFC §5.3; decisions/project_prefix_frozen_per_generation.md).

Every Smart request on a project session sends the same tools, system prompt (the project block included) and response
schema within one generation, whatever run kind it is (the owner's turn, a late answer, a project reminder, a delivered
external task, a draft event, the daily email review in a workroom) and whichever process runs it: the provider caches a
request's prefix, and one changed byte in the system prompt or the tools re-writes the whole cache at the write price.
The keep-alive and the fold re-send the owner turn's stored frame, which is this prefix too.

`prefix_for` is the one place that decides what a project request sends before its history. Smart assembles its
candidate as before (the system prompt with the life facts, standing directives, location and skills catalog of the
moment; the tool list; the schema) and hands it in. The stored prefix frame is reused, byte for byte, while its key
(`prefix_key`: the generation, the block stamp, the provider, the model, the thinking effort, `PREFIX_VERSION`, the
account's count of the owner's own fact removals, and one digest of the prompt tokens' text, the tools and the schema)
equals the candidate's. The account's parts (facts, directives, location, skills) are not in the key: they stay frozen;
a token upload, a tool or intent turned on or off, a schema change and a fact the owner removed himself are, and rebuild
the prefix at the next request. Otherwise the candidate is stored by a first-writer-wins claim on the project's prefix
document (`ProjectStorePort.claim_prefix_frame`): of two processes that build at once, the later one gets the earlier
one's frame back and sends that. So what the main chat learns about the owner (a fact, a directive, a skill, a new
location) reaches a project when its block stamp changes, and the stamp is the generation alone: the fold that starts a
generation, `$new` (nothing saved between folds changes it: `ProjectPromptService`). That freeze is the owner's decision (2026-12-04); dropping those blocks from projects
was rejected, because a project would lose what it knows about the owner.

`PREFIX_VERSION` is raised by any code change that changes what Smart assembles for a project (a new tool, another
declaration text, a new system block): a stored prefix of an older version is then rebuilt once, never sent again.

A store that fails is logged and this request sends its own candidate (nothing is stored): the turn never fails over
the cache, and the next request tries again. A request whose account reads failed (`degraded`: no facts or no skills
this time) sends the stored prefix of the same generation, stamp, provider, model, thinking and version whatever its
content, and never stores its own candidate: a transient read failure must not replace the prefix with a poorer one.

Known limit: two processes whose caches disagree (a template cached before a token upload, an agent built before an
intent was switched) build candidates of different keys and replace each other's prefix until their caches refresh. The
main service runs one instance, so this is a deploy's overlap at most. Nothing here draws a random value (an AST test bans `secrets`, `uuid4` and
`random` in this module): two processes with the same inputs build the same bytes.

Two public classes on purpose: `ProjectPrefix` is the value `prefix_for` returns and nothing else builds it.

Public interface:
    PREFIX_VERSION
    ProjectPrefix                       # frozen: what a project request sends before its history
    ProjectPrefixService(store).prefix_for(user_id, slug, candidate, *, degraded=False) -> ProjectPrefix
"""
import copy
from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple

from ..domain.project import RequestFrame, prefix_base_key, prefix_key
from ..ports.project_store_port import ProjectStorePort
from ..utils.logger import logger

# Raised with every change to what Smart assembles for a project request (the tools, their declarations, a system
# block): a stored prefix of another version is rebuilt once.
PREFIX_VERSION = 1


@dataclass(frozen=True)
class ProjectPrefix:
    """What every request of one project generation sends before its history. `source` says where it came from:
    `stored` (an earlier request's, reused), `built` (this request's candidate, now the stored one) or `unstored` (this
    request's candidate; the store failed, so the next request builds again)."""
    slug: str
    generation: Optional[int]
    block_stamp: str
    prefix_version: int
    provider: str
    model: str
    thinking_effort: Optional[str]
    system_prompt: str
    tools: Tuple[Dict[str, Any], ...]
    response_schema: Optional[Dict[str, Any]]
    source: str
    frame: RequestFrame

    def tool_list(self) -> list:
        """The tools in order, as a copy the caller may hand to a request."""
        return copy.deepcopy(list(self.tools))

    def schema(self) -> Optional[Dict[str, Any]]:
        """The response schema, as a copy."""
        return copy.deepcopy(self.response_schema)


def _prefix(slug: str, frame: RequestFrame, source: str) -> ProjectPrefix:
    return ProjectPrefix(
        slug=slug, generation=frame.generation, block_stamp=frame.block_stamp, prefix_version=frame.prefix_version,
        provider=frame.provider, model=frame.model, thinking_effort=frame.thinking_effort,
        system_prompt=frame.system_prompt, tools=tuple(copy.deepcopy(frame.tools)),
        response_schema=copy.deepcopy(frame.response_schema), source=source, frame=frame)


class ProjectPrefixService:
    """See the module docstring."""

    def __init__(self, store: ProjectStorePort) -> None:
        self._store = store

    async def prefix_for(self, user_id: str, slug: str, candidate: RequestFrame, *,
                         degraded: bool = False) -> ProjectPrefix:
        """The prefix this request sends: the stored one when its key is the candidate's, else the candidate, stored
        unless another writer stored one of the same key first (then that one). `candidate` is the request Smart
        assembled, with its generation, key, block stamp, template digest and removal count; its version is set here.
        `degraded`: an account read failed while it was assembled; the stored prefix of the same base key is sent, and
        the candidate is never stored."""
        candidate = candidate.model_copy(update={"prefix_version": PREFIX_VERSION})
        key = prefix_key(candidate)
        stored = await self._read(user_id, slug)
        if stored is not None and prefix_key(stored) == key:
            return _prefix(slug, stored, "stored")
        if degraded:
            if stored is not None and prefix_base_key(stored) == prefix_base_key(candidate):
                logger.info("[ProjectPrefix] an account read failed; the stored prefix of %s is sent", slug)
                return _prefix(slug, stored, "stored")
            logger.warning("[ProjectPrefix] an account read failed and no prefix of %s fits; this request sends its "
                           "own, unstored", slug)
            return _prefix(slug, candidate, "unstored")
        try:
            claimed = await self._store.claim_prefix_frame(user_id, slug, candidate)
        except Exception:
            logger.error("[ProjectPrefix] prefix of %s not stored; this request sends its own", slug, exc_info=True)
            return _prefix(slug, candidate, "unstored")
        if claimed is None:
            logger.warning("[ProjectPrefix] project %s not found; this request sends its own prefix", slug)
            return _prefix(slug, candidate, "unstored")
        source = "built" if claimed is candidate else "stored"
        logger.info("[ProjectPrefix] %s prefix of %s (generation %s, stamp changed: %s)", source, slug,
                    candidate.generation, stored is not None)
        return _prefix(slug, claimed, source)

    async def _read(self, user_id: str, slug: str) -> Optional[RequestFrame]:
        try:
            return await self._store.get_prefix_frame(user_id, slug)
        except Exception:
            logger.error("[ProjectPrefix] prefix of %s not read; the claim decides", slug, exc_info=True)
            return None
