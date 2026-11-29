"""
DriveSearchService — find the user's drive files by name, metadata and content
(docs/10_rfcs/USER_DRIVE_INDEXING_RFC.md §10.1, §10.2, Search v2 §25.5).

Gate (uncached) -> folder scope -> a filter-only listing (§10.1, unchanged), or a query: the query's concepts
(`drive_keys.query_concepts`, numbers first, strict AND) are looked up in parallel streams, Firestore only and lean —
the about stream (records' `about_keys`), the word stream (chunks' `word_keys`), the hint stream (passage hints'
`hint_keys`), the name stream (name keys v2, RFC Δ17) and three kNN pages (cards, chunks, hint documents) for the
meaning score (§25.5.2). Each concept's document frequency decides its allowances (absent blocks; one low-weight word
and common words may be missed, §25.5.4); the rarest required concept's in-scope files are the candidates; each
candidate's coverage is tested on its about and name keys and the keys of the chunks and hint documents the streams
named (read by id), with the minimum window for two or more chunk-covered words. Files land in About, Mentioned in,
By translation or Labelled by the weakest source class they need; Related holds at most RELATED_MAX files by meaning
(a robust z per source over its pool, abstaining under MEANING_POOL_MIN files) or a similar name. Shown counts per
tier, the rest grouped; the coverage line names what the search could not see (its enrichment counts are the ones
the last tick stored, never counted per search). A sync state not rebuilt under v2 (no `keys` in `applied_versions`,
D30) is not searched at all: the result says the index is being rebuilt and states nothing absent (XC-1). No model
call at search time (D19, D28). Decisions that need no I/O are in `drive_tiers`,
`drive_tier_pool`, `drive_tier_explain` and `drive_search`; this class reads and calls them.

Public interface:
    DriveSearchService(repo, embeddings, users, drive, connections, *, embedding_space, clock, nonce, monotonic,
                       transcribe_cap_usd, mirror, transcribe_switch_on, deleted_sources)
    await search(user_id, request, *, drives="", caps=SearchCaps.DEFAULT) -> DriveSearchResult   # one query per searched drive, merged (2b); canonical paths
    await search_state(user_id) -> SearchLine                  # the specialist's preflight line (§5.3)
    await search_states(user_id) -> Dict[str, SearchLine]      # one per live connection, by connection id
    await excerpts(user_id, request, *, shown=frozenset(), drives="", caps=ExcerptCaps.DEFAULT, batch=1) -> ExcerptResult
                                                               # shown: (ref tag, chunk id); find_passages (§28.3 A4-A8, A18);
                                                               # batch: the connector's replay (DRIVE_MCP_CONNECTOR_RFC §14.3)
    await excerpt_range(user_id, request) -> ExcerptResult    # read_passages: one file's passages by number (§28.3 A7)
    await indexing_status(user_id, *, connection_id=None) -> DriveIndexingStatus     # Cabinet (§6)
    await has_mirror_root(user_id) -> bool
    await access_note(connection, *, item_id=None, path=None) -> Optional[str]   # list/open on a 404 (§26.2, Δ55)
    await search_deleted(user_id, drive_query) -> DeletedSearchResult   # archived transcripts (§27.9.11) and the sources
                                                               # given as deleted_sources (notes); has_passage
    await text_extent(connection, item_id) -> TextExtent      # the open bound (§29.4 L5)
    await transcript_text(connection, item_id, *, path, label) -> Optional[str]
    await archived_text(connection, mirror_item_id, ...) -> Optional[str]   # opening a file of the bot's `_Transcripts`

Connections (MULTI_DRIVE_RFC §6, §8, §9): a search reads one connection's index (`ConnectionScope`; a search runs one
per searched connection, resolved per call through the injected DriveConnectionService, and merges (E9)). Its indexing switch, sync state and status feed the gate; every ref it prints carries the connection's
tag; a read named by a ref resolves the ref's connection, and a ref that resolves to none answers its code-built line
(D13). The item-level reads take the connection the caller already resolved. Monthly usage, the transcript store and
the mirror stay user-scoped (§8).

Files the bot cannot open (§26.2, D33): their cards say so in the `index:` line (drive_search.index_line), the coverage
line counts them from the tick's `inaccessible` counter (Δ56), and `access_note` gives list and open the same sentence
when the provider answers "not found" for an item the index knows to be closed.
"""
from __future__ import annotations

import asyncio
import secrets
import time
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timezone
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Dict, FrozenSet, Iterable, List, Mapping, Optional, Sequence, Set, Tuple, Union

from ..domain.drive_accuracy import scorable
from ..domain.drive_card import card_text, content_key_of, note_line
from ..domain.drive_enrich_plan import COVERAGE_COUNTERS, GAP_HELD, GAP_NO_PASSAGES, GAP_WAITING
from ..domain.drive_enrichment import USD_CAPS, HintItem, InitialBuild, JobState, UsageClass
from ..domain.drive_usage import closed_initial, new_initial_build
from ..domain.drive_excerpt_chunk import ExcerptChunk, display_number, stored_index
from ..domain.drive_excerpt_context import ExcerptContext, file_description
from ..domain.drive_excerpt_file import ExcerptFile
from ..domain.drive_excerpt_caps import ExcerptCaps
from ..domain.drive_excerpt_ledger import ExcerptLedger
from ..domain.drive_excerpt_render import context_key, excerpt_plan
from ..domain.drive_excerpt_file_context import FileContext
from ..domain.drive_excerpt_page import PageSpan
from ..domain.drive_excerpt_folder_note import FolderNote
from ..domain.drive_excerpt_range_request import ExcerptRangeRequest
from ..domain.drive_excerpt_request import ExcerptRequest
from ..domain.drive_excerpt_result import ExcerptResult
from ..domain.drive_excerpt_selection import Selection
from ..domain.drive_excerpts import rank_excerpts, select_excerpts
from ..domain.drive_index import (
    KEYS_VERSION, MIGRATION_GATE_KEY, POLICY_VERSION, DriveChunk, DriveIndexRecord, DriveSyncState, EpochPhase,
    Priority, RecordState, Scope, inaccessible,
)
from ..domain.connection_scope import ConnectionScope
from ..domain.drive_connection import DriveConnection
from ..domain.drive_connection_state import ConnectionState
from ..domain.drive_connection_status import DriveConnectionStatus
from ..domain.drive_index_lean import ChunkId
from ..domain.drive_ref_refusal import DriveRefRefusal, stale_ref_line
from ..domain.drive_index_params import (
    EXCERPT_RANGE_MAX, EXCERPTS_CHARS_MAX, EXCERPTS_LEXICAL_WINDOW, ABOUT_FETCH, CARD_FETCH, CHUNK_FETCH,
    FETCH_MAX, FOLDER_INMEM_CARDS, FOLDER_INMEM_CHUNKS, ARCHIVE_QUERY_MAX, DELETED_SHOW_MAX, GROUP_READ_MAX, HINT_FETCH,
    INACCESSIBLE_SCAN_MAX, K, KNN_ITEM_IDS_MAX, MAX_CARD_RECORDS_PER_USER, NAME_FETCH,
    NAME_KEY_QUERIES, PASSAGE_MAX_CHUNKS_PER_FILE, PROFILE_MIN_CHARS, RELATED_MAX, RELATED_SMALL,
    WINDOW_CHARS_TOTAL_V2, CABINET_UNREADABLE_MAX, TRANSCRIBE_USD_PER_MONTH, WINDOW_MAX, WORD_FETCH, WORD_FILES_MAX,
)
from ..domain.document_limits import OPEN_MAX_CHARS
from ..domain.drive_index_planner import month_key
from ..domain import drive_index_policy as policy
from ..domain.drive_indexing_status import DriveIndexingStatus
from ..domain.drive_unreadable_file import UnreadableFile, unreadable_reason
from ..domain.drive_keys import fetch_batches, name_match_v2, query_concepts, query_name_keys_v2
from ..domain.drive_match import Concept, KeyFamily, MatchTier, QueryConcepts
from ..domain.drive_search_line import SearchLine, search_line
from ..domain.drive_search_caps import SearchCaps
from ..domain.drive_search_merge import merge_excerpts, merge_results
from ..domain.drive_access_policy import in_connector, in_scope
from ..domain.drive_ancestry import Ancestry
from ..domain.drive_capabilities import DriveCapabilities
from ..domain.drive_audience import CURRENT_DRIVE_AUDIENCE, DriveAudience
from ..domain.drive_connection_access import ConnectionAccess
from ..domain.drive_feed_scope import FeedScope
from ..domain.drive_mount import Mount
from ..domain.drive_mount_table import MountTable
from ..domain.drive_mounts import (
    FOLDER_DRIVE_MISMATCH, canonical_path, resolve_drives, resolve_path,
)
from ..domain.drive_search_texts import ACCESS_NOTE_FILE, ACCESS_NOTE_FOLDER
from ..domain.drive_search import (
    INACCESSIBLE_COUNTER, UNREAD_COUNTER, MAX_CHAIN_DEPTH, NOT_READ_YET_COUNTER, STATUS_AMBIGUOUS_FOLDER,
    STATUS_DISABLED, STATUS_DISCONNECTED, STATUS_DRIVE_REFUSED, STATUS_FOLDER_NOT_FOUND, STATUS_OK, DriveSearchCard,
    DriveSearchEnvelope, DriveSearchRequest, DriveSearchResult, content_admitted, cosine_distance, hides_descendants,
    in_date_range, kinds_for, make_card, normalize_path, path_match, record_visible, render_results, resolve_chain,
    search_gate,
)
from ..domain.file_ref import FileRefKind
from ..domain.untrusted_text import REFERENCE_REMINDER, wrap_untrusted
from ..domain.drive_deleted_result import DeletedSearchResult
from ..domain.drive_deleted_search import (
    DeletedHit, matches as deleted_matches, merge_hits, passage, render_deleted, transcript_line,
)
from ..domain.drive_mirror import KIND_FILE, MIRROR_ACTIVE, MirrorDoc, ledger_key
from ..domain.drive_mirror_names import driver_keys
from ..domain.drive_text_extent import ExtentState, ExtentWhy, TextExtent
from ..domain.drive_transcript_render import card_segment, cap_plain_text, open_needs_cut, open_text
from ..domain.drive_tier_explain import explain, not_matched, passage_window
from ..domain.drive_tier_pool import (
    ConceptHits, candidate_ids, concept_trigrams, document_frequency, document_frequency_common, name_word_concepts,
    tier_order_key,
)
from ..domain.drive_tier_result import CoverageFacts, GroupMember, TierBlock, TieredResult
from ..domain.drive_tiers import (
    WHERE_HINT, Allowance, FileKeys, FileMatch, allowances, chunks_needing_text, classify,
    meaning_scores, name_query_keys, related_floor, size_band, source_scores,
)
from ..domain import drive_ref
from ..domain.user_drive import DriveItem, DriveItemNotFoundError, DrivePathError, DriveRefRefused
from ..ports.drive_index_repository import DriveIndexRepository
from ..ports.drive_mirror_repository import ARCHIVE_FAMILY, NAME_FAMILY, DriveMirrorRepository
from ..ports.embedding_service import EmbeddingService
from ..ports.user_drive_port import UserDrivePort
from ..utils.logger import exc_brief, logger

if TYPE_CHECKING:
    from .drive_connection_service import DriveConnectionService

_CHILD_PAGE = 200
_WALK_PARALLEL = 16   # folders listed at once, per level of a subtree walk
_READ_PARALLEL = 16   # files whose chunk text or hint items are read at once
_EPOCH = datetime.min.replace(tzinfo=timezone.utc)
_TIERS: Tuple[MatchTier, ...] = (MatchTier.ABOUT, MatchTier.MENTIONED, MatchTier.TRANSLATED, MatchTier.LABELLED)
# Cards that show a passage when the match came from a chunk or a grounded keyword (P6 review m3: Labelled too)
_PASSAGE_TIERS = frozenset({MatchTier.MENTIONED, MatchTier.TRANSLATED, MatchTier.LABELLED})
_VALIDITY = KeyFamily.VALIDITY_WORD.value

# A source of the deleted-files section (§27.9.11): (user, the query's concepts, the primary connection or None) -> (hits, its own
# coverage lines, e.g. "3 more archived transcripts matched."). The transcript source is built in; the owner-notes source (notes RFC §6.4) is passed as
# `deleted_sources`, without touching this one.
DeletedSource = Callable[[str, Sequence[Concept], Optional[DriveConnection]], Awaitable[Tuple[List[DeletedHit], List[str]]]]
_MIRROR_CHAIN_MAX = 12   # ledger parents walked to build a mirror path

Chain = Optional[Tuple[str, Tuple[str, ...]]]   # (path, ancestor ids) or None when hidden
Rec = Any   # a DriveIndexRecord or a DriveRecordLean: both carry the fields visibility, filters and coverage read


def _not_indexed(folder_name: str) -> DriveSearchResult:
    return DriveSearchResult(status=STATUS_OK, folder_path=folder_name, folder_not_indexed=True)


def _expiry_match(match: FileMatch) -> bool:
    """The match came through validity words (a query for what expires): the card's date is the expiry date (F5)."""
    return any(c.keys and all(k.startswith(_VALIDITY) for k in c.keys) for c in match.covers)


def _filters(request: DriveSearchRequest) -> bool:
    return bool(request.folder or request.kind or request.date_from or request.date_to)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _nonce() -> str:
    return secrets.token_hex(8)


def _similarity(distance: float) -> float:
    return 1.0 - distance


async def _empty() -> Dict[ChunkId, Tuple[str, ...]]:
    return {}


def _fenced(rec: Optional[Rec], generation: int) -> bool:
    """§7.4: a chunk or hint document counts only while its record names its generation as the readable one."""
    return (rec is not None and rec.state is not RecordState.DELETING and rec.indexed_generation is not None
            and rec.indexed_generation == generation)


@dataclass
class _Stats:
    """Counts after each stage, for the one summary line per search (§10.1, §25.5.7)."""
    warnings: List[str] = field(default_factory=list)   # logged after the summary line
    mode: str = "query"
    scope: str = "all"
    content: str = "off"             # off | wide (user-wide streams) | memory (a folder's chunks in memory) |
                                     # folder-knn (user-wide key streams, kNN over the folder's files; RFC Δ246)
    concepts: int = 0
    ignored: int = 0
    common: int = 0
    absent: int = 0
    card: int = 0
    chunk: int = 0
    hint: int = 0
    name: int = 0
    name_queries: int = 0
    about_queries: int = 0
    word_queries: int = 0
    hint_queries: int = 0
    candidates_tested: int = 0
    tiers: Dict[str, int] = field(default_factory=dict)
    related: int = 0
    pool_card: str = "-"
    pool_chunk: str = "-"
    pool_hint: str = "-"
    band: int = 0
    coverage: str = "complete"
    chars: int = 0
    visible: int = 0
    filtered: int = 0
    candidates: Set[str] = field(default_factory=set)   # filter-only: distinct visible records, before the filters
    widened: bool = False
    collapsed: int = 0
    returned: int = 0


@dataclass
class _Pool:
    """Everything one query's streams found, before the tiers: records (lean or full), per-concept hits, the keys of
    named chunks and hint documents, the kNN pages and the chunk texts and hint items read for windows."""
    leans: Dict[str, Rec] = field(default_factory=dict)
    fulls: Dict[str, DriveIndexRecord] = field(default_factory=dict)
    hits: List[ConceptHits] = field(default_factory=list)
    names: Dict[str, Rec] = field(default_factory=dict)
    name_full: bool = False
    chunk_keys: Dict[ChunkId, FrozenSet[str]] = field(default_factory=dict)
    hint_keys: Dict[ChunkId, FrozenSet[str]] = field(default_factory=dict)
    hint_checked: Set[ChunkId] = field(default_factory=set)
    card_knn: List[Tuple[str, float]] = field(default_factory=list)          # (item_id, distance)
    chunk_knn: List[Tuple[ChunkId, float]] = field(default_factory=list)
    hint_knn: List[Tuple[ChunkId, float]] = field(default_factory=list)
    vectors: bool = False                                                   # the kNN streams ran
    texts: Dict[ChunkId, str] = field(default_factory=dict)
    items: Dict[ChunkId, Tuple[HintItem, ...]] = field(default_factory=dict)
    items_read: Set[Tuple[str, int]] = field(default_factory=set)

    def add(self, rec: Rec) -> bool:
        """Keep a record (always kept: a state not rebuilt under v2 is never searched, XC-1)."""
        if isinstance(rec, DriveIndexRecord):
            self.fulls[rec.item_id] = rec
            self.leans[rec.item_id] = rec
            return True
        self.leans.setdefault(rec.item_id, rec)
        return True


@dataclass(frozen=True)
class _PostFilters:
    """What the wide streams cannot read in one composite: a single kind (the about and name streams re-read it), a
    kind family, a date range (the about stream re-reads it) and a folder (never re-read)."""
    single_kind: Optional[str]
    family: bool
    dates: bool
    folder: bool


@dataclass(frozen=True)
class _ValidUntil:
    """A record dated by its expiry date for the date filter (a query for what expires)."""
    effective_date: Optional[datetime]


@dataclass
class _Scope:
    """Read-time visibility of every record the streams named, and which pass the kind, date and folder filters."""
    paths: Dict[str, str] = field(default_factory=dict)        # visible records -> path
    passing: Set[str] = field(default_factory=set)
    filtered: bool = False                                      # a kind, date or folder filter is set


@dataclass
class _Ancestry:
    """Ancestor records loaded level by level in batches, shared by every candidate of one search."""
    repo: DriveIndexRepository
    scope: ConnectionScope
    root_item_id: str
    cache: Dict[str, Optional[Rec]] = field(default_factory=dict)
    admit: Optional[Callable[[DriveIndexRecord, Tuple[str, Tuple[str, ...]]], bool]] = None   # the connection's scope

    def seed(self, recs: Iterable[Rec]) -> None:
        for rec in recs:
            self.cache[rec.item_id] = rec

    def _missing(self, parent_id: str) -> bool:
        return bool(parent_id) and parent_id != self.root_item_id and parent_id not in self.cache

    async def load(self, recs: Iterable[Rec]) -> None:
        frontier = {r.parent_id for r in recs if self._missing(r.parent_id)}
        for _ in range(MAX_CHAIN_DEPTH):
            if not frontier:
                return
            found = await self.repo.get_records(self.scope, sorted(frontier))
            for item_id in frontier:
                self.cache[item_id] = found.get(item_id)
            frontier = {r.parent_id for r in found.values() if self._missing(r.parent_id)}

    def hidden_above(self, rec: DriveIndexRecord) -> bool:
        """An ancestor (loaded) hides its contents: opaque, inside an opaque subtree, or being deleted."""
        parent_id, seen = rec.parent_id, {rec.item_id}
        while parent_id and parent_id != self.root_item_id and parent_id not in seen and len(seen) <= MAX_CHAIN_DEPTH:
            parent = self.cache.get(parent_id)
            if parent is None:
                return False
            if hides_descendants(parent):
                return True
            seen.add(parent_id)
            parent_id = parent.parent_id
        return False

    def chain(self, rec: Rec, *, require_card: bool = True) -> Chain:
        """The record's (path, ancestor ids), None when hidden or, with a narrowed scope, outside it (design section 2
        P-C, review R1 N2: the index may still hold what a scope change took out until the tick re-indexes)."""
        found = resolve_chain(rec, self.cache.get, self.root_item_id, require_card=require_card)
        if found is not None and self.admit is not None and not self.admit(rec, found):
            return None
        return found


