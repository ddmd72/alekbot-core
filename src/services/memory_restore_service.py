"""
MemoryRestoreService — the memory parts of the restore from a data export (docs/05_building_blocks/user_cabinet/README.md
"Import", docs/05_building_blocks/memory/ENGINEERING.md "Facts restore from a data export").

`UserDataImportService` checks the user and the manifest's format (`check_format`: the archive may be another account's)
and hands each memory batch here; the Cabinet sends them in this order when the owner chose memory:

- **The confirmed people list** (`memory/confirmed_people.jsonl`, one line): stored whole under the caller's account
  only when the account has none (`ConfirmedPeopleRepository.create_absent`), with the archived entry ids.
- **The profile answers** (`memory/profile_answers.jsonl`, one line): stored whole under the caller's account only when
  it holds no answer (`ProfileAnswerRepository.create_absent`); into another account each answer's question id is
  derived again for the caller's (`archived_profile_answers`).
- **Memory facts** (`memory/facts.jsonl`): each fact created only when its id is absent (`FactRepository.create_absent`),
  under the caller's account, with vectors computed now (one embedding call per batch; a failed call refuses the whole
  batch, nothing written, so the batch can be sent again). An id stored under another account is never written
  (`id_taken`). The biographical cache is refreshed after a batch that created a fact.

The two documents come first so a restored fact naming a listed person finds the list in place. Nothing refreshes after
either document: every reader of them (the fact profiler, consolidation, the mail cards and the review pass) reads the
store fresh each time, and their own writers (`ProfileQuestionAnswers`, the owner's script) refresh nothing either. A
record that does not read as its document is counted `invalid` and writes nothing; it never refuses the batch.
"""
from typing import Any, Dict, List, Mapping, Optional, Tuple

from ..domain.entities import FactEntity
from ..domain.fact_embedding import fact_embedding_texts, label_text
from ..domain.user_data_import import (
    ImportRefusal, ImportRefused, PartReport, SkipReason, archived_confirmed_people, archived_fact,
    archived_profile_answers,
)
from ..ports.biographical_cache_port import BiographicalCacheRefresher
from ..ports.confirmed_people_repository import ConfirmedPeopleRepository
from ..ports.embedding_service import EmbeddingService
from ..ports.profile_answer_repository import ProfileAnswerRepository
from ..ports.quota_service import QuotaService
from ..ports.repository import FactRepository
from ..utils.billed_scope import billed_scope
from ..utils.logger import logger
from ..domain.account_log_id import short_account_id

Records = List[Tuple[str, Mapping[str, Any]]]


