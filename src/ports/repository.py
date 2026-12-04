from abc import ABC, abstractmethod
from datetime import datetime
from typing import AbstractSet, List, Optional, Dict, Any, Mapping, Sequence, Tuple
from ..domain.due_fact import DueFact
from ..domain.entities import FactEntity, FactState
from ..domain.stored_fact import StoredFact

class FactRepository(ABC):
    """
    Port for fact storage and retrieval (one document per fact, three embedding vectors).

    Holds for every method unless the method says otherwise:
    - Tenancy: `account_id` is the tenant; an `owner_id` argument is an account id. A read scoped to
      an account returns only that account's facts. By-id methods are not scoped: the caller compares
      `account_id`.
    - Current: a read of "current" facts filters on `state == "current"`, never on `is_current`
      (`is_current` means latest document of its lineage).
    - Identity: `id` is the document id. get_fact_by_id and get_paginated_facts
      read it from the stored `id` field, which every
      writer sets equal to the document id; a document written outside this port with a different or
      missing `id` reads back with that value (or a fresh uuid). resolve_current, get_lineage and
      get_latest_fact_by_lineage take it from the document id.
    - Legacy documents: a document with `owner_id` and no `account_id` is absent from every
      account-scoped read (they filter the stored `account_id`). Where one is returned (by-id reads,
      resolve_current), `owner_id` reads as `account_id` and
      `created_by_user_id`; an in-place write (update_fact_fields) refuses it with PermissionError, since tenancy of
      a write is the stored `account_id`. A missing `visibility`
      reads as account_shared, "private" as user_private. A document without `state` matches no
      state-filtered read. A document missing a field a read orders by is absent from that read
      (observed). A stored document that does not validate as FactEntity fails the whole call
      (observed).
    - Vectors are returned as lists of floats. A read with a projection leaves the omitted fields at
      the model default (named per method).
    - Atomicity: add_fact is an unconditional whole-document write, last writer wins. The
      version and in-place writes (write_superseding, update_fact_fields) are transactions
      under an `update_time` precondition: a document changed since it was read raises FactWriteConflict and
      nothing is written. A StoredFact carries the token it was read with; compare it for equality only.
    - Errors: backend errors propagate unless the method says it never raises.
    """

    @abstractmethod
    async def add_fact(self, fact: FactEntity) -> str:
        """Store `fact` as document `fact.id` and return `fact.id`.

        Tenancy: stored as given; the caller sets account_id.
        Idempotency: a document with that id is replaced, so one id is one document.
        """
        pass

    @abstractmethod
    async def stored_account_ids(self, fact_ids: Sequence[str]) -> Dict[str, str]:
        """Return, for each id of `fact_ids` that is stored, the account that holds it (the restore's id check).

        Tenancy: none, by id; the caller compares the account. A legacy document's `owner_id` reads as its
            account; a stored document with neither field is absent (observed).
        Returns: id -> account id; an id not stored is absent. Duplicates in `fact_ids` read once.
        Limit: none; the ids are read in chunks.
        Projection: the account fields only; no document is validated as FactEntity.
        """
        pass

    @abstractmethod
    async def create_absent(self, facts: Sequence[FactEntity]) -> List[str]:
        """Store each fact as document `fact.id` only when no document has that id; return the ids created, in input
        order (the restore from a data export).

        Tenancy: stored as given; the caller sets account_id and created_by_user_id (and checked the ids with
            stored_account_ids).
        Effect: create-only: an existing document is never changed, whatever account holds it, and its id is not
            returned. The stored form is add_fact's (vectors stored as vectors, the priority rank field).
        Input: every fact carries `vector`, `tags_vector` and `metadata_vector` (`label_vector` may be None); a fact
            without one raises ValueError before any write. One id twice in `facts` is created once (the first).
        Atomicity: one transaction per chunk of at most 100 facts (read the chunk's ids, then create the absent
            ones). A document written meanwhile under one of the ids is read as present by the retried transaction.
        Errors: a chunk whose transaction fails raises (the adapter logs it); the ids of earlier chunks stay
            created, so the caller's re-run of the same facts is safe.
        """
        pass

    @abstractmethod
    async def get_fact_by_id(self, fact_id: str) -> Optional[FactEntity]:
        """Return the fact stored under `fact_id` in any state.

        Returns every FactEntity field as stored, vectors as lists, so a read-modify-write
        loses no FactEntity field.
        Tenancy: none; the caller compares account_id.
        Errors: a missing id returns None.
        """
        pass

    @abstractmethod
    async def get_active_facts(self, owner_id: str, tags: Optional[List[str]] = None) -> List[FactEntity]:
        """Return every `state == "current"` fact of account `owner_id`.

        Args:
            owner_id: account id ("SYSTEM" holds the system prompt components).
            tags: when set, only facts carrying at least one of these tags.

        Order: none; callers sort.
        Limit: none.
        Projection: no vectors; temporal_class, context and replaces_fact_id keep the model default;
            expiry_kind, ttl_days and expires_at are returned (observed).
        """
        pass

    @abstractmethod
    async def get_active_facts_ordered(
        self,
        account_id: str,
        limit: Optional[int] = None,
        identity_only: bool = False,
        directive_only: bool = False,
    ) -> List[FactEntity]:
        """Return `state == "current"` facts of `account_id` whose context_priority is not archival.

        Args:
            limit: at most this many; None returns all.
            identity_only: only facts whose profile says `user_identity == true` (the baseline identity block,
                fact profile RFC §6 row 1); a fact with no profile is absent.
            directive_only: only facts stored with `directive == true` (the standing directives, fact profile RFC §6
                row 15); a fact without the field is absent. `identity_only` and `directive_only` together raise
                ValueError before any I/O.

        Order: context_priority critical, high, medium, low; within one priority newest first by
            created_at. The tail is the least essential (the directive cap backstop invalidates it).
        Legacy: a document without a stored priority rank is absent (observed).
        Projection: no vectors; `directive`; of the profile fields only primary_domain, sensitivity and user_identity;
            temporal_class, context, ttl_days, expires_at, replaces_fact_id and the other profile fields
            keep the model default (observed).
        """
        pass

    @abstractmethod
    async def get_longest_facts(self, account_id: str, limit: int) -> List[FactEntity]:
        """Return the `limit` `state == "current"` facts of `account_id` with the most words.

        Order: len(text.split()) descending; ties unspecified.
        Projection: as get_active_facts.
        """
        pass

    @abstractmethod
    async def get_paginated_facts(
        self,
        owner_id: str,
        limit: int = 100,
        cursor_doc_id: Optional[str] = None,
        state: str = "current",
        domain_key: Optional[str] = None,
    ) -> Tuple[List[FactEntity], Optional[str]]:
        """Return one page of `state` facts of account `owner_id` (default `"current"`) and the next cursor.

        Args:
            limit: page size.
            cursor_doc_id: document id of the last fact of the previous page.
            state: `"current"` or `"stale"`; anything else raises ValueError before any I/O.
            domain_key: when set, only facts whose profile `domain_keys` holds that registry key (a fact not yet
                profiled has none, so it is absent).

        Order: newest first by created_at; pages do not overlap and together hold every matching fact.
        Returns: (facts, next_cursor); next_cursor is None exactly when no fact follows this page.
        Legacy: a document without created_at is absent (observed).
        Errors: an unknown cursor id restarts at the first page (observed).
        """
        pass

    @abstractmethod
    async def count_facts_by_domain(
        self, owner_id: str, state: str, domain_keys: Sequence[str],
    ) -> Tuple[int, Dict[str, int]]:
        """Count the `state` facts of account `owner_id`, in all and per registry key, as get_paginated_facts lists them.

        Every number equals the length of the full listing get_paginated_facts gives for the same arguments: the total
        with no `domain_key`, each key's count with that `domain_key`. So a fact whose `domain_keys` hold two of the keys
        counts under both, and a fact not yet profiled counts in the total only; the per-key counts need not add up
        to the total.

        Args:
            state: `"current"` or `"stale"`; anything else raises ValueError before any I/O.
            domain_keys: the registry keys to count; each one is a key of the returned dict, zero included.

        Returns: (total, {key: count}).
        Legacy: a document without created_at is not counted, as it is absent from get_paginated_facts (observed).
        """
        pass

    @abstractmethod
    async def search_facts(
        self,
        query_vector: List[float],
        vector_field: str = "vector",
        limit: int = 5,
        user_id: Optional[str] = None,
        account_id: Optional[str] = None
    ) -> List[FactEntity]:
        """Cosine vector search over the `state == "current"` facts of one account.

        Args:
            vector_field: "vector" | "metadata_vector" | "tags_vector".
            limit: at most this many results.
            user_id, account_id: explicit overrides of the RequestContext ids.

        Tenancy: account_id, else the RequestContext account, else the user id (observed).
        Order: nearest first (callers rank by position, RRF).
        Projection: `vector`, `context` and the expiry decision (expiry_kind, ttl_days, expires_at) are returned;
            tags_vector, metadata_vector and replaces_fact_id are None, is_current is True and last_updated is now
            (model defaults, observed).
        Errors: no user id (argument or RequestContext) raises ValueError.
        """
        pass

    @abstractmethod
    async def resolve_current(
        self, fact_id: str, account_id: str, accepted: AbstractSet[FactState]
    ) -> Optional[StoredFact]:
        """Follow `fact_id` through `superseded_by`, within its lineage, to the document a caller may write.

        Args:
            accepted: the states the walk may end in (domain/fact_lifecycle.py: CONSOLIDATION_ACCEPTS, REVIEW_ACCEPTS, CABINET_ACCEPTS).

        Returns: the end document, whole (vectors included, as lists), with the `update_time` it was read with;
            None when the start document is missing or belongs to another account (decided before any hop).
        Errors: FactResolutionError when the chain cannot end in `accepted` (merged into another lineage, no
            successor stored, successor document missing, an end state not accepted, a cycle or more than
            MAX_FORWARD_HOPS hops). Reads are not transactional; the token is what the write is checked against.
        """
        pass

    @abstractmethod
    async def write_superseding(
        self, new_fact: FactEntity, closures: Sequence[Tuple[StoredFact, Mapping[str, Any]]]
    ) -> None:
        """Create `new_fact` and close every replaced document with its fields, in one transaction.

        `closures` pairs each replaced document with the in-place write that closes it, built by the caller
        (domain.fact_lifecycle.superseded_closure: state superseded, `superseded_by=new_fact.id`, its trail entry). Used
        for a version (one replaced document, same lineage) and a merge. `new_fact` is stored as given: its own trail is
        the caller's, and it is stored as add_fact stores a fact. The store decides nothing about either: it applies them.
        Atomicity: each replaced document must still carry the `update_time` it was read with; otherwise
            FactWriteConflict naming it, nothing written. A read-time abort, or a client that gave up after
            repeated aborts, is also FactWriteConflict (a read-time abort does not say which document was contended,
            so its conflict names the first replaced id). An existing `new_fact.id` is a bug (ids are fresh uuid4s): the
            commit fails with the backend's error, nothing written.
        Errors, before any I/O: InPlaceFieldRefused when a closure names a field outside IN_PLACE_FIELDS
            (domain/fact_lifecycle.py); ValueError when `closures` is empty or `new_fact` lacks one of its three vectors.
        """
        pass

    @abstractmethod
    async def archive_and_add(
        self, archived: StoredFact, fields: Mapping[str, Any], new_fact: FactEntity
    ) -> None:
        """Write `fields` onto the document `archived` in place and create `new_fact`, in one transaction.

        `fields` is the archive, built by the caller (domain.fact_lifecycle.archive_fields: state archived, valid_to, one
        `lifecycle_events` entry); `new_fact` is stored as given, as add_fact stores a fact: its own trail is the caller's.
        The store decides nothing about either: it applies them.
        Tenancy: `new_fact.account_id` must be `archived.fact.account_id`; inside the transaction the stored `account_id`
            must be it too (as update_fact_fields).
        Atomicity: the archived document must still carry the `update_time` it was read with; otherwise FactWriteConflict,
            nothing written. A read-time abort, or a client that gave up after repeated aborts, is also FactWriteConflict.
            An existing `new_fact.id` is a bug (ids are fresh uuid4s): the commit fails with the backend's error, raised
            as it is; nothing is archived.
        Errors: before any I/O, InPlaceFieldRefused when `fields` names a field outside IN_PLACE_FIELDS, ValueError when
            the accounts differ or `new_fact` lacks one of its three vectors; PermissionError when the stored
            `account_id` is not `archived.fact.account_id`.
        """
        pass

    @abstractmethod
    async def update_fact_fields(self, stored: StoredFact, fields: Mapping[str, Any]) -> None:
        """Update `fields` of document `stored.fact.id` in place, only those fields, under its precondition.

        Allowed keys: IN_PLACE_FIELDS (domain/fact_lifecycle.py); any other raises InPlaceFieldRefused before any I/O.
        Enum values are stored as their value.
        Errors: FactWriteConflict when the document changed since `stored` was read, or no longer exists;
            PermissionError when the stored `account_id` is not `stored.fact.account_id` (a legacy document, whose
            `owner_id` reads as its account, or a stray `owner_id` beside another account's `account_id`). Nothing is
            written in either case; both are checked inside the transaction.
        """
        pass

    @abstractmethod
    async def list_profile_states(self, account_id: str) -> List[FactEntity]:
        """Return every `state == "current"` fact of account `account_id` with what profile classification and the
        profiler read (fact profile RFC §4.2): one projected scan per profile run.

        Projection: id (the document id), account_id, created_by_user_id, lineage_id, text, type, metadata, directive,
            tags, state, created_at, and the profile fields profile_fingerprint, profile_derivation, profile_failures,
            profile_failed_fingerprint, profile_answer, user_identity, primary_domain, sensitivity, reported_date,
            profile_review_needed, and the open points of the profile: places_unresolved and profile_review_items
            (what the profile questions of the owner are made from, RFC §4.7). Every other field keeps the model
            default: no vectors, no label words, no time points, places or people.
        Tenancy: only that account's documents (the stored `account_id`).
        Order: none.
        """
        pass

    @abstractmethod
    async def list_profile_people(self, account_id: str) -> List[FactEntity]:
        """Return every `state == "current"` fact of account `account_id` with the one profile field the people cards are
        built from (fact profile RFC §7): one projected scan per card rebuild.

        Projection: id (the document id), account_id, state, people, and the fields the entity requires (created_by_user_id,
            lineage_id, text, type). Every other field keeps the model default.
        Tenancy: only that account's documents (the stored `account_id`).
        Order: none.
        """
        pass

    @abstractmethod
    async def write_fact_profile(
        self, fact_id: str, fields: Mapping[str, Any], expected_fingerprint: Optional[str]
    ) -> bool:
        """Write `fields` onto document `fact_id` in place, only those fields, when its stored `profile_fingerprint`
        still equals `expected_fingerprint` (None: the document has none); return whether it wrote.

        Allowed keys: PROFILE_FIELDS (domain/fact_profile.py); any other raises InPlaceFieldRefused before any I/O.
        `label_vector` is given as a list of floats and stored as a vector.
        Atomicity: a transaction; the compare and the write see one snapshot. A document that is missing, carries
            another fingerprint, or whose transaction gave up after repeated contention is not written (False).
        Tenancy: none; the caller writes only ids it listed for its account.
        """
        pass

    @abstractmethod
    async def list_search_snapshot(self, account_id: str) -> List[FactEntity]:
        """Return every `state == "current"` fact of account `account_id` with what the fact search reads (fact profile
        RFC §5.2): one projected scan per snapshot load.

        Projection: id (the document id), account_id, owner_id, created_by_user_id, lineage_id, text, type, state, directive,
            tags, context_priority, valid_from, valid_to, created_at, source, version, visibility, metadata,
            temporal_class, reported_date, context, expiry_kind, ttl_days, expires_at, and the profile fields label_words,
            time_role, time_points, place_keys, people, primary_domain, domain_keys, kinds, sensitivity. No vectors.
        Tenancy: only that account's documents (the stored `account_id`).
        Order: none.
        """
        pass

    @abstractmethod
    async def get_baseline_refreshed_at(self, account_id: str) -> Optional[datetime]:
        """Return `refreshed_at` of the account's baseline cache document, or None when there is none (or it has none).

        The document is written whenever the baseline is refreshed, so it changes whenever the facts do (the search
        snapshot's validity token).
        """
        pass

    @abstractmethod
    async def nearest_fact_ids(
        self, account_id: str, vector_field: str, query_vector: Sequence[float], limit: int
    ) -> List[str]:
        """Return the ids of the `limit` current facts of account `account_id` nearest to `query_vector` by cosine
        distance, nearest first.

        `vector_field` is `vector` or `label_vector`, anything else raises ValueError before any I/O. A fact without that
        vector is not a hit. The projection carries no vectors.
        Tenancy: only that account's documents (the stored `account_id`).
        """
        pass

    @abstractmethod
    async def get_fact_vectors(
        self, account_id: str, fact_ids: Sequence[str], field: str = "vector"
    ) -> Dict[str, List[float]]:
        """Return the vector in `field` of each of `fact_ids` that belongs to account `account_id` and has one.

        `field` is `vector` (the text vector) or `label_vector`, anything else raises ValueError before any I/O.
        An id that does not exist, belongs to another account, or has no vector in that field is left out of the result.
        """
        pass

    @abstractmethod
    async def get_stale_facts(self, account_id: str) -> List[FactEntity]:
        """Return every `state == "stale"` fact of account `account_id`, longest stale first.

        Order: `stale_since` ascending, a fact without it first, then the id.
        Projection: every field except `tags_vector` and `metadata_vector` (they read as None); `vector` is a list of
            floats (the review's neighbour query); `id` is the document id.
        Tenancy: only that account's documents (the stored `account_id`).
        """
        pass

    @abstractmethod
    async def get_recently_closed(self, account_id: str, since: datetime, limit: int) -> List[FactEntity]:
        """Return at most `limit` facts of account `account_id` that are `archived` or `invalidated` with `valid_to >= since`.

        Order: `valid_to` descending (the newest closure first).
        Projection: no vectors (they read as None); `id` is the document id.
        Tenancy: only that account's documents (the stored `account_id`).
        """
        pass

    @abstractmethod
    async def get_lineage(self, account_id: str, lineage_id: str) -> List[FactEntity]:
        """Return every document of `lineage_id` in account `account_id`, oldest version first, any state.

        Tenancy: only that account's documents.
        Projection: no vectors (they read as None); `id` is the document id.
        """
        pass

    @abstractmethod
    async def get_latest_fact_by_lineage(self, owner_id: str, lineage_id: str) -> Optional[FactEntity]:
        """Return the highest-version document of `lineage_id` in account `owner_id` whose state is not
        superseded, or None. No caller in src/.

        Returns the whole document (vectors as lists). Equal versions: which one is returned is unspecified.
        """
        pass

    @abstractmethod
    async def save_biographical_context_cache(self, owner_id: str, context: Dict[str, List[Dict[str, Any]]]) -> None:
        """Replace the cached biographical context of account `owner_id` with `context`.

        Input: `context` as BiographicalContextService.refresh_context returns it: "facts" and "principles" lists, and
            an optional "directives" list (missing: stored empty).
        Effect: one write of the account's cache document, merged into it: the three lists, their counts, a server
            refresh time and a version marker; get_biographical_context_cached reads the three lists.
        Errors: a store failure propagates; the previous cache stays.
        """
        pass

    @abstractmethod
    async def get_biographical_context_cached(
        self,
        owner_id: Optional[str] = None,
        limit: int = 100
    ) -> List[Dict[str, Any]]:
        """Return the cached biographical context of account `owner_id` (no fact query).

        Tenancy: owner_id None resolves the RequestContext's effective account; no account returns [].
        Returns: dicts with id, text, domain, primary_domain, sensitivity, tags, context_priority and created_at
            (ISO string); a cache written before the profile fields lacks primary_domain and sensitivity:
            the facts, then the principles, then the directives, as of the last refresh.
        Limit: ignored; the whole cache is returned (observed).
        Errors: a missing or empty cache returns []; a backend failure raises (Lelik fails the call
            closed on it); the adapter logs it and re-raises.
        """
        pass

    @abstractmethod
    async def get_biographical_context_and_removals(self, owner_id: str) -> Tuple[List[Dict[str, Any]], int]:
        """`get_biographical_context_cached(owner_id)` and the account's owner-removal count, from the same one read of
        the cache document (decisions/project_prefix_frozen_per_generation.md): a project request keys its prefix with
        the count, so a fact the owner removed leaves the project's prompt at its next request.

        Returns: the cached list as `get_biographical_context_cached` returns it, and the count (0 when none was
            counted or the cache does not exist).
        Errors: as `get_biographical_context_cached`.
        """
        pass

    @abstractmethod
    async def count_owner_removal(self, owner_id: str) -> None:
        """Count one removal of a fact by the owner himself (a Cabinet delete, a review answer that sets the fact aside)
        on account `owner_id`. Called after the removal's cache refresh, never before: a request that reads the new
        count must read the refreshed facts with it.

        Effect: one field-level server-side increment on the account's cache document (merged; the document is created
        when missing); no read, so concurrent removals each count.
        Errors: a store failure propagates.
        """
        pass

    @abstractmethod
    async def find_due_facts(self, now: datetime) -> List[DueFact]:
        """Return every `state == "current"` fact of every account whose `expires_at` is at or before `now`.

        Projection: account id, expires_at, expiry_kind, lifecycle_events and the change token; no text, no vectors.
        Tenancy: none (the janitor sweeps all accounts); each result names its account.
        Legacy: a document without `expires_at` (or with a null one) is not returned; one without `expiry_kind` is,
            with `expiry_kind=None`; one without `account_id` is skipped (logged).
        Order: none.
        """
        pass

    @abstractmethod
    async def stale_due_fact(self, due: DueFact, fields: Mapping[str, Any]) -> None:
        """Write `fields` onto the document of `due` in place, only those fields: the janitor's stale write, built by
        the caller (domain.fact_lifecycle_sweep.stale_fields from the trail `due` was read with). The store decides
        nothing about it: it applies it.

        Atomicity: a transaction under `due.update_time`; a document still carrying it has the trail `due` holds.
        Errors: InPlaceFieldRefused, before any I/O, when `fields` names a field outside IN_PLACE_FIELDS
            (domain/fact_lifecycle.py); FactWriteConflict when the document changed since it was read, or no longer
            exists; nothing is written.
        """
        pass

    @abstractmethod
    async def stale_backlog(self) -> Dict[str, Tuple[int, Optional[datetime]]]:
        """Return, per account id, how many facts are `state == "stale"` and the oldest `stale_since` among them.

        A stale fact without `stale_since` counts but has no age; an account whose stale facts all lack it maps to
        (count, None). An account with no stale fact is absent; a document without `account_id` is skipped (logged).
        """
        pass