@dataclass(frozen=True)
class _Folder:
    record: DriveIndexRecord
    path: str


_SELECT_ROUNDS = 3        # passages: re-selections once read texts are longer than their spans (a table header)
_NO_TEXT_LISTED = 10      # passages: paths named on the no-text line (the count is the whole)


@dataclass
class _ExcerptStats:
    """Counts for the one `[DriveSearch] mode=excerpts` line (no text)."""
    warnings: List[str] = field(default_factory=list)   # logged after the summary line
    mode: str = "excerpts"
    scope: str = "all"            # gate | all | files | folder-memory | folder-scoped (kNN over the walked files,
                                  # RFC Δ246) | folder-wide (incomplete walk) | range
    hits: int = 0                 # kNN hits, or chunk vectors read in memory, before the fence
    candidates: int = 0           # fenced and visible
    keyed: int = 0                # the nearest chunks whose keys were read for the lexical vote
    reads: int = 0                # get_chunks calls for texts
    distances: Dict[str, float] = field(default_factory=dict)   # the nearest chunk distance of each pooled file


@dataclass
class _ExcerptPool:
    """One passages call's candidates: fenced, visible chunk hits with their cosine distance and span size, and the
    records and chains of their files; the in-scope files with no indexed text."""
    knn: List[Tuple[ChunkId, float]] = field(default_factory=list)
    spans: Dict[ChunkId, int] = field(default_factory=dict)
    records: Dict[str, DriveIndexRecord] = field(default_factory=dict)
    chains: Dict[str, Tuple[str, Tuple[str, ...]]] = field(default_factory=dict)
    no_text: List[str] = field(default_factory=list)
    folder_path: str = ""

    def add(self, chunk: DriveChunk, distance: float, rec: DriveIndexRecord,
            chain: Tuple[str, Tuple[str, ...]]) -> None:
        cid = (chunk.item_id, chunk.generation, chunk.index)
        self.knn.append((cid, distance))
        self.spans[cid] = max(chunk.char_end - chunk.char_start, 1)
        self.records[rec.item_id] = rec
        self.chains[rec.item_id] = chain


@dataclass
class _ExcerptRanked:
    """One connection's passages pool, ranked once per call (DRIVE_MCP_CONNECTOR_RFC §14.3): every round of a batched
    call selects from it. `texts`: the chunk texts read so far in this call, reused only as reads (never as a round's
    starting sizes); a read that returned no text is not kept, so a later round reads it again."""
    pool: _ExcerptPool
    ranked: List[ChunkId]
    hashes: Dict[str, Optional[str]]
    noted: FrozenSet[str]
    building: bool
    ancestry: "_Ancestry"
    texts: Dict[ChunkId, DriveChunk] = field(default_factory=dict)


def _readable(rec: DriveIndexRecord) -> bool:
    return not rec.is_folder and rec.indexed_generation is not None and rec.chunk_count > 0


def _copy_hash(rec: DriveIndexRecord) -> Optional[str]:
    """The `_collapse` copy rule: a non-empty content hash that is not an empty file's."""
    digest = content_key_of(rec.content_identity)
    return digest if digest and not digest.endswith(":0") else None




@dataclass(frozen=True)
class _Placed:
    """Where one part of a search or passages call reads (multi-drive 2b, design section 2 P-C): the mount (None when
    the user has no connection), the folder as that connection knows it (None: the whole drive), the rename notice
    (on the first part only) and the live drives the whole call does not read."""
    mount: Optional[Mount]
    folder: Optional[str]
    notice: str = ""
    not_searched: Tuple[str, ...] = ()

    @property
    def conn(self) -> Optional[DriveConnection]:
        return self.mount.connection if self.mount is not None else None


