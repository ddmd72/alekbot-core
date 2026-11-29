"""
UserDataImportService — the index restore from a data export (docs/05_building_blocks/user_cabinet/README.md
"Data export", "Import").

The Cabinet reads the archive `GET /api/user/export` made in the browser and sends it in batches
(`import_batch(user_id, account_id, ImportBatch)`); nothing is kept between batches, so each one carries the manifest
and is checked whole. Only what is slow to rebuild after a disconnect purged it comes back:

- **Mail** (`mail/indexed_emails.jsonl`, each card with its vector): only while a Gmail is connected now, its address is
  one the archive's mail came from (`archived_mail_addresses`, over the manifest and the archived state line the batch
  carries) and no deletion window is open on the mailbox. Each mail is created under its own id only when absent
  (`MailIndexRestorePort`): the live index always wins.
- **Mail cursors** (`mail/indexing_state.jsonl`, the browser's last mail batch): the three cursors, only when the user
  has no indexing state at all; sent after the mail, so a cursor never claims mail that is not there yet. The
  incremental run then resumes from `indexed_through` instead of starting at today, and skips every listed mail that is
  stored (email_indexing_service step 1b), so no imported mail is fetched, classified or carded again.
- **Drive transcripts** (`drive/transcripts.jsonl`): one transcript per content key (the store is user-scoped). The
  batch's `mapping` says which archived connections' records named each key (built in the browser from
  `drive/index_records.jsonl`); a transcript is imported when one of them is a drive of the manifest whose kind and
  drive identity is connected now, ACTIVE and with no deletion window. It is written through
  `DriveIndexRepository.put_transcript` (head and parts as the store keeps them) only when `get_transcript` finds none;
  the transcript stage then finalizes the reconnected drive's recording from the store with no model call
  (`DriveTranscriptStage._start`).

- **Memory facts** (`memory/facts.jsonl`): any archive of this export format, also another account's (a restore into a new
  account). Each fact is created only when its id is absent (`FactRepository.create_absent`), under the caller's account,
  with vectors computed now (one embedding call per batch; a failed call refuses the whole batch, nothing written, so
  the batch can be sent again). An id stored under another account is never written (`id_taken`).

Nothing else is ever written. A refused batch (`ImportRefused`) writes nothing.
"""
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Set, Tuple

from ..domain.drive_connection import DriveConnection
from ..domain.drive_connection_state import ConnectionState
from ..domain.email import GMAIL_INDEX_PROVIDER
from ..domain.entities import FactEntity
from ..domain.fact_embedding import fact_embedding_texts, label_text
from ..domain.integration import Integration
from ..domain.user_data_import import (
    DriveReport, ImportBatch, ImportPart, ImportRefusal, ImportRefused, ImportReport, PartReport, SkipReason,
    archived_fact, archived_mail_addresses, check_format, check_manifest, gmail_state_record, indexing_cursors, mail_document, parse_record,
    stored_transcript, transcript_owner,
)
from ..ports.biographical_cache_port import BiographicalCacheRefresher
from ..ports.drive_connection_repository import DriveConnectionRepository
from ..ports.drive_index_repository import DriveIndexRepository
from ..ports.indexed_email_repository import IndexedEmailRepository
from ..ports.mail_index_restore_port import MailIndexRestorePort
from ..ports.embedding_service import EmbeddingService
from ..ports.oauth_credentials_port import OAuthCredentialsPort
from ..ports.quota_service import QuotaService
from ..ports.repository import FactRepository
from ..ports.user_repository import UserRepository
from ..utils.billed_scope import billed_scope
from ..utils.logger import logger

_MATCHED = "matched"
# When a transcript's drives all fail, the reason shown is the most telling one.
_REASON_RANK = (SkipReason.WINDOW_OPEN, SkipReason.OTHER_ACCOUNT, SkipReason.NO_CONNECTION, SkipReason.NO_DRIVE)
_Records = List[Tuple[str, Mapping[str, Any]]]


