"""
FactProfileService — the profile step of the memory-write lease (docs/10_rfcs/FACT_PROFILE_RFC.md §4.2, §4.4).

Public interface:
    FactProfileService(repo, profiler, embeddings, atlas, limits, clock, person_cards, confirmed_people, profile_answers,
                       quota, *, bio_cache)
        async scan(account_id) -> FactProfileScan                 what a run would find; reads, writes nothing
        async run(account_id, deadline, collect_points=False)     never raises; `deadline` is the lease's `until`;
            -> FactProfileRun                                     with `collect_points` the run carries the open points
                                                                  the owner may be asked (RFC §4.7)

One run, inside a lease the caller holds, reads the account's current facts once and brings every profile up to date:
  0. read the account's confirmed people list and the owner's profile answers once (each when its repository is
     wired; an unreadable list or answers document ends the step);
  1. classify each fact against its content, the list entries it names and the code inputs (registry, atlas, the
     recording year, directive or not, the owner's answers its stored answer names);
  2. free work: a profile whose only stale part is code is re-derived from its stored answer; a standing directive gets
     its fixed profile (no call); a failed fact is not retried once abandoned;
  3. model calls for the rest (newest first, at most `max_per_run`, `concurrency` at a time, each started only while the
     lease leaves `call_budget_s`); the first `unavailable` reply stops new calls: an outage is nobody's failure;
  4. one embedding batch for the label texts, then one compare-and-set write per fact (a fact that changed meanwhile is
     left for the next cycle), stopping when the lease has no time left;
  5. people cards rebuilt by code from the current facts (when a card repository is wired; RFC §7);
  6. one baseline refresh (`bio_cache`) when any profile was written, so the search snapshot (keyed by the baseline) sees it.
  7. when asked (`collect_points`) and the answers store is wired, the open points over the facts as the run left them
     (a fact written this run by its new profile, any other as read); a run that ended with an error carries none.
The service never touches the lease. Logs carry ids (8 characters), counts, reasons, ms and usd, never fact content.
"""
import asyncio
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple

from pydantic import ValidationError

from ..domain.confirmed_people import ConfirmedPeople, ConfirmedPerson
from ..domain.entities import FactEntity
from ..domain.fact_profile import FactProfile, ProfileReviewItem, ProfileTimePoint, UnresolvedPlace
from ..domain.fact_embedding import label_text
from ..domain.fact_lifecycle import is_directive
from ..domain.fact_profile_answer import ProfileAnswer
from ..domain.fact_profile_derive import DeriveOutcome, derive_profile, directive_profile, recording_year
from ..domain.fact_profile_fingerprint import (
    ABANDON_AFTER_FAILURES,
    ProfileStatus,
    classify_profile,
    failure_fields,
    named_people,
    profile_derivation,
    profile_fingerprint,
    registry_digest,
)
from ..domain.fact_profile_run import FactProfileRun, FactProfileScan
from ..domain.fact_profile_run_limits import FactProfileRunLimits
from ..domain.fact_profiler_reply import FactProfilerReply, ProfilerStatus
from ..domain.memory_write_lease import agent_timeout_s
from ..domain.person_cards import build_person_cards_counted
from ..domain.place_names import PlaceNames
from ..domain.profile_answers import EMPTY_ANSWERS, ProfileAnswers, answers_digest
from ..domain.profile_open_points import OpenPoint, PointFact, open_points
from ..ports.biographical_cache_port import BiographicalCacheRefresher
from ..ports.confirmed_people_repository import ConfirmedPeopleRepository
from ..ports.embedding_service import EmbeddingService
from ..ports.fact_profiler_port import FactProfilerPort
from ..ports.person_card_repository import PersonCardRepository
from ..ports.profile_answer_repository import ProfileAnswerRepository
from ..ports.quota_service import QuotaService
from ..ports.repository import FactRepository
from ..utils.billed_scope import billed_scope
from ..utils.logger import logger
from ..domain.account_log_id import short_account_id

SYSTEM_ACCOUNT = "SYSTEM"
Atlas = Callable[[], Awaitable[Tuple[PlaceNames, str]]]