class DriveSearchService:
    def __init__(self, repo: DriveIndexRepository, embeddings: EmbeddingService, drive: UserDrivePort,
                 connections: "DriveConnectionService", *, embedding_space: str,
                 clock: Callable[[], datetime] = _utcnow,
                 nonce: Callable[[], str] = _nonce, monotonic: Callable[[], float] = time.monotonic,
                 transcribe_cap_usd: float = TRANSCRIBE_USD_PER_MONTH,
                 mirror: Optional[DriveMirrorRepository] = None, transcribe_switch_on: bool = False,
                 deleted_sources: Sequence[DeletedSource] = ()) -> None:
        """`embedding_space` is the space query vectors are embedded in (the adapter's EMBEDDING_SPACE). The
        kNN streams run only while the index's cards are in it (§12.3). `transcribe_cap_usd` is the transcription cap
        the indexer applies (`effective_monthly_cap(DRIVE_TRANSCRIBE_USD_CAP)`, T-R3), shown by the Cabinet. `mirror` is
        the transcript mirror's repository (§27.9): the deleted-files search and the open of an archived transcript
        read it; without it neither has anything to say. `connections` resolves the connection a call reads and every
        ref it is given (MULTI_DRIVE_RFC §6, §9); the indexing switch is the connection's, read fresh with it.
        `deleted_sources` join the deleted-files section after the transcripts, in order (the owner-notes source, §6.4)."""
        self._repo = repo
        self._embeddings = embeddings
        self._connections = connections
        self._drive = drive
        self._clock = clock
        self._nonce = nonce
        self._monotonic = monotonic
        self._space = embedding_space
        self._transcribe_cap = transcribe_cap_usd
        self._mirror = mirror
        self._transcribe_switch_on = transcribe_switch_on   # the indexer's kill switch: with the connection's flag, recordings count (§27.11)
        self._deleted_sources: List[DeletedSource] = [self._deleted_transcripts, *deleted_sources]

    # ------------------------------------------------------------------------------------------
    # Which connection (MULTI_DRIVE_RFC §6, §9)
    # ------------------------------------------------------------------------------------------

    async def _searched(self, user_id: str) -> Optional[DriveConnection]:
        """The connection a search reads (stage 1: one). The primary when it is ACTIVE; else the oldest live connection
        (a primary flagged NEEDS_RECONNECT keeps its index searchable: its gate answers with the reconnect line, as a
        flagged grant did); None when the user has none. Read fresh: the indexing switch is on it."""
        primary = await self._connections.primary(user_id)
        if primary is not None:
            return primary
        live = await self._connections.list_for_user(user_id)
        return live[0] if live else None

    async def _ancestry(self, conn: DriveConnection, root_item_id: str,
                        stats: Optional[Union[_Stats, _ExcerptStats]] = None) -> _Ancestry:
        """The ancestry cache of one call over `conn`'s index, with the connection's scope as its visibility. A
        failed capabilities lookup keeps the filter off and is logged as a warning: after the call's summary line when
        `stats` is given, else at once."""
        warnings: List[str] = []
        admit = await self._scope_admit(conn, root_item_id, warnings)
        for line in warnings:
            if stats is not None:
                stats.warnings.append(line)
            else:
                logger.warning(line)
        return _Ancestry(self._repo, conn.scope, root_item_id, admit=admit)

    async def _scope_admit(self, conn: DriveConnection, root_item_id: str, warnings: List[str]
                           ) -> Optional[Callable[[DriveIndexRecord, Tuple[str, Tuple[str, ...]]], bool]]:
        """The scope test over the index's own chain (`in_scope`, no provider call for the chain), or None when the
        connection's scope covers everything (the whole drive, or no folders chosen on an area feed). Under the
        connector audience: `_connector_admit`."""
        if CURRENT_DRIVE_AUDIENCE.get() is DriveAudience.CONNECTOR:
            return await self._connector_admit(conn, root_item_id, warnings)
        if conn.scope_whole_drive:
            return None
        try:
            capabilities = await self._drive.capabilities(conn.handle)
        except Exception as exc:   # a second line of defence (the indexer applies the scope): never fails a search
            warnings.append(f"[DriveSearch] capabilities of a connection failed, scope filter off: {exc_brief(exc)}")
            return None
        if not conn.scope_folder_ids and capabilities.feed_scope is FeedScope.AREA:
            return None
        access = ConnectionAccess.of(conn, root_item_id)

        def admit(rec: DriveIndexRecord, chain: Tuple[str, Tuple[str, ...]]) -> bool:
            return in_scope(access, capabilities, Ancestry(ids=(rec.item_id, *chain[1]), reached_root=False))
        return admit

    async def _connector_admit(self, conn: DriveConnection, root_item_id: str, warnings: List[str]
                               ) -> Optional[Callable[[DriveIndexRecord, Tuple[str, Tuple[str, ...]]], bool]]:
        """The connector's index admit (DRIVE_MCP_CONNECTOR_RFC §7.3, E16): the scope test and the connector access on
        the same index chain. No connector access admits nothing; a failed capabilities lookup when the scope test
        needs one admits nothing (fail closed, unlike chat's); None only when both cover everything. An ancestor the
        index has not recorded cuts the chain, so a connector folder above it is not seen and the record is refused."""
        connector = conn.connector_access
        if connector is None:
            return lambda rec, chain: False
        capabilities: Optional[DriveCapabilities] = None
        if not conn.scope_whole_drive:
            try:
                capabilities = await self._drive.capabilities(conn.handle)
            except Exception as exc:
                warnings.append(f"[DriveSearch] capabilities of a connection failed, connector admits nothing: "
                                f"{exc_brief(exc)}")
                return lambda rec, chain: False
            if not conn.scope_folder_ids and capabilities.feed_scope is FeedScope.AREA:
                capabilities = None          # the area default covers everything: no scope test
        if capabilities is None and connector.whole:
            return None
        access = ConnectionAccess.of(conn, root_item_id)
        scope_caps = capabilities

        def admit(rec: DriveIndexRecord, chain: Tuple[str, Tuple[str, ...]]) -> bool:
            ancestry = Ancestry(ids=(rec.item_id, *chain[1]), reached_root=False)
            if scope_caps is not None and not in_scope(access, scope_caps, ancestry):
                return False
            return in_connector(access, ancestry)
        return admit

    async def _live_connection(self, user_id: str, connection_id: str) -> Optional[DriveConnection]:
        """One connection of the user when it is live (ACTIVE or NEEDS_RECONNECT), read fresh; else None."""
        conn = await self._connections.get(user_id, connection_id)
        return conn if conn is not None and conn.state is not ConnectionState.DISCONNECTED else None

    @staticmethod
    def _shown(conn: DriveConnection, path: str) -> str:
        """A connection-relative path as the model reads it: `<mount>/<path>` (design §1, E-1)."""
        return canonical_path(conn.mount_name, path)

    def _shown_folder(self, conn: Optional[DriveConnection], path: Optional[str]) -> Optional[str]:
        return self._shown(conn, path) if conn is not None and path else path

    async def _place(self, user_id: str, folder: str, drives: str) -> Union[List[_Placed], str]:
        """The parts a call reads, one per selected mount (design section 2 P-C, E9, E46). A `drive:` folder ref names
        its own connection (DriveRefRefused when it resolves to none). Otherwise `drives` selects mounts
        (`resolve_drives`: empty = every mount searched by default). A folder whose first segment names a mount is
        read on that mount only, and against a `drives` value that does not name it is refused
        (FOLDER_DRIVE_MISMATCH); an unprefixed folder is read on the primary (the searched connection) when `drives`
        is empty, else on each named drive. Returns the refusal line instead of the parts when `drives` or the folder
        is refused."""
        table = await self._connections.mounts(user_id)
        if folder and drive_ref.is_drive_ref(folder):
            conn = await self._named_connection(user_id, [folder])
            mount = self._mount_of(table, conn)
            return [_Placed(mount=mount, folder=folder, not_searched=self._others(table, [mount]))]
        selection = resolve_drives(table, drives)
        if isinstance(selection, str):
            return selection
        named = bool((drives or "").strip())
        notices = [selection.notice] if selection.notice else []
        mounts: List[Mount] = list(selection.mounts)
        folders: Dict[str, Optional[str]] = {m.connection_id: None for m in mounts}
        if folder:
            default_conn = self._searched_in(table)
            default = table.by_connection(default_conn.connection_id) if default_conn is not None else None
            if named and mounts:
                target = resolve_path(table, folder, default=mounts[0])
                if target.named:
                    if target.mount.connection_id not in folders:
                        return FOLDER_DRIVE_MISMATCH.format(folder=folder, mount_a=target.mount.name,
                                                            mount_b=", ".join(m.name for m in mounts))
                    mounts = [target.mount]
                    folders = {target.mount.connection_id: target.path or None}
                else:
                    folders = {m.connection_id: target.path or None for m in mounts}
                if target.notice and target.notice not in notices:
                    notices.append(target.notice)
            elif default is not None:
                target = resolve_path(table, folder, default=default)
                mounts = [target.mount]
                folders = {target.mount.connection_id: target.path or None}
                if target.notice and target.notice not in notices:
                    notices.append(target.notice)
        if not mounts:
            return [_Placed(mount=None, folder=folder or None, notice="\n".join(notices))]
        others = self._others(table, mounts)
        return [_Placed(mount=m, folder=folders.get(m.connection_id), notice="\n".join(notices) if i == 0 else "",
                        not_searched=others) for i, m in enumerate(mounts)]

    @staticmethod
    def _mount_of(table: MountTable, conn: DriveConnection) -> Mount:
        return table.by_connection(conn.connection_id) or Mount(connection=conn, primary=False)

    @staticmethod
    def _searched_in(table: MountTable) -> Optional[DriveConnection]:
        """`_searched` over a mount table already read: the primary while it is ACTIVE, else the oldest live one."""
        primary = table.primary()
        if primary is not None and primary.connection.state is ConnectionState.ACTIVE:
            return primary.connection
        return table.mounts[0].connection if table.mounts else None

    @staticmethod
    def _others(table: MountTable, mounts: Sequence[Mount]) -> Tuple[str, ...]:
        """The current names of the live mounts other than `mounts`."""
        keep = {m.connection_id for m in mounts}
        return tuple(m.name for m in table.mounts if m.connection_id not in keep)

    async def _ref_connection(self, user_id: str, ref: str) -> Union[Tuple[DriveConnection, str], str]:
        """The connection and item id a `drive:<tag>:<item_id>` ref names, or the code-built line for a ref that
        resolves to no live connection (D13). A text with no drive ref gets the stale line too: a passages request
        only carries refs `drive_excerpt_request` admitted."""
        found = await self._connections.resolve_ref(user_id, ref)
        if found is None:
            return stale_ref_line(ref)
        if isinstance(found, DriveRefRefusal):
            return found.line
        return found.connection, found.item_id

    # ------------------------------------------------------------------------------------------
    # Search
    # ------------------------------------------------------------------------------------------

    async def search(self, user_id: str, request: DriveSearchRequest, *, drives: str = "",
                     caps: SearchCaps = SearchCaps.DEFAULT) -> DriveSearchResult:
        """One query per searched connection, merged (2b, E9): the drives `drives` names, else (empty) every drive
        searched by default; a folder whose first segment names a drive is read on that drive only, an unprefixed
        folder on the primary (or on each drive `drives` names). A `drive:` folder ref searches the folder's own
        connection, and one that resolves to none raises DriveRefRefused with its line (section 9, D13). The folder is
        matched as the connection knows it (mount prefix removed); the result keeps the request as the model wrote it,
        prints canonical paths, and names the live drives it did not read. A part that cannot be searched (indexing
        off, disconnected, no such folder) is named as not searched while the others answer. A refused `drives` value
        (unknown name, a folder on another drive) answers STATUS_DRIVE_REFUSED with its line. `caps`: the files shown
        per tier and the result's characters (DRIVE_MCP_CONNECTOR_RFC §14.2), the chat's by default."""
        started = self._monotonic()
        placed = await self._place(user_id, request.folder or "", drives)
        if isinstance(placed, str):
            return DriveSearchResult(status=STATUS_DRIVE_REFUSED, request=request, refusal=placed)
        all_stats = [_Stats(mode="filter" if request.filter_only else "query") for _ in placed]
        results = await asyncio.gather(*(self._search_part(user_id, p, request, st, caps)
                                         for p, st in zip(placed, all_stats)))
        if len(placed) == 1 and placed[0].mount is None:
            result = results[0]
        else:
            result = merge_results([(p.mount, r) for p, r in zip(placed, results) if p.mount is not None],
                                   not_searched=placed[0].not_searched)
        result = replace(result, request=request, notice=placed[0].notice)
        stats = all_stats[0]
        stats.returned = len(result.cards)
        if result.tiered is not None:
            stats.chars = len(render_results(result, caps=caps))
        ms = round((self._monotonic() - started) * 1000)
        tiers = " ".join(f"{t.value}={stats.tiers.get(t.value, 0)}" for t in _TIERS)
        logger.info(
            f"[DriveSearch] user={user_id[:8]} status={result.status} mode={stats.mode} scope={stats.scope} "
            f"drives={len(placed)} content={stats.content} concepts={stats.concepts} "
            f"ignored={stats.ignored} common={stats.common} absent={stats.absent} {tiers} related={stats.related} "
            f"card={stats.card} chunk={stats.chunk} hint={stats.hint} name={stats.name} "
            f"name_queries={stats.name_queries} about_queries={stats.about_queries} "
            f"word_queries={stats.word_queries} hint_queries={stats.hint_queries} "
            f"tested={stats.candidates_tested} pool_card={stats.pool_card} pool_chunk={stats.pool_chunk} "
            f"pool_hint={stats.pool_hint} band={stats.band} coverage={stats.coverage} chars={stats.chars} "
            f"visible={stats.visible} filtered={stats.filtered} collapsed={stats.collapsed} "
            f"returned={stats.returned} building={result.envelope.building} ms={ms}")
        for st in all_stats:
            for line in st.warnings:
                logger.warning(line)
        return result

    async def _search_part(self, user_id: str, part: _Placed, request: DriveSearchRequest,
                           stats: _Stats, caps: SearchCaps = SearchCaps.DEFAULT) -> DriveSearchResult:
        """One connection's search: its own gate (E9), its folder, its folder path printed canonical."""
        conn = part.conn
        found = await self._search(user_id, conn, replace(request, folder=part.folder), stats, caps=caps)
        return replace(found, folder_path=self._shown_folder(conn, found.folder_path))

    async def search_states(self, user_id: str) -> Dict[str, SearchLine]:
        """The `search` line of every live connection, by connection id (the preflight's `drives` lines, design §4):
        one sync-state read each, in parallel. A connection whose read fails is left out (the caller's optimistic
        rule); the line is `search_state`'s, for that connection."""
        live = (await self._connections.mounts(user_id)).mounts

        async def one(mount: Mount) -> Optional[Tuple[str, SearchLine]]:
            conn = mount.connection
            try:
                state = await self._repo.get_sync_state(conn.scope)
            except Exception as exc:
                logger.warning(f"[DriveSearch] search state of a connection failed: {exc_brief(exc)}")
                return None
            return conn.connection_id, search_line(conn.indexing_enabled, state, conn, self._clock())

        return dict(r for r in await asyncio.gather(*(one(m) for m in live)) if r is not None)

    async def search_state(self, user_id: str) -> SearchLine:
        """The drive specialist's `search` line (DRIVE_SPECIALIST_RFC §5.3): the same connection (its switch and status)
        and sync state a search reads first, read now; no stream runs."""
        conn = await self._searched(user_id)
        state = await self._repo.get_sync_state(conn.scope) if conn is not None else None
        return search_line(bool(conn is not None and conn.indexing_enabled), state, conn, self._clock())

    async def _search(self, user_id: str, conn: Optional[DriveConnection], request: DriveSearchRequest,
                      stats: _Stats, not_searched: Tuple[str, ...] = (), *,
                      caps: SearchCaps = SearchCaps.DEFAULT) -> DriveSearchResult:
        # §10.1 step 0: the connection (its switch and status) and its sync state, read now.
        state = await self._repo.get_sync_state(conn.scope) if conn is not None else None
        enabled = bool(conn is not None and conn.indexing_enabled)
        gate = search_gate(enabled, state, conn, self._clock())
        if conn is None or gate.status != STATUS_OK:
            return DriveSearchResult(status=gate.status, envelope=DriveSearchEnvelope(enabled=enabled),
                                     request=request, other_drive=gate.other_drive)
        if gate.rebuilding or state is None or not state.root_item_id:
            # Nothing stored yet, or a purge is deleting what was: say so instead of answering from it.
            envelope = DriveSearchEnvelope(building=True, reconnect_needed=gate.reconnect_needed,
                                           not_searched_drives=not_searched)
            return DriveSearchResult(status=STATUS_OK, envelope=envelope, request=request,
                                     matched_total=0 if request.filter_only else None)
        if MIGRATION_GATE_KEY not in state.applied_versions:
            # D30: built by v1 and not rebuilt yet. Its records are keyed by another keyer, so no stream runs (no
            # query embedding, no reads) and nothing is stated absent or counted: every word would read "No file
            # holds" and a listing would serve v1 records (XC-1). The tick does no work on it either.
            stats.mode = "awaiting_rebuild"
            envelope = DriveSearchEnvelope(building=True, reconnect_needed=gate.reconnect_needed,
                                           index_as_of=state.observed_as_of, not_searched_drives=not_searched)
            return DriveSearchResult(status=STATUS_OK, envelope=envelope, request=request, awaiting_rebuild=True,
                                     matched_total=0 if request.filter_only else None)
        use_cards = state.cards_in_space(self._space)
        envelope, result = await asyncio.gather(self._envelope(conn, state, gate.reconnect_needed, use_cards),
                                                self._body(conn, request, state, use_cards, stats, caps))
        envelope = replace(envelope, not_searched_drives=not_searched)
        result = replace(result, envelope=envelope, ref_tag=conn.ref_tag)
        if result.tiered is not None:
            coverage = replace(result.tiered.coverage, building=envelope.building, reading=envelope.reading,
                               refreshing=envelope.refreshing, not_read_yet=envelope.not_read_yet,
                               not_searched_drives=not_searched,
                               names_only=result.tiered.coverage.names_only or not envelope.content_search)
            stats.coverage = "complete" if replace(coverage, inaccessible=0) == CoverageFacts() else "incomplete"
            result = replace(result, tiered=replace(result.tiered, coverage=coverage))
        return result

    async def _body(self, conn: DriveConnection, request: DriveSearchRequest, state: DriveSyncState, use_cards: bool,
                    stats: _Stats, caps: SearchCaps = SearchCaps.DEFAULT) -> DriveSearchResult:
        kinds = kinds_for(request.kind)
        ancestry = await self._ancestry(conn, state.root_item_id, stats)
        folder: Optional[_Folder] = None
        if request.folder:
            found = await self._resolve_folder(conn, request.folder, ancestry)
            if isinstance(found, DriveSearchResult):
                return replace(found, request=request)
            folder = found
            if hides_descendants(folder.record):   # nothing below it is carded: an empty walk is not "no match"
                return DriveSearchResult(status=STATUS_OK, request=request, folder_path=folder.path,
                                         folder_not_indexed=True)
        subtree: Optional[List[DriveIndexRecord]] = None
        if folder is not None:
            walked, complete = await self._walk(conn, folder.record)
            if complete:
                stats.scope = "folder-memory"
                ancestry.seed(walked)
                subtree = walked
            else:
                stats.scope = "folder-wide"
        if request.filter_only and request.name_words and not _filters(request):
            return await self._query(conn, request, state, kinds, folder, subtree, ancestry, use_cards, stats,
                                     names_only=True, caps=caps)
        if request.filter_only:
            if subtree is not None:
                return await self._filter_in_memory(request, kinds, folder, subtree, ancestry, stats, conn)
            return await self._filter_only(conn, request, kinds, folder, ancestry, stats)
        return await self._query(conn, request, state, kinds, folder, subtree, ancestry, use_cards, stats, caps=caps)

    # ------------------------------------------------------------------------------------------
    # Query (Search v2, §25.5)
    # ------------------------------------------------------------------------------------------

    async def _query(self, conn: DriveConnection, request: DriveSearchRequest, state: DriveSyncState, kinds: FrozenSet[str],
                     folder: Optional[_Folder], subtree: Optional[List[DriveIndexRecord]], ancestry: _Ancestry,
                     use_cards: bool, stats: _Stats, names_only: bool = False, *,
                     caps: SearchCaps = SearchCaps.DEFAULT) -> DriveSearchResult:
        """One query (§25.5). `names_only`: the request held only generic words ("todo", "files"), searched as name
        words by the name stream alone (P6 review m6), never by content and never with a D29 line."""
        if names_only:
            q = QueryConcepts(name_word_concepts(request.query), (), ())
        else:
            q = query_concepts(request.query)
        concepts = list(q.concepts)
        stats.concepts, stats.ignored = len(concepts), len(q.ignored)
        with_content = content_admitted() and not names_only
        members: List[Optional[str]] = list(sorted(kinds)) or [None]   # a family: one kNN per member kind
        pool = _Pool(hits=[ConceptHits() for _ in concepts])
        post = _PostFilters(single_kind=members[0] if len(members) == 1 else None, family=len(members) > 1,
                            dates=request.date_from is not None or request.date_to is not None,
                            folder=folder is not None and subtree is None)
        if subtree is not None:
            carded = sum(1 for r in subtree if r.has_card) or 1
            await self._memory_pool(conn, request.query, concepts, subtree, pool, ancestry, with_content,
                                    use_cards, members, stats)
        else:
            carded = max(int(state.counters.get("carded", 0)), 1)
            await self._wide_pool(conn, request, concepts, members, post, pool, with_content, use_cards, stats)
        await self._records(conn, pool)
        self._fence(pool)
        validity = self._validity_keys(concepts, pool)
        scope = await self._scope(pool, request, kinds, folder, ancestry, validity)
        stats.band = size_band(carded)

        df, full = document_frequency(pool.hits)
        in_scope = [h.files() & scope.passing for h in pool.hits]
        unchecked = [c.word for c, h, s in zip(concepts, pool.hits, in_scope)
                     if not s and h.unchecked and scope.filtered]
        if names_only:
            absent: List[str] = []
            absent_in_scope: List[str] = []
        else:
            absent = [c.word for c, n in zip(concepts, df) if n == 0 and subtree is None]
            # a scope's absence is stated only when it was read, never from a truncated page (P6 review M1)
            absent_in_scope = [c.word for c, n, s in zip(concepts, df, in_scope)
                               if c.word not in absent and c.word not in unchecked and not s
                               and (scope.filtered or subtree is not None)]
        blocked = set(absent) | set(absent_in_scope)
        stats.absent = len(blocked)
        others = [c for c in concepts if c.word not in blocked]
        df_of = {c.word: n for c, n in zip(concepts, document_frequency_common(pool.hits))}   # Δ90: no `sl:` hits
        allowance = allowances(others, df_of, carded)
        stats.common = len(allowance.common)
        tested = [i for i, c in enumerate(concepts) if c.word not in blocked]
        matches = await self._matches(conn, pool, [concepts[i] for i in tested], [pool.hits[i] for i in tested],
                                      [in_scope[i] for i in tested], [df[i] for i in tested],
                                      [full[i] for i in tested], allowance, stats)
        page_full = any(full[i] for i in tested)
        without: Optional[int] = None
        if blocked:
            without = len(matches) if others else None
            matches = {}

        meaning = self._meaning(pool, scope, stats)
        today = self._clock().date()
        tiered_ids, blocks, expired = self._tiers(matches, pool, scope, meaning, page_full, today,
                                                  count_expired=request.date_from is None, mount=conn.mount_name,
                                                  caps=caps)
        name_keys = tuple(dict.fromkeys(k for c in concepts for k in (*sorted(name_query_keys(c)),
                                                                         *concept_trigrams(c))))
        related, related_small = self._related(name_keys, pool, scope, meaning, kinds, carded, tiered_ids,
                                               set(matches))
        shown_ids = [i for tier in _TIERS for i in tiered_ids.get(tier, [])[:caps.shown(tier)]]
        await self._load_full(conn, pool, shown_ids + [i for i, _ in related])
        cards, also_at = self._collapse(tiered_ids, pool, scope, caps)
        built = await self._build_cards(conn, cards, matches, pool, scope, also_at)
        built += tuple(self._related_card(pool, scope, item, similar, conn) for item, similar in related)
        stats.tiers = {t.value: b.total for t, b in blocks.items()}
        stats.related = len(related)

        conjunction: Tuple[Tuple[str, int], ...] = ()
        if not names_only and not blocked and not unchecked and not matches and len(concepts) >= 2:
            conjunction = tuple((c.word, len(s)) for c, s in zip(concepts, in_scope))
        keys_v = state.applied_versions.get("keys")   # not the gate key (Δ65: that is `accuracy`)
        not_described, not_describable, no_passages = self._job_counts(state)
        long_docs = sum(1 for i, r in pool.fulls.items()
                        if i in scope.passing and r.chunk_count > PASSAGE_MAX_CHUNKS_PER_FILE)
        coverage = CoverageFacts(
            rekeying=keys_v is not None and int(keys_v) != KEYS_VERSION, full_page=page_full,
            keys_cut=sum(1 for c in built if c.keys_cut), cut=q.cut, not_described=not_described,
            not_describable=not_describable, no_passages=no_passages + long_docs, unchecked=tuple(unchecked),
            names_only=names_only, inaccessible=0 if built else await self._closed_in_scope(conn, state, folder, subtree, ancestry))   # Δ93
        position = request.query.casefold()
        ordered = sorted(concepts, key=lambda c: (position.find(c.word) % (len(position) + 1), concepts.index(c)))
        tiered = TieredResult(
            concepts=tuple(c.word for c in ordered), ignored=q.ignored,
            common=tuple(c.word for c in concepts if c.word in allowance.common),
            coverage=coverage, blocks=tuple(blocks[t] for t in _TIERS if t in blocks),
            related_small=related_small, absent=tuple(absent), absent_in_scope=tuple(absent_in_scope),
            without=without, without_at_least=bool(blocked) and page_full, conjunction=conjunction,
            expired=expired)
        return DriveSearchResult(status=STATUS_OK, cards=built, request=request,
                                 folder_path=folder.path if folder else None, tiered=tiered)

    # -- streams --------------------------------------------------------------------------------

    async def _wide_pool(self, conn: DriveConnection, request: DriveSearchRequest, concepts: Sequence[Concept],
                         members: Sequence[Optional[str]], post: _PostFilters, pool: _Pool, with_content: bool,
                         use_cards: bool, stats: _Stats) -> None:
        """The user-wide streams (§25.5.2), all in parallel: about, word and hint pages per concept, the name stream
        per concept, and the kNN pages. Kind, date and folder filters are post-filters, so `df` is user-wide; past a
        full page the about stream reads its filtered composite and the name stream its kind prefilter (P6 review
        M1). A concept with a full page no scoped read covered is `unchecked`: the scope's absence is never claimed
        from it."""
        about = [self._about_hits(conn, c, request, post.single_kind, stats) for c in concepts] \
            if with_content else []
        words = [self._word_hits(conn, c, stats) for c in concepts] if with_content else []
        hints = [self._hint_hits(conn, c, stats) for c in concepts] if with_content else []
        results = await asyncio.gather(
            asyncio.gather(*about), asyncio.gather(*words), asyncio.gather(*hints),
            self._name_hits(conn, concepts, post.single_kind, stats),
            self._knn(conn, request.query, members, use_cards, content_admitted(), pool, stats))
        about_pages, word_pages, hint_pages, (named, name_pages), _ = results
        stats.content = "wide" if with_content else "off"
        for i, (recs, full, scoped) in enumerate(about_pages):
            for rec in recs:
                if pool.add(rec):
                    pool.hits[i].add_about(rec.item_id, set(rec.about_keys) & set(concepts[i].about_keys))
            pool.hits[i].full |= full
            pool.hits[i].unchecked |= full and not (scoped and not post.family and not post.folder)
        for i, (chunks, full) in enumerate(word_pages):
            for cid in chunks:
                pool.hits[i].words.setdefault(cid[0], set()).add(cid)
            pool.hits[i].full |= full
            pool.hits[i].unchecked |= full
        for i, (docs, full) in enumerate(hint_pages):
            for doc in docs:
                cid = (doc.item_id, doc.generation, doc.index)
                pool.hint_keys[cid] = frozenset(doc.hint_keys)
                pool.hint_checked.add(cid)
                pool.hits[i].hints.setdefault(doc.item_id, set()).add(cid)
            pool.hits[i].full |= full
            pool.hits[i].unchecked |= full
        self._add_names(named, concepts, pool, stats)
        for i, (full, scoped) in enumerate(name_pages):
            pool.hits[i].full |= full
            pool.hits[i].unchecked |= full and not (scoped and not post.dates and not post.family and not post.folder)

    async def _name_hits(self, conn: DriveConnection, concepts: Sequence[Concept], single_kind: Optional[str],
                         stats: _Stats) -> Tuple[List[DriveIndexRecord], List[Tuple[bool, bool]]]:
        """The name stream on name keys v2 (§25.5.2, RFC Δ17), per concept (P6 review M4): each concept's whole keys
        in fetches of at most 30 (`fetch_batches`), so a word's hits never depend on the other words; past a full
        page under a single kind, the kind-prefiltered page too. Then single-trigram queries (native and skeleton
        trigrams, round-robin over the words, at most NAME_KEY_QUERIES): they find similar names, never cover.
        Returns (records, per concept (a page was full, a full page was re-read under the kind and was not full))."""

        async def concept_pages(concept: Concept) -> Tuple[List[DriveIndexRecord], bool, bool]:
            whole = [*(k for k in concept.word_keys), *sorted(name_query_keys(concept) - set(concept.word_keys))]
            out: List[DriveIndexRecord] = []
            full = False
            scoped = True
            for keys in fetch_batches(whole):
                page = await self._repo.find_by_name_keys(conn.scope, keys, NAME_FETCH, None)
                stats.name_queries += 1
                out.extend(page)
                if len(page) >= NAME_FETCH:
                    full = True
                    if single_kind is None:
                        scoped = False
                        continue
                    narrow = await self._repo.find_by_name_keys(conn.scope, keys, NAME_FETCH, single_kind)
                    stats.name_queries += 1
                    out.extend(narrow)
                    scoped = scoped and len(narrow) < NAME_FETCH
            return out, full, scoped

        grams: List[str] = []
        lists = [list(concept_trigrams(c)) for c in concepts if not c.is_number]
        for i in range(max((len(g) for g in lists), default=0)):
            for gram_list in lists:
                if i < len(gram_list) and gram_list[i] not in grams and len(grams) < NAME_KEY_QUERIES:
                    grams.append(gram_list[i])
        pages, gram_pages = await asyncio.gather(
            asyncio.gather(*(concept_pages(c) for c in concepts)),
            asyncio.gather(*(self._repo.find_by_name_keys(conn.scope, [g], NAME_FETCH, None) for g in grams)))
        stats.name_queries += len(grams)
        merged: Dict[str, DriveIndexRecord] = {}
        for recs in [p[0] for p in pages] + list(gram_pages):
            for rec in recs:
                merged.setdefault(rec.item_id, rec)
        return list(merged.values()), [(full, scoped) for _, full, scoped in pages]

    def _add_names(self, named: Sequence[DriveIndexRecord], concepts: Sequence[Concept], pool: _Pool,
                   stats: _Stats) -> None:
        stats.name = len(named)
        for rec in named:
            if not pool.add(rec):
                continue
            pool.names[rec.item_id] = rec
            tokens = set(rec.name_tokens)
            for i, concept in enumerate(concepts):
                if tokens & name_query_keys(concept):
                    pool.hits[i].names.add(rec.item_id)

    async def _about_hits(self, conn: DriveConnection, concept: Concept, request: DriveSearchRequest,
                          single_kind: Optional[str], stats: _Stats) -> Tuple[List[Rec], bool, bool]:
        """One concept's about pages (§25.5.2), one per key batch of at most 30: newest first, ABOUT_FETCH a page,
        read on through the cursor up to GROUP_READ_MAX when full. Past a full page under a single-kind or date
        filter, the filtered composite is read too, so a filtered search still sees its files. A concept covered by
        validity words also reads the soonest-expiring records (`find_expiring`, §25.5.4) from `drive_date_from`
        (else today): for what expires the dates bound the expiry date (P6 review M2). Returns (records, a page was
        full, every full page was re-read in scope and the re-read was not full)."""
        filtered = single_kind is not None or request.date_from is not None or request.date_to is not None

        async def batch(keys: Tuple[str, ...]) -> Tuple[List[Rec], bool, bool]:
            out: List[Rec] = []
            after: Optional[str] = None
            while True:
                page = await self._repo.find_by_about_keys(conn.scope, keys, ABOUT_FETCH, after=after)
                stats.about_queries += 1
                out.extend(page)
                if len(page) < ABOUT_FETCH:
                    return out, False, True
                if len(out) >= GROUP_READ_MAX:
                    break
                after = page[-1].item_id
            if not filtered:
                return out, True, False
            narrow = await self._repo.find_by_about_keys(
                conn.scope, keys, ABOUT_FETCH, kind=single_kind, date_from=request.date_from, date_to=request.date_to)
            stats.about_queries += 1
            return out + narrow, True, len(narrow) < ABOUT_FETCH

        pages = await asyncio.gather(*(batch(b) for b in fetch_batches(concept.about_keys)))
        recs = [r for page, _, _ in pages for r in page]
        full = any(f for _, f, _ in pages)
        scoped = all(s for _, _, s in pages)
        validity = [k for k in concept.about_keys if k.startswith(_VALIDITY)]
        if validity and any(set(r.about_keys) & set(validity) for r in recs):
            start = request.date_from.date() if request.date_from is not None else self._clock().date()
            expiring = await asyncio.gather(*(self._repo.find_expiring(conn.scope, b, start, ABOUT_FETCH)
                                              for b in fetch_batches(validity)))
            stats.about_queries += len(expiring)
            recs += [r for page in expiring for r in page]
        return recs, full, scoped

    async def _word_hits(self, conn: DriveConnection, concept: Concept, stats: _Stats) -> Tuple[List[ChunkId], bool]:
        """One concept's word pages (§25.5.2): WORD_FETCH chunks ordered by item, continued past the last item while
        the page is full and it names fewer than WORD_FILES_MAX files. Chunk ids only."""

        async def batch(keys: Tuple[str, ...]) -> Tuple[List[ChunkId], bool]:
            out: List[ChunkId] = []
            files: Set[str] = set()
            after: Optional[str] = None
            while True:
                page = await self._repo.find_chunks_by_word_keys(conn.scope, keys, WORD_FETCH, after_item_id=after)
                stats.word_queries += 1
                out.extend((c.item_id, c.generation, c.index) for c in page)
                files.update(c.item_id for c in page)
                if len(page) < WORD_FETCH:
                    return out, False
                if len(files) >= WORD_FILES_MAX:
                    return out, True
                after = page[-1].item_id

        pages = await asyncio.gather(*(batch(b) for b in fetch_batches(concept.word_keys)))
        return [cid for page, _ in pages for cid in page], any(f for _, f in pages)

    async def _hint_hits(self, conn: DriveConnection, concept: Concept, stats: _Stats) -> Tuple[List[Any], bool]:
        """One concept's hint pages (§25.5.2): HINT_FETCH hint documents ordered by item; a number has none."""
        batches = fetch_batches(concept.hint_keys)
        pages = await asyncio.gather(*(self._repo.find_hints_by_keys(conn.scope, b, HINT_FETCH) for b in batches))
        stats.hint_queries += len(batches)
        return [d for page in pages for d in page], any(len(page) >= HINT_FETCH for page in pages)

    async def _knn(self, conn: DriveConnection, query: str, members: Sequence[Optional[str]], use_cards: bool,
                   with_content: bool, pool: _Pool, stats: _Stats) -> None:
        """The meaning streams (§25.5.2): one query embedding; card, chunk and hint kNN, one per member kind under a
        kind filter (so the floor is the filtered pool's). Off while the index's vectors are in another space."""
        if not use_cards:
            return
        vector = await self._embeddings.get_embedding(query, task_type="RETRIEVAL_QUERY")
        pool.vectors = True

        async def none() -> List[Any]:
            return []

        cards, chunks, hints = await asyncio.gather(
            asyncio.gather(*(self._repo.find_nearest_cards(conn.scope, vector, CARD_FETCH, k) for k in members)),
            asyncio.gather(*(self._repo.find_nearest_chunks(conn.scope, vector, CHUNK_FETCH, k) for k in members))
            if with_content else none(),
            asyncio.gather(*(self._repo.find_nearest_hints(conn.scope, vector, HINT_FETCH, k) for k in members))
            if with_content else none())
        for page in cards:
            for rec, distance in page:
                pool.add(rec)
                pool.card_knn.append((rec.item_id, distance))
        for page in chunks:
            pool.chunk_knn += [((c.item_id, c.generation, c.index), d) for c, d in page]
        for page in hints:
            pool.hint_knn += [((h.item_id, h.generation, h.index), d) for h, d in page]
        stats.card, stats.chunk, stats.hint = len(pool.card_knn), len(pool.chunk_knn), len(pool.hint_knn)

    async def _memory_pool(self, conn: DriveConnection, query: str, concepts: Sequence[Concept],
                           subtree: Sequence[DriveIndexRecord], pool: _Pool, ancestry: _Ancestry, with_content: bool,
                           use_cards: bool, members: Sequence[Optional[str]], stats: _Stats) -> None:
        """A folder whose subtree fits FOLDER_INMEM_CARDS (§25.5.5): its records' about and name keys in memory, and
        its chunks' word keys, hint documents and vectors while they fit FOLDER_INMEM_CHUNKS; past that the user-wide
        word and hint key streams run under the folder post-filter, and the chunk and hint kNN over the folder's
        readable files only (RFC Δ246)."""
        for rec in subtree:
            pool.add(rec)
        name_keys = [k for c in concepts for k in (*name_query_keys(c), *concept_trigrams(c))]
        named = [r for r in subtree if name_match_v2(r.name_tokens, name_keys) is not None]
        self._add_names(named, concepts, pool, stats)
        if with_content:
            for rec in subtree:
                held = set(rec.about_keys)
                for i, concept in enumerate(concepts):
                    if held & set(concept.about_keys):
                        pool.hits[i].add_about(rec.item_id, held & set(concept.about_keys))
        vector: Optional[List[float]] = None
        if use_cards:
            vector = await self._embeddings.get_embedding(query, task_type="RETRIEVAL_QUERY")
            pool.vectors = True
            carded = [r.item_id for r in subtree if r.has_card and (members == [None] or r.kind in members)]
            vectors = await self._repo.card_vectors(conn.scope, carded)
            pool.card_knn = [(i, cosine_distance(vector, v)) for i, v in vectors.items()]
            stats.card = len(pool.card_knn)
        if not with_content:
            return
        readable = [r for r in subtree if r.indexed_generation is not None and r.chunk_count > 0
                    and ancestry.chain(r) is not None]
        if sum(r.chunk_count for r in readable) > FOLDER_INMEM_CHUNKS:
            stats.content = "folder-knn"
            words, hints = await asyncio.gather(asyncio.gather(*(self._word_hits(conn, c, stats) for c in concepts)),
                                                asyncio.gather(*(self._hint_hits(conn, c, stats) for c in concepts)))
            for i, (chunks, full) in enumerate(words):
                for cid in chunks:
                    pool.hits[i].words.setdefault(cid[0], set()).add(cid)
                pool.hits[i].full |= full
                pool.hits[i].unchecked |= full   # a full user-wide page may not have reached the folder
            for i, (docs, full) in enumerate(hints):
                for doc in docs:
                    cid = (doc.item_id, doc.generation, doc.index)
                    pool.hint_keys[cid] = frozenset(doc.hint_keys)
                    pool.hint_checked.add(cid)
                    pool.hits[i].hints.setdefault(doc.item_id, set()).add(cid)
                pool.hits[i].full |= full
                pool.hits[i].unchecked |= full
            if vector is not None:
                await self._scoped_knn_vectors(conn, vector, members, readable, pool, stats)
            return
        stats.content = "memory"
        for start in range(0, len(readable), _WALK_PARALLEL):
            batch = readable[start:start + _WALK_PARALLEL]
            rows, hint_rows = await asyncio.gather(
                asyncio.gather(*(self._repo.get_chunks_with_vectors(
                    conn.scope, r.item_id, int(r.indexed_generation or 0), range(r.chunk_count), text=False, terms=True,
                    vectors=vector is not None) for r in batch)),
                asyncio.gather(*(self._repo.get_hints_with_vectors(conn.scope, r.item_id, int(r.indexed_generation or 0))
                                 for r in batch)))
            for row in rows:
                for chunk, chunk_vector in row:
                    cid = (chunk.item_id, chunk.generation, chunk.index)
                    pool.chunk_keys[cid] = frozenset(chunk.word_keys)
                    if vector is not None and chunk_vector:
                        pool.chunk_knn.append((cid, cosine_distance(vector, chunk_vector)))
                    for i, concept in enumerate(concepts):
                        if pool.chunk_keys[cid] & set(concept.word_keys):
                            pool.hits[i].words.setdefault(chunk.item_id, set()).add(cid)
            for docs in hint_rows:
                for doc, hint_vector in docs:
                    cid = (doc.item_id, doc.generation, doc.index)
                    pool.hint_keys[cid] = frozenset(doc.hint_keys)
                    pool.hint_checked.add(cid)
                    pool.items[cid] = tuple(doc.items)
                    if vector is not None and hint_vector:
                        pool.hint_knn.append((cid, cosine_distance(vector, hint_vector)))
                    for i, concept in enumerate(concepts):
                        if pool.hint_keys[cid] & set(concept.hint_keys):
                            pool.hits[i].hints.setdefault(doc.item_id, set()).add(cid)
                pool.items_read.update((d.item_id, d.generation) for d, _ in docs)
        stats.chunk, stats.hint = len(pool.chunk_knn), len(pool.hint_knn)

    async def _scoped_knn_vectors(self, conn: DriveConnection, vector: List[float], members: Sequence[Optional[str]],
                                  readable: Sequence[DriveIndexRecord], pool: _Pool, stats: _Stats) -> None:
        """The meaning streams of a folder past FOLDER_INMEM_CHUNKS whose walk is complete (RFC Δ246): chunk and hint
        kNN over the folder's readable files only, one per member kind as the user-wide streams run (the kind picks
        the files from the walked records; the query has no kind filter), each the files' top CHUNK_FETCH /
        HINT_FETCH. A user-wide top-K kept to the folder lost the folder's chunks whenever closer ones lay outside."""
        gate = asyncio.Semaphore(_WALK_PARALLEL)
        groups = [[r.item_id for r in readable if k is None or r.kind == k] for k in members]
        chunks, hints = await asyncio.gather(
            asyncio.gather(*(self._nearest_in(self._repo.find_nearest_chunks_in, conn.scope, vector, CHUNK_FETCH, ids,
                                              gate) for ids in groups)),
            asyncio.gather(*(self._nearest_in(self._repo.find_nearest_hints_in, conn.scope, vector, HINT_FETCH, ids,
                                              gate) for ids in groups)))
        pool.chunk_knn = [((c.item_id, c.generation, c.index), d) for page in chunks for c, d in page]
        pool.hint_knn = [((h.item_id, h.generation, h.index), d) for page in hints for h, d in page]
        stats.chunk, stats.hint = len(pool.chunk_knn), len(pool.hint_knn)

    @staticmethod
    async def _nearest_in(find: Callable[[ConnectionScope, List[float], int, Sequence[str]],
                                         Awaitable[List[Tuple[Any, float]]]],
                          scope: ConnectionScope, vector: List[float], limit: int, item_ids: Sequence[str],
                          gate: asyncio.Semaphore) -> List[Tuple[Any, float]]:
        """kNN over a known set of files (RFC Δ246): one query per KNN_ITEM_IDS_MAX ids (Firestore's `in` limit), at
        most _WALK_PARALLEL in flight under `gate`. Each batch's top `limit` holds every one of the set's top `limit`
        that lies in it, so the union, sorted by distance and cut at `limit`, is the set's top `limit` exactly."""
        ids = list(dict.fromkeys(item_ids))

        async def batch(part: Sequence[str]) -> List[Tuple[Any, float]]:
            async with gate:
                return await find(scope, vector, limit, part)

        pages = await asyncio.gather(*(batch(ids[i:i + KNN_ITEM_IDS_MAX])
                                       for i in range(0, len(ids), KNN_ITEM_IDS_MAX)))
        merged = sorted((hit for page in pages for hit in page), key=lambda hit: hit[1])
        return merged[:limit]

    # -- records, fence, visibility -------------------------------------------------------------

    async def _records(self, conn: DriveConnection, pool: _Pool) -> None:
        """Whole records for the files named only by chunks or hint documents, and for every kNN file (the meaning
        score reads its chunk count and length)."""
        named = {i for h in pool.hits for i in (*h.words, *h.hints)} - set(pool.leans)
        meaning = {cid[0] for cid, _ in pool.chunk_knn + pool.hint_knn} - set(pool.fulls)
        await self._load_full(conn, pool, sorted(named | meaning))

    async def _load_full(self, conn: DriveConnection, pool: _Pool, item_ids: Iterable[str]) -> None:
        wanted = sorted({i for i in item_ids if i not in pool.fulls})
        if wanted:
            for rec in (await self._repo.get_records(conn.scope, wanted)).values():
                pool.add(rec)

    def _fence(self, pool: _Pool) -> None:
        """§7.4 on every stream's chunks and hint documents: only the readable generation counts."""
        for hits in pool.hits:
            for by_file in (hits.words, hits.hints):
                for item in list(by_file):
                    kept = {cid for cid in by_file[item] if _fenced(pool.leans.get(item), cid[1])}
                    if kept:
                        by_file[item] = kept
                    else:
                        del by_file[item]
        pool.chunk_knn = [(cid, d) for cid, d in pool.chunk_knn if _fenced(pool.leans.get(cid[0]), cid[1])]
        pool.hint_knn = [(cid, d) for cid, d in pool.hint_knn if _fenced(pool.leans.get(cid[0]), cid[1])]

    @staticmethod
    def _validity_keys(concepts: Sequence[Concept], pool: _Pool) -> FrozenSet[str]:
        """The validity keys (`lv:`) of the concepts some about hit holds them for: a query for what expires."""
        held = {k for i in set().union(*(h.about for h in pool.hits)) if i in pool.leans
                for k in pool.leans[i].about_keys if k.startswith(_VALIDITY)} if pool.hits else set()
        return frozenset(k for c in concepts for k in c.about_keys if k in held)

    async def _scope(self, pool: _Pool, request: DriveSearchRequest, kinds: FrozenSet[str],
                     folder: Optional[_Folder], ancestry: _Ancestry, validity: FrozenSet[str]) -> _Scope:
        """Read-time visibility (§5.2, §17.1 d) of every record named, then the kind, date and folder filters. A
        record holding a validity key of the query is dated by its `valid_until` (P6 review M2)."""
        scope = _Scope(filtered=bool(kinds or request.date_from or request.date_to or folder))
        await ancestry.load(pool.leans.values())
        for item, rec in pool.leans.items():
            chain = ancestry.chain(rec)
            if chain is None:
                continue
            path, ancestors = chain
            scope.paths[item] = path
            if kinds and rec.kind not in kinds:
                continue
            dated = (_ValidUntil(rec.valid_until) if validity and set(rec.about_keys) & validity else rec)
            if not in_date_range(dated, request):
                continue
            if folder is not None and folder.record.item_id not in ancestors:
                continue
            scope.passing.add(item)
        return scope

    # -- coverage and tiers ---------------------------------------------------------------------

    async def _matches(self, conn: DriveConnection, pool: _Pool, concepts: Sequence[Concept], hits: Sequence[ConceptHits],
                       in_scope: Sequence[Set[str]], df: Sequence[int], full: Sequence[bool], allowance: Allowance,
                       stats: _Stats) -> Dict[str, FileMatch]:
        """Test each candidate's coverage (§25.5.2, §25.5.4): its about and name keys and the keys of the chunks and
        hint documents the streams named for it, read by id; chunk texts and hint items only where two or more words
        are covered in one chunk (the minimum window)."""
        if not concepts:
            return {}
        candidates = sorted(candidate_ids(concepts, in_scope, df, allowance, full))
        stats.candidates_tested += len(candidates)
        chunk_ids = {item: set().union(*(h.words.get(item, set()) | h.hints.get(item, set()) for h in hits))
                     for item in candidates}
        await self._read_keys(conn, pool, [cid for ids in chunk_ids.values() for cid in ids])
        files = {item: FileKeys(
            item_id=item, about_keys=frozenset(pool.leans[item].about_keys),
            name_keys=frozenset(pool.leans[item].name_tokens),
            chunk_keys={cid: pool.chunk_keys[cid] for cid in chunk_ids[item] if cid in pool.chunk_keys},
            hint_keys={cid: pool.hint_keys[cid] for cid in chunk_ids[item] if cid in pool.hint_keys})
            for item in candidates}
        needed = {item: chunks_needing_text(f, concepts) for item, f in files.items()}
        await self._read_texts(conn, pool, [cid for ids in needed.values() for cid in ids])
        await self._read_items(conn, pool, [cid for item, ids in needed.items() for cid in ids
                                               if cid in files[item].hint_keys])
        out: Dict[str, FileMatch] = {}
        for item, f in files.items():
            match = classify(f, concepts, allowance, pool.texts, pool.items)
            if match is not None:
                out[item] = match
        return out

    async def _read_keys(self, conn: DriveConnection, pool: _Pool, ids: Iterable[ChunkId]) -> None:
        wanted = sorted(set(ids))
        chunk_ids = [cid for cid in wanted if cid not in pool.chunk_keys]
        hint_ids = [cid for cid in wanted if cid not in pool.hint_checked]
        chunks, hints = await asyncio.gather(
            self._repo.get_chunk_keys(conn.scope, chunk_ids) if chunk_ids else _empty(),
            self._repo.get_hint_keys(conn.scope, hint_ids) if hint_ids else _empty())
        pool.chunk_keys.update({cid: frozenset(keys) for cid, keys in chunks.items()})
        pool.hint_keys.update({cid: frozenset(keys) for cid, keys in hints.items()})
        pool.hint_checked.update(hint_ids)

    async def _read_texts(self, conn: DriveConnection, pool: _Pool, ids: Iterable[ChunkId]) -> None:
        """Chunk texts by id, one read per file generation."""
        by_file: Dict[Tuple[str, int], Set[int]] = {}
        for item, gen, index in ids:
            if (item, gen, index) not in pool.texts:
                by_file.setdefault((item, gen), set()).add(index)
        groups = sorted(by_file.items())
        for start in range(0, len(groups), _READ_PARALLEL):
            part = groups[start:start + _READ_PARALLEL]
            rows = await asyncio.gather(*(self._repo.get_chunks(conn.scope, item, gen, sorted(indexes))
                                          for (item, gen), indexes in part))
            for row in rows:
                for chunk in row:
                    pool.texts[(chunk.item_id, chunk.generation, chunk.index)] = chunk.text

    async def _read_items(self, conn: DriveConnection, pool: _Pool, ids: Iterable[ChunkId]) -> None:
        """Hint items (evidence spans) by file generation."""
        wanted = sorted({(item, gen) for item, gen, _ in ids} - pool.items_read)
        for start in range(0, len(wanted), _READ_PARALLEL):
            part = wanted[start:start + _READ_PARALLEL]
            rows = await asyncio.gather(*(self._repo.get_hints(conn.scope, item, gen) for item, gen in part))
            for docs in rows:
                for doc in docs:
                    pool.items[(doc.item_id, doc.generation, doc.index)] = tuple(doc.items)
            pool.items_read.update(part)

    def _meaning(self, pool: _Pool, scope: _Scope, stats: _Stats) -> Dict[str, float]:
        """`meaning(file)` (§25.5.3): per source, each visible file's best similarity over its kNN page, the robust z
        over the best MEANING_POOL files (a pool under MEANING_POOL_MIN abstains), the long-document correction on
        chunks and hints; EPUBs give no chunk score and notes under PROFILE_MIN_CHARS no chunk or hint score."""
        excluded = frozenset(i for i, r in pool.fulls.items()
                             if r.kind == "epub" or 0 < r.text_chars < PROFILE_MIN_CHARS)

        def best(page: Sequence[Tuple[Any, float]], by_item: bool, skip: FrozenSet[str]) -> Dict[str, float]:
            out: Dict[str, float] = {}
            for key, distance in page:
                item = key if by_item else key[0]
                if item in scope.paths and item not in skip:
                    out[item] = max(out.get(item, -1.0), _similarity(distance))
            return out

        sources = [best(pool.card_knn, True, frozenset()), best(pool.chunk_knn, False, excluded),
                   best(pool.hint_knn, False, excluded)]
        scored = [source_scores(s) for s in sources]
        stats.pool_card, stats.pool_chunk, stats.pool_hint = (
            "abstain" if z is None else str(len(z)) for z in scored)
        counts = {i: r.chunk_count for i, r in pool.fulls.items()}
        return meaning_scores(scored[0] or {}, scored[1] or {}, scored[2] or {}, chunk_counts=counts,
                              no_chunk_score=excluded)

    def _tiers(self, matches: Mapping[str, FileMatch], pool: _Pool, scope: _Scope, meaning: Mapping[str, float],
               page_full: bool, today: date, *, count_expired: bool = True, mount: str = "",
               caps: SearchCaps = SearchCaps.DEFAULT
               ) -> Tuple[Dict[MatchTier, List[str]], Dict[MatchTier, TierBlock], int]:
        """Each match in its tier, ordered (validity matches soonest first, expired ones counted, §25.5.4), with its
        totals; the members past the shown count become group members."""
        by_tier: Dict[MatchTier, List[str]] = {}
        expired = 0
        start = datetime(today.year, today.month, today.day, tzinfo=timezone.utc)
        validity: Dict[str, datetime] = {}
        for item, match in matches.items():
            rec = pool.leans[item]
            if _expiry_match(match):
                if count_expired and rec.valid_until is not None and rec.valid_until < start:
                    expired += 1
                    continue
                if rec.valid_until is not None:
                    validity[item] = rec.valid_until
            by_tier.setdefault(match.tier, []).append(item)
        blocks: Dict[MatchTier, TierBlock] = {}
        for tier, items in by_tier.items():
            items.sort(key=lambda i: (0 if i in validity else 1, validity.get(i, _EPOCH).timestamp(),
                                      *tier_order_key(len(matches[i].missed), meaning.get(i),
                                                      pool.leans[i].effective_date, i)))
            rest = tuple(self._member(pool, scope, i, mount) for i in items[caps.shown(tier):])
            blocks[tier] = TierBlock(tier, len(items), at_least=page_full, rest=rest, nonce=self._nonce())
        return by_tier, blocks, expired

    @staticmethod
    def _member(pool: _Pool, scope: _Scope, item: str, mount: str) -> GroupMember:
        rec = pool.leans[item]
        path = canonical_path(mount, scope.paths.get(item, rec.name)) if mount else scope.paths.get(item, rec.name)
        when = rec.effective_date
        return GroupMember(folder=path.rsplit("/", 1)[0] if "/" in path else "/", kind=rec.kind,
                           month=when.strftime("%Y-%m") if when else "")

    def _related(self, qkeys: Sequence[str], pool: _Pool, scope: _Scope, meaning: Mapping[str, float],
                 kinds: FrozenSet[str], carded: int, tiered: Mapping[MatchTier, List[str]],
                 matched: Set[str]) -> Tuple[List[Tuple[str, bool]], bool]:
        """Related by meaning only (§25.5.3): similar names first (over the name_match_v2 floor, not covering the
        query), then files whose meaning clears the band's floor; at most RELATED_MAX, never a file of another tier.
        When every source abstained on a drive under the first band and nothing else matched, the best RELATED_SMALL
        by similarity (never under a kind filter; beside matches it would only be filler)."""
        taken = set(matched) | {i for items in tiered.values() for i in items}
        names = sorted(((name_match_v2(r.name_tokens, qkeys) or 0, i) for i, r in pool.names.items()
                        if i in scope.passing and i not in taken and name_match_v2(r.name_tokens, qkeys) is not None),
                       key=lambda p: (-p[0], p[1]))
        out: List[Tuple[str, bool]] = [(i, True) for _, i in names[:RELATED_MAX]]
        floor = related_floor(size_band(carded))
        for item, z in sorted(meaning.items(), key=lambda kv: (-kv[1], kv[0])):
            if len(out) >= RELATED_MAX:
                break
            if z >= floor and item in scope.passing and item not in taken and item not in dict(out):
                out.append((item, False))
        small = False
        if not meaning and pool.vectors and not out and not taken and not kinds and carded < 200:
            sims: Dict[str, float] = {}
            for key, distance in [(k, d) for k, d in pool.card_knn] + [(c[0], d) for c, d in pool.chunk_knn]:
                if key in scope.passing and key not in taken:
                    sims[key] = max(sims.get(key, -1.0), _similarity(distance))
            best = sorted(sims.items(), key=lambda kv: (-kv[1], kv[0]))[:RELATED_SMALL]
            out = [(i, False) for i, _ in best]
            small = bool(out)
        return out, small

    # -- cards ----------------------------------------------------------------------------------

    def _collapse(self, tiered: Mapping[MatchTier, List[str]], pool: _Pool, scope: _Scope,
                  caps: SearchCaps = SearchCaps.DEFAULT) -> Tuple[List[Tuple[MatchTier, str]], Dict[str, List[str]]]:
        """The shown files in tier order, identical copies (same content hash, not empty) collapsed into one shown
        copy's `also_at`: the first noted copy when any copy carries the owner's note (decided on the lean
        `owner_note_id`, DRIVE_FILE_NOTES_RFC §6.1, review I7), else the first shown one."""
        candidates = [(tier, item) for tier in _TIERS for item in tiered.get(tier, [])[:caps.shown(tier)]]

        def collapsible(item: str) -> Optional[str]:
            digest = content_key_of(pool.leans[item].content_identity)
            return digest if digest and not digest.endswith(":0") else None

        keeper: Dict[str, str] = {}
        for _, item in candidates:
            digest = collapsible(item)
            if digest is None:
                continue
            noted = bool(pool.leans[item].owner_note_id)
            if digest not in keeper or (noted and not pool.leans[keeper[digest]].owner_note_id):
                keeper[digest] = item
        shown: List[Tuple[MatchTier, str]] = []
        also_at: Dict[str, List[str]] = {}
        for tier, item in candidates:
            digest = collapsible(item)
            if digest is not None and keeper[digest] != item:
                also_at.setdefault(keeper[digest], []).append(scope.paths[item])
                continue
            shown.append((tier, item))
        return shown, also_at

    async def _build_cards(self, conn: DriveConnection, shown: Sequence[Tuple[MatchTier, str]],
                           matches: Mapping[str, FileMatch], pool: _Pool, scope: _Scope,
                           also_at: Mapping[str, List[str]]) -> Tuple[DriveSearchCard, ...]:
        """Cards of the shown files: card text, match sources, the passage of Mentioned and By-translation cards cut
        around the matched words or the evidence span, sharing WINDOW_CHARS_TOTAL_V2 in tier order."""
        chunks = [matches[i].chunk for _, i in shown if matches[i].chunk is not None]
        await self._read_texts(conn, pool, [c for c in chunks if c is not None])
        await self._read_items(conn, pool, [matches[i].chunk for _, i in shown  # type: ignore[misc]
                                               if matches[i].chunk is not None
                                               and any(c.where == WHERE_HINT for c in matches[i].covers)])
        budget = WINDOW_CHARS_TOTAL_V2
        out: List[DriveSearchCard] = []
        for tier, item in shown:
            rec = pool.fulls.get(item)
            if rec is None:
                continue
            match = matches[item]
            text = pool.texts.get(match.chunk) if match.chunk is not None else None
            items = pool.items.get(match.chunk, ()) if match.chunk is not None else ()
            explained = explain(match, rec, rec.name, text, items)
            passage = ""
            if tier in _PASSAGE_TIERS and text:
                passage = passage_window(text, explained.spans, min(WINDOW_MAX, budget))
                budget -= len(passage)
            card = make_card(rec, self._shown(conn, scope.paths[item]), card_text(rec, owner=False), self._nonce(),
                             conn.ref_tag)
            out.append(replace(card, tier=tier.value, sources=explained.sources, passage=passage,
                               not_matched=not_matched(match), keys_cut=rec.keys_capped,
                               also_at=tuple(self._shown(conn, p) for p in also_at.get(item, ())),
                               expiry_match=_expiry_match(match)))
        return tuple(out)

    def _related_card(self, pool: _Pool, scope: _Scope, item: str, similar: bool,
                      conn: DriveConnection) -> DriveSearchCard:
        rec = pool.fulls[item]
        card = make_card(rec, self._shown(conn, scope.paths[item]), card_text(rec, owner=False), self._nonce(),
                         conn.ref_tag)
        return replace(card, tier=MatchTier.RELATED.value, similar_name=similar)

    @staticmethod
    def _job_counts(state: DriveSyncState) -> Tuple[int, int, int]:
        """The coverage line's enrichment counts (§25.5.6), as the last tick stored them (XC-9: no count query per
        search): text files with no description yet whose job waits, or is held — a file already described whose
        re-description waits is not one (XC-3) — and profiled books, sheets and data files (no passage keywords)."""
        def count(gap: str) -> int:
            return int(state.counters.get(COVERAGE_COUNTERS[gap], 0))

        return count(GAP_WAITING), count(GAP_HELD), count(GAP_NO_PASSAGES)

    # ------------------------------------------------------------------------------------------
    # Passages (§28.3 A4-A8, A18): find_passages and read_passages
    # ------------------------------------------------------------------------------------------

    async def excerpts(self, user_id: str, request: ExcerptRequest, *,
                       shown: FrozenSet[Tuple[str, ChunkId]] = frozenset(), drives: str = "",
                       caps: ExcerptCaps = ExcerptCaps.DEFAULT, batch: int = 1) -> ExcerptResult:
        """The indexed passages nearest the question (A4), in scope (A5: `file_refs`, else `folder`, else the whole
        drive), selected new-only against `shown` (A6: the run's ledger keys, (ref tag, chunk id); each connection
        reads the ones of its own tag), with the "where it comes from" context (A18). The search's gate first; vectors
        in another embedding space answer `wrong_space` (plan D-P4: nothing to rank). One read per selected connection,
        merged by best chunk distance with the per-call caps applied after the merge (2b, E9; `merge_excerpts`).
        `file_refs` name their connection (a ref that resolves to none raises DriveRefRefused with its line, section 9,
        D13); `drives` and the folder's mount prefix select the drives as for `search` (design section 2 P-C). A
        refused `drives` value answers STATUS_DRIVE_REFUSED with its line.

        `caps` (DRIVE_MCP_CONNECTOR_RFC §14.2): the per-call caps of the selection and the merge, the chat's by
        default. `batch` (§14.3): the answer of the batch-th of identical calls whose results feed one
        `ExcerptLedger`. Each connection's pool and ranking run once; then rounds of select (each connection against
        the ledger's keys of its tag) and merge, each round's merged result recorded by the ledger, so a chunk the
        merge dropped or whose text read failed stays selectable. A round that selects nothing new ends the loop and
        is the answer (past the end). The answer carries `more` and the context the earlier rounds showed
        (`seen_folders`, `seen_files`). `batch=1` is the chat's call: one round, no ledger."""
        started = self._monotonic()
        notice = ""
        if request.file_refs:
            conn = await self._named_connection(user_id, list(request.file_refs))
            table = await self._connections.mounts(user_id)
            placed = [_Placed(mount=self._mount_of(table, conn), folder=request.folder or None,
                              not_searched=())]
        else:
            found_parts = await self._place(user_id, request.folder, drives)
            if isinstance(found_parts, str):
                return ExcerptResult(status=STATUS_DRIVE_REFUSED, request=request, refusal=found_parts)
            placed = found_parts
            notice = placed[0].notice
        if len(placed) == 1 and placed[0].mount is None:
            result = ExcerptResult(status=STATUS_DISCONNECTED, request=request, notice=notice)
            self._log_excerpts(user_id, result, _ExcerptStats(), started)
            return result
        all_stats = [_ExcerptStats() for _ in placed]
        prepared = await asyncio.gather(*(self._excerpts_prepare(p, request, st) for p, st in zip(placed, all_stats)))
        ledger = ExcerptLedger()
        seen = shown
        for round_number in range(1, max(batch, 1) + 1):
            result = await self._excerpts_round(placed, prepared, all_stats, request, seen, caps, notice)
            if round_number >= batch or not any(f.chunks for f in result.files):
                break
            ledger.add(result, excerpt_plan(result, shown_folders=ledger.folders_shown(),
                                            described_files=ledger.files_described()))
            seen = shown | ledger.keys()
        if ledger:
            result = replace(result, seen_folders=ledger.folders_shown(), seen_files=ledger.files_described())
        self._log_excerpts(user_id, result, all_stats[0], started)
        for st in all_stats:
            for line in st.warnings:
                logger.warning(line)
        return result

    async def _excerpts_round(self, placed: Sequence[_Placed], prepared: Sequence[Union[ExcerptResult, _ExcerptRanked]],
                              all_stats: Sequence[_ExcerptStats], request: ExcerptRequest,
                              shown: FrozenSet[Tuple[str, ChunkId]], caps: ExcerptCaps, notice: str) -> ExcerptResult:
        """One round: every connection selects against `shown`, then the merge (one connection: its result)."""
        parts = await asyncio.gather(*(self._excerpts_part(p, request, ready, shown, st, caps)
                                       for p, ready, st in zip(placed, prepared, all_stats)))
        if len(parts) == 1:
            return replace(parts[0], request=request, notice=notice, not_searched_drives=placed[0].not_searched)
        merged = merge_excerpts([(p.mount, r, st.distances) for p, r, st in zip(placed, parts, all_stats)],
                                request=request, not_searched=placed[0].not_searched,
                                no_text_listed=_NO_TEXT_LISTED, caps=caps)
        return replace(merged, notice=notice)

    async def _excerpts_prepare(self, part: _Placed, request: ExcerptRequest,
                                stats: _ExcerptStats) -> Union[ExcerptResult, _ExcerptRanked]:
        """One connection's pool and ranking, once per call: its folder; an answer with no pool (the gate, a folder
        state) as a result."""
        conn = part.conn
        if conn is None:
            raise RuntimeError("a part without a connection is answered by `excerpts` before any part is read")
        scoped = replace(request, folder=part.folder or "") if not request.file_refs else request
        return await self._excerpt_pool(conn, scoped, stats)

    async def _excerpts_part(self, part: _Placed, request: ExcerptRequest,
                             prepared: Union[ExcerptResult, _ExcerptRanked], shown: FrozenSet[Tuple[str, ChunkId]],
                             stats: _ExcerptStats, caps: ExcerptCaps) -> ExcerptResult:
        """One connection's passages of one round: the ledger keys of its own tag, its tag on the result."""
        conn = part.conn
        if conn is None:
            raise RuntimeError("a part without a connection is answered by `excerpts` before any part is read")
        scoped = replace(request, folder=part.folder or "") if not request.file_refs else request
        if isinstance(prepared, ExcerptResult):
            found = prepared
        else:
            own = frozenset(key for tag, key in shown if tag == conn.ref_tag)
            found = await self._excerpts_selected(conn, scoped, prepared, own, stats, caps)
        return replace(found, request=request, ref_tag=conn.ref_tag,
                       repeated_tags=(conn.ref_tag,) * len(found.repeated),
                       folder_path=self._shown_folder(conn, found.folder_path) or "")

    async def excerpt_range(self, user_id: str, request: ExcerptRangeRequest) -> ExcerptResult:
        """One file's passages by display number (A7): its readable generation only, at most EXCERPT_RANGE_MAX chunks
        and EXCERPTS_CHARS_MAX characters (the first always), `continue_at` naming the first passage left out. Reads
        no vector, so only the search's gate applies, not the embedding space. The file's ref names the connection;
        one that resolves to none raises DriveRefRefused (§9, D13)."""
        started = self._monotonic()
        stats = _ExcerptStats(mode="excerpt_range", scope="range")
        conn = await self._named_connection(user_id, [request.file_ref])
        result = replace(await self._excerpt_range(conn, request, stats), ref_tag=conn.ref_tag)
        self._log_excerpts(user_id, result, stats, started)
        for line in stats.warnings:
            logger.warning(line)
        return result

    async def _named_connection(self, user_id: str, refs: Sequence[str]) -> DriveConnection:
        """The one connection every ref in `refs` names. DriveRefRefused (the first refusal's line) for a ref that
        resolves to no live connection; DrivePathError when the refs name two drives (one drive per call: a passages
        request reads one connection's index)."""
        found: Dict[str, DriveConnection] = {}
        for ref in refs:
            resolved = await self._ref_connection(user_id, ref)
            if isinstance(resolved, str):
                raise DriveRefRefused(resolved)
            found.setdefault(resolved[0].connection_id, resolved[0])
        if len(found) > 1:
            raise DrivePathError("These files are on different drives: read the passages of one drive per call.")
        return next(iter(found.values()))

    async def _extent_or_none(self, conn: DriveConnection, item_id: str) -> Optional[TextExtent]:
        """`text_extent` for a cut line only: a failed lookup leaves the line at "the index could not be asked"."""
        try:
            return await self.text_extent(conn, item_id)
        except Exception as exc:
            logger.warning("[DriveSearch] extent lookup for a transcript cut failed: %s", exc_brief(exc))
            return None

    async def text_extent(self, conn: DriveConnection, item_id: str) -> TextExtent:
        """What the index holds of one file's text (§29.4 L5): the gate, one record read and the ancestor chain, the
        same reads as `_excerpt_range`; no vector, no chunk. `pageable` exactly when `read_passages from 1` returns
        text and the record is current (L3)."""
        ref = drive_ref.format(conn.ref_tag, item_id)
        gated = await self._excerpt_gate(conn, ExcerptRangeRequest(ref, 1, 1))
        if isinstance(gated, ExcerptResult):
            if gated.status == STATUS_DISABLED:
                return TextExtent(ExtentState.NOT_INDEXED, ExtentWhy.OFF)
            if gated.status != STATUS_OK:
                return TextExtent(ExtentState.NOT_INDEXED, ExtentWhy.NOT_CONNECTED)
            return TextExtent(ExtentState.NOT_INDEXED, ExtentWhy.REBUILDING)
        ancestry = await self._ancestry(conn, gated.root_item_id)
        rec = (await self._repo.get_records(conn.scope, [item_id])).get(item_id)
        if rec is None:
            return TextExtent(ExtentState.NOT_INDEXED, ExtentWhy.NOT_READ)
        await ancestry.load([rec])
        if ancestry.chain(rec) is None:
            return TextExtent(ExtentState.NOT_INDEXED, ExtentWhy.HIDDEN)
        if not _readable(rec):
            return TextExtent(ExtentState.NOT_INDEXED, ExtentWhy.NO_TEXT)
        numbers = dict(text_chars=rec.text_chars, passages=rec.chunk_count, truncated=rec.truncated,
                       version=int(rec.indexed_generation or 0), pages_total=rec.chunk_count)
        if rec.stale:
            return TextExtent(ExtentState.STALE, **numbers)
        return TextExtent(ExtentState.PAGEABLE, **numbers)

    def _log_excerpts(self, user_id: str, result: ExcerptResult, stats: _ExcerptStats, started: float) -> None:
        ms = round((self._monotonic() - started) * 1000)
        chunks = sum(len(f.chunks) for f in result.files)
        chars = sum(len(c.text) for f in result.files for c in f.chunks)
        logger.info(
            f"[DriveSearch] user={user_id[:8]} status={result.status} mode={stats.mode} scope={stats.scope} "
            f"hits={stats.hits} candidates={stats.candidates} keyed={stats.keyed} selected={chunks} "
            f"files={len(result.files)} repeated={len(result.repeated)} no_text={result.no_text} "
            f"continue_at={result.continue_at} chars={chars} reads={stats.reads} building={result.building} "
            f"awaiting_rebuild={result.awaiting_rebuild} wrong_space={result.wrong_space} ms={ms}")

    async def _excerpt_gate(self, conn: DriveConnection,
                            request: Union[ExcerptRequest, ExcerptRangeRequest]) -> Union[ExcerptResult, DriveSyncState]:
        """The search's gate sequence (§10.1 step 0, D30) over `conn`, answered with the search's statuses and flags."""
        state = await self._repo.get_sync_state(conn.scope)
        gate = search_gate(conn.indexing_enabled, state, conn, self._clock())
        if gate.status != STATUS_OK:
            return ExcerptResult(status=gate.status, request=request, other_drive=gate.other_drive)
        if gate.rebuilding or state is None or not state.root_item_id:
            return ExcerptResult(status=STATUS_OK, request=request, building=True)
        if MIGRATION_GATE_KEY not in state.applied_versions:
            return ExcerptResult(status=STATUS_OK, request=request, building=True, awaiting_rebuild=True)
        return state

    async def _excerpt_pool(self, conn: DriveConnection, request: ExcerptRequest,
                            stats: _ExcerptStats) -> Union[ExcerptResult, _ExcerptRanked]:
        """The gate, the scope's pool (A5) and its A4 ranking; a result when the gate or the scope answers alone."""
        gated = await self._excerpt_gate(conn, request)
        if isinstance(gated, ExcerptResult):
            stats.scope = "gate"
            return gated
        state = gated
        if not state.cards_in_space(self._space):
            stats.scope = "gate"
            return ExcerptResult(status=STATUS_OK, request=request, wrong_space=True)
        ancestry = await self._ancestry(conn, state.root_item_id, stats)
        scoped, building = await asyncio.gather(self._excerpt_scope(conn, request, ancestry, stats),
                                                self._building(conn, state))
        if isinstance(scoped, ExcerptResult):
            return replace(scoped, building=building)
        pool = scoped
        stats.candidates = len(pool.knn)
        for (item_id, _, _), distance in pool.knn:
            stats.distances[item_id] = min(distance, stats.distances.get(item_id, distance))
        concepts = query_concepts(request.question).concepts
        nearest = [cid for cid, _ in sorted(pool.knn, key=lambda hit: hit[1])][:EXCERPTS_LEXICAL_WINDOW]
        keys = await self._repo.get_chunk_keys(conn.scope, nearest) if nearest and concepts else {}
        stats.keyed = len(nearest) if concepts else 0
        return _ExcerptRanked(
            pool=pool, ranked=rank_excerpts(pool.knn, keys, concepts),
            hashes={item_id: _copy_hash(rec) for item_id, rec in pool.records.items()},
            noted=frozenset(item_id for item_id, rec in pool.records.items() if rec.owner_note_id),
            building=building, ancestry=ancestry)

    async def _excerpts_selected(self, conn: DriveConnection, request: ExcerptRequest, ready: _ExcerptRanked,
                                 shown: FrozenSet[ChunkId], stats: _ExcerptStats, caps: ExcerptCaps) -> ExcerptResult:
        pool = ready.pool
        files, selection = await self._excerpt_files(conn, ready, shown, stats, caps)
        return ExcerptResult(
            status=STATUS_OK, request=request, files=files, repeated=selection.repeated,
            no_text=len(pool.no_text), no_text_paths=tuple(pool.no_text[:_NO_TEXT_LISTED]), building=ready.building,
            folder_path=pool.folder_path,
            context=self._excerpt_context(conn, files, pool.records, pool.chains, ready.ancestry), more=selection.left)

    async def _excerpt_scope(self, conn: DriveConnection, request: ExcerptRequest, ancestry: _Ancestry,
                             stats: _ExcerptStats) -> Union[ExcerptResult, _ExcerptPool]:
        """A5: `file_refs` (they take precedence over a folder), a folder, or the whole drive."""
        if request.file_refs:
            stats.scope = "files"
            return await self._refs_pool(conn, request, ancestry, stats)
        if request.folder:
            found = await self._resolve_folder(conn, request.folder, ancestry)
            if isinstance(found, DriveSearchResult):
                return ExcerptResult(
                    status=found.status, request=request, folder_path=found.folder_path or "",
                    folder_candidates=tuple(c.path for c in found.cards) if found.status == STATUS_AMBIGUOUS_FOLDER
                    else (), folder_lookup_truncated=found.folder_lookup_truncated,
                    folder_not_indexed=found.folder_not_indexed)
            if hides_descendants(found.record):   # nothing below it is indexed
                return ExcerptResult(status=STATUS_OK, request=request, folder_path=found.path,
                                     folder_not_indexed=True)
            return await self._folder_pool(conn, request, found, ancestry, stats)
        stats.scope = "all"
        vector = await self._question_vector(request.question)
        hits = await self._repo.find_nearest_chunks(conn.scope, vector, CHUNK_FETCH)
        pool = _ExcerptPool()
        await self._hits_pool(conn, hits, ancestry, pool, stats)
        return pool

    async def _question_vector(self, question: str) -> List[float]:
        return await self._embeddings.get_embedding(question, task_type="RETRIEVAL_QUERY")

    async def _refs_pool(self, conn: DriveConnection, request: ExcerptRequest, ancestry: _Ancestry,
                         stats: _ExcerptStats) -> _ExcerptPool:
        """Each named file's readable generation, its chunk vectors by index, cosine in memory. A ref that names no
        visible file with indexed text is counted on the no-text line."""
        named = [(ref, parsed.item_id if isinstance(parsed := drive_ref.parse(ref), drive_ref.DriveRef) else "")
                 for ref in request.file_refs]
        found, vector = await asyncio.gather(self._repo.get_records(conn.scope, [i for _, i in named if i]),
                                             self._question_vector(request.question))
        await ancestry.load(found.values())
        pool = _ExcerptPool()
        readable: List[Tuple[DriveIndexRecord, Tuple[str, Tuple[str, ...]]]] = []
        for ref, item_id in named:
            rec = found.get(item_id)
            chain = ancestry.chain(rec) if rec is not None else None
            if rec is None or chain is None or not _readable(rec):
                pool.no_text.append(self._shown(conn, chain[0]) if chain is not None else ref)
                continue
            readable.append((rec, chain))
        await self._excerpt_memory_pool(conn, vector, readable, pool, stats)
        return pool

    async def _folder_pool(self, conn: DriveConnection, request: ExcerptRequest, folder: _Folder, ancestry: _Ancestry,
                           stats: _ExcerptStats) -> _ExcerptPool:
        """The search's walk: a complete one whose Σ chunk_count fits FOLDER_INMEM_CHUNKS ranks in memory; past that
        bound, a kNN over the walked readable files only, their top CHUNK_FETCH (RFC Δ246); an incomplete walk, the
        user-wide kNN at FETCH_MAX kept by ancestry. The no-text line counts the walked files only when the walk is
        complete."""
        (walked, complete), vector = await asyncio.gather(self._walk(conn, folder.record),
                                                          self._question_vector(request.question))
        ancestry.seed([folder.record, *walked])
        pool = _ExcerptPool(folder_path=folder.path)
        if not complete:
            stats.scope = "folder-wide"
            hits = await self._repo.find_nearest_chunks(conn.scope, vector, FETCH_MAX)
            await self._hits_pool(conn, hits, ancestry, pool, stats, folder_id=folder.record.item_id)
            return pool
        readable: List[Tuple[DriveIndexRecord, Tuple[str, Tuple[str, ...]]]] = []
        for rec in walked:
            if rec.is_folder:
                continue
            chain = ancestry.chain(rec)
            if chain is None:
                continue
            if _readable(rec):
                readable.append((rec, chain))
            else:
                pool.no_text.append(self._shown(conn, chain[0]))
        if sum(rec.chunk_count for rec, _ in readable) <= FOLDER_INMEM_CHUNKS:
            stats.scope = "folder-memory"
            await self._excerpt_memory_pool(conn, vector, readable, pool, stats)
            return pool
        stats.scope = "folder-scoped"
        hits = await self._nearest_in(self._repo.find_nearest_chunks_in, conn.scope, vector, CHUNK_FETCH,
                                      [rec.item_id for rec, _ in readable], asyncio.Semaphore(_WALK_PARALLEL))
        await self._hits_pool(conn, hits, ancestry, pool, stats, known=dict((r.item_id, (r, c)) for r, c in readable))
        return pool

    async def _excerpt_memory_pool(self, conn: DriveConnection, vector: List[float],
                           readable: Sequence[Tuple[DriveIndexRecord, Tuple[str, Tuple[str, ...]]]], pool: _ExcerptPool,
                           stats: _ExcerptStats) -> None:
        """Chunk vectors of the readable generation by index, no text and no keys, ranked by cosine in memory."""
        for start in range(0, len(readable), _WALK_PARALLEL):
            batch = readable[start:start + _WALK_PARALLEL]
            rows = await asyncio.gather(*(self._repo.get_chunks_with_vectors(
                conn.scope, rec.item_id, int(rec.indexed_generation or 0), range(rec.chunk_count), text=False,
                terms=False) for rec, _ in batch))
            for (rec, chain), row in zip(batch, rows):
                for chunk, chunk_vector in row:
                    stats.hits += 1
                    if chunk_vector and _fenced(rec, chunk.generation):
                        pool.add(chunk, cosine_distance(vector, chunk_vector), rec, chain)

    async def _hits_pool(self, conn: DriveConnection, hits: Sequence[Tuple[DriveChunk, float]], ancestry: _Ancestry,
                         pool: _ExcerptPool, stats: _ExcerptStats, *, folder_id: Optional[str] = None,
                         known: Optional[Mapping[str, Tuple[DriveIndexRecord, Tuple[str, Tuple[str, ...]]]]] = None
                         ) -> None:
        """`find_nearest_chunks` is not fenced (port): every hit's record is read and the hit kept only for its
        readable generation and a visible file (inside `folder_id` when given). `known`: the complete walk's readable
        files with their chains; hits outside them are out of scope and cost no read."""
        stats.hits = len(hits)
        if known is not None:
            resolved = dict(known)
        else:
            recs = await self._repo.get_records(conn.scope, sorted({chunk.item_id for chunk, _ in hits}))
            await ancestry.load(recs.values())
            resolved = {}
            for item_id, rec in recs.items():
                chain = ancestry.chain(rec)
                if chain is not None and (folder_id is None or folder_id in chain[1]):
                    resolved[item_id] = (rec, chain)
        for chunk, distance in hits:
            entry = resolved.get(chunk.item_id)
            if entry is not None and _fenced(entry[0], chunk.generation):
                pool.add(chunk, distance, *entry)

    async def _excerpt_files(self, conn: DriveConnection, ready: _ExcerptRanked, shown: FrozenSet[ChunkId],
                             stats: _ExcerptStats,
                             caps: ExcerptCaps) -> Tuple[Tuple[ExcerptFile, ...], Selection]:
        """A6 select over the ranked pool, texts by one `get_chunks` per file generation. Selection runs on span sizes
        first; a read text longer than its span (a continued table's header) re-runs it, at most _SELECT_ROUNDS
        times. Texts an earlier round of the call read are taken from `ready.texts` instead of read again."""
        pool = ready.pool
        ranked = list(ready.ranked)
        sizes = dict(pool.spans)
        texts: Dict[ChunkId, DriveChunk] = {}
        absent: Set[ChunkId] = set()
        selection = Selection()
        for _ in range(_SELECT_ROUNDS):
            selection = select_excerpts(ranked, sizes, shown=shown, hashes=ready.hashes, noted=ready.noted,
                                        caps=caps)
            missing = [key for key in selection.chunks if key not in texts]
            if not missing:
                break
            read = await self._call_texts(conn, missing, ready.texts, stats)
            texts.update(read)
            absent.update(key for key in missing if key not in read)
            keeper_of = {copy: keeper for keeper, copies in selection.also_at.items() for copy in copies}
            for cid in ranked:
                keeper = keeper_of.get(cid[0], cid[0])
                key = (keeper, int(pool.records[keeper].indexed_generation or 0), cid[2])
                if key in texts:
                    sizes[cid] = len(texts[key].text)
            ranked = [cid for cid in ranked if cid not in absent]
        chosen = [key for key in selection.chunks if key in texts]
        by_file: Dict[str, List[DriveChunk]] = {}
        for key in chosen:
            by_file.setdefault(key[0], []).append(texts[key])
        files = tuple(self._excerpt_file(conn, pool.records[item_id], pool.chains[item_id], chunks,
                                         [pool.chains[c][0] for c in selection.also_at.get(item_id, ())
                                          if c in pool.chains])
                      for item_id, chunks in by_file.items())
        return files, selection

    async def _call_texts(self, conn: DriveConnection, keys: Sequence[ChunkId], cache: Dict[ChunkId, DriveChunk],
                          stats: _ExcerptStats) -> Dict[ChunkId, DriveChunk]:
        """`_excerpt_texts` for the keys `cache` (this call's earlier reads) lacks; what it read joins `cache`."""
        out = {key: cache[key] for key in keys if key in cache}
        need = [key for key in keys if key not in cache]
        if need:
            read = await self._excerpt_texts(conn, need, stats)
            cache.update(read)
            out.update(read)
        return out

    async def _excerpt_texts(self, conn: DriveConnection, keys: Sequence[ChunkId],
                             stats: _ExcerptStats) -> Dict[ChunkId, DriveChunk]:
        by_file: Dict[Tuple[str, int], Set[int]] = {}
        for item_id, generation, index in keys:
            by_file.setdefault((item_id, generation), set()).add(index)
        groups = sorted(by_file.items())
        out: Dict[ChunkId, DriveChunk] = {}
        for start in range(0, len(groups), _READ_PARALLEL):
            part = groups[start:start + _READ_PARALLEL]
            rows = await asyncio.gather(*(self._repo.get_chunks(conn.scope, item_id, generation, sorted(indexes))
                                          for (item_id, generation), indexes in part))
            stats.reads += len(part)
            for row in rows:
                for chunk in row:
                    out[(chunk.item_id, chunk.generation, chunk.index)] = chunk
        return out

    @staticmethod
    def _excerpt_file(conn: DriveConnection, rec: DriveIndexRecord, chain: Tuple[str, Tuple[str, ...]],
                      chunks: Sequence[DriveChunk], also_at: Sequence[str] = ()) -> ExcerptFile:
        """The file's identity from its record (as a search card's), its marks and its chunks in index order; its
        paths are canonical (`<mount>/<path>`)."""
        return ExcerptFile(
            item_id=rec.item_id, ref=drive_ref.format(conn.ref_tag, rec.item_id), name=rec.name,
            path=canonical_path(conn.mount_name, chain[0]), kind=rec.kind,
            generation=int(rec.indexed_generation or 0), chunk_count=rec.chunk_count, size_bytes=rec.size_bytes,
            modified_at=rec.modified_at, web_url=rec.web_url, stale=rec.stale, truncated=rec.truncated,
            capture=rec.capture, card_accuracy=rec.card_accuracy if scorable(rec) else None,
            content_hash=content_key_of(rec.content_identity), ref_tag=conn.ref_tag,
            also_at=tuple(canonical_path(conn.mount_name, p) for p in also_at),
            chunks=tuple(ExcerptChunk(c.item_id, c.generation, c.index, c.text, c.char_start, c.char_end)
                         for c in sorted(chunks, key=lambda c: c.index)))

    @staticmethod
    def _excerpt_context(conn: DriveConnection, files: Sequence[ExcerptFile], records: Mapping[str, DriveIndexRecord],
                         chains: Mapping[str, Tuple[str, Tuple[str, ...]]], ancestry: _Ancestry) -> ExcerptContext:
        """A18 from what is already loaded: each shown file's ancestor ids (its chain), description and own note;
        each noted ancestor folder from the ancestry cache (no read). Copies show the keeper's chain only; a chain
        broken by an unrecorded ancestor shows its known part."""
        contexts: List[FileContext] = []
        folders: Dict[str, FolderNote] = {}
        tag = conn.ref_tag
        for file in files:
            rec = records[file.item_id]
            path, ancestors = chains[file.item_id]
            contexts.append(FileContext(item_id=context_key(tag, file.item_id),
                                        path=canonical_path(conn.mount_name, path),
                                        ancestors=tuple(context_key(tag, a) for a in ancestors),
                                        description=file_description(rec), own_note=note_line(rec)))
            for folder_id in ancestors:
                key = context_key(tag, folder_id)
                folder = ancestry.cache.get(folder_id)
                if key in folders or folder is None:
                    continue
                line = note_line(folder)
                chain = ancestry.chain(folder, require_card=False) if line else None
                if chain is not None:
                    folders[key] = FolderNote(item_id=key, path=canonical_path(conn.mount_name, chain[0]),
                                              depth=len(chain[1]) + 1, line=line)
        return ExcerptContext(files=tuple(contexts), folders=folders)

    async def _excerpt_range(self, conn: DriveConnection, request: ExcerptRangeRequest, stats: _ExcerptStats) -> ExcerptResult:
        gated = await self._excerpt_gate(conn, request)
        if isinstance(gated, ExcerptResult):
            stats.scope = "gate"
            return gated
        state = gated
        ancestry = await self._ancestry(conn, state.root_item_id, stats)
        parsed = drive_ref.parse(request.file_ref)
        item_id = parsed.item_id if isinstance(parsed, drive_ref.DriveRef) else ""
        found, building = await asyncio.gather(self._repo.get_records(conn.scope, [item_id]),
                                               self._building(conn, state))
        rec = found.get(item_id)
        chain: Optional[Tuple[str, Tuple[str, ...]]] = None
        if rec is not None:
            await ancestry.load([rec])
            chain = ancestry.chain(rec)
        if rec is None or chain is None or not _readable(rec):
            return ExcerptResult(status=STATUS_OK, request=request, no_text=1, building=building,
                                 no_text_paths=(self._shown(conn, chain[0]) if chain is not None else request.file_ref,))
        first = stored_index(request.first)
        if request.page and first >= rec.chunk_count:
            span = PageSpan(first=request.first, last=request.first - 1, total=rec.chunk_count,
                            version=int(rec.indexed_generation or 0), past_end=True, truncated=rec.truncated,
                            stale=rec.stale, path=self._shown(conn, chain[0]), ref=drive_ref.format(conn.ref_tag, item_id))
            return ExcerptResult(status=STATUS_OK, request=request, building=building, page=span)
        last = min(stored_index(request.last), rec.chunk_count - 1, first + EXCERPT_RANGE_MAX - 1)
        generation = int(rec.indexed_generation or 0)
        rows = await self._repo.get_chunks(conn.scope, item_id, generation, list(range(first, last + 1))) \
            if first <= last else []
        stats.reads = 1 if first <= last else 0
        stats.hits = stats.candidates = len(rows)
        kept: List[DriveChunk] = []
        chars = 0
        continue_at: Optional[int] = None
        for chunk in sorted(rows, key=lambda c: c.index):
            if kept and chars + len(chunk.text) > EXCERPTS_CHARS_MAX:
                continue_at = display_number(chunk.index)
                break
            kept.append(chunk)
            chars += len(chunk.text)
        files = (self._excerpt_file(conn, rec, chain, kept),) if kept else ()
        span = None
        if request.page:
            # `next` comes from the request, never from the last returned row: a dropped chunk must not move the reader
            end = continue_at is None and last >= rec.chunk_count - 1
            following = continue_at if continue_at is not None else (None if end else display_number(last) + 1)
            shown = display_number(max(c.index for c in kept)) if kept else request.first
            span = PageSpan(first=request.first, last=shown, total=rec.chunk_count, version=generation,
                            next=following, end=end, truncated=rec.truncated, stale=rec.stale, path=self._shown(conn, chain[0]),
                            ref=drive_ref.format(conn.ref_tag, item_id))
        return ExcerptResult(status=STATUS_OK, request=request, files=files, building=building,
                             continue_at=continue_at, page=span,
                             context=self._excerpt_context(conn, files, {item_id: rec}, {item_id: chain}, ancestry))

    # ------------------------------------------------------------------------------------------
    # Filter-only listings (§10.1, unchanged)
    # ------------------------------------------------------------------------------------------

    async def _filter_in_memory(self, request: DriveSearchRequest, kinds: FrozenSet[str], folder: Optional[_Folder],
                                subtree: List[DriveIndexRecord], ancestry: _Ancestry,
                                stats: _Stats, conn: DriveConnection) -> DriveSearchResult:
        pool = [r for r in subtree if not kinds or r.kind in kinds]
        stats.card = len(pool)
        kept, paths = await self._visible(pool, request, kinds, folder, ancestry, stats)
        kept.sort(key=lambda r: (r.effective_date or _EPOCH, r.item_id), reverse=True)
        return DriveSearchResult(status=STATUS_OK, cards=self._cards(kept, paths, stats, conn), request=request,
                                 matched_total=len(kept), folder_path=folder.path if folder else None)

    async def _filter_only(self, conn: DriveConnection, request: DriveSearchRequest, kinds: FrozenSet[str],
                           folder: Optional[_Folder], ancestry: _Ancestry, stats: _Stats) -> DriveSearchResult:
        """§10.1: a plain query on kind / effective_date, newest first, no kNN, and how many matched. A kind
        family runs one query per member kind, merged (RFC Δ20)."""
        members: List[Optional[str]] = list(sorted(kinds)) or [None]
        fetch = CARD_FETCH
        while True:
            pages = await asyncio.gather(*(
                self._repo.filter_records(conn.scope, k, request.date_from, request.date_to, fetch) for k in members))
            recs = sorted((r for page in pages for r in page),
                          key=lambda r: (r.effective_date or _EPOCH, r.item_id), reverse=True)
            stats.card = len(recs)
            full = any(len(page) >= fetch for page in pages)
            kept, paths = await self._visible(recs, request, kinds, folder, ancestry, stats)
            if len(kept) >= K or stats.widened or not full:
                break
            stats.widened = True
            fetch = FETCH_MAX
        return DriveSearchResult(status=STATUS_OK, cards=self._cards(kept, paths, stats, conn), request=request,
                                 matched_total=len(kept), matched_at_least=full,
                                 folder_path=folder.path if folder else None)

    async def _visible(self, recs: Sequence[DriveIndexRecord], request: DriveSearchRequest, kinds: FrozenSet[str],
                       folder: Optional[_Folder], ancestry: _Ancestry,
                       stats: _Stats) -> Tuple[List[DriveIndexRecord], Dict[str, str]]:
        """Read-time visibility (§5.2, §17.1 d), then the kind, date and folder post-filters (§10.1 step 4)."""
        await ancestry.load(recs)
        kept: List[DriveIndexRecord] = []
        paths: Dict[str, str] = {}
        visible = 0
        for rec in recs:
            if rec.item_id in paths:
                continue
            chain = ancestry.chain(rec)
            if chain is None:
                continue
            visible += 1
            path, ancestor_ids = chain
            stats.candidates.add(rec.item_id)
            if kinds and rec.kind not in kinds:
                continue
            if not in_date_range(rec, request):
                continue
            if folder is not None and folder.record.item_id not in ancestor_ids:
                continue
            kept.append(rec)
            paths[rec.item_id] = path
        stats.visible += visible
        stats.filtered += len(kept)
        return kept, paths

    def _cards(self, ranked: Sequence[DriveIndexRecord], paths: Dict[str, str],
               stats: _Stats, conn: DriveConnection) -> Tuple[DriveSearchCard, ...]:
        """Collapse identical files (same content hash) into one card with `also_at`, then cut at K. Empty files
        all share one hash, so only files with content collapse."""
        cards: List[DriveSearchCard] = []
        by_hash: Dict[str, int] = {}
        for rec in ranked:
            path = paths[rec.item_id]
            same_as = content_key_of(rec.content_identity) if rec.size_bytes > 0 else None
            if same_as and same_as in by_hash:
                first = by_hash[same_as]
                cards[first] = replace(cards[first], also_at=cards[first].also_at + (self._shown(conn, path),))
                stats.collapsed += 1
                continue
            if len(cards) >= K:
                continue   # keep scanning: a later duplicate still adds its path to a shown card
            if same_as:
                by_hash[same_as] = len(cards)
            cards.append(make_card(rec, self._shown(conn, path), card_text(rec, owner=False), self._nonce(), conn.ref_tag))
        return tuple(cards)

    # ------------------------------------------------------------------------------------------
    # Folder scope
    # ------------------------------------------------------------------------------------------

    async def _resolve_folder(self, conn: DriveConnection, wanted: str,
                              ancestry: _Ancestry) -> Union[_Folder, DriveSearchResult]:
        """By `drive:` ref, or by path after NFC + casefold: root-anchored descent first, then folders named
        like the last segment anywhere (one exact path wins, else one suffix match). Several matches are
        returned as candidates, never guessed (§10.1). Nothing found while a lookup page was full is "could
        not resolve", not "not in the index"; so is a single *suffix* match from a full name page, since
        another match may lie past the page. One exact path is unique in a drive, so it is used even then. A folder ref
        was resolved to `conn` by the caller (its tag is `conn`'s)."""
        parsed = drive_ref.parse(wanted)
        item_id = parsed.item_id if isinstance(parsed, drive_ref.DriveRef) else None
        if item_id is not None:
            rec = (await self._repo.get_records(conn.scope, [item_id])).get(item_id)
            if rec is None or not rec.is_folder:
                return DriveSearchResult(status=STATUS_FOLDER_NOT_FOUND)
            await ancestry.load([rec])
            if not self._connector_sees(rec, ancestry):     # outside connector access: no name, no "not indexed"
                return DriveSearchResult(status=STATUS_FOLDER_NOT_FOUND)
            if rec.scope is Scope.INSIDE_OPAQUE or rec.state is RecordState.DELETING or ancestry.hidden_above(rec):
                return _not_indexed(rec.name)
            chain = ancestry.chain(rec, require_card=False)
            if chain is None:
                return DriveSearchResult(status=STATUS_FOLDER_NOT_FOUND)
            return _Folder(rec, chain[0])
        segments = [p.strip() for p in wanted.replace("\\", "/").split("/") if p.strip()]
        if not segments:
            return DriveSearchResult(status=STATUS_FOLDER_NOT_FOUND)
        anchored, descent_complete, hider = await self._descend(conn, ancestry.root_item_id, segments)
        if not anchored and hider is not None:
            await ancestry.load([hider])
            if not self._connector_sees(hider, ancestry):   # outside connector access: as if no such folder
                return DriveSearchResult(status=STATUS_FOLDER_NOT_FOUND)
            return _not_indexed(hider.name)   # the path runs into a folder whose contents are not indexed
        matches = await self._as_folders(anchored, ancestry)
        page_full = not descent_complete
        guessed = False   # one suffix match from a full name page: another may sit past it (§10.1)
        if not matches:
            # name keys v2 without trigrams: words, skeletons and digits ("2026" is n:/y:, P6 review m1)
            keys = [k for k in query_name_keys_v2(segments[-1]) if not k.startswith("t:")]
            pages = [await self._repo.find_by_name_keys(conn.scope, b, NAME_FETCH, "folder") for b in fetch_batches(keys)]
            named = list({r.item_id: r for page in pages for r in page}.values())
            page_full_by_name = any(len(page) >= NAME_FETCH for page in pages)
            page_full = page_full or page_full_by_name
            candidates = await self._as_folders([r for r in named if r.is_folder], ancestry)
            exact = [f for f in candidates if path_match(f.path, wanted) == "exact"]
            suffix = [f for f in candidates if path_match(f.path, wanted) == "suffix"]
            matches = exact or suffix
            guessed = page_full_by_name and not exact and len(matches) == 1
        if len(matches) == 1 and not guessed:
            return matches[0]
        if not matches or guessed:
            return DriveSearchResult(status=STATUS_FOLDER_NOT_FOUND, folder_lookup_truncated=page_full)
        cards = tuple(make_card(f.record, self._shown(conn, f.path), card_text(f.record, owner=False), self._nonce(),
                           conn.ref_tag)
                      for f in sorted(matches, key=lambda f: f.path)[:K])
        return DriveSearchResult(status=STATUS_AMBIGUOUS_FOLDER, cards=cards)

    @staticmethod
    def _connector_sees(rec: DriveIndexRecord, ancestry: _Ancestry) -> bool:
        """Under the connector audience: the record lies inside connector access by its recorded ancestors (walked
        through the loaded cache, a hiding ancestor included, an unrecorded one ending the chain), so a folder outside
        it is never named, not even as "not indexed" (DRIVE_MCP_CONNECTOR_RFC §7.7). Always True with no audience."""
        if CURRENT_DRIVE_AUDIENCE.get() is not DriveAudience.CONNECTOR or ancestry.admit is None:
            return True
        ancestors: List[str] = []
        parent_id, seen = rec.parent_id, {rec.item_id}
        while (parent_id and parent_id != ancestry.root_item_id and parent_id not in seen
               and len(ancestors) < MAX_CHAIN_DEPTH):
            parent = ancestry.cache.get(parent_id)
            if parent is None:
                break
            seen.add(parent_id)
            ancestors.append(parent_id)
            parent_id = parent.parent_id
        return ancestry.admit(rec, ("", tuple(ancestors)))

    async def _as_folders(self, recs: List[DriveIndexRecord], ancestry: _Ancestry) -> List[_Folder]:
        await ancestry.load(recs)
        out: List[_Folder] = []
        for rec in recs:
            chain = ancestry.chain(rec, require_card=False)
            if chain is not None:
                out.append(_Folder(rec, chain[0]))
        return out

    async def _descend(self, conn: DriveConnection, root_item_id: str, segments: Sequence[str]
                       ) -> Tuple[List[DriveIndexRecord], bool, Optional[DriveIndexRecord]]:
        """Match the path segment by segment from the drive's root through `children`, reading at most
        FOLDER_INMEM_CARDS records. Returns (matching folders, the descent read everything it needed, a folder
        hiding its contents that a middle segment matched)."""
        level = [root_item_id]
        budget = FOLDER_INMEM_CARDS
        found: List[DriveIndexRecord] = []
        hider: Optional[DriveIndexRecord] = None
        for depth, segment in enumerate(segments):
            want = normalize_path(segment)
            last = depth == len(segments) - 1
            found = []
            for parent_id in level:
                kids = await self._children_of(conn, parent_id, budget + 1)
                budget -= len(kids)
                if budget < 0:
                    return [], False, hider
                for kid in kids:
                    if not kid.is_folder or normalize_path(kid.name) != want:
                        continue
                    if not last and kid.scope is not Scope.UNRESOLVED and hides_descendants(kid):
                        hider = hider or kid
                    elif record_visible(kid, require_card=False):
                        found.append(kid)
            if not found:
                return [], True, hider
            level = [r.item_id for r in found]
        return found, True, hider

    async def _children_of(self, conn: DriveConnection, parent_id: str, cap: int,
                           budget: Optional[List[int]] = None) -> List[DriveIndexRecord]:
        """A folder's direct children, paged, at most `cap` of them. `budget` (one mutable count shared by
        parallel listings) is checked before each page and charged after it; at zero the listing stops."""
        out: List[DriveIndexRecord] = []
        after: Optional[str] = None
        while len(out) < cap:
            want = min(_CHILD_PAGE, cap - len(out))
            if budget is not None:
                if budget[0] <= 0:
                    break
                want = min(want, budget[0])
            page = await self._repo.children(conn.scope, parent_id, after, want)
            out.extend(page)
            if budget is not None:
                budget[0] -= len(page)
            if len(page) < want:
                break
            after = page[-1].item_id
        return out

    async def _walk(self, conn: DriveConnection, folder: DriveIndexRecord) -> Tuple[List[DriveIndexRecord], bool]:
        """The folder's subtree, level by level, up to _WALK_PARALLEL folders listed at once, never entering
        an opaque or deleting folder; stops once more than FOLDER_INMEM_CARDS records are read. One budget is
        shared by every listing and checked before each page, so the walk overshoots by at most one page
        per parallel listing. Returns (records, complete)."""
        out: List[DriveIndexRecord] = []
        budget = [FOLDER_INMEM_CARDS + 1]   # records left to read before the walk is known incomplete
        level = [folder.item_id]
        while level:
            below: List[str] = []
            for i in range(0, len(level), _WALK_PARALLEL):
                cap = FOLDER_INMEM_CARDS - len(out) + 1
                pages = await asyncio.gather(*(self._children_of(conn, pid, cap, budget)
                                               for pid in level[i:i + _WALK_PARALLEL]))
                for page in pages:
                    out.extend(page)
                    below.extend(r.item_id for r in page if r.is_folder and not hides_descendants(r))
                if len(out) > FOLDER_INMEM_CARDS:
                    return out, False
            level = below
        return out, True

    # ------------------------------------------------------------------------------------------
    # Envelope and status
    # ------------------------------------------------------------------------------------------

    async def _envelope(self, conn: DriveConnection, state: DriveSyncState, reconnect_needed: bool,
                        use_cards: bool) -> DriveSearchEnvelope:
        waiting = int(state.counters.get(NOT_READ_YET_COUNTER, 0))
        return DriveSearchEnvelope(
            building=await self._building(conn, state), reconnect_needed=reconnect_needed,
            refreshing=not use_cards, content_search=content_admitted(),
            index_as_of=state.observed_as_of, not_read_yet=waiting,
            # the flip's upgrade pass re-plans records it has not reached yet: reading whatever the counters say (F4-1)
            reading=int(state.applied_versions.get("policy", POLICY_VERSION)) != POLICY_VERSION,
            index_full=int(state.counters.get("carded", 0)) >= MAX_CARD_RECORDS_PER_USER,
            inaccessible=int(state.counters.get(INACCESSIBLE_COUNTER, 0)),
        )

    async def _closed_in_scope(self, conn: DriveConnection, state: DriveSyncState, folder: Optional[_Folder],
                               subtree: Optional[List[DriveIndexRecord]], ancestry: _Ancestry) -> int:
        """Files the bot cannot open that this search's scope holds (B-minor 2): all of them for an unscoped search
        (the tick's counter), inside the folder for a folder-scoped one."""
        total = int(state.counters.get(INACCESSIBLE_COUNTER, 0))
        if folder is None or total == 0:
            return total
        if subtree is not None:
            return sum(1 for r in subtree if inaccessible(r))
        marked = await self._repo.inaccessible_records(conn.scope, INACCESSIBLE_SCAN_MAX, lean=True)
        await ancestry.load(marked)
        top = folder.record.item_id
        count = 0
        for rec in marked:
            parent_id, seen = rec.parent_id, {rec.item_id}
            while parent_id and parent_id not in seen and len(seen) <= MAX_CHAIN_DEPTH:
                if parent_id == top:
                    count += 1
                    break
                parent = ancestry.cache.get(parent_id)
                if parent is None:
                    break
                seen.add(parent_id)
                parent_id = parent.parent_id
        return count

    async def access_note(self, conn: DriveConnection, *, item_id: Optional[str] = None,
                          path: Optional[str] = None) -> Optional[str]:
        """The search card's sentence for an item the index knows the bot cannot open (§26.2, Δ55), by id or by folder
        path (resolved in the index as a search scope is), in `conn`'s index; None for an item the index does not know
        or can read, so the caller keeps its own answer. Under the connector audience also None for an item outside
        connector access (the index chain, fail closed), so the note never tells the client such an item exists. None
        while the connection's deletion window is open (its index is not served)."""
        if conn.pending_purge:
            return None
        rec: Optional[DriveIndexRecord] = None
        if item_id is not None:
            rec = (await self._repo.get_records(conn.scope, [item_id])).get(item_id)
        elif path:
            state = await self._repo.get_sync_state(conn.scope)
            if state is None or not state.root_item_id:
                return None
            found = await self._resolve_folder(conn, path, await self._ancestry(conn, state.root_item_id))
            rec = found.record if isinstance(found, _Folder) else None
        if rec is None or not inaccessible(rec):
            return None
        if CURRENT_DRIVE_AUDIENCE.get() is DriveAudience.CONNECTOR:
            state = await self._repo.get_sync_state(conn.scope)
            if state is None or not state.root_item_id:
                return None
            ancestry = await self._ancestry(conn, state.root_item_id)
            await ancestry.load([rec])
            if ancestry.chain(rec, require_card=False) is None:
                return None
        return ACCESS_NOTE_FOLDER if rec.is_folder else ACCESS_NOTE_FILE

    async def transcript_text(self, conn: DriveConnection, item_id: str, *, path: str = "",
                              label: str = "") -> Optional[str]:
        """What opening a transcribed recording returns (§27.11): the transcript, or the stub's card line, inside the
        nonce wrapper under the reference reminder, capped at `OPEN_MAX_CHARS` (G19). None when the record
        has no current transcript, or the connection's deletion window is open (not served), so the caller keeps its own
        branch (Δ121). Speech is other people's: never logged."""
        if conn.pending_purge:
            return None
        rec = (await self._repo.get_records(conn.scope, [item_id])).get(item_id)
        if rec is None or rec.transcript_state != JobState.CURRENT.value:
            return None
        if rec.transcript_stub:
            body = card_segment(rec)
        elif rec.transcript_key:
            stored = await self._repo.get_transcript(conn.user_id, rec.transcript_key)
            body = None
            if stored is not None:
                # the file's path is looked up only when the cut note will use it
                cuts = open_needs_cut(stored, max_chars=OPEN_MAX_CHARS)
                mirror_path = ""
                # the connector never gets the mirror's path: it names a folder outside its access (§7.7)
                if cuts and CURRENT_DRIVE_AUDIENCE.get() is not DriveAudience.CONNECTOR:
                    mirror_path = self._shown_folder(conn, await self._active_mirror_path(conn, rec.identity)) or ""
                # the cut line names the record's real state (§29.10): asked only when the text is cut
                extent = await self._extent_or_none(conn, item_id) if cuts else None
                body = open_text(stored, max_chars=OPEN_MAX_CHARS, mirror_path=mirror_path, live=True, extent=extent)
        else:
            body = None
        if not body:
            return None
        wrapped = wrap_untrusted(f"{label}\n{body}" if label else body, nonce=self._nonce(),
                                 store=FileRefKind.DRIVE, ref=drive_ref.format(conn.ref_tag, item_id), label=path)
        return f"{REFERENCE_REMINDER}\n{wrapped}"

    # ------------------------------------------------------------------------------------------
    # The transcript mirror's read side (§27.9.11)
    # ------------------------------------------------------------------------------------------

    async def search_deleted(self, user_id: str, drive_query: str) -> DeletedSearchResult:
        """The deleted-files search: the heading `Deleted files (N):` and one wrapped entry per hit,
        for the orchestrator, and the drive files the shown refs open (so "open the second one" works next turn). Runs before (and
        without) the index gate: with drive search off it still answers from the ledger. An empty query lists the
        newest. Speech is other people's: entries go inside the nonce wrapper, never logged. The searched connection
        (stage 1: one) is the one whose archived files are checked and opened; the files of another drive are shown
        unchecked, with no ref to open."""
        concepts = query_concepts(drive_query or "").concepts
        try:
            conn = await self._searched(user_id)
        except Exception as exc:
            logger.warning(f"[DriveSearch] deleted-files search: connection lookup failed: {exc_brief(exc)}")
            conn = None
        status = DriveConnectionStatus.of(conn)
        hits: List[DeletedHit] = []
        coverage: List[str] = []
        for source in self._deleted_sources:
            found, lines = await source(user_id, concepts, conn)
            hits.extend(found)
            coverage.extend(lines)
        hits = merge_hits(hits)   # an item with an archived transcript and a note is one entry (notes RFC §0.3)
        logger.info(f"[DriveSearch] user={user_id[:8]} deleted-files hits={len(hits)} coverage={len(coverage)} "
                    f"concepts={len(concepts)} connected={status.connected}")
        text = render_deleted(hits, connected=status.connected and not status.needs_reconnect, coverage=coverage)
        items = [h.item for h in hits if h.item is not None]
        return DeletedSearchResult(text, items, has_passage=any(h.passage for h in hits),
                                   ref_tag=conn.ref_tag if conn is not None and items else "")

    async def _deleted_transcripts(self, user_id: str, concepts: Sequence[Concept],
                                   conn: Optional[DriveConnection]) -> Tuple[List[DeletedHit], List[str]]:
        if self._mirror is None:
            return [], []
        pending = await self._pending_identities(user_id)
        candidates = [d for d in await self._archived_candidates(user_id, concepts) if d.drive_identity not in pending]
        status = DriveConnectionStatus.of(conn)
        checkable = status.connected and not status.needs_reconnect
        shown: List[Tuple[MirrorDoc, bool, bool]] = []     # (document, on the connected drive, verified)
        index = 0
        check_cap = 2 * DELETED_SHOW_MAX                   # a hit the owner deleted is replaced by the next, within reason
        while index < len(candidates) and len(shown) < DELETED_SHOW_MAX and index < check_cap:
            batch = candidates[index:index + min(DELETED_SHOW_MAX - len(shown), check_cap - index)]
            index += len(batch)
            verdicts = await asyncio.gather(*(self._verify_archived(conn, d, checkable) for d in batch))
            shown.extend((d, on_drive, verified) for d, (keep, on_drive, verified) in zip(batch, verdicts) if keep)
        wanted = {k for c in concepts for k in c.word_keys}
        roots = {r.root_item_id: r.root_name for r in await self._mirror.roots(user_id)}
        folders: Dict[str, Optional[MirrorDoc]] = {}
        stored_all = await asyncio.gather(*(self._stored(user_id, d) for d, _, _ in shown))
        owners = await self._owners_by_identity(user_id)
        hits: List[DeletedHit] = []
        for (doc, on_drive, verified), stored in zip(shown, stored_all):
            relative_archive, _ = await self._mirror_chain(user_id, doc, roots, folders)
            # the drive the document lives on names the mount; a drive with no connection keeps the stored paths (E-12)
            owner = owners.get(doc.drive_identity) if doc.drive_identity else conn
            archive_path = canonical_path(owner.mount_name, relative_archive) if owner is not None else relative_archive
            source_path = canonical_path(owner.mount_name, doc.source_path) \
                if owner is not None and doc.source_path else doc.source_path
            # a file on the searched connection's drive opens by its tagged ref; another drive's has none to open
            ref = drive_ref.format(conn.ref_tag, doc.mirror_item_id) if conn is not None and on_drive else ""
            hits.append(DeletedHit(
                name=doc.source_name, path=source_path, day=doc.archive_day,
                transcript_line=transcript_line(doc.seconds, doc.speakers, doc.languages),
                passage=(passage(stored, wanted) or "") if stored is not None and wanted else "",
                refs=(f"archived transcript: {ref} ({archive_path})" if ref
                      else f"archived transcript: {archive_path}",),
                on_connected_drive=on_drive, verified=verified, nonce=self._nonce(), ref=ref,
                item=DriveItem(item_id=doc.mirror_item_id, name=doc.mirror_name, path=archive_path,
                               is_folder=False) if ref else None,
                item_key=doc.source_identity))
        rest = len(candidates) - index
        return hits, ([f"{rest} more archived transcripts matched."] if rest > 0 else [])

    async def _pending_identities(self, user_id: str) -> Set[str]:
        """The drives whose deletion window is open (`decisions/disconnect_purge_24h.md`) and that no other connection
        of the user reads: their archived transcripts are not served. A failed read hides nothing more (logged)."""
        try:
            every = await self._connections.list_for_user(user_id, include_disconnected=True)
        except Exception as exc:
            logger.warning(f"[DriveSearch] deleted-files search: connection lookup failed: {exc_brief(exc)}")
            return set()
        open_drives = {c.drive_identity for c in every if c.purge is None and c.state is not ConnectionState.DISCONNECTED}
        return {c.drive_identity for c in every if c.purge is not None} - open_drives

    async def _owners_by_identity(self, user_id: str) -> Dict[str, DriveConnection]:
        """The user's live connections by drive identity (the first of two on one drive); empty when the read fails."""
        try:
            table = await self._connections.mounts(user_id)
        except Exception as exc:
            logger.warning(f"[DriveSearch] deleted-files search: mount lookup failed: {exc_brief(exc)}")
            return {}
        owners: Dict[str, DriveConnection] = {}
        for mount in table.mounts:
            owners.setdefault(mount.connection.drive_identity, mount.connection)
        return owners

    async def _archived_candidates(self, user_id: str, concepts: Sequence[Concept]) -> List[MirrorDoc]:
        """Archived transcript files matching every concept (strict AND over `archive_keys` and `name_keys`), newest
        first; with no concept at all the newest ten (§27.9.11)."""
        if self._mirror is None:
            return []
        if not concepts:
            newest = await self._mirror.archived_newest(user_id, ARCHIVE_QUERY_MAX)
            return [d for d in newest if d.kind == KIND_FILE][:10]
        keys = driver_keys(concepts)
        by_archive, by_name = await asyncio.gather(
            self._mirror.archived_by_keys(user_id, ARCHIVE_FAMILY, keys, ARCHIVE_QUERY_MAX),
            self._mirror.archived_by_keys(user_id, NAME_FAMILY, keys, ARCHIVE_QUERY_MAX))
        found: Dict[str, MirrorDoc] = {}
        for doc in (*by_archive, *by_name):
            if doc.kind == KIND_FILE and deleted_matches(concepts, set(doc.archive_keys) | set(doc.name_keys)):
                found[doc.key] = doc
        return sorted(found.values(), key=lambda d: (d.archived_at or _EPOCH, d.key), reverse=True)

    async def _verify_archived(self, conn: Optional[DriveConnection], doc: MirrorDoc,
                               checkable: bool) -> Tuple[bool, bool, bool]:
        """(keep, on the searched connection's drive, verified). One `get_change` of the mirror file: not found or
        deleted means the owner removed it, so it is not shown. A document of another drive (by drive identity,
        MULTI_DRIVE_RFC §10), or an unreachable drive, is shown unchecked."""
        if conn is None or (doc.drive_identity and doc.drive_identity != conn.drive_identity):
            return True, False, False
        if not checkable:
            return True, True, False
        try:
            change = await self._drive.get_change(conn.handle, doc.mirror_item_id)
        except DriveItemNotFoundError:
            return False, True, True
        except Exception as exc:
            logger.warning(f"[DriveSearch] deleted-files search: archive check failed: {exc_brief(exc)}")
            return True, True, False
        return (not change.deleted), True, True

    async def _stored(self, user_id: str, doc: MirrorDoc) -> Optional[Any]:
        if not doc.content_key:
            return None
        try:
            return await self._repo.get_transcript(user_id, doc.content_key)
        except Exception as exc:
            logger.warning(f"[DriveSearch] deleted-files search: store read failed: {exc_brief(exc)}")
            return None

    async def _mirror_chain(self, user_id: str, doc: MirrorDoc, roots: Mapping[str, str],
                            folders: Dict[str, Optional[MirrorDoc]]) -> Tuple[str, bool]:
        """The file's path in the bot's folder (`_Transcripts/Archive/<day>/…/<name>`), built from the ledger's
        `mirror_parent_id` chain, and whether the chain reached a root; a chain that breaks ends at what is known."""
        if self._mirror is None:
            return doc.mirror_name, False
        parts = [doc.mirror_name]
        parent = doc.mirror_parent_id
        complete = False
        for _ in range(_MIRROR_CHAIN_MAX):
            if not parent:
                break
            if parent in roots:
                parts.append(roots[parent])
                complete = True
                break
            if parent not in folders:
                folders[parent] = await self._mirror.by_mirror_item(user_id, parent)
            folder = folders[parent]
            if folder is None:
                break
            parts.append(folder.mirror_name)
            parent = folder.mirror_parent_id
        return "/".join(p for p in reversed(parts) if p), complete

    async def _mirror_path(self, user_id: str, doc: MirrorDoc, roots: Mapping[str, str],
                           folders: Dict[str, Optional[MirrorDoc]]) -> str:
        return (await self._mirror_chain(user_id, doc, roots, folders))[0]

    async def has_mirror_root(self, user_id: str) -> bool:
        """The user has a `_Transcripts` folder on some drive (the Cabinet's disclosure clause, Δ202)."""
        return self._mirror is not None and bool(await self._mirror.roots(user_id))

    async def _active_mirror_path(self, conn: DriveConnection, source_identity: str) -> str:
        """The path of a source recording's transcript file in the connection's own `_Transcripts` (its ledger key by
        the connection's drive identity and the source's identity, MULTI_DRIVE_RFC §10), for an open's cut note; ""
        without one (no mirror, no identity, no file yet, or a failed lookup: the note then names nothing)."""
        if self._mirror is None or not source_identity or not conn.drive_identity:
            return ""
        try:
            key = ledger_key(conn.user_id, KIND_FILE, conn.drive_identity, source_identity)
            doc = (await self._mirror.get_docs(conn.user_id, [key])).get(key)
            if doc is None or not doc.mirror_item_id or doc.state != MIRROR_ACTIVE:
                return ""
            roots = {r.root_item_id: r.root_name for r in await self._mirror.roots(conn.user_id)}
            return await self._mirror_path(conn.user_id, doc, roots, {})
        except Exception as exc:
            logger.warning(f"[DriveSearch] mirror path lookup failed: {exc_brief(exc)}")
            return ""

    async def archived_text(self, conn: DriveConnection, mirror_item_id: str, *, label: str = "", path: str = "",
                            file_text: Optional[Callable[[], Awaitable[str]]] = None) -> Optional[str]:
        """What opening a transcript file of the mirror returns (§27.9.11): `open_text` of the pinned store entry, capped
        at `OPEN_MAX_CHARS`, the cut note naming the file's path, inside the nonce wrapper under the
        reference reminder. With no store entry, `file_text` (the downloaded file) is capped the same way. None when
        the item is no mirror file (the caller opens it as any file), or the connection's deletion window is open (its
        store entries are not served). Speech is other people's: never logged."""
        if self._mirror is None or conn.pending_purge:
            return None
        doc = await self._mirror.by_mirror_item(conn.user_id, mirror_item_id)
        if doc is None or doc.kind != KIND_FILE:
            return None
        roots = {r.root_item_id: r.root_name for r in await self._mirror.roots(conn.user_id)}
        chain_path, complete = await self._mirror_chain(conn.user_id, doc, roots, {})
        # a broken ledger chain: the item's own path (the caller's: already canonical)
        mirror_path = self._shown(conn, chain_path) if complete else (path or self._shown(conn, chain_path))
        stored = await self._stored(conn.user_id, doc)
        body: Optional[str] = None
        if stored is not None:
            body = open_text(stored, max_chars=OPEN_MAX_CHARS, mirror_path=mirror_path) or None
        if body is None and file_text is not None:
            body = cap_plain_text(await file_text(), max_chars=OPEN_MAX_CHARS, path=mirror_path)
        if not body:
            return None
        wrapped = wrap_untrusted(f"{label}\n{body}" if label else body, nonce=self._nonce(),
                                 store=FileRefKind.DRIVE, ref=drive_ref.format(conn.ref_tag, mirror_item_id),
                                 label=path or mirror_path)
        return f"{REFERENCE_REMINDER}\n{wrapped}"

    async def _building(self, conn: DriveConnection, state: DriveSyncState) -> bool:
        """The set of items may be incomplete (§10.2): an epoch not idle, a first-seen or re-listing record
        due (class 2, RFC Δ18), or an unresolved record being resolved at CASCADE priority — limit-1 queries,
        never a counter. Edits and other cascades do not count; nor does an unresolved record waiting on a
        RETRY-class lookup or parked, or a parent that is never found would keep `building` true for good."""
        if state.epoch_phase is not EpochPhase.IDLE:
            return True
        if state.walking:      # a scope walk leaves the item set incomplete; never `has_pending_listing` (stays True for an inaccessible folder)
            return True
        first_seen, resolving = await asyncio.gather(
            self._repo.oldest_due_at(conn.scope, int(Priority.FIRST_SEEN)),
            self._repo.has_record_in(conn.scope, RecordState.UNRESOLVED, int(Priority.CASCADE)))
        return first_seen is not None or resolving

    async def _initial_build(self, conn: DriveConnection) -> InitialBuild:
        """The initial build of the connection's provider account (MULTI_DRIVE_RFC §10, D8), as the indexer reads it. A
        connection without an account is a programming error: logged at ERROR, and no initial build is reported."""
        account = conn.provider_account
        if account is None:
            logger.error(f"[DriveSearch] connection {conn.connection_id[:8]} of {conn.user_id[:8]} has no provider "
                         f"account: no initial build reported")
            return closed_initial(new_initial_build(), self._clock())
        return await self._repo.get_initial_build(conn.user_id, account.realm, account.subject)

    async def _unreadable_files(self, conn: DriveConnection) -> Tuple[UnreadableFile, ...]:
        """Up to CABINET_UNREADABLE_MAX files that could not be read, with the kind sets the indexer's counter uses
        (`_unread_counters`: recordings only while the kill switch and the connection's flag are both on). A failed read
        is logged and leaves the list empty: the rest of the status still returns."""
        media = {"transcribed": policy.TRANSCRIBED_KINDS} if self._transcribe_switch_on and conn.transcribe_enabled else {}
        try:
            records = await self._repo.unreadable_records(conn.scope, policy.ADMITTED_KINDS, policy.TRIAGED_KINDS,
                                                          limit=CABINET_UNREADABLE_MAX, **media)
        except Exception as exc:
            logger.warning("[DriveSearch] the unreadable files could not be listed: %s", exc_brief(exc))
            return ()
        return tuple(UnreadableFile(name=r.name, reason=unreadable_reason(r), web_url=r.web_url) for r in records)

    async def indexing_status(self, user_id: str, *, connection_id: Optional[str] = None) -> DriveIndexingStatus:
        """The Cabinet card (§6): counters, last sync, error category, index full, building, of the searched connection
        (stage 1: the primary; its own indexing switch), or with `connection_id` of that live connection (MULTI_DRIVE_RFC
        §11.7; absent or DISCONNECTED reads as no connection). Usage and the initial build stay the user's (§8, §10)."""
        conn = await self._searched(user_id) if connection_id is None else await self._live_connection(user_id,
                                                                                                        connection_id)
        state = await self._repo.get_sync_state(conn.scope) if conn is not None else None
        enabled = bool(conn is not None and conn.indexing_enabled)
        if conn is None or state is None:
            return DriveIndexingStatus(enabled=enabled, counters={}, building=enabled)
        now = self._clock()
        usage, build = await asyncio.gather(self._repo.get_model_usage(user_id, month_key(now)),
                                            self._initial_build(conn))
        unreadable_total = max(0, int(state.counters.get(UNREAD_COUNTER, 0))
                               - int(state.counters.get(NOT_READ_YET_COUNTER, 0)))
        unreadable = await self._unreadable_files(conn) if unreadable_total else ()
        return DriveIndexingStatus(
            unreadable=unreadable, unreadable_total=unreadable_total,
            awaiting_rebuild=MIGRATION_GATE_KEY not in state.applied_versions and not state.purging,
            enabled=enabled, counters=dict(state.counters), last_success_at=state.last_success_at,
            last_error=state.last_error.value if state.last_error else None, index_as_of=state.observed_as_of,
            index_full=int(state.counters.get("carded", 0)) >= MAX_CARD_RECORDS_PER_USER,
            building=enabled and (state.purging or not state.root_item_id or await self._building(conn, state)),
            access_lost_at=state.access_lost_at, purging=state.purging,
            readable_chunks=await self._repo.readable_chunk_total(conn.scope),
            # what each month's cap has paid: the initial build's dollars are its own line, never against a cap (XC-4)
            usd_month={c.value: usage.cap_usd(c.value) for c in UsageClass},
            # the transcription cap as the indexer applies it: the optional knob only lowers it (T-R3)
            usd_caps={**USD_CAPS, UsageClass.TRANSCRIBE.value: self._transcribe_cap},
            initial_build_spent_usd=build.spent_usd, initial_build_allowance_usd=build.allowance_usd,
            initial_build_closed=build.closed_at is not None,
            scope_removing=len([r for r in state.removing_roots if r != state.root_item_id]),
            scope_removing_outside=bool(state.root_item_id) and state.root_item_id in state.removing_roots,
            scope_walking=state.walking, scope_listed=state.walk_listed, scope_blocked=state.walk_blocked,
        )
