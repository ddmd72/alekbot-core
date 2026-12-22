"""
FirestoreDriveIndexRepository — DriveIndexRepository on Firestore (docs/10_rfcs/USER_DRIVE_INDEXING_RFC.md §4, §12.5).

Collections (env-prefixed through EnvironmentConfig):
    {prefix}drive_index_records   doc id record_doc_id(scope, item_id); every DriveIndexRecord field under its own
                                  name, plus `card_vector` (Vector, 768) and `has_card_vector` (bool, mirrors it).
                                  `inaccessible_notified_since` is the fan-out's: RECORD_FIELDS (the tick's writes and
                                  reads) leave it out, `set_inaccessible_notified` writes it with a field update and
                                  `inaccessible_records` reads it (§26.2, Δ54)
    {prefix}drive_index_chunks    doc id chunk_doc_id(scope, item_id, generation, index); every DriveChunk field
                                  under its own name, plus `vector` (Vector, 768) (§3.3, §24.6)
    {prefix}drive_sync_state      doc id sync_state_doc_id(scope) (the connection id); every DriveSyncState field
    {prefix}drive_index_hints     doc id chunk_doc_id(...) of the chunk; every DriveHintDoc field (items as maps), plus
                                  `hint_vector` (Vector, 768) (Search v2, §25.2.2)
    {prefix}drive_model_usage     `{user_id}:{YYYY-MM}` (per-class dollars, fallback, calls, daily map, `expires_at` for
                                  the TTL) and `initial_build_doc_id(user_id, realm, subject)` (the initial build, one
                                  per provider account, MULTI_DRIVE_RFC §10); no purge deletes them (§25.4.5)

Connection scope (MULTI_DRIVE_RFC §8, E8, I3): records, chunks, hints, the sync state, transcript jobs (with their window
results) and batches are keyed `{connection_id}:…` and carry `user_id` and `connection_id`; every query filters
`connection_id` (the composite and vector indexes have its twin, P1b-6). A document read whose stored `user_id` is not the
scope's is dropped and logged at ERROR; a write whose object carries no connection id is a ValueError before any write.
Aggregation counts cannot read a field, so they rest on the connection id alone (random, never reused across users). The
transcript store, the usage months and the initial builds are user-scoped.

Search v2 (§25.13.1): stream reads project the lean fields only (RECORD_LEAN_FIELDS, CHUNK_LEAN_FIELDS,
HINT_LEAN_FIELDS); a key list is cut at 30 values and a kind is one `==` (a family is the caller's post-filter); every
document write goes in batches of at most RECORD_WRITE_BATCH documents and WRITE_BATCH_BYTES estimated bytes; every batch
delete goes through `_delete_refs`, which halves a batch Firestore rejects as too big (InvalidArgument).

Reference semantics: InMemoryDriveIndexRepository. The deliberate differences are Firestore's own:
    - `due_records` reads one query per priority class (0..4) and stops when the page is full, so every query
      orders by its own inequality field first. A record due without a priority would never be returned, so
      `upsert_records` refuses it (ValueError), as the in-memory repository does.
    - `lowest_ranked_carded` has no `state` filter: a `deleting` record carries no card (the planner drops it),
      so it never has `has_card_vector == True`.
    - ties the port does not order (`filter_records`, `card_capped`, `records_seen_before`) break on the doc id.

Writes:
    - A record write is `set(doc, merge=[every record field])`: each listed top-level field is replaced whole (a
      nested map such as `facets` loses stale keys), and the fields not listed — `card_vector` and its mirror — are
      kept. A given vector adds both to the merge list; a record with has_card=False lists them with DELETE_FIELD.
    - `create_sync_state_if_absent` is a document `create()`: AlreadyExists means a state is there, nothing written.
    - `save_sync_state` merges every state field except the fan-out flags (`_FLAGS`: `stale_alerted`,
      `reconnect_notified`, the alert flags and R1's `disconnected_by_user_at`); only `update_sync_flags` writes them,
      with `update`, so a missing state stays missing.
    - `save_sync_state` never writes `lease_owner`/`lease_until` either: the lease is taken and released in
      transactions by `acquire_lease`/`release_lease` only (a creating `acquire_lease` writes it with the new
      state). A tick that outlived its lease would otherwise write it back and then release the new holder's.
    - `save_sync_state` and `delete_sync_state` (a purge, the whole document, the lease with it) run in a
      transaction that reads `lease_owner` first and writes only when it is the caller's `owner` (None for a missing
      document); otherwise LeaseLost and nothing is written (§7.1 fencing).

Vectors: record queries, `get_records` and `find_nearest_cards` project the record fields, so they never load
`card_vector`; only `card_vectors` reads it (its purpose). The kNN projection lists `card_distance` as well. Chunk
reads likewise project the chunk fields (`chunk_distance` with the kNN); only `get_chunks_with_vectors` reads `vector`.
The two search streams (`find_nearest_chunks`, `find_chunks_by_term`) leave out `text`, `content_terms` and the v2
chunk keys (`word_keys`, `keys_version`) as well: a widened page is up to FETCH_MAX chunks, and windows are read by id
with `get_chunks`.
Chunk reads are never fenced: the search service compares each chunk's generation with its record (§7.4).
Errors: Firestore's transient errors (DeadlineExceeded, ServiceUnavailable, InternalServerError, Aborted,
ResourceExhausted) and FailedPrecondition (a composite index missing or still building, logged ERROR) leave every
public method as DriveIndexStoreUnavailable, which the tick treats as systemic (§8.2); any other error keeps its type.
Datetimes come back as plain tz-aware UTC datetimes, never DatetimeWithNanoseconds (see
firestore_credential_store.py: `.replace()` on one breaks write-back).
"""
from __future__ import annotations

import asyncio
import functools
import inspect
import uuid
from dataclasses import fields, is_dataclass, replace
from datetime import date, datetime, timezone
from enum import Enum
from typing import AbstractSet, Any, Callable, Dict, FrozenSet, List, Mapping, Optional, Sequence, Tuple, TypeVar, Union

from google.api_core.exceptions import (
    Aborted, AlreadyExists, DeadlineExceeded, FailedPrecondition, InternalServerError, InvalidArgument, NotFound,
    ResourceExhausted, ServiceUnavailable,
)
from google.cloud import firestore
from google.cloud.firestore import FieldFilter
from google.cloud.firestore_v1.base_vector_query import DistanceMeasure
from google.cloud.firestore_v1.field_path import FieldPath
from google.cloud.firestore_v1.vector import Vector

from ..config.environment import EnvironmentConfig
from ..domain.connection_scope import ConnectionScope
from ..domain.drive_cap_alert import CapCounts
from ..domain.drive_content_identity import ContentIdentity
from ..domain.drive_media_facts import DriveMediaFacts
from ..domain.drive_enrichment import (
    DriveHintDoc, DriveProfile, EnrichJob, GradedValue, HintItem, InitialBuild, JobState, KeyValue, ModelUsageMonth,
    PhotoObject, ProfileDate, ProfileEntity, UsageClass,
)
from ..domain.reconnect_policy import Cleared
from ..domain.drive_index import (
    ContentClass, DocumentBrief, DriveChunk, DriveIndexRecord, DriveIndexStoreUnavailable, DriveSyncState, EpochPhase,
    ErrorCategory, LeaseLost, Priority, Reason, RecordState, Scope, TriageVerdict, chunk_doc_id, record_doc_id,
    sync_state_doc_id,
)
from ..domain.drive_note_check import NoteCheck
from ..domain.drive_index_lean import (
    RECORD_LEAN_FIELDS, ChunkId, DriveChunkLean, DriveHintLean, DriveRecordLean, lean_of,
)
from ..domain.drive_index_params import (
    CONCEPT_KEYS_MAX, KEYED_DELETE_BATCH, KNN_ITEM_IDS_MAX, NAME_QUERY_KEYS_MAX, RECORD_WRITE_BATCH,
    TRANSCRIPT_DOC_BYTES, WRITE_BATCH_BYTES,
)
from ..domain.drive_transcript import (
    RETAINED_DISCONNECT, JobWindow, Segment, StitchedTranscript, StoredTranscript, TranscriptBatch, TranscriptJob, WindowSpec,
    WINDOW_STATES, WindowTranscript, batch_url_fields, job_url_fields, normalized_batch, transcript_batch_doc_id,
    transcript_doc_id, transcript_job_doc_id,
)
from ..domain.drive_usage import (
    closed_initial, initial_build_doc_id, new_initial_build, reserved_field, spent_initial, usage_doc_id,
    usage_expires_at,
)
from ..ports.drive_index_repository import DriveIndexRepository
from ..utils.logger import exc_brief, logger
from ..utils.firestore_transaction import run_transaction

CARD_VECTOR = "card_vector"
HAS_CARD_VECTOR = "has_card_vector"
CARD_DISTANCE = "card_distance"
CHUNK_VECTOR = "vector"
CHUNK_DISTANCE = "chunk_distance"
_TS_MIN = datetime(1, 1, 1, tzinfo=timezone.utc)   # Firestore's smallest timestamp: `>=` it excludes nulls
_FLAGS = ("stale_alerted", "reconnect_notified", "migration_alerted", "stall_alerted",
          "card_cap_alerted", "chunk_cap_alerted", "disconnected_by_user_at")
_LEASE = ("lease_owner", "lease_until")
IN_VALUES_MAX = 30                                  # Firestore `in` limit (and the disjunction limit per query)
# metadata_only reasons that leave an admitted document unread (drive_search.is_unread, §10.2)
UNREAD_REASONS: Tuple[Reason, ...] = (Reason.TOO_LARGE, Reason.NO_TEXT, Reason.MACHINE_TEXT, Reason.USER_CHUNK_CAP)
# The fan-out's own record field (§26.2, Δ54): the tick merges whole records, so a field in its writes would be cleared by
# any stale snapshot and the notice repeated. Like the sync state's fan-out flags, it is outside RECORD_FIELDS.
RECORD_FANOUT_FIELDS: Tuple[str, ...] = ("inaccessible_notified_since",)
RECORD_FIELDS: Tuple[str, ...] = tuple(f.name for f in fields(DriveIndexRecord) if f.name not in RECORD_FANOUT_FIELDS)
_ALL_RECORD_FIELDS: Tuple[str, ...] = RECORD_FIELDS + RECORD_FANOUT_FIELDS
# What the tick and the fan-out read of a marked record (§26.2, reviews of S1): the tick's counters
# (drive_access.access_counts, which reads drive_search.is_not_read_yet) and parent map; the fan-out's notice
# (drive_access.notice_batch, and notice_paths, whose resolve_chain needs scope and state to see the record)
ACCESS_MARK_FIELDS: Tuple[str, ...] = (
    "user_id", "item_id", "parent_id", "name", "is_folder", "kind", "scope", "state", "reason", "indexed_generation",
    "card_capped", "triage_verdict", "inaccessible_since", "inaccessible_notified_since")
# What the Cabinet's unreadable list reads of a record (USER_DRIVE_INDEXING_RFC §6): the name, why and where to open it;
# `user_id` for I3
UNREADABLE_FIELDS: Tuple[str, ...] = ("user_id", "item_id", "name", "is_folder", "kind", "state", "reason", "web_url")
CHUNK_FIELDS: Tuple[str, ...] = tuple(f.name for f in fields(DriveChunk))
# search streams (port): no text (windows read it by id) and no content_terms (up to 256 per chunk; the term stream
# knows its term from its own query, review D-M3)
# Search v2 chunk keys (§25.2.2) are not read by the v1 streams either (§25.13.3: no keys): up to 900 per chunk
CHUNK_KEY_FIELDS: Tuple[str, ...] = ("word_keys", "keys_version")
STREAM_FIELDS: Tuple[str, ...] = tuple(name for name in CHUNK_FIELDS
                                       if name not in ("text", "content_terms") + CHUNK_KEY_FIELDS)
_DOC_FIELDS: Tuple[str, ...] = tuple(f.name for f in fields(DriveSyncState) if f.name not in _FLAGS)
# Search v2 lean projections (§25.13.3): streams read no text, no keys, no vector, no hint items
CHUNK_LEAN_FIELDS: Tuple[str, ...] = tuple(f.name for f in fields(DriveChunkLean))
HINT_FIELDS: Tuple[str, ...] = tuple(f.name for f in fields(DriveHintDoc))
HINT_LEAN_FIELDS: Tuple[str, ...] = tuple(f.name for f in fields(DriveHintLean))
HINT_VECTOR = "hint_vector"
HINT_DISTANCE = "hint_distance"
USAGE_EXPIRES_AT = "expires_at"                     # the TTL field of a month's usage document (§25.4.5)
USAGE_USD_FIELDS: Tuple[str, ...] = tuple(f"{c.value}_usd" for c in UsageClass)
USAGE_INITIAL_FIELDS: Tuple[str, ...] = tuple(f"{c.value}_initial_usd" for c in UsageClass)
USAGE_RESERVED_FIELDS: Tuple[str, ...] = tuple(f.name for f in fields(ModelUsageMonth)
                                               if f.name.endswith("_reserved_usd"))
STATE_FIELDS: Tuple[str, ...] = tuple(name for name in _DOC_FIELDS if name not in _LEASE)   # save_sync_state's


# -- serialization ------------------------------------------------------------------------------

def _plain(value: Any) -> Any:
    """Firestore-encodable copy: dataclasses (a brief, a profile, photo objects) as maps, enums as values, mappings as
    dicts, tuples as lists (recursively), a `date` (a profile date, Firestore has no date type) as "YYYY-MM-DD"."""
    if is_dataclass(value) and not isinstance(value, type):
        return {f.name: _plain(getattr(value, f.name)) for f in fields(value)}
    if isinstance(value, date) and not isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Mapping):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


def _dt(value: Any) -> Optional[datetime]:
    """A stored timestamp as a plain tz-aware UTC datetime (never DatetimeWithNanoseconds)."""
    if value is None:
        return None
    plain = datetime(value.year, value.month, value.day, value.hour, value.minute, value.second,
                     value.microsecond, tzinfo=value.tzinfo or timezone.utc)
    return plain.astimezone(timezone.utc)


def _optional(cast: Callable[[Any], Any]) -> Callable[[Any], Any]:
    return lambda v: None if v is None else cast(v)


def _int_map(value: Any) -> Dict[str, int]:
    return {str(k): int(v) for k, v in (value or {}).items()}


def _brief(value: Any) -> Optional[DocumentBrief]:
    if not value:
        return None
    return DocumentBrief(doc_type=value.get("doc_type", ""), description=value.get("description", ""),
                         doc_date=_dt(value.get("doc_date")), parties=tuple(value.get("parties") or ()),
                         amount=value.get("amount", ""), date_grade=value.get("date_grade", ""))


def _strs(value: Any) -> Tuple[str, ...]:
    return tuple(str(v) for v in (value or ()))


def _photo_objects(value: Any) -> Tuple[PhotoObject, ...]:
    return tuple(PhotoObject(name=v.get("name", ""), forms=_strs(v.get("forms"))) for v in (value or ()))