_WRITTEN, _REDERIVED, _DIRECTIVE, _FAILED = "written", "rederived", "directive", "failed"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _stored_time_points(stored: Any) -> Tuple[ProfileTimePoint, ...]:
    """The time points of a stored profile (`{from, to, precision, source}`); an entry that is not that shape is skipped."""
    return tuple(
        ProfileTimePoint(t["from"], t["to"], t["precision"], t["source"]) for t in stored or []
        if isinstance(t, dict) and all(isinstance(t.get(k), str) for k in ("from", "to", "precision", "source")))


def _stored_answer(fact: FactEntity) -> Optional[ProfileAnswer]:
    """The stored model answer when it still validates against the current schema."""
    if not fact.profile_answer:
        return None
    try:
        return ProfileAnswer.model_validate(fact.profile_answer)
    except ValidationError:
        return None


def _drops_text(drops: Dict[str, int]) -> str:
    return ",".join(f"{reason}:{n}" for reason, n in sorted(drops.items())) or "none"


@dataclass
class _Item:
    fact: FactEntity
    status: ProfileStatus
    is_directive: bool
    derivation: str
    answer: Optional[ProfileAnswer]
    named: Tuple[ConfirmedPerson, ...] = ()     # the list entries the fact names: part of its fingerprint
    listed: Tuple[ConfirmedPerson, ...] = ()    # the whole list: what the call carries
    year: Optional[int] = None                  # the recording year

    @property
    def needs_call(self) -> bool:
        if self.is_directive or self.status in (ProfileStatus.FRESH, ProfileStatus.ABANDONED):
            return False
        return self.status is not ProfileStatus.STALE_DERIVATION or self.answer is None


@dataclass
class _Plan:
    """What one run read once: the atlas and the run's code digests (a called fact's derivation is recomputed from
    them with its new answer), the owner's answers, and the classified facts."""
    names: PlaceNames
    registry: str
    atlas: str
    answers: ProfileAnswers
    items: List[_Item]
    confirmed: Optional[ConfirmedPeople] = None

    def derivation(self, item: _Item, answer: Optional[ProfileAnswer]) -> str:
        """The derivation string of `item` when its profile is derived from `answer`."""
        digest = "" if item.is_directive else answers_digest(self.answers, answer, item.fact.lineage_id, self.names)
        return profile_derivation(self.registry, self.atlas, item.is_directive, item.year, digest)


@dataclass
class _Pending:
    """One write decided, not yet made."""
    fact: FactEntity
    kind: str
    fields: Dict[str, Any]
    label_text: Optional[str] = None
    drops: Dict[str, int] = field(default_factory=dict)
    ms: int = 0
    usd: float = 0.0
    abandoned: bool = False
    outcome: str = "written"   # the log word of a stored profile: written, or rederived


@dataclass
class _Called:
    item: _Item
    reply: FactProfilerReply
    ms: int


@dataclass
class _Tally:
    scan: FactProfileScan = field(default_factory=FactProfileScan)
    rederived: int = 0
    directives: int = 0
    called: int = 0
    written: int = 0
    failed: int = 0
    newly_abandoned: int = 0
    deferred: int = 0
    lost_cas: int = 0
    usd: float = 0.0
    drops: Dict[str, int] = field(default_factory=dict)
    outage: bool = False
    refreshed: bool = False
    cards: int = 0
    flagged: int = 0
    error: bool = False
    plan: Optional[_Plan] = None
    # The open-point fields of the profiles this run wrote, by fact id: the view the points are read from.
    written_open: Dict[str, Tuple[Any, Any, Any]] = field(default_factory=dict)

    def freeze(self) -> FactProfileRun:
        return FactProfileRun(
            scan=self.scan, rederived=self.rederived, directives=self.directives, called=self.called,
            written=self.written, failed=self.failed, newly_abandoned=self.newly_abandoned, deferred=self.deferred,
            lost_cas=self.lost_cas, usd=self.usd, drops=dict(self.drops), outage=self.outage,
            refreshed=self.refreshed, cards=self.cards, flagged=self.flagged, error=self.error)


