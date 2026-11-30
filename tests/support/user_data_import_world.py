"""The index restore over real parts, end to end: Alex's mail index (records, cards with vectors, cursors) and drive
transcripts are written by the production stores on one `EvalDb`, the real export makes the archive, `purge()` deletes
what a passed deletion window deletes, `reconnect()` connects the same mailbox and drive again (a new connection of the
same kind and drive identity), and the real `UserDataImportService` over `FirestoreMailIndexRestore`, the real mail
repository and the real drive index repository restores from it, batch by batch.

`batches(archive)` is the reference for what the Cabinet's reader (src/web/static/cabinet-zip.js `importRequests`) sends:
the same files, lines, batch limits, state line and transcript mapping; the node test of the reader compares the two.

    world = ImportWorld()
    await world.seed()
    archive = await world.archive()
    await world.purge()
    await world.reconnect()
    totals = await world.run(archive)        # every batch through the real service, the answers summed
"""
import io
import json
import zipfile
from datetime import datetime, timezone
from typing import Any, Dict, Iterator, List, Optional

from src.adapters.firestore_account_repo import FirestoreAccountRepository
from src.adapters.firestore_confirmed_people_repo import FirestoreConfirmedPeopleRepository
from src.adapters.firestore_drive_index_repo import FirestoreDriveIndexRepository
from src.adapters.firestore_email_card_store import FirestoreEmailCardStore
from src.adapters.firestore_indexed_email_repo import FirestoreIndexedEmailRepository
from src.adapters.firestore_mail_index_restore import FirestoreMailIndexRestore
from src.adapters.firestore_profile_answer_repo import FirestoreProfileAnswerRepository
from src.adapters.firestore_user_data_export_source import FirestoreUserDataExportSource
from src.adapters.firestore_repo import FirestoreFactRepository
from src.adapters.firestore_user_repo import FirestoreUserRepository
from src.config.environment import EnvironmentConfig
from src.domain.billing import BillingAccount
from src.domain.drive_connection_state import ConnectionState
from src.domain.drive_transcript import Segment, StitchedTranscript, StoredTranscript
from src.domain.entities import FactEntity
from src.domain.email import GMAIL_INDEX_PROVIDER, IndexedEmail, IndexingState
from src.domain.email_card_lifecycle import CardExpect
from src.domain.provider_account import ProviderAccount
from src.domain.user import UserProfile
from src.domain.user_data_import import IMPORT_BATCH_MAX_LINES, IMPORT_FACTS_BATCH_LINES, ImportReport, parse_batch
from src.ports.biographical_cache_port import BiographicalCacheRefresher
from src.services.memory_restore_service import MemoryRestoreService
from src.services.user_data_export_service import UserDataExportService
from src.services.user_data_import_service import UserDataImportService
from src.utils.zip_stream import zip_stream
from tests.support.drive_connection_repo import FakeDriveConnectionRepository
from tests.support.drive_connections import seed as seed_connection
from tests.support.fact_kit import make_fact
from tests.support.fact_store import HashEmbedder
from tests.support.firestore_eval import EvalDb, stored_vector
from tests.support.oauth_credentials_store import CredentialsStore, creds, delete_kind

ALEX, ALEX_ACC = "usr-1", "acc-1"
ALEX_MAIL, CLARA_MAIL = "alex@example.com", "clara@example.com"
DRIVE_KIND, WORK_DRIVE, OTHER_DRIVE = "fake_a", "fake_a:drive-work", "fake_a:drive-other"
T1 = datetime(2026, 3, 1, 9, 30, tzinfo=timezone.utc)
T_EXPORT = datetime(2026, 11, 28, 8, 0, tzinfo=timezone.utc)
T_PURGE = datetime(2026, 11, 29, 9, 0, tzinfo=timezone.utc)
T_IMPORT = datetime(2026, 11, 29, 10, 0, tzinfo=timezone.utc)
EXACT = 0.1234567890123456789
VECTORS = {"e1": [EXACT, -1.5e-7, 3.0, 1e21], "e2": [1.0 / 3.0, 2.0 / 7.0, -0.0, 5e-324]}
SHORT_KEY = "audio:abc123:4096"           # an inline transcript (segments on the head)
LONG_KEY = "video:def/456:999999"         # one sharded into parts (`/` in the key, as a digest may hold)
ORPHAN_KEY = "audio:zzz999:12"            # a transcript no archived record names


def _transcript(key: str, texts: List[str]) -> StoredTranscript:
    segments = tuple(Segment(start_s=float(n), speaker=n % 2, text=text) for n, text in enumerate(texts))
    return StoredTranscript(
        content_key=key, summary=f"Standup of {key[:5]}", summary_language="en", transcribe_version=3,
        render_version=2, summary_version=1, last_used_at=T1,
        transcript=StitchedTranscript(segments=segments, language_codes=("en",), speakers=2, duration_s=61.5))