def _profile(value: Any) -> Optional[DriveProfile]:
    """A stored profile (§25.2.1); missing lists read as empty, so a later field added to the profile reads back."""
    if not value:
        return None
    return DriveProfile(
        title=value.get("title", ""), what_it_is=value.get("what_it_is", ""), language=value.get("language", ""),
        doc_type=value.get("doc_type", ""), life_domains=_strs(value.get("life_domains")),
        dates=tuple(ProfileDate(label=d.get("label", ""), iso=date.fromisoformat(d["iso"]),
                                  printed=d.get("printed", ""))
                    for d in value.get("dates") or ()),
        entities=tuple(ProfileEntity(name=e.get("name", ""), type=e.get("type", ""), printed=e.get("printed", ""),
                                     forms=_strs(e.get("forms")), found=_strs(e.get("found")))
                       for e in value.get("entities") or ()),
        key_values=tuple(KeyValue(label=k.get("label", ""), printed=k.get("printed", ""),
                                  canonical=k.get("canonical", "")) for k in value.get("key_values") or ()),
        topics=_strs(value.get("topics")), topics_native=_strs(value.get("topics_native")),
        topic_words=_strs(value.get("topic_words")), label_words=_strs(value.get("label_words")),
        domain_words=_strs(value.get("domain_words")), validity_words=_strs(value.get("validity_words")),
        graded=tuple(GradedValue(field=g.get("field", ""), value=g.get("value", ""), grade=g.get("grade", ""),
                                 seen_as=g.get("seen_as", "")) for g in value.get("graded") or ()))


def _dt_map(value: Any) -> Dict[str, datetime]:
    return {str(k): v for k, v in ((k, _dt(v)) for k, v in (value or {}).items()) if v is not None}


def _note_checks(value: Any) -> Tuple[NoteCheck, ...]:
    """The owner-notes archive checks (DRIVE_FILE_NOTES_RFC §3.4): a list of maps, `last_seen_at` a timestamp."""
    return tuple(NoteCheck(note_id=str(v.get("note_id", "")), item_id=str(v.get("item_id", "")),
                           why=str(v.get("why", "")), last_seen_at=_dt(v.get("last_seen_at")))
                 for v in (value or ()) if v.get("note_id") and v.get("item_id"))


_RECORD_READERS: Dict[str, Callable[[Any], Any]] = {
    "facets": lambda v: dict(v or {}),
    "content_class": ContentClass,
    "scope": Scope,
    "state": RecordState,
    "reason": _optional(Reason),
    "modified_at": _dt, "fs_modified_at": _dt, "effective_date": _dt,
    "dirty_since": _dt, "due_at": _dt, "attempt_started_at": _dt, "defer_until": _dt, "model_read_at": _dt,
    "name_tokens": lambda v: tuple(v or ()),
    "priority": _optional(int), "defer_priority": _optional(int),
    "brief": _brief,
    "triage_verdict": _optional(TriageVerdict),
    # Search v2 (§25.2.1)
    "profile": _profile, "photo_objects": _photo_objects,
    "valid_until": _dt, "profile_defer_until": _dt, "passages_defer_until": _dt, "passages_done_at": _dt,
    "enrich_wake_at": _dt,
    "about_keys": _strs, "place_forms": _strs, "photo_scene_labels": _strs,
    "passages_generation": _optional(int),
    # §26.2 (D33)
    "inaccessible_since": _dt, "inaccessible_checked_at": _dt, "inaccessible_notified_since": _dt,
    # §27 (transcripts)
    "transcript_wake_at": _dt, "transcript_languages": _strs, "transcript_hold": _optional(str),
    "mirror_retry_at": _dt,       # §27.9.4
    "owner_life_areas": _strs,    # DRIVE_FILE_NOTES_RFC §3.3
    # MULTI_DRIVE_RFC §7.2 (slice 1b): the typed shapes, stored as maps
    "media": DriveMediaFacts.from_dict, "content_identity": ContentIdentity.from_stored,
}

_STATE_READERS: Dict[str, Callable[[Any], Any]] = {
    "epoch_phase": EpochPhase,
    "last_error": _optional(ErrorCategory),
    "purging": bool, "systemic_failures": int, "created_at": _dt,
    "applied_versions": _int_map, "target_versions": _int_map, "counters": _int_map,
    "round_started_at": _dt, "lease_until": _dt, "continuation_enqueued_at": _dt,
    "observed_as_of": _dt, "access_lost_at": _dt, "last_success_at": _dt,
    "stale_alerted": bool, "reconnect_notified": bool,
    "model_backoff_until": _dt, "model_failures": int, "model_pages_used": int, "triage_images_used": int,
    "model_backoff_by_agent": _dt_map,
    "described_count": int, "described_grew_at": _dt,
    "migration_alerted": bool, "stall_alerted": bool,
    "card_cap_alerted": bool, "chunk_cap_alerted": bool,
    "disconnected_by_user_at": _dt,   # R1 (SECRETS_AT_REST_RFC §6.2 F1), a fan-out flag
    "purge_keep_transcripts": bool,
    # DRIVE_FILE_NOTES_RFC §3.4: the notes step's watermark pair, pass end and space-pass cursor
    "notes_applied_at": _dt, "notes_scanned_at": _dt, "notes_space_at": _dt, "notes_paging": bool,
    "notes_tick_at": _dt,
    "notes_merge_version": int,
    # owner notes (DRIVE_FILE_NOTES_RFC §3.4, §7.4)
    "note_checks": _note_checks, "notes_audited_at": _dt, "notes_audit_after_at": _dt, "notes_audit_after_id": str,
    # DRIVE_SCOPE_WALK_RFC §5.2: Firestore returns arrays as lists; the state keeps tuples
    "applied_roots": _strs, "removing_roots": _strs,
    "applied_whole": bool, "ancestry_dirty": bool, "walking": bool, "walk_listed": int, "walk_blocked": int,
    "top_level_cursor": str, "top_level_unclean": bool, "diff_parents": _strs, "skeleton_cursor": str,
}


def record_to_doc(rec: DriveIndexRecord) -> Dict[str, Any]:
    """Every record field the tick writes, under its own name; the vector is not part of the record, and neither is the
    fan-out's `inaccessible_notified_since` (RECORD_FANOUT_FIELDS, Δ54)."""
    return {name: _plain(getattr(rec, name)) for name in RECORD_FIELDS}


def record_from_doc(data: Mapping[str, Any]) -> DriveIndexRecord:
    """Missing fields take the dataclass default (schema growth); vector and extra fields are ignored."""
    kwargs = {name: _RECORD_READERS.get(name, lambda v: v)(data[name]) for name in _ALL_RECORD_FIELDS if name in data}
    return DriveIndexRecord(**kwargs)


def state_to_doc(state: DriveSyncState) -> Dict[str, Any]:
    """Every state field except the fan-out flags (their only writer is update_sync_flags). Includes the lease,
    which only a creating `acquire_lease` writes from here; `save_sync_state` sends just STATE_FIELDS."""
    return {name: _plain(getattr(state, name)) for name in _DOC_FIELDS}


def state_from_doc(user_id: str, data: Mapping[str, Any]) -> DriveSyncState:
    kwargs = {name: _STATE_READERS.get(name, lambda v: v)(data[name])
              for f in fields(DriveSyncState) if (name := f.name) in data and name != "user_id"}
    return DriveSyncState(user_id=user_id, **kwargs)


def chunk_to_doc(chunk: DriveChunk) -> Dict[str, Any]:
    """Every chunk field under its own name; the vector is not part of the chunk."""
    return {name: _plain(getattr(chunk, name)) for name in CHUNK_FIELDS}


def chunk_from_doc(data: Mapping[str, Any]) -> DriveChunk:
    """Vector, distance and extra fields are ignored."""
    return DriveChunk(user_id=data["user_id"], item_id=data["item_id"], generation=int(data["generation"]),
                      index=int(data["index"]), text=data.get("text", ""), char_start=int(data.get("char_start", 0)),
                      char_end=int(data.get("char_end", 0)), kind=data.get("kind", ""),
                      content_terms=tuple(data.get("content_terms") or ()),
                      word_keys=tuple(data.get("word_keys") or ()), keys_version=int(data.get("keys_version", 0)),
                      connection_id=data.get("connection_id", ""))


def chunk_lean_from_doc(data: Mapping[str, Any]) -> DriveChunkLean:
    return DriveChunkLean(user_id=data["user_id"], item_id=data["item_id"], generation=int(data["generation"]),
                          index=int(data["index"]), kind=data.get("kind", ""))


def lean_record_from_doc(data: Mapping[str, Any]) -> DriveRecordLean:
    """A record read with RECORD_LEAN_FIELDS (or whole): the same readers as `record_from_doc` (the projection has no
    `user_id`; the lean record has none either)."""
    return lean_of(record_from_doc({"user_id": "", **data}))


def hint_to_doc(doc: DriveHintDoc) -> Dict[str, Any]:
    """Every hint-document field under its own name (`items` as maps); the vector is not part of the document."""
    return {name: _plain(getattr(doc, name)) for name in HINT_FIELDS}


def _hint_items(value: Any) -> Tuple[HintItem, ...]:
    return tuple(HintItem(text=v.get("text", ""), type=v.get("type", ""), evidence=v.get("evidence", ""),
                          evidence_start=int(v.get("evidence_start", -1)), evidence_end=int(v.get("evidence_end", -1)))
                 for v in (value or ()))


def hint_from_doc(data: Mapping[str, Any]) -> DriveHintDoc:
    """Vector, distance and extra fields are ignored."""
    return DriveHintDoc(user_id=data["user_id"], item_id=data["item_id"], generation=int(data["generation"]),
                        index=int(data["index"]), kind=data.get("kind", ""),
                        chunk_text_hash=data.get("chunk_text_hash", ""), items=_hint_items(data.get("items")),
                        hint_keys=_strs(data.get("hint_keys")), passages_version=int(data.get("passages_version", 0)),
                        connection_id=data.get("connection_id", ""))


def hint_lean_from_doc(data: Mapping[str, Any]) -> DriveHintLean:
    return DriveHintLean(user_id=data["user_id"], item_id=data["item_id"], generation=int(data["generation"]),
                         index=int(data["index"]), kind=data.get("kind", ""), hint_keys=_strs(data.get("hint_keys")))


def usage_from_doc(data: Mapping[str, Any]) -> ModelUsageMonth:
    """A month's usage document; a class or a day never written reads as zero."""
    daily = {str(day): (float((v or {}).get("total_usd", 0.0)), float((v or {}).get("fallback_usd", 0.0)))
             for day, v in (data.get("daily") or {}).items()}
    return ModelUsageMonth(**{name: float(data.get(name, 0.0))
                              for name in (*USAGE_USD_FIELDS, *USAGE_INITIAL_FIELDS, *USAGE_RESERVED_FIELDS)},
                           fallback_usd=float(data.get("fallback_usd", 0.0)), calls=int(data.get("calls", 0)),
                           daily=daily, fallback_alerted_day=str(data.get("fallback_alerted_day") or ""))


def initial_to_doc(user_id: str, build: InitialBuild) -> Dict[str, Any]:
    return {"user_id": user_id, "allowance_usd": build.allowance_usd, "spent_usd": build.spent_usd,
            "opened_at": build.opened_at, "closed_at": build.closed_at}


def initial_from_doc(data: Mapping[str, Any]) -> InitialBuild:
    allowance = data.get("allowance_usd")
    return InitialBuild(allowance_usd=new_initial_build().allowance_usd if allowance is None else float(allowance),
                        spent_usd=float(data.get("spent_usd", 0.0)), opened_at=_dt(data.get("opened_at")),
                        closed_at=_dt(data.get("closed_at")))


# -- transcripts (§27.3-§27.5, §27.8 b) -------------------------------------------------------------------------------
# Hand-written codecs: the job's windows are flat maps (the spec's fields beside the state), and no field of any of
# these documents is a URL (§27.4): `file_ref` is the provider's file NAME (`files/<id>`).

def _segment_to_doc(seg: Segment) -> Dict[str, Any]:
    doc: Dict[str, Any] = {"start_s": seg.start_s, "speaker": seg.speaker, "text": seg.text}
    if seg.interpolated:
        doc["interpolated"] = True
    if seg.gap:
        doc["gap"] = True
    return doc


def _segment_from_doc(data: Mapping[str, Any]) -> Segment:
    speaker = data.get("speaker")
    return Segment(start_s=float(data.get("start_s", 0.0)), speaker=None if speaker is None else int(speaker),
                   text=data.get("text", ""), interpolated=bool(data.get("interpolated", False)),
                   gap=bool(data.get("gap", False)))


def _window_to_doc(window: JobWindow) -> Dict[str, Any]:
    return {"index": window.spec.index, "start_s": window.spec.start_s, "duration_s": window.spec.duration_s,
            "state": window.state, "file_ref": window.file_ref, "request_key": window.request_key,
            "attempts": window.attempts, "time_resubmits": window.time_resubmits,
            "interp_resubmits": window.interp_resubmits,
            "coverage_resubmits": window.coverage_resubmits, "gap": window.gap, "batch_name": window.batch_name,
            "files_expire_at": window.files_expire_at, "reupload_used": window.reupload_used,
            "batch_resubmits": window.batch_resubmits, "refused": window.refused,
            "lost_purchases": window.lost_purchases, "accepted_short": window.accepted_short}


def _window_from_doc(data: Mapping[str, Any]) -> JobWindow:
    if data.get("state", "extracted") not in WINDOW_STATES:
        logger.error(f"[DriveIndex] transcript job window {data.get('index')}: unknown state {data.get('state')!r}")
        raise ValueError(f"unknown window state {data.get('state')!r}")
    return JobWindow(
        spec=WindowSpec(index=int(data["index"]), start_s=float(data.get("start_s", 0.0)),
                        duration_s=float(data.get("duration_s", 0.0))),
        state=data.get("state", "extracted"), file_ref=data.get("file_ref", ""),
        request_key=data.get("request_key", ""), attempts=int(data.get("attempts", 0)),
        time_resubmits=int(data.get("time_resubmits", 0)), interp_resubmits=int(data.get("interp_resubmits", 0)),
        coverage_resubmits=int(data.get("coverage_resubmits", 0)),
        gap=bool(data.get("gap", False)), batch_name=data.get("batch_name", ""),
        files_expire_at=_dt(data.get("files_expire_at")), reupload_used=bool(data.get("reupload_used", False)),
        batch_resubmits=int(data.get("batch_resubmits", 0)), refused=bool(data.get("refused", False)),
        lost_purchases=int(data.get("lost_purchases", 0)), accepted_short=bool(data.get("accepted_short", False)))


def job_to_doc(job: TranscriptJob) -> Dict[str, Any]:
    return {"user_id": job.user_id, "item_id": job.item_id, "content_key": job.content_key,
            "content_version": job.content_version, "duration_s": job.duration_s,
            "windows": [_window_to_doc(w) for w in job.windows], "batch_name": job.batch_name,
            "files_expire_at": job.files_expire_at, "reserved_usd": job.reserved_usd,
            "reserved_month": job.reserved_month, "transcribed_at": job.transcribed_at,
            "connection_id": job.connection_id}


def job_from_doc(data: Mapping[str, Any]) -> TranscriptJob:
    return TranscriptJob(
        user_id=data["user_id"], item_id=data["item_id"], content_key=data.get("content_key", ""),
        content_version=int(data.get("content_version", 0)), duration_s=float(data.get("duration_s", 0.0)),
        windows=tuple(_window_from_doc(w) for w in data.get("windows") or ()), batch_name=data.get("batch_name", ""),
        files_expire_at=_dt(data.get("files_expire_at")), reserved_usd=float(data.get("reserved_usd", 0.0)),
        reserved_month=data.get("reserved_month", ""), transcribed_at=_dt(data.get("transcribed_at")),
        connection_id=data.get("connection_id", ""))