class FactProfileService:

    def __init__(
        self,
        repo: FactRepository,
        profiler: FactProfilerPort,
        embeddings: EmbeddingService,
        atlas: Atlas,
        limits: FactProfileRunLimits,
        clock: Callable[[], datetime] = _utcnow,
        person_cards: Optional[PersonCardRepository] = None,
        confirmed_people: Optional[ConfirmedPeopleRepository] = None,
        profile_answers: Optional[ProfileAnswerRepository] = None,
        quota: Optional[QuotaService] = None,
        *,
        bio_cache: BiographicalCacheRefresher,
    ) -> None:
        self._quota = quota   # bills the label embeddings (outside any agent execution) to the account
        self._repo = repo
        self._profiler = profiler
        self._embeddings = embeddings
        self._atlas = atlas
        self._max_per_run = limits.max_per_run
        self._call_budget_s = limits.call_budget_s
        self._concurrency = limits.concurrency
        self._bio_cache = bio_cache
        self._clock = clock
        self._person_cards = person_cards
        self._confirmed_people = confirmed_people
        self._profile_answers = profile_answers

    async def scan(self, account_id: str) -> FactProfileScan:
        """The account's facts by status and the model calls a run would make (no cap applied). Reads only."""
        if account_id == SYSTEM_ACCOUNT:
            return FactProfileScan()
        plan = await self._plan(account_id)
        return self._count(plan.items)

    async def run(self, account_id: str, deadline: datetime, collect_points: bool = False) -> FactProfileRun:
        """One profile step under a lease that expires at `deadline`. Never raises: an error is logged and returned as
        `error=True` with the counts reached so far. With `collect_points` (and the answers store wired) a run that ended
        without error carries `open_points`: reading them failing is an error of the run, so a caller never takes
        nothing found for nothing to ask."""
        if account_id == SYSTEM_ACCOUNT:
            return FactProfileRun()
        tally = _Tally()
        points: Tuple[OpenPoint, ...] = ()
        try:
            async with billed_scope(self._quota, account_id, "fact profile"):
                await self._run(account_id, deadline, tally)
            if collect_points and self._profile_answers is not None and tally.plan is not None:
                points = await asyncio.to_thread(self._collect_points, tally.plan, tally.written_open)
        except Exception:
            tally.error = True
            points = ()
            logger.error(f"[FactProfile] run failed account={short_account_id(account_id)}", exc_info=True)
        run = replace(tally.freeze(), open_points=points)
        scan = run.scan
        logger.info(
            f"[FactProfile] run account={short_account_id(account_id)} scanned={scan.scanned} missing={scan.missing} "
            f"stale={scan.stale_input + scan.stale_derivation} rederived={run.rederived} written={run.written} "
            f"failed={run.failed} deferred={run.deferred} lost_cas={run.lost_cas} flagged={run.flagged} usd={run.usd:.4f}")
        return run

    # ------------------------------------------------------------------------------------------------ planning

    async def _plan(self, account_id: str) -> _Plan:
        confirmed = await self._read_confirmed(account_id)
        answers = await self._read_answers(account_id)
        listed = confirmed.entries() if confirmed is not None else ()
        facts = await self._repo.list_profile_states(account_id)
        names, atlas = await self._atlas()
        plan = _Plan(names, registry_digest(), atlas, answers, [], confirmed)
        # Pure CPU over every fact of the account: in a worker thread, so the event loop keeps serving requests.
        plan.items = await asyncio.to_thread(self._classify_all, plan, facts, confirmed, listed)
        return plan

    @staticmethod
    def _classify_all(plan: _Plan, facts: List[FactEntity], confirmed: Optional[ConfirmedPeople],
                      listed: Tuple[ConfirmedPerson, ...]) -> List[_Item]:
        """Classify every fact against its content, the list entries it names and the code inputs. Blocking and pure:
        the caller runs it off the event loop; `plan` is read, never written."""
        items: List[_Item] = []
        for fact in facts:
            item = _Item(fact, ProfileStatus.MISSING, is_directive(fact), "", _stored_answer(fact),
                         tuple(named_people(confirmed, fact.text, fact.metadata)), listed,
                         recording_year(fact.reported_date, fact.created_at))
            # The stored answer is what a re-derivation reads, so its named answers belong to the stored string.
            item.derivation = plan.derivation(item, item.answer)
            item.status = classify_profile(fact, item.derivation, item.named)
            items.append(item)
        return items

    @staticmethod
    def _collect_points(plan: _Plan, written: Dict[str, Tuple[Any, Any, Any]]) -> Tuple[OpenPoint, ...]:
        """The open points over the facts as the run left them: a fact written this run by the open-point fields it was
        written with, any other as it was read."""
        view = []
        for item in plan.items:
            fact = item.fact
            places, review, times = written.get(
                fact.id, (fact.places_unresolved, fact.profile_review_items, fact.time_points))
            view.append(PointFact(
                fact.id, fact.lineage_id, fact.text, fact.created_at,
                tuple(UnresolvedPlace(p["city"], p["country"]) for p in places or []
                      if isinstance(p, dict) and isinstance(p.get("city"), str) and isinstance(p.get("country"), str)),
                tuple(ProfileReviewItem(i["field"], i["mention"]) for i in review or []
                      if isinstance(i, dict) and isinstance(i.get("field"), str) and isinstance(i.get("mention"), str)),
                _stored_time_points(times)))
        return tuple(open_points(view, plan.answers, plan.confirmed, plan.names))

    async def _read_confirmed(self, account_id: str) -> Optional[ConfirmedPeople]:
        """The account's confirmed list. An unreadable list propagates: classifying without it would mark every fact that
        names a listed person stale and re-profile it without the list."""
        if self._confirmed_people is None:
            return None
        try:
            return await self._confirmed_people.get(account_id)
        except Exception:
            logger.error(f"[FactProfile] confirmed people unreadable account={short_account_id(account_id)}")
            raise

    async def _read_answers(self, account_id: str) -> ProfileAnswers:
        """The owner's answers to profile questions. An unreadable document propagates: deriving without it would undo
        the answers."""
        if self._profile_answers is None:
            return EMPTY_ANSWERS
        try:
            return await self._profile_answers.get(account_id)
        except Exception:
            logger.error(f"[FactProfile] profile answers unreadable account={short_account_id(account_id)}")
            raise

    @staticmethod
    def _count(items: List[_Item]) -> FactProfileScan:
        def n(status: ProfileStatus) -> int:
            return sum(1 for item in items if item.status is status)

        return FactProfileScan(
            scanned=len(items), missing=n(ProfileStatus.MISSING), stale_input=n(ProfileStatus.STALE_INPUT),
            stale_derivation=n(ProfileStatus.STALE_DERIVATION), abandoned=n(ProfileStatus.ABANDONED),
            fresh=n(ProfileStatus.FRESH), to_call=sum(1 for item in items if item.needs_call),
            needs_review=sum(1 for item in items if item.fact.profile_review_needed is True))

    async def _run(self, account_id: str, deadline: datetime, tally: _Tally) -> None:
        plan = await self._plan(account_id)
        tally.plan = plan
        items = plan.items
        tally.scan = self._count(items)

        derived = [item for item in items if self._rederives(item)]
        # derive_profile is pure CPU per fact (a derivation bump re-derives every fact): off the event loop, in item order.
        outcomes = dict(zip((id(i) for i in derived), await asyncio.to_thread(self._derive_all, derived, plan)))
        pending: List[_Pending] = []
        for item in items:
            if item.status in (ProfileStatus.FRESH, ProfileStatus.ABANDONED):
                continue
            if item.is_directive:
                pending.append(self._directive_write(item))
            elif id(item) in outcomes:
                pending.append(self._derived_write(item, outcomes[id(item)]))

        targets = sorted((i for i in items if i.needs_call),
                         key=lambda i: (-i.fact.created_at.timestamp(), i.fact.id))
        if self._max_per_run is not None:
            targets = targets[:self._max_per_run]
        called = await self._call_all(account_id, targets, deadline)
        for entry in called:
            if entry is None:
                continue
            tally.called += 1
            tally.usd += entry.reply.usd
            if entry.reply.status is ProfilerStatus.UNAVAILABLE:
                tally.outage = True
                continue
            pending.append(self._called_write(entry, plan))
        tally.deferred += tally.scan.to_call - tally.called

        await self._attach_vectors(pending)
        await self._write_all(pending, deadline, tally)
        await self._rebuild_cards(account_id, tally)

        if tally.written:
            try:
                await self._bio_cache.refresh_cache(owner_id=account_id)
                tally.refreshed = True
            except Exception:
                logger.warning(f"[FactProfile] baseline refresh failed account={short_account_id(account_id)}", exc_info=True)

    async def _rebuild_cards(self, account_id: str, tally: _Tally) -> None:
        """People cards (RFC §7): rebuilt from the current facts after the writes, so this run's profiles count and a fact
        that left `current` lowers a count even when nothing was written. An error is logged; the run goes on."""
        if self._person_cards is None:
            return
        try:
            people = await self._repo.list_profile_people(account_id)
            built = await asyncio.to_thread(build_person_cards_counted, people)   # pure CPU over the whole account
            await self._person_cards.replace_cards(account_id, built.cards)
        except Exception:
            logger.error(f"[FactProfile] cards failed account={short_account_id(account_id)}", exc_info=True)
            return
        tally.cards = len(built.cards)
        logger.info(f"[FactProfile] cards account={short_account_id(account_id)} cards={len(built.cards)} ambiguous={built.ambiguous}")

    # ------------------------------------------------------------------------------------------------ model calls

    async def _call_all(self, account_id: str, targets: List[_Item], deadline: datetime) -> List[Optional[_Called]]:
        gate = asyncio.Semaphore(self._concurrency)
        outage = asyncio.Event()

        async def one(item: _Item) -> Optional[_Called]:
            async with gate:
                if outage.is_set() or agent_timeout_s(deadline, self._clock()) <= self._call_budget_s:
                    return None
                started = self._clock()
                reply = await self._ask(account_id, item)
                if reply.status is ProfilerStatus.UNAVAILABLE:
                    outage.set()
                return _Called(item, reply, int((self._clock() - started).total_seconds() * 1000))

        return list(await asyncio.gather(*(one(item) for item in targets)))

    async def _ask(self, account_id: str, item: _Item) -> FactProfilerReply:
        fact = item.fact
        try:
            return await self._profiler.profile(account_id, fact.text, fact.metadata, people=item.listed)
        except Exception:
            logger.error(f"[FactProfile] profiler raised fact={fact.id[:8]}", exc_info=True)
            return FactProfilerReply.unavailable()

    # ------------------------------------------------------------------------------------------------ what to write

    def _directive_write(self, item: _Item) -> _Pending:
        fact, profile = item.fact, directive_profile()
        if item.status is ProfileStatus.STALE_DERIVATION:
            fields = self._rederived_fields(profile, item.derivation)
        else:
            fields = self._success_fields(profile, item, None)
        fields["label_vector"] = None
        return _Pending(fact, _DIRECTIVE, fields,
                        outcome="rederived" if item.status is ProfileStatus.STALE_DERIVATION else "written")

    @staticmethod
    def _rederives(item: _Item) -> bool:
        """The item is re-derived from its stored answer, with no model call."""
        return (item.status is ProfileStatus.STALE_DERIVATION and not item.is_directive and item.answer is not None)

    @staticmethod
    def _derive_all(items: List[_Item], plan: _Plan) -> List[DeriveOutcome]:
        """The stored answer of each item derived against the fact. Blocking and pure: the caller runs it off the loop."""
        return [derive_profile(item.answer, item.fact.text, item.fact.metadata, plan.names, item.year, item.listed,
                               plan.answers, item.fact.lineage_id) for item in items if item.answer is not None]

    def _derived_write(self, item: _Item, outcome: DeriveOutcome) -> _Pending:
        if outcome.redo_reason is not None:
            return self._failure(item, outcome.profile.profile_drops)
        return _Pending(item.fact, _REDERIVED, self._rederived_fields(outcome.profile, item.derivation),
                        label_text=self._label_text(outcome.profile), drops=dict(outcome.profile.profile_drops),
                        outcome="rederived")

    def _called_write(self, entry: _Called, plan: _Plan) -> _Pending:
        item, reply = entry.item, entry.reply
        if reply.status is not ProfilerStatus.OK or reply.answer is None:
            pending = self._failure(item, {})
        else:
            outcome: DeriveOutcome = derive_profile(reply.answer, item.fact.text, item.fact.metadata, plan.names,
                                                    item.year, item.listed, plan.answers, item.fact.lineage_id)
            if outcome.redo_reason is not None:
                pending = self._failure(item, outcome.profile.profile_drops)
            else:
                # The new answer may name other answered points than the stored one: its own digest is stored.
                fields = self._success_fields(outcome.profile, item, reply.model, plan.derivation(item, reply.answer))
                pending = _Pending(item.fact, _WRITTEN, fields, label_text=self._label_text(outcome.profile),
                                   drops=dict(outcome.profile.profile_drops))
        pending.ms, pending.usd = entry.ms, reply.usd
        return pending

    def _failure(self, item: _Item, drops: Any) -> _Pending:
        fact = item.fact
        fingerprint = profile_fingerprint(fact.text, fact.metadata, item.named)
        fields = failure_fields(fact.profile_failures, fact.profile_failed_fingerprint, fingerprint)
        return _Pending(fact, _FAILED, fields, drops=dict(drops),
                        abandoned=fields["profile_failures"] >= ABANDON_AFTER_FAILURES)

    @staticmethod
    def _label_text(profile: FactProfile) -> Optional[str]:
        return label_text(profile.label_words)

    @staticmethod
    def _rederived_fields(profile: FactProfile, derivation: str) -> Dict[str, Any]:
        return {**profile.stored(), "profile_derivation": derivation, "label_vector": None}

    def _success_fields(self, profile: FactProfile, item: _Item, model: Optional[str],
                        derivation: Optional[str] = None) -> Dict[str, Any]:
        fact = item.fact
        derivation = item.derivation if derivation is None else derivation
        return {
            **profile.stored(), "label_vector": None,
            "profile_fingerprint": profile_fingerprint(fact.text, fact.metadata, item.named),
            "profile_derivation": derivation, "profile_model": model, "profiled_at": self._clock(),
            "profile_failures": None, "profile_failed_fingerprint": None,
        }

    # ------------------------------------------------------------------------------------------------ writing

    async def _attach_vectors(self, pending: List[_Pending]) -> None:
        """One embedding batch for every label text; a profile with no label words keeps `label_vector` None."""
        labelled = [p for p in pending if p.label_text is not None]
        if not labelled:
            return
        vectors = await self._embeddings.get_embeddings_batch([p.label_text for p in labelled if p.label_text])
        if len(vectors) != len(labelled):
            raise ValueError(f"embedding batch returned {len(vectors)} vectors for {len(labelled)} texts")
        for p, vector in zip(labelled, vectors):
            p.fields["label_vector"] = list(vector)

    async def _write_all(self, pending: List[_Pending], deadline: datetime, tally: _Tally) -> None:
        for index, p in enumerate(pending):
            if agent_timeout_s(deadline, self._clock()) <= 0:
                tally.deferred += len(pending) - index
                return
            wrote = await self._repo.write_fact_profile(p.fact.id, p.fields, p.fact.profile_fingerprint)
            if not wrote:
                tally.lost_cas += 1
                self._log_fact(p, "lost_cas")
                continue
            for reason, n in p.drops.items():
                tally.drops[reason] = tally.drops.get(reason, 0) + n
            if p.kind == _FAILED:
                tally.failed += 1
                if p.abandoned:
                    tally.newly_abandoned += 1
                self._log_fact(p, "abandoned" if p.abandoned else "failed")
                continue
            tally.written += 1
            if "places_unresolved" in p.fields:
                tally.written_open[p.fact.id] = (p.fields["places_unresolved"], p.fields["profile_review_items"],
                                                  p.fields.get("time_points"))
            if p.fields.get("profile_review_needed") is True:
                tally.flagged += 1
            if p.kind == _DIRECTIVE:
                tally.directives += 1
            elif p.kind == _REDERIVED:
                tally.rederived += 1
            self._log_fact(p, p.outcome)

    @staticmethod
    def _log_fact(p: _Pending, outcome: str) -> None:
        logger.info(f"[FactProfile] fact={p.fact.id[:8]} outcome={outcome} drops={_drops_text(p.drops)} "
                    f"ms={p.ms} usd={p.usd:.4f}")