class MemoryRestoreService:

    def __init__(self, *, facts: FactRepository, embeddings: EmbeddingService, bio_cache: BiographicalCacheRefresher,
                 quota: Optional[QuotaService], confirmed_people: ConfirmedPeopleRepository,
                 profile_answers: ProfileAnswerRepository) -> None:
        self._facts, self._embeddings, self._bio_cache, self._quota = facts, embeddings, bio_cache, quota
        self._people, self._answers = confirmed_people, profile_answers

    async def confirmed_people(self, account_id: str, manifest: Mapping[str, Any], records: Records,
                               part: PartReport) -> None:
        """The archived list into `account_id`: `imported` 1 when written, `present` 1 when the account has a list (or
        a stored one that cannot be read: it is left as it is), `invalid` 1 for a record that is not the archive's list."""
        archive_account = str(manifest.get("account_id"))
        for record_id, data in records:
            found = archived_confirmed_people(record_id, data, archive_account_id=archive_account)
            if found is None:
                part.invalid += 1
                continue
            people, source = found
            try:
                created = await self._people.create_absent(account_id, people, source)
            except ValueError as exc:
                logger.error(f"[DataImport] stored confirmed people list unreadable account={short_account_id(account_id)}: {exc}")
                created = False
            if created:
                part.imported += 1
            else:
                part.present += 1

    async def profile_answers(self, account_id: str, manifest: Mapping[str, Any], records: Records,
                              part: PartReport) -> None:
        """The archived answers into `account_id`: `imported` 1 when written, `present` 1 when the account holds an
        answer (or a stored document that cannot be read), `invalid` 1 for a record that is not the archive's answers."""
        archive_account = str(manifest.get("account_id"))
        for record_id, data in records:
            answers = archived_profile_answers(record_id, data, archive_account_id=archive_account,
                                               account_id=account_id)
            if answers is None:
                part.invalid += 1
                continue
            try:
                created = await self._answers.create_absent(account_id, answers)
            except ValueError as exc:
                logger.error(f"[DataImport] stored profile answers unreadable account={short_account_id(account_id)}: {exc}")
                created = False
            if created:
                part.imported += 1
            else:
                part.present += 1

    async def facts(self, user_id: str, account_id: str, manifest: Mapping[str, Any], records: Records,
                    part: PartReport) -> None:
        """The archived facts created into `account_id` by `user_id`, counted in `part`. ImportRefused
        EMBEDDING_UNAVAILABLE (nothing written) when the vectors cannot be computed."""
        store = self._facts
        archive_user, archive_account = str(manifest.get("user_id")), str(manifest.get("account_id"))
        candidates: Dict[str, FactEntity] = {}
        for record_id, data in records:
            fact = archived_fact(record_id, data, archive_user_id=archive_user, archive_account_id=archive_account,
                                 user_id=user_id, account_id=account_id)
            if fact is None or record_id in candidates:
                part.invalid += 1
            elif isinstance(fact, SkipReason):
                part.skip(fact)
            else:
                candidates[record_id] = fact
        if not candidates:
            return
        stored = await store.stored_account_ids(list(candidates))
        absent: List[FactEntity] = []
        for fact_id, fact in candidates.items():
            if fact_id not in stored:
                absent.append(fact)
            elif stored[fact_id] == account_id:
                part.present += 1
            else:
                part.skip(SkipReason.ID_TAKEN)
        if not absent:
            return
        embedded = await self._embed_facts(account_id, absent)
        created = set(await store.create_absent(embedded))
        part.imported += len(created)
        part.present += len(embedded) - len(created)
        if created:
            await self._bio_cache.refresh_cache(owner_id=account_id)

    async def _embed_facts(self, account_id: str, facts: List[FactEntity]) -> List[FactEntity]:
        """The facts with their vectors: one embedding call for every fact's three texts (as `FactWriteService`) and
        label text (as `FactProfileService`). Any failure refuses the batch; no fact text reaches the log."""
        texts: List[str] = []
        for fact in facts:
            texts.extend(fact_embedding_texts(fact.text, fact.tags, fact.metadata))
        labels = [label_text(fact.label_words) for fact in facts]
        texts.extend(t for t in labels if t is not None)
        try:
            async with billed_scope(self._quota, account_id, "fact restore"):
                vectors = await self._embeddings.get_embeddings_batch(texts, "RETRIEVAL_DOCUMENT")
        except Exception as exc:
            logger.error(f"[DataImport] fact embedding failed: {type(exc).__name__}", exc_info=True)
            raise ImportRefused(ImportRefusal.EMBEDDING_UNAVAILABLE) from exc
        if len(vectors) != len(texts) or any(not v for v in vectors):
            logger.error(f"[DataImport] fact embedding returned {len(vectors)} vectors for {len(texts)} texts")
            raise ImportRefused(ImportRefusal.EMBEDDING_UNAVAILABLE)
        label_vectors = iter(vectors[3 * len(facts):])
        out: List[FactEntity] = []
        for index, fact in enumerate(facts):
            text_v, tags_v, metadata_v = vectors[3 * index:3 * index + 3]
            out.append(fact.model_copy(update={
                "vector": list(text_v), "tags_vector": list(tags_v), "metadata_vector": list(metadata_v),
                "label_vector": list(next(label_vectors)) if labels[index] is not None else None}))
        return out