def window_result_to_doc(scope: ConnectionScope, item_id: str, index: int, result: WindowTranscript) -> Dict[str, Any]:
    """`connection_id` beside `user_id`: the purge's collection-group sweep of the windows filters it (§8)."""
    return {"user_id": scope.user_id, "connection_id": scope.connection_id, "item_id": item_id, "index": index,
            "language_codes": list(result.language_codes),
            "speakers": result.speakers, "no_speech": result.no_speech,
            "segments": [_segment_to_doc(s) for s in result.segments]}


def window_result_from_doc(data: Mapping[str, Any]) -> WindowTranscript:
    return WindowTranscript(language_codes=_strs(data.get("language_codes")), speakers=int(data.get("speakers", 0)),
                            no_speech=bool(data.get("no_speech", False)),
                            segments=tuple(_segment_from_doc(s) for s in data.get("segments") or ()))


def batch_to_doc(batch: TranscriptBatch) -> Dict[str, Any]:
    return {"user_id": batch.user_id, "name": batch.name, "request_keys": list(batch.request_keys),
            "submitted_at": batch.submitted_at, "last_polled_at": batch.last_polled_at,
            "reserved_usd": batch.reserved_usd, "reserved_month": batch.reserved_month, "state": batch.state,
            "created_at": batch.created_at, "next_poll_at": batch.next_poll_at, "kind": batch.kind,
            "booked_at": batch.booked_at, "display_name": batch.display_name, "provider_name": batch.provider_name,
            "lookups": batch.lookups, "connection_id": batch.connection_id}


def batch_from_doc(data: Mapping[str, Any]) -> TranscriptBatch:
    return TranscriptBatch(
        name=data["name"], user_id=data["user_id"], request_keys=_strs(data.get("request_keys")),
        submitted_at=_dt(data.get("submitted_at")), last_polled_at=_dt(data.get("last_polled_at")),
        reserved_usd=float(data.get("reserved_usd", 0.0)), reserved_month=data.get("reserved_month", ""),
        state=data.get("state", "submitted"), created_at=_dt(data.get("created_at")),
        next_poll_at=_dt(data.get("next_poll_at")), kind=data.get("kind", "transcribe"),
        booked_at=_dt(data.get("booked_at")), display_name=data.get("display_name", ""),
        provider_name=data.get("provider_name", ""), lookups=int(data.get("lookups", 0)),
        connection_id=data.get("connection_id", ""))


def transcript_head_to_doc(user_id: str, stored: StoredTranscript, parts: int) -> Dict[str, Any]:
    """The store's head document WITHOUT the segments (they ride inline or in `parts/{n}`, see `put_transcript`)."""
    t = stored.transcript
    return {"user_id": user_id, "content_key": stored.content_key, "stub": stored.stub, "summary": stored.summary,
            "summary_language": stored.summary_language, "transcribe_version": stored.transcribe_version,
            "render_version": stored.render_version, "summary_version": stored.summary_version,
            "last_used_at": stored.last_used_at, "has_transcript": t is not None, "parts": parts,
            "language_codes": list(t.language_codes) if t else [], "speakers": t.speakers if t else 0,
            "duration_s": t.duration_s if t else 0.0, "uncertain_seam": bool(t and t.uncertain_seam),
            "truncated": bool(t and t.truncated),
            # I8 (MULTI_DRIVE_RFC §10): a put keeps the retention the stored transcript carries
            "retained_at": stored.retained_at, "retained_reason": stored.retained_reason}


def transcript_from_doc(head: Mapping[str, Any], segments: Sequence[Mapping[str, Any]]) -> StoredTranscript:
    transcript: Optional[StitchedTranscript] = None
    if head.get("has_transcript"):
        transcript = StitchedTranscript(
            segments=tuple(_segment_from_doc(s) for s in segments), language_codes=_strs(head.get("language_codes")),
            speakers=int(head.get("speakers", 0)), duration_s=float(head.get("duration_s", 0.0)),
            uncertain_seam=bool(head.get("uncertain_seam", False)), truncated=bool(head.get("truncated", False)))
    return StoredTranscript(
        content_key=head["content_key"], transcript=transcript, stub=head.get("stub", ""),
        summary=head.get("summary", ""), summary_language=head.get("summary_language", ""),
        transcribe_version=int(head.get("transcribe_version", 0)), render_version=int(head.get("render_version", 0)),
        summary_version=int(head.get("summary_version", 0)), last_used_at=_dt(head.get("last_used_at")),
        retained_at=_dt(head.get("retained_at")), retained_reason=head.get("retained_reason", "") or "")


_PART_MARGIN_BYTES = 4_096      # a part's own fields and the document name, on top of its segments' estimate


def _refuse_urls(kind: str, fields: Sequence[str]) -> None:
    """§27.4: no URL is persisted. Logs the field names (never the values) and refuses the write."""
    if fields:
        logger.error(f"[DriveIndex] transcript {kind} refused: URL-like value in {', '.join(fields)}")
        raise ValueError(f"transcript {kind} holds a URL in {', '.join(fields)}")


def split_segments(segments: Sequence[Mapping[str, Any]], limit: int) -> List[List[Mapping[str, Any]]]:
    """Consecutive runs of encoded segments, each estimated at most `limit` bytes (one segment over it goes alone)."""
    parts: List[List[Mapping[str, Any]]] = []
    current: List[Mapping[str, Any]] = []
    used = 0
    for seg in segments:
        size = stored_bytes(seg)
        if current and used + size > limit:
            parts.append(current)
            current, used = [], 0
        current.append(seg)
        used += size
    if current:
        parts.append(current)
    return parts


def _query_keys(keys: Sequence[str], method: str) -> List[str]:
    """The distinct keys of one `array_contains_any`, in order. More than CONCEPT_KEYS_MAX (Firestore's limit of 30
    values and 30 disjunctions per query) is refused, logged, never cut: a cut key is a file lost without a trace.
    The caller splits its lists (§25.5.1)."""
    wanted = list(dict.fromkeys(keys))
    if len(wanted) > CONCEPT_KEYS_MAX:
        logger.error(f"[DriveIndex] {method} refused: {len(wanted)} distinct keys, at most {CONCEPT_KEYS_MAX}")
        raise ValueError(f"{method}: {len(wanted)} distinct keys, at most {CONCEPT_KEYS_MAX}")
    return wanted


def _knn_item_ids(item_ids: Sequence[str], method: str) -> List[str]:
    """The distinct item ids of one scoped kNN (`item_id in [...]`), in order. More than KNN_ITEM_IDS_MAX (Firestore's
    `in` limit) is refused, logged, never cut: the caller batches (RFC Δ246)."""
    wanted = list(dict.fromkeys(item_ids))
    if len(wanted) > KNN_ITEM_IDS_MAX:
        logger.error(f"[DriveIndex] {method} refused: {len(wanted)} distinct item ids, at most {KNN_ITEM_IDS_MAX}")
        raise ValueError(f"{method}: {len(wanted)} distinct item ids, at most {KNN_ITEM_IDS_MAX}")
    return wanted


def _chunks(items: Sequence[Any], size: int = RECORD_WRITE_BATCH) -> List[Sequence[Any]]:
    return [items[i:i + size] for i in range(0, len(items), size)]


# -- write batches by bytes (§25.2.6) ---------------------------------------------------------------------------------

_DOC_OVERHEAD_BYTES = 1_024     # the document name, write metadata and the merge mask, generously


def stored_bytes(value: Any) -> int:
    """An upper estimate of a value's size in the write request: protobuf bytes, each value wrapped in its `Value`
    message and each array element or map entry in its own (a string its UTF-8 bytes + 6, a number 12, a timestamp 16,
    a vector element 12). Nothing else counts the bytes of a write, so the estimate leans high
    (tests/unit/adapters/test_firestore_drive_index_v2_wire.py checks it against the SDK's own encoding)."""
    if value is None or isinstance(value, bool):
        return 4
    if isinstance(value, (int, float)):
        return 12
    if isinstance(value, datetime):
        return 16
    if isinstance(value, str):
        return len(value.encode("utf-8")) + 6
    if isinstance(value, Vector):
        return 12 * len(value) + 32
    if isinstance(value, Mapping):
        return sum(len(str(k).encode("utf-8")) + 6 + stored_bytes(v) for k, v in value.items()) + 6
    if isinstance(value, (list, tuple)):
        return sum(stored_bytes(v) for v in value) + 6
    return 64   # a sentinel such as DELETE_FIELD, or a transform


_INDEX_ENTRY_FIXED_BYTES = 32   # Firestore's per-entry constant (storage-size rules)
_DOC_NAME_FIXED_BYTES = 16


def _field_path_bytes(path: str) -> int:
    """A field path: the UTF-8 bytes of its segments + 1 per segment."""
    return sum(len(seg.encode("utf-8")) + 1 for seg in path.split("."))


def index_entry_bytes(doc_name: str, data: Mapping[str, Any]) -> int:
    """An upper estimate of the bytes of the single-field index entries a whole-document set creates (RFC Δ245).
    Firestore counts them toward a commit's size ("Transaction too big") besides the request bytes. Storage-size
    rule (https://firebase.google.com/docs/firestore/storage-size): an index entry = document name size + field path
    size + field value size + 32 bytes, the name being its path segments' UTF-8 bytes + 1 each + 16. A scalar field
    has two entries (ascending, descending), an array element one (array-contains), a map is counted by dotted path,
    a `Vector` none. Value sizes are `stored_bytes`, which leans high; the exemptions in
    config/firestore.indexes.json are deliberately ignored."""
    name = sum(len(seg.encode("utf-8")) + 1 for seg in doc_name.split("/")) + _DOC_NAME_FIXED_BYTES
    per_entry = name + _INDEX_ENTRY_FIXED_BYTES

    def walk(prefix: str, value: Any) -> int:
        if isinstance(value, Vector):
            return 0
        if isinstance(value, Mapping):
            return sum(walk(f"{prefix}.{k}", v) for k, v in value.items())
        if isinstance(value, (list, tuple)):
            return sum(per_entry + _field_path_bytes(prefix) + stored_bytes(v) for v in value)
        return 2 * (per_entry + _field_path_bytes(prefix) + stored_bytes(value))

    return sum(walk(str(k), v) for k, v in data.items())


def _write_bytes(write: Tuple[Any, Dict[str, Any]]) -> int:
    """Request bytes plus index-entry bytes of one (reference, data) write. A reference without a string `path`
    (a test double) names its document by nothing, the fixed 16 bytes standing in."""
    ref, data = write
    path = getattr(ref, "path", "")
    return stored_bytes(data) + index_entry_bytes(path if isinstance(path, str) else "", data)


def byte_batches(writes: Sequence[Any], size_of: Callable[[Any], int]) -> List[List[Any]]:
    """Consecutive batches of at most RECORD_WRITE_BATCH writes and WRITE_BATCH_BYTES estimated bytes (Firestore
    refuses a request over 10 MiB; a v2 chunk is about 25-35 KB, so 400 of them would pass it). A single write over
    the byte budget goes alone."""
    batches: List[List[Any]] = []
    current: List[Any] = []
    used = 0
    for write in writes:
        size = size_of(write) + _DOC_OVERHEAD_BYTES
        if current and (len(current) >= RECORD_WRITE_BATCH or used + size > WRITE_BATCH_BYTES):
            batches.append(current)
            current, used = [], 0
        current.append(write)
        used += size
    if current:
        batches.append(current)
    return batches


async def _fence(ref: Any, transaction: Any, owner: Optional[str], connection_id: str, *,
                 missing_ok: bool = False, scope: Optional[ConnectionScope] = None) -> bool:
    """Read the stored lease holder in the transaction; raise LeaseLost unless it is `owner` (None for a missing
    document, or any owner with `missing_ok`). Returns whether the document exists. With `scope` (and `missing_ok`), a
    document of another user counts as missing (I3)."""
    snap = await ref.get(transaction=transaction)
    if not snap.exists and missing_ok:
        return False
    if snap.exists and missing_ok and scope is not None and not _owned_doc(scope, snap.to_dict() or {}, "sync state"):
        return False
    held = (snap.to_dict() or {}).get("lease_owner") if snap.exists else None
    if held != owner:
        raise LeaseLost(f"sync state of connection {connection_id[:8]} is held by {held!r}, not {owner!r}")
    return bool(snap.exists)


def _connection_of(kind: str, connection_id: str) -> str:
    """The connection id a write is keyed by; ValueError (logged) before any write when it is empty (§8)."""
    if not connection_id:
        logger.error(f"[DriveIndex] refused {kind} write: no connection id")
        raise ValueError(f"a {kind} write needs its connection id")
    return connection_id


def _scope_of(obj: Any) -> ConnectionScope:
    """The scope of a written object (a record, chunk, hint document, job or batch); ValueError without a connection."""
    return ConnectionScope(user_id=obj.user_id, connection_id=_connection_of(type(obj).__name__, obj.connection_id))


def _owned_doc(scope: ConnectionScope, data: Mapping[str, Any], what: str) -> bool:
    """I3: a stored document whose `user_id` is not the scope's is treated as absent and logged at ERROR."""
    if data.get("user_id") == scope.user_id:
        return True
    logger.error(f"[DriveIndex] {what} of connection {scope.connection_id[:8]} belongs to another user: treated as "
                 f"absent")
    return False


_O = TypeVar("_O")


def _owned_all(scope: ConnectionScope, found: Sequence[_O], what: str) -> List[_O]:
    """`found` without the objects of another user (I3, each logged at ERROR)."""
    return [obj for obj in found if _owned_doc(scope, {"user_id": getattr(obj, "user_id")}, what)]


def _owned_pairs(scope: ConnectionScope, found: Sequence[Tuple[_O, Any]], what: str) -> List[Tuple[_O, Any]]:
    """`_owned_all` over (object, value) pairs."""
    return [pair for pair in found if _owned_doc(scope, {"user_id": getattr(pair[0], "user_id")}, what)]


# -- the adapter ----------------------------------------------------------------------------------