class UserDataImportService:

    def __init__(self, *, users: UserRepository, mail_restore: MailIndexRestorePort,
                 email_index: IndexedEmailRepository, credentials: OAuthCredentialsPort,
                 drive_connections: Optional[DriveConnectionRepository] = None,
                 drive_index: Optional[DriveIndexRepository] = None,
                 facts: Optional[FactRepository] = None, embeddings: Optional[EmbeddingService] = None,
                 bio_cache: Optional[BiographicalCacheRefresher] = None, quota: Optional[QuotaService] = None,
                 clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)) -> None:
        self._users, self._mail_restore, self._email_index = users, mail_restore, email_index
        self._credentials, self._connections, self._drive_index = credentials, drive_connections, drive_index
        self._facts, self._embeddings, self._bio_cache, self._quota = facts, embeddings, bio_cache, quota
        self._clock = clock

    async def import_batch(self, user_id: str, account_id: str, batch: ImportBatch) -> ImportReport:
        """What this batch brought back, in its part's report, and what was left out and why. ImportRefused (nothing
        written) for a locked user, a manifest that is not an export of this user and account, or a malformed line."""
        user = await self._users.get_user(user_id)
        if user is None or not user.is_active:
            raise ImportRefused(ImportRefusal.INACTIVE)
        report = ImportReport()
        if batch.part is ImportPart.FACTS:
            manifest = check_format(batch.manifest)
            await self._facts_batch(user_id, account_id, manifest, [parse_record(line) for line in batch.lines],
                                    report.facts)
            logger.info(f"📥 Data import batch: user={user_id[:8]} part=facts lines={len(batch.lines)} "
                        f"answer={report.facts.to_json()}")
            return report
        manifest = check_manifest(batch.manifest, user_id, account_id)
        records = [parse_record(line) for line in batch.lines]
        if batch.part is ImportPart.MAIL:
            state = _gmail_state(user_id, [parse_record(line) for line in batch.states])
            await self._mail(user_id, manifest, state, records, report.mail)
        elif batch.part is ImportPart.MAIL_STATE:
            await self._mail_state(user_id, manifest, _gmail_state(user_id, records), report.mail_state)
        else:
            await self._transcripts(user_id, manifest, records, batch.mapping, report)
        logger.info(f"📥 Data import batch: user={user_id[:8]} part={batch.part.value} lines={len(records)} "
                    f"answer={getattr(report, batch.part.value).to_json()}")
        return report

    # -- memory facts -------------------------------------------------------------------------------------------

    async def _facts_batch(self, user_id: str, account_id: str, manifest: Mapping[str, Any], records: _Records,
                           part: PartReport) -> None:
        store = self._facts
        if store is None or self._embeddings is None:
            raise ImportRefused(ImportRefusal.EMBEDDING_UNAVAILABLE, "facts restore is not wired")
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
        embedded = await self._embed_facts(self._embeddings, account_id, absent)
        created = set(await store.create_absent(embedded))
        part.imported += len(created)
        part.present += len(embedded) - len(created)
        if created and self._bio_cache is not None:
            await self._bio_cache.refresh_cache(owner_id=account_id)

    async def _embed_facts(self, embeddings: EmbeddingService, account_id: str,
                           facts: List[FactEntity]) -> List[FactEntity]:
        """The facts with their vectors: one embedding call for every fact's three texts (as `FactWriteService`) and
        label text (as `FactProfileService`). Any failure refuses the batch; no fact text reaches the log."""
        texts: List[str] = []
        for fact in facts:
            texts.extend(fact_embedding_texts(fact.text, fact.tags, fact.metadata))
        labels = [label_text(fact.label_words) for fact in facts]
        texts.extend(t for t in labels if t is not None)
        try:
            async with billed_scope(self._quota, account_id, "fact restore"):
                vectors = await embeddings.get_embeddings_batch(texts, "RETRIEVAL_DOCUMENT")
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

    # -- mail ---------------------------------------------------------------------------------------------------

    async def _mail(self, user_id: str, manifest: Mapping[str, Any], state: Optional[Mapping[str, Any]],
                    records: _Records, part: PartReport) -> None:
        reason = await self._mailbox_refusal(user_id, archived_mail_addresses(manifest, state))
        if reason is not None:
            part.skipped = reason
            return
        documents: Dict[str, Dict[str, Any]] = {}
        for record_id, data in records:
            document = mail_document(record_id, data, user_id)
            if document is None:
                part.invalid += 1
            else:
                documents[record_id] = document
        if documents:
            created, present = await self._mail_restore.insert_absent(user_id, documents)
            part.imported += created
            part.present += present

    async def _mail_state(self, user_id: str, manifest: Mapping[str, Any], state: Optional[Mapping[str, Any]],
                          part: PartReport) -> None:
        cursors = indexing_cursors(state, user_id) if state is not None else None
        if cursors is None:
            part.skipped = SkipReason.NOT_IN_ARCHIVE
            return
        reason = await self._mailbox_refusal(user_id, archived_mail_addresses(manifest, state))
        if reason is not None:
            part.skipped = reason
        elif await self._email_index.get_indexing_state(user_id, GMAIL_INDEX_PROVIDER) is not None:
            part.skipped = SkipReason.ALREADY_PRESENT
            part.present = 1
        else:
            await self._email_index.update_indexing_state(cursors)
            part.imported = 1

    async def _mailbox_refusal(self, user_id: str, addresses: Set[str]) -> Optional[SkipReason]:
        """None when the Gmail connected now is one the archive's mail came from and its index is not waiting for
        its deletion."""
        mail = [c for c in await self._credentials.list_for_user(user_id) if c.integration is Integration.MAIL]
        if not mail:
            return SkipReason.NO_CONNECTION
        if not any(c.account.label.strip().lower() in addresses for c in mail):
            return SkipReason.OTHER_ACCOUNT
        state = await self._email_index.get_indexing_state(user_id, GMAIL_INDEX_PROVIDER)
        if state is not None and state.purge is not None:
            return SkipReason.WINDOW_OPEN
        return None

    # -- drive transcripts ---------------------------------------------------------------------------------------

    async def _transcripts(self, user_id: str, manifest: Mapping[str, Any], records: _Records,
                           mapping: Mapping[str, Sequence[str]], report: ImportReport) -> None:
        part = report.transcripts
        if self._connections is None or self._drive_index is None:
            part.skipped = SkipReason.NO_CONNECTION
            return
        outcomes = self._drive_outcomes(manifest, await self._connections.list_for_user(user_id), report)
        for _, data in records:
            key = transcript_owner(data, user_id)
            if key is None:
                part.invalid += 1
                continue
            results = [outcomes.get(cid, SkipReason.NO_DRIVE) for cid in mapping.get(key, ())] or [SkipReason.NO_DRIVE]
            if _MATCHED not in results:
                part.skip(min((r for r in results if isinstance(r, SkipReason)), key=_REASON_RANK.index))
                continue
            await self._transcript(user_id, key, data, part)

    @staticmethod
    def _drive_outcomes(manifest: Mapping[str, Any], current: List[DriveConnection],
                        report: ImportReport) -> Dict[str, Any]:
        """Archived connection id -> `matched` (a connection of the same kind and drive identity is ACTIVE now with no
        deletion window) or the reason it is not. A connection id the manifest does not list is no drive."""
        outcomes: Dict[str, Any] = {}
        for drive in manifest.get("drive_connections") or ():
            if not isinstance(drive, Mapping) or not isinstance(drive.get("connection_id"), str):
                continue
            kind, identity = drive.get("kind"), drive.get("drive_identity")
            same = [c for c in current if c.kind == kind and c.drive_identity == identity]
            result: Any
            if any(c.state is ConnectionState.ACTIVE and c.purge is None for c in same):
                result = _MATCHED
            elif any(c.purge is not None for c in same):
                result = SkipReason.WINDOW_OPEN
            elif any(c.kind == kind and c.state is ConnectionState.ACTIVE for c in current):
                result = SkipReason.OTHER_ACCOUNT
            else:
                result = SkipReason.NO_CONNECTION
            outcomes[drive["connection_id"]] = result
            report.drives.append(DriveReport(str(drive.get("mount_name") or ""), str(kind or ""),
                                             result if isinstance(result, str) else result.value))
        return outcomes

    async def _transcript(self, user_id: str, key: str, data: Mapping[str, Any], part: PartReport) -> None:
        stored = stored_transcript(data, user_id, self._clock())
        store = self._drive_index
        if stored is None or store is None:
            part.invalid += 1
            return
        if await store.get_transcript(user_id, key) is not None:
            part.present += 1
            return
        await store.put_transcript(user_id, stored)
        part.imported += 1


def _gmail_state(user_id: str, records: _Records) -> Optional[Mapping[str, Any]]:
    """The user's archived Gmail indexing state among the records, if any."""
    return next((data for record_id, data in records if gmail_state_record(record_id, data, user_id)), None)