SHORT = _transcript(SHORT_KEY, ["Alex opens the standup", "Lukas reports"])
LONG = _transcript(LONG_KEY, [f"segment {n} " + "word " * 120 for n in range(2000)])   # over TRANSCRIPT_DOC_BYTES
ORPHAN = _transcript(ORPHAN_KEY, ["nobody names it"])


class CountingEmbedder(HashEmbedder):
    """The deterministic embedder, counting its batch calls; `fail` makes the next calls raise."""

    def __init__(self) -> None:
        self.calls: List[List[str]] = []
        self.fail = False

    async def get_embeddings_batch(self, texts: List[str], task_type: str = "RETRIEVAL_DOCUMENT") -> List[List[float]]:
        self.calls.append(list(texts))
        if self.fail:
            raise RuntimeError("embedding provider is down")
        return await super().get_embeddings_batch(texts, task_type)


class CountingCache(BiographicalCacheRefresher):
    """The cache refresher of the world: remembers the accounts it was asked to refresh."""

    def __init__(self) -> None:
        self.refreshed: List[str] = []

    async def refresh_cache(self, owner_id: str, facts_limit: Optional[int] = None,
                            principles_limit: Optional[int] = None) -> None:
        self.refreshed.append(owner_id)


_FACT_VECTORS = frozenset({"vector", "tags_vector", "metadata_vector", "label_vector"})


def fact_line(fact_id: str, text: str, **over: Any) -> str:
    """One `memory/facts.jsonl` line of Alex's archive: the fact as the export writes it, without its vectors."""
    fact = make_fact(text, id=fact_id, account=over.pop("account", ALEX_ACC),
                     **{"created_by_user_id": ALEX, "lineage_id": f"lin-{fact_id}", **over})
    data = fact.model_dump(mode="json", exclude=_FACT_VECTORS)
    return json.dumps({"id": fact_id, "data": data})


def archived_fact_of(line: str) -> FactEntity:
    """The fact a `fact_line` stands for (vectors None)."""
    return FactEntity.model_validate(json.loads(line)["data"])