class FirestoreDriveIndexRepository(DriveIndexRepository):
    def __init__(self, db_client: Any, env_config: EnvironmentConfig) -> None:
        self._db = db_client
        self._records = db_client.collection(env_config.drive_index_records_collection)
        self._states = db_client.collection(env_config.drive_sync_state_collection)
        self._chunks_name = env_config.drive_index_chunks_collection   # resolved per call, like a reference
        self._hints_name = env_config.drive_index_hints_collection     # (Search v2, §25.2.2)
        self._usage_name = env_config.drive_model_usage_collection     # (Search v2, §25.4.5)
        self._jobs_name = env_config.drive_transcript_jobs_collection          # (transcripts, §27.3)
        self._batches_name = env_config.drive_transcript_batches_collection    # (§27.5, G10)
        self._transcripts_name = env_config.drive_transcripts_collection       # (§27.8 b)
        self._windows_name = env_config.drive_transcript_windows_subcollection  # (G11, T-R13)
        self._parts_name = env_config.drive_transcript_parts_subcollection
        # Serialises this process's initial-build spends (review m1): enrichment spends concurrently on one document,
        # and a transaction that loses its retries is an Aborted after the money was spent. The transaction stays for
        # other processes (the indexer runs max-instances 1, concurrency 1).
        self._initial_lock = asyncio.Lock()
        logger.info(f"📂 DriveIndex repo initialized (records={env_config.drive_index_records_collection}, "
                    f"chunks={self._chunks_name}, hints={self._hints_name}, usage={self._usage_name}, "
                    f"state={env_config.drive_sync_state_collection})")

    # -- sync state --------------------------------------------------------------------------

    def _state_ref(self, connection_id: str) -> Any:
        return self._states.document(connection_id)

    async def get_sync_state(self, scope: ConnectionScope) -> Optional[DriveSyncState]:
        snap = await self._state_ref(sync_state_doc_id(scope)).get()
        if not snap.exists or not _owned_doc(scope, snap.to_dict(), "sync state"):
            return None
        return state_from_doc(scope.user_id, snap.to_dict())

    async def save_sync_state(self, state: DriveSyncState, owner: Optional[str] = None) -> None:
        doc = state_to_doc(state)
        data = {name: doc[name] for name in STATE_FIELDS}
        ref = self._state_ref(_connection_of("sync state", state.connection_id))

        async def _save(transaction: Any) -> None:
            await _fence(ref, transaction, owner, state.connection_id)
            transaction.set(ref, data, merge=list(STATE_FIELDS))

        await run_transaction(self._db, _save, what="drive index save sync state")

    async def create_sync_state_if_absent(self, state: DriveSyncState) -> bool:
        try:
            await self._state_ref(_connection_of("sync state", state.connection_id)).create(state_to_doc(state))
        except AlreadyExists:
            return False
        return True

    async def update_sync_flags(self, scope: ConnectionScope, *, stale_alerted: Optional[bool] = None,
                                reconnect_notified: Optional[bool] = None, migration_alerted: Optional[bool] = None,
                                stall_alerted: Optional[bool] = None,
                                card_cap_alerted: Optional[bool] = None,
                                chunk_cap_alerted: Optional[bool] = None,
                                disconnected_by_user_at: Union[datetime, Cleared, None] = None) -> None:
        """A field update in a transaction that reads the document's `user_id` first (I3): another user's state is
        never written."""
        given = {"stale_alerted": stale_alerted, "reconnect_notified": reconnect_notified,
                 "migration_alerted": migration_alerted, "stall_alerted": stall_alerted,
                 "card_cap_alerted": card_cap_alerted,
                 "chunk_cap_alerted": chunk_cap_alerted}
        changes: Dict[str, Any] = {name: value for name, value in given.items() if value is not None}
        if disconnected_by_user_at is not None:
            changes["disconnected_by_user_at"] = None if disconnected_by_user_at is Cleared.MARK \
                else disconnected_by_user_at
        if not changes:
            return
        ref = self._state_ref(sync_state_doc_id(scope))

        async def _update(transaction: Any) -> None:
            snap = await ref.get(transaction=transaction)
            if not snap.exists:
                logger.debug(f"[DriveIndex] no sync state for connection {scope.connection_id[:8]}; flags "
                             f"{sorted(changes)} not written")
                return
            if _owned_doc(scope, snap.to_dict(), "sync state"):
                transaction.update(ref, changes)

        await run_transaction(self._db, _update, what="drive index update sync flags")

    async def delete_sync_state(self, scope: ConnectionScope, owner: Optional[str] = None) -> None:
        ref = self._state_ref(sync_state_doc_id(scope))

        async def _delete(transaction: Any) -> None:
            if await _fence(ref, transaction, owner, scope.connection_id, missing_ok=True, scope=scope):
                transaction.delete(ref)

        await run_transaction(self._db, _delete, what="drive index delete sync state")

    async def acquire_lease(self, scope: ConnectionScope, owner: str, now: datetime, until: datetime, *,
                            create: bool) -> Optional[DriveSyncState]:
        ref = self._state_ref(sync_state_doc_id(scope))

        async def _take(transaction: Any) -> Optional[DriveSyncState]:
            snap = await ref.get(transaction=transaction)
            if not snap.exists and not create:
                return None
            if snap.exists and not _owned_doc(scope, snap.to_dict(), "sync state"):
                return None   # another user's state under this id: never taken, never overwritten (I3)
            state = (state_from_doc(scope.user_id, snap.to_dict()) if snap.exists
                     else DriveSyncState(user_id=scope.user_id, connection_id=scope.connection_id))
            if state.lease_owner and state.lease_until and state.lease_until > now and state.lease_owner != owner:
                return None
            taken = replace(state, lease_owner=owner, lease_until=until)
            if snap.exists:
                transaction.update(ref, {"lease_owner": owner, "lease_until": until})
            else:
                transaction.set(ref, {**state_to_doc(taken), "lease_owner": owner, "lease_until": until})
            return taken

        return await run_transaction(self._db, _take, what="drive index acquire lease")

    async def release_lease(self, scope: ConnectionScope, owner: str) -> None:
        ref = self._state_ref(sync_state_doc_id(scope))

        async def _release(transaction: Any) -> None:
            snap = await ref.get(transaction=transaction)
            data = snap.to_dict() or {} if snap.exists else {}
            if snap.exists and data.get("user_id") == scope.user_id and data.get("lease_owner") == owner:
                transaction.update(ref, {"lease_owner": None, "lease_until": None})

        await run_transaction(self._db, _release, what="drive index release lease")

    async def list_sync_scopes(self) -> List[ConnectionScope]:
        """Every state document's (`user_id`, id); a document that names no valid connection (no `user_id`, or an id
        that is no connection id) is skipped with an ERROR."""
        scopes: List[ConnectionScope] = []
        async for snap in self._states.select(["user_id"]).stream():
            user_id = (snap.to_dict() or {}).get("user_id")
            try:
                scopes.append(ConnectionScope(user_id=str(user_id or ""), connection_id=snap.id))
            except ValueError:
                logger.error(f"[DriveIndex] sync state {snap.id[:8]} names no connection: skipped")
        return sorted(scopes, key=lambda sc: sc.connection_id)

    # -- records -----------------------------------------------------------------------------

    def _ref(self, scope: ConnectionScope, item_id: str) -> Any:
        return self._records.document(record_doc_id(scope, item_id))

    def _conn_query(self, scope: ConnectionScope) -> Any:
        return self._records.where(filter=FieldFilter("connection_id", "==", scope.connection_id))

    async def _read(self, scope: ConnectionScope, query: Any) -> List[DriveIndexRecord]:
        recs = [record_from_doc(snap.to_dict()) for snap in await query.select(list(RECORD_FIELDS)).get()]
        return _owned_all(scope, recs, "record")

    async def _read_fields(self, scope: ConnectionScope, query: Any, names: Sequence[str]) -> List[DriveIndexRecord]:
        recs = [record_from_doc(snap.to_dict()) for snap in await query.select(list(names)).get()]
        return _owned_all(scope, recs, "record")

    async def get_records(self, scope: ConnectionScope, item_ids: Sequence[str]) -> Dict[str, DriveIndexRecord]:
        found: Dict[str, DriveIndexRecord] = {}
        unique = list(dict.fromkeys(item_ids))   # a feed page repeats items (S0a)
        for chunk in _chunks(unique):
            async for snap in self._db.get_all([self._ref(scope, i) for i in chunk], field_paths=list(RECORD_FIELDS)):
                if snap.exists:
                    rec = record_from_doc(snap.to_dict())
                    if _owned_all(scope, [rec], "record"):
                        found[rec.item_id] = rec
        return found

    async def records_by_identity(self, scope: ConnectionScope,
                                  identities: Sequence[str]) -> Dict[str, DriveIndexRecord]:
        """`connection_id ==` and `identity in [...]`, IN_VALUES_MAX identities per query (equality filters only)."""
        found: Dict[str, DriveIndexRecord] = {}
        for part in _chunks(sorted(set(i for i in identities if i)), IN_VALUES_MAX):
            query = self._conn_query(scope).where(filter=FieldFilter("identity", "in", list(part)))
            for rec in await self._read(scope, query):
                found.setdefault(rec.identity, rec)
        return found

    async def upsert_records(self, records: Sequence[DriveIndexRecord],
                             card_vectors: Optional[Mapping[str, Sequence[float]]] = None) -> None:
        stuck = [rec.item_id for rec in records if rec.due_at is not None and rec.priority is None]
        if stuck:   # due_records queries per priority class: such a record would never be worked again
            logger.error(f"[DriveIndex] refused write: due without a priority: {stuck[:5]}")
            raise ValueError(f"records due without a priority: {stuck[:5]}")
        for rec in records:
            _connection_of("record", rec.connection_id)
        writes = []
        for rec in records:
            data = record_to_doc(rec)
            if card_vectors and rec.item_id in card_vectors:
                data[CARD_VECTOR] = Vector([float(x) for x in card_vectors[rec.item_id]])
                data[HAS_CARD_VECTOR] = True
            elif not rec.has_card:
                data[CARD_VECTOR] = firestore.DELETE_FIELD
                data[HAS_CARD_VECTOR] = False
            writes.append((self._records.document(record_doc_id(_scope_of(rec), rec.item_id)), data))
        await self._set_in_batches(writes, merge=True)   # by bytes too: a v2 record carries a profile and keys

    async def delete_records(self, scope: ConnectionScope, item_ids: Sequence[str]) -> None:
        await self._delete_refs([self._ref(scope, item_id) for item_id in dict.fromkeys(item_ids)])

    async def due_records(self, scope: ConnectionScope, now: datetime, limit: int,
                          skip_classes: AbstractSet[int] = frozenset()) -> List[DriveIndexRecord]:
        """One equality query per class keeps due_at the first (and only range) ordering (§7.8); a skipped class is
        not queried (the same index serves the rest)."""
        due: List[DriveIndexRecord] = []
        for priority in Priority:
            if len(due) >= limit:
                break
            if int(priority) in skip_classes:
                continue
            query = (self._conn_query(scope)
                     .where(filter=FieldFilter("priority", "==", int(priority)))
                     .where(filter=FieldFilter("due_at", "<=", now))
                     .order_by("due_at").order_by("item_id").limit(limit - len(due)))
            due.extend(await self._read(scope, query))
        return due

    async def oldest_due_at(self, scope: ConnectionScope, priority: int) -> Optional[datetime]:
        query = (self._conn_query(scope)
                 .where(filter=FieldFilter("priority", "==", int(priority)))
                 .where(filter=FieldFilter("due_at", ">=", _TS_MIN))
                 .order_by("due_at").order_by("item_id").limit(1))
        recs = await self._read(scope, query)
        return recs[0].due_at if recs else None

    async def has_record_in(self, scope: ConnectionScope, state: RecordState, priority: int) -> bool:
        query = (self._conn_query(scope).where(filter=FieldFilter("state", "==", state.value))
                 .where(filter=FieldFilter("priority", "==", int(priority)))
                 .select([FieldPath.document_id()]).limit(1))
        return bool(await query.get())

    async def has_pending_listing(self, scope: ConnectionScope) -> bool:
        query = (self._conn_query(scope).where(filter=FieldFilter("reobserve_pending", "==", True))
                 .select([FieldPath.document_id()]).limit(1))
        return bool(await query.get())

    async def scope_ancestor_records(self, scope: ConnectionScope, limit: int) -> List[DriveIndexRecord]:
        query = (self._conn_query(scope).where(filter=FieldFilter("reason", "==", Reason.SCOPE_ANCESTOR.value))
                 .limit(limit))
        return await self._read(scope, query)

    async def children(self, scope: ConnectionScope, parent_id: str, after_item_id: Optional[str],
                       limit: int) -> List[DriveIndexRecord]:
        query = self._conn_query(scope).where(filter=FieldFilter("parent_id", "==", parent_id))
        if after_item_id is not None:
            query = query.where(filter=FieldFilter("item_id", ">", after_item_id))
        return await self._read(scope, query.order_by("item_id").limit(limit))

    async def records_page(self, scope: ConnectionScope, after_item_id: Optional[str], limit: int) -> List[DriveIndexRecord]:
        query = self._conn_query(scope)
        if after_item_id is not None:
            query = query.where(filter=FieldFilter("item_id", ">", after_item_id))
        return await self._read(scope, query.order_by("item_id").limit(limit))

    async def records_seen_before(self, scope: ConnectionScope, epoch: int, limit: int) -> List[DriveIndexRecord]:
        query = (self._conn_query(scope).where(filter=FieldFilter("seen_epoch", "<", epoch))
                 .order_by("seen_epoch").order_by("item_id").limit(limit))
        return await self._read(scope, query)

    def _carded(self, scope: ConnectionScope) -> Any:
        return self._conn_query(scope).where(filter=FieldFilter(HAS_CARD_VECTOR, "==", True))

    @staticmethod
    async def _count(query: Any) -> int:
        result = await query.count(alias="n").get()
        return int(result[0][0].value)

    async def count_carded(self, scope: ConnectionScope) -> int:
        return await self._count(self._carded(scope))

    async def lowest_ranked_carded(self, scope: ConnectionScope) -> Optional[DriveIndexRecord]:
        """Highest card_rank, then oldest modified_at with a missing date last, then item_id (§5.4).

        No `state != deleting` filter: a deleting record carries no card (the planner drops it on entering the state),
        so its `has_card_vector` is False and `_carded` never returns it."""
        top = await self._read(scope, self._carded(scope).order_by("card_rank", direction=firestore.Query.DESCENDING)
                               .limit(1))
        if not top:
            return None
        dated_query, undated_query = self.eviction_rank_queries(scope, top[0].card_rank)
        dated = await self._read(scope, dated_query)
        if dated:
            return dated[0]
        undated = await self._read(scope, undated_query)
        return undated[0] if undated else None

    def eviction_rank_queries(self, scope: ConnectionScope, card_rank: int) -> Tuple[Any, Any]:
        """The two within-rank queries of `lowest_ranked_carded` (oldest dated, then undated). Not a port method:
        scripts/infrastructure/drive_index_smoke.py runs them directly, since an empty index never reaches them."""
        same_rank = self._carded(scope).where(filter=FieldFilter("card_rank", "==", card_rank))
        dated = (same_rank.where(filter=FieldFilter("modified_at", ">=", _TS_MIN))
                 .order_by("modified_at").order_by("item_id").limit(1))
        undated = same_rank.where(filter=FieldFilter("modified_at", "==", None)).order_by("item_id").limit(1)
        return dated, undated

    async def card_capped(self, scope: ConnectionScope, limit: int) -> List[DriveIndexRecord]:
        """Best card_rank first, then newest modified_at; a missing date sorts last (null is lowest) (§5.4)."""
        query = (self._conn_query(scope).where(filter=FieldFilter("card_capped", "==", True))
                 .order_by("card_rank").order_by("modified_at", direction=firestore.Query.DESCENDING).limit(limit))
        return await self._read(scope, query)

    async def chunk_capped(self, scope: ConnectionScope, limit: int) -> List[DriveIndexRecord]:
        """Best card_rank first, then newest modified_at (a missing date last: null is lowest), then item_id (§5.4)."""
        query = (self._conn_query(scope)
                 .where(filter=FieldFilter("state", "==", RecordState.METADATA_ONLY.value))
                 .where(filter=FieldFilter("reason", "==", Reason.USER_CHUNK_CAP.value))
                 .order_by("card_rank").order_by("modified_at", direction=firestore.Query.DESCENDING)
                 .order_by("item_id").limit(limit))
        return await self._read(scope, query)

    def capped_count_queries(self, scope: ConnectionScope) -> Tuple[Any, Any]:
        """`count_capped`'s two queries, equality filters only (card cap, chunk cap): served by the single-field
        indexes, no composite needed (the `count_by_state` precedent). Not a port method: a provisioning test reads
        them."""
        card = self._conn_query(scope).where(filter=FieldFilter("card_capped", "==", True))
        chunk = (self._conn_query(scope)
                 .where(filter=FieldFilter("state", "==", RecordState.METADATA_ONLY.value))
                 .where(filter=FieldFilter("reason", "==", Reason.USER_CHUNK_CAP.value)))
        return card, chunk

    async def count_capped(self, scope: ConnectionScope) -> CapCounts:
        """Two count aggregations, never a scan."""
        card, chunk = await asyncio.gather(*(self._count(q) for q in self.capped_count_queries(scope)))
        return CapCounts(card=card, chunk=chunk)

    def unread_count_queries(self, scope: ConnectionScope, kinds: AbstractSet[str],
                             triaged: AbstractSet[str] = frozenset(), pending: Optional[bool] = None,
                             transcribed: AbstractSet[str] = frozenset()) -> List[Any]:
        """The count queries of `count_unread`: one per unread class — failed, pending without a readable generation,
        and one per metadata_only reason — each with one `kind in [...]` filter of at most IN_VALUES_MAX kinds, so a
        query never exceeds Firestore's disjunction limit; the triaged kinds (not also in `kinds`) get the same
        classes with `triage_verdict == text` (§24.5, review D-M4). Folders are excluded by kind ("folder" is no
        content kind). The `transcribed` kinds (not also in `kinds`) get the classes without `no_text`
        (G20). Not a port method: the smoke script runs them directly. `pending=True`: only the not-read-yet
        class (pending without a readable generation, not `card_capped`); `pending=False`: only the could-not-be-read
        classes (final review F5-2)."""
        documents = sorted(set(kinds))
        images = sorted(set(triaged) - set(kinds))
        verdict = (("triage_verdict", "==", TriageVerdict.TEXT.value),)
        waiting = (("state", "==", RecordState.PENDING.value), ("indexed_generation", "==", None))
        unreadable = ([(("state", "==", RecordState.FAILED.value),)]
                      + [(("state", "==", RecordState.METADATA_ONLY.value), ("reason", "==", reason.value))
                         for reason in UNREAD_REASONS])
        if pending is None:
            classes = unreadable[:1] + [waiting] + unreadable[1:]
        elif pending:
            classes = [(*waiting, ("card_capped", "==", False))]   # held by the card cap is not waiting
        else:
            classes = unreadable
        # a recording's `no_text` is a silent-recording stub, not an unreadable file (G20): the same classes without it
        media_classes = [c for c in classes if ("reason", "==", Reason.NO_TEXT.value) not in c]
        queries = []
        for wanted, extra, wanted_classes in ((documents, (), classes), (images, verdict, classes),
                                              (sorted(set(transcribed) - set(kinds)), (), media_classes)):
            for part in _chunks(wanted, IN_VALUES_MAX):
                for filters in wanted_classes:
                    query = self._conn_query(scope)
                    for field_path, op, value in (*filters, *extra):
                        query = query.where(filter=FieldFilter(field_path, op, value))
                    queries.append(query.where(filter=FieldFilter("kind", "in", list(part))))
        return queries

    async def count_unread(self, scope: ConnectionScope, kinds: AbstractSet[str],
                           triaged: AbstractSet[str] = frozenset(), *, pending: Optional[bool] = None,
                           transcribed: AbstractSet[str] = frozenset()) -> int:
        """Count aggregations over the unread classes (per 30 kinds: six classes for the documents and for the text images, five for the transcribed kinds, which have no `no_text` class),
        summed; never a scan. The classes are disjoint (by state, then by reason; a kind in one list only), so the
        sum counts each record once."""
        queries = self.unread_count_queries(scope, kinds, triaged, pending, transcribed)
        if not queries:
            return 0
        return sum(await asyncio.gather(*(self._count(q) for q in queries)))

    async def unreadable_records(self, scope: ConnectionScope, kinds: AbstractSet[str],
                                 triaged: AbstractSet[str] = frozenset(), *, transcribed: AbstractSet[str] = frozenset(),
                                 limit: int) -> List[DriveIndexRecord]:
        """The `count_unread(pending=False)` queries, each with `limit` and only the fields the list needs: the same filters as the
        counts, so no new composite index (no `order_by`). Merged by item id and cut to `limit`; I3 per record."""
        if limit <= 0:
            return []
        queries = self.unread_count_queries(scope, kinds, triaged, False, transcribed)
        pages = await asyncio.gather(*(self._read_fields(scope, q.limit(limit), UNREADABLE_FIELDS) for q in queries))
        merged: Dict[str, DriveIndexRecord] = {}
        for page in pages:
            for rec in page:
                merged.setdefault(rec.item_id, rec)
        return sorted(merged.values(), key=lambda r: r.item_id)[:limit]

    def inaccessible_query(self, scope: ConnectionScope, limit: int) -> Any:
        """`inaccessible_records`' query (composite index connection_id + inaccessible_since, §26.9 step 3). Not a port
        method: the smoke script runs it."""
        return (self._conn_query(scope).where(filter=FieldFilter("inaccessible_since", ">=", _TS_MIN))
                .order_by("inaccessible_since").limit(limit))

    async def inaccessible_records(self, scope: ConnectionScope, limit: int, *, lean: bool = False) -> List[DriveIndexRecord]:
        """Ties on `inaccessible_since` are ordered by the document name, `{connection_id}:{item_id}`: by item id.
        `lean` projects ACCESS_MARK_FIELDS (which hold `user_id`, so I3 is checked either way)."""
        fields_read = ACCESS_MARK_FIELDS if lean else _ALL_RECORD_FIELDS
        query = self.inaccessible_query(scope, limit).select(list(fields_read))
        return _owned_all(scope, [record_from_doc(snap.to_dict()) for snap in await query.get()], "record")

    async def set_inaccessible_notified(self, scope: ConnectionScope, values: Mapping[str, Optional[datetime]]) -> None:
        """One field `update` per record: never a merge-set, which would re-create a record deleted meanwhile as a stub."""
        for item_id, since in sorted(values.items()):
            try:
                await self._ref(scope, item_id).update({RECORD_FANOUT_FIELDS[0]: since})
            except NotFound:
                logger.info(f"[DriveIndex] record {item_id} of connection {scope.connection_id[:8]} is gone; its notice "
                            f"flag is not written")

    async def count_by_state(self, scope: ConnectionScope) -> Dict[str, int]:
        states = list(RecordState)
        counts = await asyncio.gather(
            *(self._count(self._conn_query(scope).where(filter=FieldFilter("state", "==", s.value)))
              for s in states),
            self.count_carded(scope))
        result = {s.value: n for s, n in zip(states, counts[:-1]) if n}
        result["carded"] = counts[-1]
        return result

    async def delete_user_records(self, scope: ConnectionScope, limit: int) -> int:
        snaps = await self._conn_query(scope).select([FieldPath.document_id()]).limit(limit).get()
        await self._delete_refs([snap.reference for snap in snaps])
        return len(snaps)

    # -- search ------------------------------------------------------------------------------

    async def find_nearest_cards(self, scope: ConnectionScope, vector: Sequence[float], limit: int,
                                 kind: Optional[str] = None) -> List[Tuple[DriveIndexRecord, float]]:
        query = self._conn_query(scope)
        if kind is not None:
            query = query.where(filter=FieldFilter("kind", "==", kind))
        # the distance comes back under a projection only when its name is selected too (verified live 2026-10-12)
        projected = query.select([*RECORD_FIELDS, CARD_DISTANCE])
        nearest = projected.find_nearest(vector_field=CARD_VECTOR, query_vector=Vector([float(x) for x in vector]),
                                         limit=limit, distance_measure=DistanceMeasure.COSINE,
                                         distance_result_field=CARD_DISTANCE)
        hits: List[Tuple[DriveIndexRecord, float]] = []
        for snap in await nearest.get():
            data = snap.to_dict()
            rec = record_from_doc(data)
            if _owned_all(scope, [rec], "record"):
                hits.append((rec, float(data[CARD_DISTANCE])))
        return hits

    async def find_by_name_keys(self, scope: ConnectionScope, keys: Sequence[str], limit: int,
                                kind: Optional[str] = None) -> List[DriveIndexRecord]:
        """One `array_contains_any` query. The search service sends one whole-token or trigram key per call (at
        most NAME_KEY_QUERIES of each) plus one call with the remaining keys (RFC Δ17), so a common key cannot
        crowd out a rare one.
        Firestore takes at most NAME_QUERY_KEYS_MAX values: the distinct keys are cut there, in order."""
        wanted = list(dict.fromkeys(keys))[:NAME_QUERY_KEYS_MAX]
        if not wanted:
            return []
        query = self._conn_query(scope)
        if kind is not None:
            query = query.where(filter=FieldFilter("kind", "==", kind))
        query = query.where(filter=FieldFilter("name_tokens", "array_contains_any", wanted))
        return await self._read(scope, query.order_by("item_id").limit(limit))

    async def filter_records(self, scope: ConnectionScope, kind: Optional[str], date_from: Optional[datetime],
                             date_to: Optional[datetime], limit: int) -> List[DriveIndexRecord]:
        query = self._conn_query(scope)
        if kind is not None:
            query = query.where(filter=FieldFilter("kind", "==", kind))
        query = query.where(filter=FieldFilter("effective_date", ">=", date_from or _TS_MIN))   # no dateless record
        if date_to is not None:
            query = query.where(filter=FieldFilter("effective_date", "<=", date_to))
        return await self._read(scope, query.order_by("effective_date", direction=firestore.Query.DESCENDING).limit(limit))

    async def card_vectors(self, scope: ConnectionScope, item_ids: Sequence[str]) -> Dict[str, List[float]]:
        vectors: Dict[str, List[float]] = {}
        for chunk in _chunks(list(dict.fromkeys(item_ids))):
            refs = [self._ref(scope, i) for i in chunk]
            async for snap in self._db.get_all(refs, field_paths=["user_id", "item_id", CARD_VECTOR]):
                data = snap.to_dict() if snap.exists else None
                if data and data.get(CARD_VECTOR) is not None and _owned_doc(scope, data, "record"):
                    vectors[data["item_id"]] = [float(x) for x in data[CARD_VECTOR]]
        return vectors

    # -- chunks (§3.3, §7.4, §24.6) -------------------------------------------------------------

    @property
    def _chunk_col(self) -> Any:
        return self._db.collection(self._chunks_name)

    def _chunk_ref(self, scope: ConnectionScope, item_id: str, generation: int, index: int) -> Any:
        return self._chunk_col.document(chunk_doc_id(scope, item_id, generation, index))

    def _conn_chunks(self, scope: ConnectionScope) -> Any:
        return self._chunk_col.where(filter=FieldFilter("connection_id", "==", scope.connection_id))

    async def write_chunks(self, chunks: Sequence[DriveChunk], vectors: Sequence[Sequence[float]]) -> None:
        if len(chunks) != len(vectors):
            logger.error(f"[DriveIndex] refused chunk write: {len(chunks)} chunks but {len(vectors)} vectors")
            raise ValueError(f"{len(chunks)} chunks but {len(vectors)} vectors")
        for chunk in chunks:
            _connection_of("chunk", chunk.connection_id)
        writes = []
        for chunk, vector in zip(chunks, vectors):
            data = chunk_to_doc(chunk)
            data[CHUNK_VECTOR] = Vector([float(x) for x in vector])
            writes.append((self._chunk_ref(_scope_of(chunk), chunk.item_id, chunk.generation, chunk.index), data))
        await self._set_in_batches(writes)   # by bytes too: a v2 chunk carries up to WORD_KEYS_PER_CHUNK keys, each an index entry (§25.2.6, RFC Δ245)

    async def delete_chunks_except(self, scope: ConnectionScope, item_id: str, keep_generation: Optional[int]) -> int:
        """Equality filters only (single-field indexes); the generation is compared here. An item holds at most a
        few generations of MAX_CHUNKS_PER_FILE chunks: collection runs after every commit (§7.4)."""
        query = (self._conn_chunks(scope).where(filter=FieldFilter("item_id", "==", item_id))
                 .select(["user_id", "generation"]))
        doomed = [snap.reference for snap in await query.get()
                  if (snap.to_dict() or {}).get("generation") != keep_generation
                  and _owned_doc(scope, snap.to_dict() or {}, "chunk")]
        await self._delete_refs(doomed, KEYED_DELETE_BATCH)
        return len(doomed)

    def nearest_chunks_query(self, scope: ConnectionScope, vector: Sequence[float], limit: int,
                             kind: Optional[str] = None) -> Any:
        """The vector query `find_nearest_chunks` runs. Not a port method: the S3 cost script
        (scripts/infrastructure/drive_chunk_knn_cost.py) runs it with explain options to read its billed reads."""
        query = self._conn_chunks(scope)
        if kind is not None:
            query = query.where(filter=FieldFilter("kind", "==", kind))
        # as find_nearest_cards: under a projection the distance comes back only when its name is selected too
        projected = query.select([*STREAM_FIELDS, CHUNK_DISTANCE])
        return projected.find_nearest(vector_field=CHUNK_VECTOR, query_vector=Vector([float(x) for x in vector]),
                                      limit=limit, distance_measure=DistanceMeasure.COSINE,
                                      distance_result_field=CHUNK_DISTANCE)

    async def find_nearest_chunks(self, scope: ConnectionScope, vector: Sequence[float], limit: int,
                                  kind: Optional[str] = None) -> List[Tuple[DriveChunk, float]]:
        hits: List[Tuple[DriveChunk, float]] = []
        for snap in await self.nearest_chunks_query(scope, vector, limit, kind).get():
            data = snap.to_dict()
            hits.append((chunk_from_doc(data), float(data[CHUNK_DISTANCE])))
        return _owned_pairs(scope, hits, "chunk")

    async def find_nearest_chunks_in(self, scope: ConnectionScope, vector: Sequence[float], limit: int,
                                     item_ids: Sequence[str]) -> List[Tuple[DriveChunk, float]]:
        """`connection_id ==` and `item_id in [...]` before `find_nearest` (composite connection_id, item_id, vector; RFC Δ246):
        the scan reads only those files' chunks."""
        wanted = _knn_item_ids(item_ids, "find_nearest_chunks_in")
        if not wanted:
            return []
        query = self._conn_chunks(scope).where(filter=FieldFilter("item_id", "in", wanted))
        nearest = query.select([*STREAM_FIELDS, CHUNK_DISTANCE]).find_nearest(
            vector_field=CHUNK_VECTOR, query_vector=Vector([float(x) for x in vector]), limit=limit,
            distance_measure=DistanceMeasure.COSINE, distance_result_field=CHUNK_DISTANCE)
        hits: List[Tuple[DriveChunk, float]] = []
        for snap in await nearest.get():
            data = snap.to_dict()
            hits.append((chunk_from_doc(data), float(data[CHUNK_DISTANCE])))
        return _owned_pairs(scope, hits, "chunk")

    async def find_chunks_by_term(self, scope: ConnectionScope, term: str, limit: int,
                                  kind: Optional[str] = None) -> List[DriveChunk]:
        """One `array_contains` per term, never `array_contains_any`: a shared query returns its first matches by
        id, so a common term would crowd out a rare one (§24.6, RFC Δ17)."""
        query = self._conn_chunks(scope)
        if kind is not None:
            query = query.where(filter=FieldFilter("kind", "==", kind))
        query = (query.where(filter=FieldFilter("content_terms", "array_contains", term))
                 .order_by("item_id").order_by("generation").order_by("index").limit(limit))
        return _owned_all(scope, [chunk_from_doc(snap.to_dict())
                                  for snap in await query.select(list(STREAM_FIELDS)).get()], "chunk")

    async def find_next_file_with_term(self, scope: ConnectionScope, term: str, after_item_id: str,
                                       kind: Optional[str] = None) -> Optional[DriveChunk]:
        """The term page's query with a cursor on item_id alone: a cursor shorter than the ordering positions past
        every document sharing its prefix, so past all of the item's chunks (arbiter R2 S-M1). Same composite index
        as `find_chunks_by_term`."""
        query = self._conn_chunks(scope)
        if kind is not None:
            query = query.where(filter=FieldFilter("kind", "==", kind))
        query = (query.where(filter=FieldFilter("content_terms", "array_contains", term))
                 .order_by("item_id").order_by("generation").order_by("index")
                 .start_after({"item_id": after_item_id}).limit(1))
        snaps = await query.select(list(STREAM_FIELDS)).get()
        found = _owned_all(scope, [chunk_from_doc(snaps[0].to_dict())], "chunk") if snaps else []
        return found[0] if found else None

    async def _get_chunk_docs(self, scope: ConnectionScope, item_id: str, generation: int, indexes: Sequence[int],
                              field_paths: List[str]) -> List[Mapping[str, Any]]:
        wanted = sorted(set(indexes))
        refs = [self._chunk_ref(scope, item_id, generation, i) for i in wanted]
        found: Dict[int, Mapping[str, Any]] = {}
        for part in _chunks(refs):
            async for snap in self._db.get_all(part, field_paths=field_paths):
                data = snap.to_dict() if snap.exists else None
                if data:
                    found[int(data["index"])] = data
        return [found[i] for i in wanted if i in found]

    async def get_chunks(self, scope: ConnectionScope, item_id: str, generation: int,
                         indexes: Sequence[int]) -> List[DriveChunk]:
        docs = await self._get_chunk_docs(scope, item_id, generation, indexes, list(CHUNK_FIELDS))
        return _owned_all(scope, [chunk_from_doc(d) for d in docs], "chunk")

    async def get_chunks_with_vectors(self, scope: ConnectionScope, item_id: str, generation: int, indexes: Sequence[int], *,
                                      text: bool = True, terms: bool = True,
                                      vectors: bool = True) -> List[Tuple[DriveChunk, List[float]]]:
        skipped = {name for name, wanted in (("text", text), ("content_terms", terms), ("word_keys", terms))
                   if not wanted}
        paths = [name for name in CHUNK_FIELDS if name not in skipped] + ([CHUNK_VECTOR] if vectors else [])
        docs = await self._get_chunk_docs(scope, item_id, generation, indexes, paths)
        if not vectors:
            return _owned_pairs(scope, [(chunk_from_doc(d), []) for d in docs], "chunk")
        return _owned_pairs(scope, [(chunk_from_doc(d), [float(x) for x in d[CHUNK_VECTOR]])
                                    for d in docs if d.get(CHUNK_VECTOR)], "chunk")

    async def readable_chunk_total(self, scope: ConnectionScope) -> int:
        """Σ chunk_count over records with a readable generation: one sum aggregation. An aggregation reads index
        entries only, so its composite index carries chunk_count (§12.5)."""
        query = self._conn_query(scope).where(filter=FieldFilter("indexed_generation", ">=", 0))
        result = await query.sum("chunk_count", alias="n").get()
        return int(result[0][0].value or 0)

    async def chunks_page(self, scope: ConnectionScope, after: Optional[Tuple[str, int, int]],
                          limit: int) -> List[DriveChunk]:
        query = (self._conn_chunks(scope).order_by("item_id").order_by("generation").order_by("index"))
        if after is not None:
            query = query.start_after({"item_id": after[0], "generation": after[1], "index": after[2]})
        # ids only (review m3): the sweep needs (item_id, generation, index), and a v2 chunk carries up to 900 keys
        snaps = await query.select(list(CHUNK_LEAN_FIELDS)).limit(limit).get()
        return _owned_all(scope, [chunk_from_doc(snap.to_dict()) for snap in snaps], "chunk")

    async def delete_user_chunks(self, scope: ConnectionScope, limit: int) -> int:
        snaps = await self._conn_chunks(scope).select([FieldPath.document_id()]).limit(limit).get()
        await self._delete_refs([snap.reference for snap in snaps], KEYED_DELETE_BATCH)
        return len(snaps)

    async def _set_in_batches(self, writes: Sequence[Tuple[Any, Dict[str, Any]]], *,
                              merge: bool = False) -> None:
        """(reference, data) pairs as whole-document sets (or merges of the listed fields), in batches bounded by request plus index-entry bytes."""
        for part in byte_batches(writes, _write_bytes):
            batch = self._db.batch()
            for ref, data in part:
                if merge:
                    batch.set(ref, data, merge=list(data))
                else:
                    batch.set(ref, data)
            await batch.commit()

    async def _delete_refs(self, refs: Sequence[Any], size: int = RECORD_WRITE_BATCH) -> None:
        """The one batch-delete path. Firestore counts a deleted document's index entries toward the commit size and
        answers a too-big commit with InvalidArgument; a delete carries no byte estimate, so a rejected batch is halved
        until it fits (deletes are idempotent: a half already committed is safe). A single ref that still fails is real."""
        for part in _chunks(refs, size):
            await self._commit_deletes(part)

    async def _commit_deletes(self, refs: Sequence[Any]) -> None:
        batch = self._db.batch()
        for ref in refs:
            batch.delete(ref)
        try:
            await batch.commit()
        except InvalidArgument as exc:
            if len(refs) <= 1:
                logger.error(f"[DriveIndex] a single-document delete was rejected: {exc_brief(exc)}")
                raise
            mid = len(refs) // 2
            await self._commit_deletes(refs[:mid])
            await self._commit_deletes(refs[mid:])

    # -- Search v2: record streams and enrichment reads (§25.13.1) ---------------------------------------------------

    async def _read_lean(self, scope: ConnectionScope, query: Any) -> List[DriveRecordLean]:
        """The lean fields plus `user_id`, which the lean record does not hold but I3 checks."""
        snaps = await query.select([*RECORD_LEAN_FIELDS, "user_id"]).get()
        return [lean_record_from_doc(data) for data in (snap.to_dict() for snap in snaps)
                if _owned_doc(scope, data, "record")]

    def about_query(self, scope: ConnectionScope, keys: Sequence[str], *, kind: Optional[str] = None,
                    date_from: Optional[datetime] = None, date_to: Optional[datetime] = None) -> Any:
        """The query of `find_by_about_keys` before its cursor and limit, None without keys. Not a port method: the
        smoke script runs it with the most disjunctions one query may carry. One `array_contains_any` of at most
        CONCEPT_KEYS_MAX keys and one `kind ==` (a family is post-filtered by the caller, §25.5.5), so a query never
        passes Firestore's 30 disjunctions."""
        wanted = _query_keys(keys, "find_by_about_keys")
        if not wanted:
            return None
        query = self._conn_query(scope)
        if kind is not None:
            query = query.where(filter=FieldFilter("kind", "==", kind))
        query = query.where(filter=FieldFilter("about_keys", "array_contains_any", wanted))
        if date_from is not None:
            query = query.where(filter=FieldFilter("effective_date", ">=", date_from))
        if date_to is not None:
            query = query.where(filter=FieldFilter("effective_date", "<=", date_to))   # a range excludes nulls
        return (query.order_by("effective_date", direction=firestore.Query.DESCENDING)
                .order_by("item_id", direction=firestore.Query.DESCENDING))

    async def find_by_about_keys(self, scope: ConnectionScope, keys: Sequence[str], limit: int, *, kind: Optional[str] = None,
                                 date_from: Optional[datetime] = None, date_to: Optional[datetime] = None,
                                 after: Optional[str] = None) -> List[DriveRecordLean]:
        """Without a date filter the ordering alone keeps the undated records, last: every record stores
        `effective_date` (null included) and Firestore orders null below every timestamp. The cursor is the stored
        (effective_date, item_id) of the record `after`, read by id first."""
        query = self.about_query(scope, keys, kind=kind, date_from=date_from, date_to=date_to)
        if query is None:
            return []
        if after is not None:
            snap = await self._ref(scope, after).get(field_paths=["effective_date", "item_id"])
            if not snap.exists:
                return []   # the cursor record is gone: the paging ends (port)
            data = snap.to_dict() or {}
            query = query.start_after({"effective_date": data.get("effective_date"), "item_id": after})
        return await self._read_lean(scope, query.limit(limit))

    async def find_expiring(self, scope: ConnectionScope, keys: Sequence[str], after_date: date,
                            limit: int) -> List[DriveRecordLean]:
        wanted = _query_keys(keys, "find_expiring")
        if not wanted:
            return []
        start = datetime(after_date.year, after_date.month, after_date.day, tzinfo=timezone.utc)
        query = (self._conn_query(scope).where(filter=FieldFilter("about_keys", "array_contains_any", wanted))
                 .where(filter=FieldFilter("valid_until", ">=", start))
                 .order_by("valid_until").order_by("item_id").limit(limit))
        return await self._read_lean(scope, query)

    async def enrich_queue(self, scope: ConnectionScope, limit: int, job: Optional[str] = None) -> List[DriveIndexRecord]:
        queued = (FieldFilter("enrich_ready", "==", True) if job is None
                  else FieldFilter(f"{EnrichJob(job).value}_state", "==", JobState.READY.value))
        query = (self._conn_query(scope).where(filter=queued)
                 .order_by("effective_day", direction=firestore.Query.DESCENDING)
                 .order_by("parent_id").order_by("item_id").limit(limit))
        return await self._read(scope, query)

    async def enrich_wakeups(self, scope: ConnectionScope, now: datetime, limit: int) -> List[DriveIndexRecord]:
        query = (self._conn_query(scope).where(filter=FieldFilter("enrich_wake_at", "<=", now))
                 .order_by("enrich_wake_at").order_by("item_id").limit(limit))
        return await self._read(scope, query)

    def job_state_count_queries(self, scope: ConnectionScope, kinds: AbstractSet[str]) -> List[Tuple[str, str, Any]]:
        """(job, state, query) for `count_by_job_state`: one count per job, state and batch of at most IN_VALUES_MAX
        kinds (`kind in [...]`, the only disjunction in the query). Not a port method: the smoke script runs them."""
        queries = []
        for part in _chunks(sorted(set(kinds)), IN_VALUES_MAX):
            for job in EnrichJob:
                for state in JobState:
                    query = (self._conn_query(scope)
                             .where(filter=FieldFilter(f"{job.value}_state", "==", state.value))
                             .where(filter=FieldFilter("kind", "in", list(part))))
                    queries.append((job.value, state.value, query))
        return queries

    DESCRIBE_GAPS = ("waiting", "held", "no_passages")   # drive_enrich_plan.GAP_* (the derived `describe_gap`)

    def describe_gap_count_queries(self, scope: ConnectionScope) -> List[Tuple[str, Any]]:
        """(gap, query) for `count_describe_gaps`: equality filters only (connection_id, describe_gap), served by the
        single-field indexes. Not a port method: the smoke script runs them."""
        return [(gap, self._conn_query(scope).where(filter=FieldFilter("describe_gap", "==", gap)))
                for gap in self.DESCRIBE_GAPS]

    async def count_describe_gaps(self, scope: ConnectionScope) -> Dict[str, int]:
        """Three count aggregations a tick, never a scan; a gap with no record is left out."""
        queries = self.describe_gap_count_queries(scope)
        totals = await asyncio.gather(*(self._count(q) for _, q in queries))
        return {gap: n for (gap, _), n in zip(queries, totals) if n}

    async def count_by_job_state(self, scope: ConnectionScope, kinds: AbstractSet[str]) -> Dict[str, Dict[str, int]]:
        """Count aggregations, never a scan; a state with no record is left out (as in `count_by_state`)."""
        queries = self.job_state_count_queries(scope, kinds)
        totals = await asyncio.gather(*(self._count(q) for _, _, q in queries))
        counts: Dict[str, Dict[str, int]] = {job.value: {} for job in EnrichJob}
        for (job, state, _), n in zip(queries, totals):
            if n:
                counts[job][state] = counts[job].get(state, 0) + n
        return counts

    async def keys_pending_page(self, scope: ConnectionScope, after: Optional[str], limit: int) -> List[DriveIndexRecord]:
        query = self._conn_query(scope).where(filter=FieldFilter("keys_pending", "==", True))
        if after is not None:
            query = query.where(filter=FieldFilter("item_id", ">", after))
        return await self._read(scope, query.order_by("item_id").limit(limit))

    async def get_records_lean(self, scope: ConnectionScope, item_ids: Sequence[str]) -> Dict[str, DriveRecordLean]:
        found: Dict[str, DriveRecordLean] = {}
        for part in _chunks(list(dict.fromkeys(item_ids))):
            refs = [self._ref(scope, i) for i in part]
            async for snap in self._db.get_all(refs, field_paths=[*RECORD_LEAN_FIELDS, "user_id"]):
                if snap.exists and _owned_doc(scope, snap.to_dict(), "record"):
                    lean = lean_record_from_doc(snap.to_dict())
                    found[lean.item_id] = lean
        return found

    # -- Search v2: chunk keys (§25.2.2) ---------------------------------------------------------------------------

    def word_keys_query(self, scope: ConnectionScope, keys: Sequence[str]) -> Any:
        """`find_chunks_by_word_keys`' query before its cursor and limit, None without keys (smoke script)."""
        wanted = _query_keys(keys, "find_chunks_by_word_keys")
        if not wanted:
            return None
        return (self._conn_chunks(scope).where(filter=FieldFilter("word_keys", "array_contains_any", wanted))
                .order_by("item_id").order_by("generation").order_by("index"))

    async def find_chunks_by_word_keys(self, scope: ConnectionScope, keys: Sequence[str], limit: int,
                                       after_item_id: Optional[str] = None) -> List[DriveChunkLean]:
        """A cursor on item_id alone positions past every chunk of that item (as `find_next_file_with_term`)."""
        query = self.word_keys_query(scope, keys)
        if query is None:
            return []
        if after_item_id is not None:
            query = query.start_after({"item_id": after_item_id})
        snaps = await query.select(list(CHUNK_LEAN_FIELDS)).limit(limit).get()
        return _owned_all(scope, [chunk_lean_from_doc(snap.to_dict()) for snap in snaps], "chunk")

    async def _keys_by_id(self, scope: ConnectionScope, refs_of: Callable[[ChunkId], Any], ids: Sequence[ChunkId],
                          field: str) -> Dict[ChunkId, Tuple[str, ...]]:
        found: Dict[ChunkId, Tuple[str, ...]] = {}
        wanted = list(dict.fromkeys(ids))
        for part in _chunks(wanted):
            async for snap in self._db.get_all([refs_of(i) for i in part],
                                               field_paths=["user_id", "item_id", "generation", "index", field]):
                data = snap.to_dict() if snap.exists else None
                if data and _owned_doc(scope, data, field):
                    found[(data["item_id"], int(data["generation"]), int(data["index"]))] = _strs(data.get(field))
        return found

    async def get_chunk_keys(self, scope: ConnectionScope, ids: Sequence[ChunkId]) -> Dict[ChunkId, Tuple[str, ...]]:
        return await self._keys_by_id(scope, lambda i: self._chunk_ref(scope, *i), ids, "word_keys")

    # -- Search v2: hint documents (§25.2.2) -------------------------------------------------------------------------

    @property
    def _hint_col(self) -> Any:
        return self._db.collection(self._hints_name)

    def _hint_ref(self, scope: ConnectionScope, item_id: str, generation: int, index: int) -> Any:
        return self._hint_col.document(chunk_doc_id(scope, item_id, generation, index))

    def _conn_hints(self, scope: ConnectionScope) -> Any:
        return self._hint_col.where(filter=FieldFilter("connection_id", "==", scope.connection_id))

    def hint_keys_query(self, scope: ConnectionScope, keys: Sequence[str]) -> Any:
        """`find_hints_by_keys`' query before its cursor and limit, None without keys (smoke script). Kind is never
        in it: the caller post-filters (§25.5.5, no `kind + hint_keys` composite)."""
        wanted = _query_keys(keys, "find_hints_by_keys")
        if not wanted:
            return None
        return (self._conn_hints(scope).where(filter=FieldFilter("hint_keys", "array_contains_any", wanted))
                .order_by("item_id").order_by("generation").order_by("index"))

    async def find_hints_by_keys(self, scope: ConnectionScope, keys: Sequence[str], limit: int,
                                 after_item_id: Optional[str] = None) -> List[DriveHintLean]:
        query = self.hint_keys_query(scope, keys)
        if query is None:
            return []
        if after_item_id is not None:
            query = query.start_after({"item_id": after_item_id})
        snaps = await query.select(list(HINT_LEAN_FIELDS)).limit(limit).get()
        return _owned_all(scope, [hint_lean_from_doc(snap.to_dict()) for snap in snaps], "hint")

    async def get_hint_keys(self, scope: ConnectionScope, ids: Sequence[ChunkId]) -> Dict[ChunkId, Tuple[str, ...]]:
        return await self._keys_by_id(scope, lambda i: self._hint_ref(scope, *i), ids, "hint_keys")

    async def find_nearest_hints(self, scope: ConnectionScope, vector: Sequence[float], limit: int,
                                 kind: Optional[str] = None) -> List[Tuple[DriveHintLean, float]]:
        query = self._conn_hints(scope)
        if kind is not None:
            query = query.where(filter=FieldFilter("kind", "==", kind))
        # as find_nearest_cards: under a projection the distance comes back only when its name is selected too
        nearest = query.select([*HINT_LEAN_FIELDS, HINT_DISTANCE]).find_nearest(
            vector_field=HINT_VECTOR, query_vector=Vector([float(x) for x in vector]), limit=limit,
            distance_measure=DistanceMeasure.COSINE, distance_result_field=HINT_DISTANCE)
        hits: List[Tuple[DriveHintLean, float]] = []
        for snap in await nearest.get():
            data = snap.to_dict()
            hits.append((hint_lean_from_doc(data), float(data[HINT_DISTANCE])))
        return _owned_pairs(scope, hits, "hint")

    async def find_nearest_hints_in(self, scope: ConnectionScope, vector: Sequence[float], limit: int,
                                    item_ids: Sequence[str]) -> List[Tuple[DriveHintLean, float]]:
        """`connection_id ==` and `item_id in [...]` before `find_nearest` (composite connection_id, item_id, hint_vector; RFC
        Δ246)."""
        wanted = _knn_item_ids(item_ids, "find_nearest_hints_in")
        if not wanted:
            return []
        query = self._conn_hints(scope).where(filter=FieldFilter("item_id", "in", wanted))
        nearest = query.select([*HINT_LEAN_FIELDS, HINT_DISTANCE]).find_nearest(
            vector_field=HINT_VECTOR, query_vector=Vector([float(x) for x in vector]), limit=limit,
            distance_measure=DistanceMeasure.COSINE, distance_result_field=HINT_DISTANCE)
        hits: List[Tuple[DriveHintLean, float]] = []
        for snap in await nearest.get():
            data = snap.to_dict()
            hits.append((hint_lean_from_doc(data), float(data[HINT_DISTANCE])))
        return _owned_pairs(scope, hits, "hint")

    def _generation_hints(self, scope: ConnectionScope, item_id: str, generation: int) -> Any:
        return (self._conn_hints(scope).where(filter=FieldFilter("item_id", "==", item_id))
                .where(filter=FieldFilter("generation", "==", generation)).order_by("index"))

    async def get_hints(self, scope: ConnectionScope, item_id: str, generation: int) -> List[DriveHintDoc]:
        snaps = await self._generation_hints(scope, item_id, generation).select(list(HINT_FIELDS)).get()
        return _owned_all(scope, [hint_from_doc(snap.to_dict()) for snap in snaps], "hint")

    async def get_hints_with_vectors(self, scope: ConnectionScope, item_id: str,
                                     generation: int) -> List[Tuple[DriveHintDoc, List[float]]]:
        query = self._generation_hints(scope, item_id, generation).select([*HINT_FIELDS, HINT_VECTOR])
        rows: List[Tuple[DriveHintDoc, List[float]]] = []
        for snap in await query.get():
            data = snap.to_dict()
            rows.append((hint_from_doc(data), [float(x) for x in data.get(HINT_VECTOR) or ()]))
        return _owned_pairs(scope, rows, "hint")

    async def write_hints(self, docs: Sequence[DriveHintDoc], vectors: Sequence[Sequence[float]]) -> None:
        if len(docs) != len(vectors):
            logger.error(f"[DriveIndex] refused hint write: {len(docs)} documents but {len(vectors)} vectors")
            raise ValueError(f"{len(docs)} hint documents but {len(vectors)} vectors")
        for doc in docs:
            _connection_of("hint", doc.connection_id)
        writes = []
        for doc, vector in zip(docs, vectors):
            data = hint_to_doc(doc)
            data[HINT_VECTOR] = Vector([float(x) for x in vector])
            writes.append((self._hint_ref(_scope_of(doc), doc.item_id, doc.generation, doc.index), data))
        await self._set_in_batches(writes)

    async def delete_hints_except(self, scope: ConnectionScope, item_id: str, keep_generation: Optional[int]) -> int:
        """Equality filters only, the generation compared here (as `delete_chunks_except`)."""
        query = (self._conn_hints(scope).where(filter=FieldFilter("item_id", "==", item_id))
                 .select(["user_id", "generation"]))
        doomed = [snap.reference for snap in await query.get()
                  if (snap.to_dict() or {}).get("generation") != keep_generation
                  and _owned_doc(scope, snap.to_dict() or {}, "hint")]
        await self._delete_refs(doomed, KEYED_DELETE_BATCH)
        return len(doomed)

    async def delete_user_hints(self, scope: ConnectionScope, limit: int) -> int:
        snaps = await self._conn_hints(scope).select([FieldPath.document_id()]).limit(limit).get()
        await self._delete_refs([snap.reference for snap in snaps], KEYED_DELETE_BATCH)
        return len(snaps)

    async def hints_page(self, scope: ConnectionScope, after: Optional[ChunkId], limit: int) -> List[DriveHintLean]:
        query = self._conn_hints(scope).order_by("item_id").order_by("generation").order_by("index")
        if after is not None:
            query = query.start_after({"item_id": after[0], "generation": after[1], "index": after[2]})
        snaps = await query.select(list(HINT_LEAN_FIELDS)).limit(limit).get()
        return _owned_all(scope, [hint_lean_from_doc(snap.to_dict()) for snap in snaps], "hint")

    # -- Search v2: model usage and the initial build (§25.4.5, D27) ----------------------------------------------------

    @property
    def _usage_col(self) -> Any:
        return self._db.collection(self._usage_name)

    async def get_model_usage(self, user_id: str, month: str) -> ModelUsageMonth:
        snap = await self._usage_col.document(usage_doc_id(user_id, month)).get()
        return usage_from_doc(snap.to_dict()) if snap.exists else ModelUsageMonth()

    async def add_model_usage(self, user_id: str, month: str, day: str, cls: str, usd: float, fallback_usd: float,
                              calls: int, covered_usd: float = 0.0) -> None:
        """One merge write with server-side increments: concurrent adds never lose one (no transaction). The initial
        build's share is written only when there is one."""
        name = f"{UsageClass(cls).value}_usd"   # ValueError for an unknown class, before any write
        data: Dict[str, Any] = {
            "user_id": user_id, "month": month, USAGE_EXPIRES_AT: usage_expires_at(month),
            name: firestore.Increment(float(usd)), "fallback_usd": firestore.Increment(float(fallback_usd)),
            "calls": firestore.Increment(int(calls)),
        }
        if day:   # "" = no daily entry (a booking into a month other than the day's)
            data["daily"] = {day: {"total_usd": firestore.Increment(float(usd)),
                                   "fallback_usd": firestore.Increment(float(fallback_usd))}}
        if covered_usd > 0:
            data[f"{UsageClass(cls).value}_initial_usd"] = firestore.Increment(float(covered_usd))
        await self._usage_col.document(usage_doc_id(user_id, month)).set(data, merge=True)

    async def mark_fallback_alerted(self, user_id: str, month: str, day: str) -> None:
        data: Dict[str, Any] = {"user_id": user_id, "month": month, USAGE_EXPIRES_AT: usage_expires_at(month),
                                "fallback_alerted_day": day}
        await self._usage_col.document(usage_doc_id(user_id, month)).set(data, merge=True)

    async def reserve_model_usd(self, user_id: str, month: str, cls: str, delta_usd: float) -> None:
        """One merge write with a server-side increment on `<cls>_reserved_usd`: concurrent reservations never lose
        one, and nothing spans two documents (G9: the month is the reservation's)."""
        name = reserved_field(cls)   # ValueError for a class with no reservations, before any write
        data: Dict[str, Any] = {"user_id": user_id, "month": month, USAGE_EXPIRES_AT: usage_expires_at(month),
                                name: firestore.Increment(float(delta_usd))}
        await self._usage_col.document(usage_doc_id(user_id, month)).set(data, merge=True)

    async def get_initial_build(self, user_id: str, realm: str, subject: str) -> InitialBuild:
        snap = await self._usage_col.document(initial_build_doc_id(user_id, realm, subject)).get()
        return initial_from_doc(snap.to_dict()) if snap.exists else new_initial_build()

    async def spend_initial_build(self, user_id: str, realm: str, subject: str, usd: float,
                                  now: datetime) -> Tuple[InitialBuild, float]:
        ref = self._usage_col.document(initial_build_doc_id(user_id, realm, subject))

        async def _spend(transaction: Any) -> Tuple[InitialBuild, float]:
            snap = await ref.get(transaction=transaction)
            before = initial_from_doc(snap.to_dict()) if snap.exists else new_initial_build()
            after, covered = spent_initial(before, usd, now)
            if after != before:
                transaction.set(ref, initial_to_doc(user_id, after))
            return after, covered

        async with self._initial_lock:
            return await run_transaction(self._db, _spend, what="drive index spend initial build")

    async def close_initial_build(self, user_id: str, realm: str, subject: str, now: datetime) -> None:
        ref = self._usage_col.document(initial_build_doc_id(user_id, realm, subject))

        async def _close(transaction: Any) -> None:
            snap = await ref.get(transaction=transaction)
            before = initial_from_doc(snap.to_dict()) if snap.exists else new_initial_build()
            after = closed_initial(before, now)
            if after != before:
                transaction.set(ref, initial_to_doc(user_id, after))

        async with self._initial_lock:
            await run_transaction(self._db, _close, what="drive index close initial build")


    # -- transcripts: jobs, window results, batches, the store (§27.3-§27.5, §27.8 b) ---------------------------------

    def _job_ref(self, scope: ConnectionScope, item_id: str) -> Any:
        return self._db.collection(self._jobs_name).document(transcript_job_doc_id(scope, item_id))

    def _window_col(self, scope: ConnectionScope, item_id: str) -> Any:
        """The job's `windows` subcollection (G11)."""
        return self._db.collection(
            f"{self._jobs_name}/{transcript_job_doc_id(scope, item_id)}/{self._windows_name}")

    def _batch_ref(self, scope: ConnectionScope, name: str) -> Any:
        return self._db.collection(self._batches_name).document(transcript_batch_doc_id(scope, name))

    def _transcript_ref(self, user_id: str, content_key: str) -> Any:
        return self._db.collection(self._transcripts_name).document(transcript_doc_id(user_id, content_key))

    def _parts_col(self, user_id: str, content_key: str) -> Any:
        return self._db.collection(f"{self._transcripts_name}/{transcript_doc_id(user_id, content_key)}/{self._parts_name}")

    async def get_transcript_job(self, scope: ConnectionScope, item_id: str) -> Optional[TranscriptJob]:
        snap = await self._job_ref(scope, item_id).get()
        if not snap.exists or not _owned_doc(scope, snap.to_dict(), "transcript job"):
            return None
        return job_from_doc(snap.to_dict())

    async def save_transcript_job(self, job: TranscriptJob) -> None:
        _refuse_urls("job", job_url_fields(job))
        _connection_of("transcript job", job.connection_id)
        await self._job_ref(_scope_of(job), job.item_id).set(job_to_doc(job))

    async def delete_transcript_job(self, scope: ConnectionScope, item_id: str) -> None:
        snap = await self._job_ref(scope, item_id).get(field_paths=["user_id"])
        if snap.exists and not _owned_doc(scope, snap.to_dict() or {}, "transcript job"):
            return   # another user's job under this id is never deleted (I3)
        snaps = await self._window_col(scope, item_id).select([FieldPath.document_id()]).get()
        await self._delete_refs([snap.reference for snap in snaps], KEYED_DELETE_BATCH)
        await self._job_ref(scope, item_id).delete()

    async def save_window_result(self, scope: ConnectionScope, item_id: str, index: int, result: WindowTranscript) -> None:
        await self._window_col(scope, item_id).document(str(index)).set(
            window_result_to_doc(scope, item_id, index, result))

    async def get_window_results(self, scope: ConnectionScope, item_id: str) -> Dict[int, WindowTranscript]:
        snaps = await self._window_col(scope, item_id).order_by("index").get()
        results = {}
        for snap in snaps:
            data = snap.to_dict()
            if _owned_doc(scope, data, "transcript window"):
                results[int(data["index"])] = window_result_from_doc(data)
        return results

    async def create_batch(self, batch: TranscriptBatch) -> bool:
        _refuse_urls("batch", batch_url_fields(batch))
        batch = normalized_batch(batch)
        try:
            await self._batch_ref(_scope_of(batch), batch.name).create(batch_to_doc(batch))
        except AlreadyExists:
            return False
        return True

    async def save_batch(self, batch: TranscriptBatch) -> None:
        _refuse_urls("batch", batch_url_fields(batch))
        batch = normalized_batch(batch)
        await self._batch_ref(_scope_of(batch), batch.name).set(batch_to_doc(batch))

    async def delete_batch(self, scope: ConnectionScope, name: str) -> None:
        ref = self._batch_ref(scope, name)
        snap = await ref.get(field_paths=["user_id"])
        if snap.exists and _owned_doc(scope, snap.to_dict() or {}, "transcript batch"):
            await ref.delete()

    async def get_open_batches(self, scope: ConnectionScope, now: datetime, limit: int) -> List[TranscriptBatch]:
        query = (self._db.collection(self._batches_name)
                 .where(filter=FieldFilter("connection_id", "==", scope.connection_id))
                 .where(filter=FieldFilter("next_poll_at", "<=", now)).order_by("next_poll_at").limit(limit))
        out: List[TranscriptBatch] = []
        for snap in await query.get():   # one unreadable document is dropped alone, never the poll of the others
            try:
                if _owned_doc(scope, snap.to_dict(), "transcript batch"):
                    out.append(batch_from_doc(snap.to_dict()))
            except (KeyError, ValueError, TypeError) as exc:
                logger.error(f"[DriveIndex] a transcript batch document of connection={scope.connection_id[:8]} is "
                             f"unreadable "
                             f"({type(exc).__name__}): skipped")
        return out

    async def get_transcript(self, user_id: str, content_key: str) -> Optional[StoredTranscript]:
        """Head and parts are separate reads, so a put landing between them shows as a token mismatch: the head is read
        once more and, if its token changed, the parts again. Absent (and an ERROR) only when an unchanged head still
        lacks parts."""
        ref = self._transcript_ref(user_id, content_key)
        snap = await ref.get()
        for attempt in (1, 2):
            if not snap.exists:
                return None
            head = snap.to_dict()
            parts = int(head.get("parts", 0))
            if parts == 0:
                return transcript_from_doc(head, head.get("segments") or ())
            token = head.get("token", "")
            by_index: Dict[int, Any] = {}
            for part in await self._parts_col(user_id, content_key).order_by("index").get():
                data = part.to_dict()
                if data.get("token", "") == token and int(data["index"]) < parts:   # extras of other puts are ignored
                    by_index[int(data["index"])] = data.get("segments") or []
            if set(by_index) == set(range(parts)):
                return transcript_from_doc(head, [seg for i in range(parts) for seg in by_index[i]])
            if attempt == 2:
                break
            snap = await ref.get()
            if snap.exists and (snap.to_dict() or {}).get("token", "") == token:
                break   # the head did not move: the parts really are missing
        logger.error(f"[DriveIndex] transcript store: head names {parts} parts, found {len(by_index)}")
        return None

    async def put_transcript(self, user_id: str, stored: StoredTranscript) -> None:
        """One head document; the segments inline while the whole fits TRANSCRIPT_DOC_BYTES, otherwise in part
        documents, written first, the head last. Every put carries a fresh token, written into the head and each part
        (part ids carry it too): a head only ever reads the parts of its own put, so a put cut before its head leaves
        the old transcript whole, and a leftover of another put is ignored. The parts of other tokens are deleted
        after the head."""
        encoded = [_segment_to_doc(s) for s in stored.transcript.segments] if stored.transcript else []
        head = transcript_head_to_doc(user_id, stored, 0)
        token = uuid.uuid4().hex
        head["token"] = token
        if stored_bytes(head) + stored_bytes(encoded) + _DOC_OVERHEAD_BYTES <= TRANSCRIPT_DOC_BYTES:
            if encoded:
                head["segments"] = encoded
            parts: List[List[Mapping[str, Any]]] = []
        else:
            parts = split_segments(encoded, TRANSCRIPT_DOC_BYTES - _PART_MARGIN_BYTES)
            head["parts"] = len(parts)
        col = self._parts_col(user_id, stored.content_key)
        for n, segments in enumerate(parts):
            await col.document(f"{token}-{n}").set({"user_id": user_id, "content_key": stored.content_key,
                                                    "index": n, "token": token, "segments": list(segments)})
        await self._transcript_ref(user_id, stored.content_key).set(head)
        stale = [snap.reference for snap in await col.select(["token"]).get()
                 if (snap.to_dict() or {}).get("token") != token]
        await self._delete_refs(stale, KEYED_DELETE_BATCH)

    async def touch_transcript(self, user_id: str, content_key: str, last_used_at: datetime) -> None:
        try:
            await self._transcript_ref(user_id, content_key).update({"last_used_at": last_used_at})
        except NotFound:
            return   # never creates a head; the transcript was removed

    async def retain_transcript(self, user_id: str, content_key: str, at: datetime, reason: str) -> bool:
        """A transaction on the head only (an earlier mark keeps its time); never creates a head."""
        ref = self._transcript_ref(user_id, content_key)

        async def _retain(transaction: Any) -> bool:
            snap = await ref.get(transaction=transaction)
            if not snap.exists:
                return False
            if (snap.to_dict() or {}).get("retained_at") is None:
                transaction.update(ref, {"retained_at": at, "retained_reason": reason})
            return True

        return bool(await run_transaction(self._db, _retain, what="drive index retain transcript"))

    async def transcript_retained(self, user_id: str, content_key: str) -> bool:
        snap = await self._transcript_ref(user_id, content_key).get(field_paths=["retained_at"])
        return bool(snap.exists and (snap.to_dict() or {}).get("retained_at") is not None)

    async def retained_transcripts(self, user_id: str, limit: int) -> List[str]:
        query = (self._db.collection(self._transcripts_name).where(filter=FieldFilter("user_id", "==", user_id))
                 .where(filter=FieldFilter("retained_reason", "==", RETAINED_DISCONNECT))
                 .select(["content_key"]).limit(limit))
        return [str((snap.to_dict() or {}).get("content_key") or "") for snap in await query.get()]

    async def delete_transcript(self, user_id: str, content_key: str) -> None:
        await self._transcript_ref(user_id, content_key).delete()
        snaps = await self._parts_col(user_id, content_key).select([FieldPath.document_id()]).get()
        await self._delete_refs([snap.reference for snap in snaps], KEYED_DELETE_BATCH)

    # -- transcripts: queues on the records, copies in flight, orphans, purge (§27.3, §27.8 b, G12) ----------------------

    async def transcript_queue(self, scope: ConnectionScope, limit: int) -> List[DriveIndexRecord]:
        """`transcript_state == "ready"`, the `enrich_queue` order: (effective_day DESC, parent_id, item_id)."""
        query = (self._conn_query(scope).where(filter=FieldFilter("transcript_state", "==", JobState.READY.value))
                 .order_by("effective_day", direction=firestore.Query.DESCENDING)
                 .order_by("parent_id").order_by("item_id").limit(limit))
        return await self._read(scope, query)

    async def transcript_wakeups(self, scope: ConnectionScope, now: datetime, limit: int) -> List[DriveIndexRecord]:
        query = (self._conn_query(scope).where(filter=FieldFilter("transcript_wake_at", "<=", now))
                 .order_by("transcript_wake_at").order_by("item_id").limit(limit))
        return await self._read(scope, query)

    async def transcript_records(self, scope: ConnectionScope, state: str, limit: int,
                                 after: Optional[str] = None) -> List[DriveIndexRecord]:
        """Two equality filters and no ordering (single-field indexes serve it, the `delete_chunks_except` practice);
        Firestore returns them in document-id order (`record_doc_id`: the connection, then the item id). `after` adds a range on
        the document id (the implicit order), which the same single-field indexes serve: no composite."""
        query = self._conn_query(scope).where(filter=FieldFilter("transcript_state", "==", state))
        if after is not None:
            query = query.where(filter=FieldFilter(FieldPath.document_id(), ">", self._ref(scope, after)))
        return await self._read(scope, query.limit(limit))

    async def mirror_queue(self, scope: ConnectionScope, limit: int) -> List[DriveIndexRecord]:
        """`mirror_due == true`, newest `effective_day` first, then item id (one composite, §27.15 step 8c)."""
        query = (self._conn_query(scope).where(filter=FieldFilter("mirror_due", "==", True))
                 .order_by("effective_day", direction=firestore.Query.DESCENDING).order_by("item_id").limit(limit))
        return await self._read(scope, query)

    async def mirror_wakeups(self, scope: ConnectionScope, now: datetime, limit: int) -> List[DriveIndexRecord]:
        query = (self._conn_query(scope).where(filter=FieldFilter("mirror_retry_at", "<=", now))
                 .order_by("mirror_retry_at").order_by("item_id").limit(limit))
        return await self._read(scope, query)

    async def jobs_by_content_key(self, scope: ConnectionScope, content_key: str) -> List[TranscriptJob]:
        """A QUERY on the raw `content_key` field (the document id is escaped, never matched): the jobs of one
        connection that carry the key. Few by construction (copies of one recording)."""
        query = (self._db.collection(self._jobs_name)
                 .where(filter=FieldFilter("connection_id", "==", scope.connection_id))
                 .where(filter=FieldFilter("content_key", "==", content_key)))
        jobs = [job_from_doc(data) for data in (snap.to_dict() for snap in await query.get())
                if _owned_doc(scope, data, "transcript job")]
        return sorted(jobs, key=lambda j: j.item_id)

    async def orphan_transcripts(self, user_id: str, before: datetime, limit: int) -> List[str]:
        """Content keys of the heads last used before `before`, least recently used first (the sweep deletes the ones
        no record references, §27.8 b)."""
        query = (self._db.collection(self._transcripts_name).where(filter=FieldFilter("user_id", "==", user_id))
                 .where(filter=FieldFilter("last_used_at", "<", before)).order_by("last_used_at")
                 .select(["content_key"]).limit(limit))
        return [(snap.to_dict() or {}).get("content_key", "") for snap in await query.get()]

    async def transcript_key_in_use(self, user_id: str, content_key: str) -> bool:
        """Two equality filters, one document id read (the `transcript_records` practice: single-field indexes). By
        `user_id`, on purpose: the store is user-scoped, so a record of any connection of the user keeps the head."""
        query = (self._records.where(filter=FieldFilter("user_id", "==", user_id))
                 .where(filter=FieldFilter("transcript_key", "==", content_key))
                 .select([FieldPath.document_id()]).limit(1))
        return bool(await query.get())

    async def transcript_key_used_elsewhere(self, scope: ConnectionScope, content_key: str) -> bool:
        """The `transcript_key_in_use` query reading `connection_id` (a recording has a handful of copies at most)."""
        query = (self._records.where(filter=FieldFilter("user_id", "==", scope.user_id))
                 .where(filter=FieldFilter("transcript_key", "==", content_key)).select(["connection_id"]))
        return any((snap.to_dict() or {}).get("connection_id") != scope.connection_id for snap in await query.get())

    @property
    def windows_group(self) -> str:
        """The collection-group id of the window results (env-prefixed, T-R13). Not a port member."""
        return self._windows_name

    @property
    def parts_group(self) -> str:
        return self._parts_name

    async def user_subdoc_refs(self, group: str, user_id: str, limit: int) -> List[Any]:
        """References of the user's documents in the collection group `group` (the env-prefixed parts name: the store
        is user-scoped), under any parent: the sweep deletes the ones whose parent is gone. Not a port method: the
        smoke script runs it (read-only)."""
        return await self._subdoc_refs(group, "user_id", user_id, limit)

    async def connection_subdoc_refs(self, group: str, connection_id: str, limit: int) -> List[Any]:
        """`user_subdoc_refs` by `connection_id`: the window results, which belong to one connection's jobs (§8). Not a
        port method: the smoke script runs it (read-only)."""
        return await self._subdoc_refs(group, "connection_id", connection_id, limit)

    async def _subdoc_refs(self, group: str, field: str, value: str, limit: int) -> List[Any]:
        query = (self._db.collection_group(group).where(filter=FieldFilter(field, "==", value))
                 .order_by("index").select([FieldPath.document_id()]).limit(limit))
        return [snap.reference for snap in await query.get()]

    async def _purge_with_subdocs(self, collection: str, sub: Optional[str], field: str, value: str,
                                  limit: int) -> int:
        """Delete up to `limit` documents with `field == value` from `collection` (`user_id` for the store,
        `connection_id` for jobs and batches), each one's `sub` subcollection first (a crash leaves the parent, so the
        next call finds it again). One equality and direct subcollection reads only."""
        snaps = await (self._db.collection(collection).where(filter=FieldFilter(field, "==", value))
                       .select([FieldPath.document_id()]).limit(limit).get())
        subdocs: List[Any] = []
        if sub is not None:
            for snap in snaps:
                col = self._db.collection(f"{collection}/{snap.reference.id}/{sub}")
                subdocs += [s.reference for s in await col.select([FieldPath.document_id()]).get()]
        await self._delete_refs(subdocs, KEYED_DELETE_BATCH)
        await self._delete_refs([snap.reference for snap in snaps], KEYED_DELETE_BATCH)
        return len(snaps)

    async def delete_user_transcript_orphans(self, scope: ConnectionScope, limit: int, *, keep_transcripts: bool) -> int:
        """All of the connection's window documents and, unless `keep_transcripts`, the user's part documents, up to
        `limit` in all (collection-group sweeps), live ones included. Only after the three helpers returned 0 in the
        same purge; `keep_transcripts` never touches the parts group."""
        deleted = 0
        groups = (((self._windows_name, "connection_id", scope.connection_id),) if keep_transcripts
                  else ((self._windows_name, "connection_id", scope.connection_id),
                        (self._parts_name, "user_id", scope.user_id)))
        for group, field, value in groups:
            refs = await self._subdoc_refs(group, field, value, limit - deleted)
            await self._delete_refs(refs, KEYED_DELETE_BATCH)
            deleted += len(refs)
            if deleted >= limit:
                break
        return deleted

    async def delete_user_transcript_jobs(self, scope: ConnectionScope, limit: int) -> int:
        """Jobs and their window documents."""
        return await self._purge_with_subdocs(self._jobs_name, self._windows_name, "connection_id",
                                              scope.connection_id, limit)

    async def delete_user_batches(self, scope: ConnectionScope, limit: int) -> int:
        return await self._purge_with_subdocs(self._batches_name, None, "connection_id", scope.connection_id, limit)

    async def delete_user_transcripts(self, user_id: str, limit: int) -> int:
        """Store heads and their part documents (any token)."""
        return await self._purge_with_subdocs(self._transcripts_name, self._parts_name, "user_id", user_id, limit)

    async def delete_user_transcripts_except(self, user_id: str, limit: int, keep: FrozenSet[str],
                                             after: Optional[str] = None) -> Tuple[int, Optional[str]]:
        """One page of the user's heads by document id (equality on `user_id` and the implicit order: single-field
        indexes serve it), the unkept ones deleted with their parts. `next_cursor` is the page's last id, None only when
        the page came back short (the end): a page of kept heads deletes nothing and is not the end (Δ214)."""
        query = self._db.collection(self._transcripts_name).where(filter=FieldFilter("user_id", "==", user_id))
        if after is not None:
            query = query.where(filter=FieldFilter(FieldPath.document_id(), ">",
                                                   self._db.collection(self._transcripts_name).document(after)))
        snaps = await query.select(["content_key"]).limit(limit).get()
        doomed = [snap for snap in snaps if (snap.to_dict() or {}).get("content_key", "") not in keep]
        subdocs: List[Any] = []
        for snap in doomed:
            col = self._db.collection(f"{self._transcripts_name}/{snap.reference.id}/{self._parts_name}")
            subdocs += [s.reference for s in await col.select([FieldPath.document_id()]).get()]
        await self._delete_refs(subdocs, KEYED_DELETE_BATCH)
        await self._delete_refs([snap.reference for snap in doomed], KEYED_DELETE_BATCH)
        return len(doomed), (snaps[-1].reference.id if snaps and len(snaps) >= limit else None)