class ImportWorld:

    def __init__(self) -> None:
        self.env = EnvironmentConfig()
        self.db = EvalDb()
        self.accounts = FirestoreAccountRepository(db_client=self.db, collection_name=self.env.account_collection_name)
        self.users = FirestoreUserRepository(self.db, self.env, self.accounts)
        self.connections = FakeDriveConnectionRepository()
        self.credentials = CredentialsStore()
        self.mail = FirestoreIndexedEmailRepository(self.db, self.env)
        self.cards = FirestoreEmailCardStore(self.db, self.env)
        self.drive_index = FirestoreDriveIndexRepository(self.db, self.env)
        self.exporter = UserDataExportService(
            source=FirestoreUserDataExportSource(self.db, self.env), users=self.users, accounts=self.accounts,
            drive_connections=self.connections, credentials=self.credentials.repo, clock=lambda: T_EXPORT)
        self.embedder = CountingEmbedder()
        self.cache = CountingCache()
        self.facts = FirestoreFactRepository(self.db, self.env, embedding_service=self.embedder)
        self.people = FirestoreConfirmedPeopleRepository(self.db, self.env)
        self.answers = FirestoreProfileAnswerRepository(self.db, self.env)
        self.service = self.build()

    def build(self, **over: Any) -> UserDataImportService:
        parts: Dict[str, Any] = dict(
            users=self.users, mail_restore=FirestoreMailIndexRestore(self.db, self.env), email_index=self.mail,
            credentials=self.credentials.repo, drive_connections=self.connections, drive_index=self.drive_index,
            memory=MemoryRestoreService(facts=self.facts, embeddings=self.embedder, bio_cache=self.cache, quota=None,
                                        confirmed_people=self.people, profile_answers=self.answers),
            clock=lambda: T_IMPORT)
        parts.update(over)
        return UserDataImportService(**parts)

    # -- before the disconnect -----------------------------------------------------------------------------------

    async def seed(self) -> None:
        await self.accounts.create_account(BillingAccount(account_id=ALEX_ACC, iam_policy={ALEX: "owner"}))
        await self.users.create_user(UserProfile(user_id=ALEX, account_id=ALEX_ACC, email=ALEX_MAIL,
                                                 display_name="Alex"))
        await self.connect_gmail(ALEX_MAIL)
        await self.mail.save_batch([
            IndexedEmail(email_id="e1", user_id=ALEX, account_id=ALEX_ACC, source=GMAIL_INDEX_PROVIDER,
                         subject="Lease renewal", from_address="clara@example.com", email_date=T1,
                         attachments=["lease.pdf"], indexed_at=T1, consolidated_at=T1),
            IndexedEmail(email_id="e2", user_id=ALEX, account_id=ALEX_ACC, source=GMAIL_INDEX_PROVIDER,
                         subject="Chess club", from_address="club@example.org", email_date=T1, indexed_at=T1)])
        for email_id, vector in VECTORS.items():
            await self.cards.write_card(ALEX, email_id, {
                "card_state": "carded", "card_version": 1, "people_digest": "pd-1", "card_model": "m-small",
                "carded_at": T1, "card_failures": 0, "card_reason": "", "about_keys": ["lease"],
                "month_keys": ["2026-03"], "template_key": "", "card": {"profile": {"title": email_id}}},
                vector, CardExpect(None, None))
        await self.mail.update_indexing_state(IndexingState(
            user_id=ALEX, provider=GMAIL_INDEX_PROVIDER, indexed_through=T_EXPORT, oldest_indexed_through=T1))
        await seed_connection(self.connections, ALEX, "conn-1", kind=DRIVE_KIND, drive_identity=WORK_DRIVE, tag="a1",
                              transcribe_enabled=True)
        for item, key in (("r1", SHORT_KEY), ("r2", LONG_KEY)):
            self.db.collection(self.env.drive_index_records_collection).docs[f"conn-1:{item}"] = {
                "user_id": ALEX, "connection_id": "conn-1", "item_id": item, "transcript_key": key}
        for stored in (SHORT, LONG, ORPHAN):
            await self.drive_index.put_transcript(ALEX, stored)
        self.db.collection(self.env.domain_facts_collection).docs["f1"] = {
            "account_id": ALEX_ACC, "text": "Alex lives on Oak Street", "state": "current"}

    async def connect_gmail(self, address: str) -> None:
        await self.credentials.repo.save(creds(ALEX, "gmail", account_id=ALEX_ACC, account=ProviderAccount(
            realm="google", subject=f"sub-{address}", label=address)))

    async def archive(self) -> bytes:
        async def parts():
            async for chunk in self.exporter.export(ALEX, ALEX_ACC):
                yield chunk.name, chunk.data
        return b"".join([piece async for piece in zip_stream(parts())])

    # -- the window passed, then the reconnect -------------------------------------------------------------------

    async def purge(self) -> None:
        """What the end of both deletion windows leaves: no mail, no cursors, none of the drive's transcripts or
        records, no Gmail credential, the drive's connection DISCONNECTED; and the fact deleted separately (to show the
        import never brings anything else back)."""
        await delete_kind(self.credentials.repo, ALEX, "gmail")
        await self.mail.delete_by_user(ALEX)
        await self.mail.clear_indexing_state(ALEX, GMAIL_INDEX_PROVIDER)
        while await self.drive_index.delete_user_transcripts(ALEX, 100):
            pass
        self.db.collection(self.env.drive_index_records_collection).docs.clear()
        await self.connections.transition(ALEX, "conn-1", ConnectionState.DISCONNECTED, T_PURGE)
        await self.connections.update_purge(ALEX, "conn-1", purged_at=T_PURGE, close=True)
        del self.db.collection(self.env.domain_facts_collection).docs["f1"]

    async def reconnect(self, *, address: str = ALEX_MAIL, drive_identity: str = WORK_DRIVE,
                        state: ConnectionState = ConnectionState.ACTIVE) -> None:
        await self.connect_gmail(address)
        await seed_connection(self.connections, ALEX, "conn-2", kind=DRIVE_KIND, drive_identity=drive_identity,
                              tag="a2", state=state, primary=False)

    # -- reading what is stored ----------------------------------------------------------------------------------

    def fact_docs(self) -> Dict[str, Dict[str, Any]]:
        """The raw stored fact documents, document id -> fields (a copy)."""
        return {k: dict(v) for k, v in self.db.collection(self.env.domain_facts_collection).docs.items()}

    def mail_docs(self) -> Dict[str, Dict[str, Any]]:
        out = {}
        for doc_id, data in self.db.collection(self.env.domain_email_facts_collection).docs.items():
            plain = dict(data)
            if plain.get("card_vector") is not None:
                plain["card_vector"] = stored_vector(plain["card_vector"])
            out[doc_id] = plain
        return out

    def snapshot(self) -> Dict[str, Dict[str, Any]]:
        """Every collection of the database, document id -> fields (a copy)."""
        return {name: {k: dict(v) for k, v in col.docs.items()} for name, col in self.db.cols.items()}

    async def run(self, archive: bytes, service: Optional[UserDataImportService] = None) -> Dict[str, Any]:
        """Every batch of the archive through the service, in order, the answers summed per part (as the Cabinet
        sums them)."""
        totals: Dict[str, Any] = {p: {"imported": 0, "present": 0, "invalid": 0, "skipped": None, "skipped_counts": {}}
                                  for p in ("mail", "mail_state", "transcripts")}
        totals["drives"] = []
        for body in batches(archive):
            report: ImportReport = await (service or self.service).import_batch(ALEX, ALEX_ACC, parse_batch(body))
            answer = report.to_json()
            into, got = totals[body["part"]], answer[body["part"]]
            for name in ("imported", "present", "invalid"):
                into[name] += got[name]
            into["skipped"] = into["skipped"] or got["skipped"]
            for reason, n in got.get("skipped_counts", {}).items():
                into["skipped_counts"][reason] = into["skipped_counts"].get(reason, 0) + n
            totals["drives"] = answer["drives"] or totals["drives"]
        return totals

    def state_doc(self) -> Optional[Dict[str, Any]]:
        return self.db.collection(self.env.email_indexing_state_collection).docs.get(f"{ALEX}_{GMAIL_INDEX_PROVIDER}")


BATCH_BYTES = 4 * 1024 * 1024       # cabinet-zip.js IMPORT_BATCH_BYTES


def _lines(archive: zipfile.ZipFile, name: str) -> List[str]:
    if name not in archive.namelist():
        return []
    return [line for line in archive.read(name).decode("utf-8").split("\n") if line.strip()]


def _grouped(lines: List[str], max_lines: int = IMPORT_BATCH_MAX_LINES) -> Iterator[List[str]]:
    batch: List[str] = []
    size = 0
    for line in lines:
        n = len(json.dumps(line, ensure_ascii=False).encode("utf-8")) + 1
        if batch and (size + n > BATCH_BYTES or len(batch) >= max_lines):
            yield batch
            batch, size = [], 0
        batch.append(line)
        size += n
    if batch:
        yield batch


def batches(archive: bytes, max_lines: int = IMPORT_BATCH_MAX_LINES) -> List[Dict[str, Any]]:
    """The bodies of POST /api/user/import/batch the Cabinet sends for this archive, in order."""
    files = zipfile.ZipFile(io.BytesIO(archive))
    manifest = json.loads(files.read("manifest.json"))
    states = _lines(files, "mail/indexing_state.jsonl")
    out: List[Dict[str, Any]] = [{"manifest": manifest, "part": "mail", "lines": batch, "states": states}
                                 for batch in _grouped(_lines(files, "mail/indexed_emails.jsonl"), max_lines)]
    if states:
        out.append({"manifest": manifest, "part": "mail_state", "lines": states})
    mapping: Dict[str, List[str]] = {}
    for line in _lines(files, "drive/index_records.jsonl"):
        data = json.loads(line)["data"]
        key, connection = data.get("transcript_key"), data.get("connection_id")
        if isinstance(key, str) and key and isinstance(connection, str) and connection not in mapping.setdefault(key, []):
            mapping[key].append(connection)
    for batch in _grouped(_lines(files, "drive/transcripts.jsonl"), max_lines):
        keys = [json.loads(line)["data"].get("content_key") for line in batch]
        out.append({"manifest": manifest, "part": "transcripts", "lines": batch,
                    "mapping": {k: mapping[k] for k in keys if isinstance(k, str) and k in mapping}})
    return out


def _without_vectors(line: str) -> str:
    record = json.loads(line)
    for name in _FACT_VECTORS:
        record["data"].pop(name, None)
    return json.dumps(record)


def memory_batches(archive: bytes) -> List[Dict[str, Any]]:
    """The bodies the Cabinet sends for this archive when memory is chosen (`importRequests` with "facts"), in order:
    the confirmed people list and the profile answers (the file's one line each, when the archive has the file), then
    the facts without their vectors in batches of IMPORT_FACTS_BATCH_LINES."""
    files = zipfile.ZipFile(io.BytesIO(archive))
    manifest = json.loads(files.read("manifest.json"))
    out: List[Dict[str, Any]] = []
    for part, name in (("confirmed_people", "memory/confirmed_people.jsonl"),
                       ("profile_answers", "memory/profile_answers.jsonl")):
        lines = _lines(files, name)
        if lines:
            out.append({"manifest": manifest, "part": part, "lines": lines[:1]})
    facts = [_without_vectors(line) for line in _lines(files, "memory/facts.jsonl")]
    out.extend({"manifest": manifest, "part": "facts", "lines": batch}
               for batch in _grouped(facts, IMPORT_FACTS_BATCH_LINES))
    return out