# Transient on Firestore's side: the same call may succeed later, so it is never one file's failure (§8.2).
_TRANSIENT = (DeadlineExceeded, ServiceUnavailable, InternalServerError, Aborted, ResourceExhausted)
# A query whose composite index is missing or still building (final review F4-2): no file's fault, and it does not heal
# by itself — logged as an error, and systemic for the tick like a transient error, so no file is counted for it.
_MISSING_INDEX = (FailedPrecondition,)



def _store_errors(method: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(method)
    async def run(*args: Any, **kwargs: Any) -> Any:
        try:
            return await method(*args, **kwargs)
        except _TRANSIENT as exc:
            logger.warning(f"[DriveIndex] index store {method.__name__} failed: {type(exc).__name__}: {exc}")
            raise DriveIndexStoreUnavailable(f"{method.__name__}: {type(exc).__name__}") from exc
        except _MISSING_INDEX as exc:
            logger.error(f"[DriveIndex] index store {method.__name__} failed, an index is missing or building: "
                         f"{type(exc).__name__}: {exc}")
            # the provider's message names the index to create (the smoke check and the deploy step print it)
            raise DriveIndexStoreUnavailable(f"{method.__name__}: {type(exc).__name__}: {exc}") from exc
    return run



for _name, _method in list(vars(FirestoreDriveIndexRepository).items()):
    if not _name.startswith("_") and inspect.iscoroutinefunction(_method):
        setattr(FirestoreDriveIndexRepository, _name, _store_errors(_method))
