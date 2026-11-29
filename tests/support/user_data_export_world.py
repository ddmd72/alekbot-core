"""The GDPR export over real parts: `FirestoreUserDataExportSource`, the real user and account repositories and the real
credential store on one `EvalDb`, the in-memory drive connection repository and workspace store, and the real
`UserDataExportService`. Alex (usr-1, acc-1) is the exported user; Clara (usr-2, acc-2) owns data that must never appear.

    world = ExportWorld()
    await world.seed_alex()
    files = await world.files()        # archive file name -> bytes
    records = world.records(files, "memory/facts.jsonl")
"""
import json
from datetime import datetime, timezone

from typing import Any, Dict, List

from google.cloud.firestore_v1.vector import Vector

from src.adapters.firestore_account_repo import FirestoreAccountRepository
from src.adapters.firestore_user_data_export_source import FirestoreUserDataExportSource
from src.adapters.firestore_user_repo import FirestoreUserRepository
from src.config.environment import EnvironmentConfig
from src.domain.billing import BillingAccount
from src.domain.consent import ConsentRecord
from src.domain.drive_connection_state import ConnectionState
from src.domain.provider_account import ProviderAccount
from src.domain.user import UserProfile
from src.domain.user_data_export import UploadedFileInfo
from src.ports.user_file_listing_port import UserFileListingPort
from src.services.user_data_export_service import UserDataExportService
from tests.support.drive_connection_repo import FakeDriveConnectionRepository
from tests.support.drive_connections import seed as seed_connection
from tests.support.firestore_eval import EvalDb
from tests.support.oauth_credentials_store import CredentialsStore, creds
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

ALEX, ALEX_ACC, CLARA, CLARA_ACC = "usr-1", "acc-1", "usr-2", "acc-2"
T1 = datetime(2026, 3, 1, 9, 30, tzinfo=timezone.utc)
# An awkward float: its JSON text must read back as the very same number.
EXACT = 0.1234567890123456789
CARD_VECTOR = [EXACT, -1.5e-7, 3.0, 1e21]
SECRETS = ("at-old", "rt-old", "pin-digest-xyz", "worker-key-xyz")


class Uploads(UserFileListingPort):
    async def list_files(self, user_id: str) -> List[UploadedFileInfo]:
        return [UploadedFileInfo("lease.pdf", "application/pdf", 1234, T1)] if user_id == ALEX else []


class ExportWorld:

    def __init__(self) -> None:
        self.env = EnvironmentConfig()
        self.db = EvalDb()
        self.accounts = FirestoreAccountRepository(db_client=self.db, collection_name=self.env.account_collection_name)
        self.users = FirestoreUserRepository(self.db, self.env, self.accounts)
        self.connections = FakeDriveConnectionRepository()
        self.credentials = CredentialsStore()
        self.workspace = InMemoryWorkspaceStore()
        self.source = FirestoreUserDataExportSource(self.db, self.env)
        self.service = self.build()

    def build(self, source: Any = None, **over: Any) -> UserDataExportService:
        parts: Dict[str, Any] = dict(
            source=source or self.source, users=self.users, accounts=self.accounts, drive_connections=self.connections,
            credentials=self.credentials.repo, workspace=self.workspace, uploads=Uploads(),
            clock=lambda: datetime(2026, 11, 29, 8, 0, tzinfo=timezone.utc))
        parts.update(over)
        return UserDataExportService(**parts)

    def put(self, collection: str, doc_id: str, data: Dict[str, Any]) -> None:
        self.db.collection(collection).docs[doc_id] = data

    async def seed_alex(self) -> None:
        env = self.env
        for user, account in ((ALEX, ALEX_ACC), (CLARA, CLARA_ACC)):
            await self.accounts.create_account(BillingAccount(account_id=account, iam_policy={user: "owner", **({CLARA: "member"} if user == ALEX else {})}))
            await self.users.create_user(UserProfile(
                user_id=user, account_id=account, email="alex@example.com" if user == ALEX else "clara@example.com",
                display_name="Alex" if user == ALEX else "Clara",
                consents={"terms": ConsentRecord("2026-12-01", T1)} if user == ALEX else {}))
        for fact_id, owner, text in (("f1", ALEX_ACC, "Alex lives on Oak Street"), ("f2", ALEX_ACC, "Alex plays chess"),
                                     ("f3", CLARA_ACC, "Clara's passport is valid until 2026-12-09")):
            self.put(env.domain_facts_collection, fact_id, {
                "text": text, "account_id": owner, "state": "current" if fact_id != "f2" else "stale",
                "lineage_id": f"l-{fact_id}", "version": 1, "created_at": T1, "embedding": Vector(CARD_VECTOR)})
        self.put(env.memory_fact_drafts_collection, f"{ALEX}:ab12", {"user_id": ALEX, "facts": [{"text": "Alex walks daily in the park, now with the dog"}]})
        self.put(env.person_cards_collection, f"{ALEX_ACC}:doe_mari", {"account_id": ALEX_ACC, "display": "Maria Doe"})
        self.put(env.confirmed_people_collection, ALEX_ACC, {"people": [{"name": "Maria Doe"}]})
        self.put(env.profile_answers_collection, ALEX_ACC, {"answers": {"q1": "a"}})
        self.put(env.memory_inbox_collection, "s1", {"user_id": ALEX, "status": "received", "text": "Alex trains daily"})
        self.put(env.memory_inbox_state_collection, ALEX, {"last_triage_at": T1})
        self.put(env.sessions_collection, f"{ALEX}:chan", {"owner_id": ALEX, "history": [{"role": "user", "text": "hi"}]})
        self.put(env.sessions_collection, f"{CLARA}:chan", {"owner_id": CLARA, "history": []})
        self.put(env.orchestrator_notes_collection, "n1", {"user_id": ALEX, "text": "Water the plants", "due": T1})
        self.put(env.task_search_index_collection, f"{ALEX}_t1", {"user_id": ALEX, "title": "Pay rent"})
        self.put(env.task_config_collection, ALEX, {"user_id": ALEX, "list_id": "L1"})
        self.put(env.skills_collection, f"{ALEX}:greet", {"user_id": ALEX, "name": "greet", "current": 2})
        self.put(f"{env.skills_collection}/{ALEX}:greet/versions", "v1", {"description": "first"})
        self.put(f"{env.skills_collection}/{ALEX}:greet/versions", "v2", {"description": "second"})
        self.put(f"{env.skills_collection}/{ALEX}:greet/files", "sha1", {"content": "# greet"})
        self.put(env.skill_drafts_collection, f"{ALEX}:cd34", {"user_id": ALEX, "name": "draft"})
        self.put(env.domain_email_facts_collection, f"{ALEX}_e1", {
            "user_id": ALEX, "email_id": "e1", "subject": "Lease", "card_vector": Vector(CARD_VECTOR),
            "card_text": "Alex signs a lease", "indexed_at": T1})
        self.put(env.domain_email_facts_collection, f"{CLARA}_e9", {"user_id": CLARA, "subject": "Passport renewal"})
        self.put(env.email_indexing_state_collection, f"{ALEX}_gmail", {"user_id": ALEX, "provider": "gmail"})
        self.put(env.drive_user_settings_collection, ALEX, {"user_id": ALEX, "primary_connection_id": "conn-1"})
        self.put(env.drive_index_records_collection, "conn-1:r1", {
            "user_id": ALEX, "connection_id": "conn-1", "name": "Plan.docx", "card_vector": Vector(CARD_VECTOR),
            "has_card_vector": True})
        self.put(env.drive_transcripts_collection, f"{ALEX}:k1", {
            "user_id": ALEX, "content_key": "k1", "summary": "Standup", "has_transcript": True, "parts": 2,
            "token": "tok", "stub": ""})
        parts = f"{env.drive_transcripts_collection}/{ALEX}:k1/{env.drive_transcript_parts_subcollection}"
        self.put(parts, "tok-1", {"index": 1, "token": "tok", "segments": [{"text": "second"}]})
        self.put(parts, "tok-0", {"index": 0, "token": "tok", "segments": [{"text": "first"}]})
        self.put(parts, "old-0", {"index": 0, "token": "old", "segments": [{"text": "leftover"}]})
        self.put(env.drive_notes_collection, f"{ALEX}:note1", {"user_id": ALEX, "note_id": "note1", "text": "Plan notes",
                                                              "note_vector": Vector(CARD_VECTOR)})
        self.put(f"{env.drive_notes_collection}/{ALEX}:note1/versions", "v1", {"text": "Plan notes"})
        await self.credentials.repo.save(creds(ALEX, "gmail"))
        drive_credential = await self.credentials.repo.save(creds(
            ALEX, "microsoft_onedrive", account=ProviderAccount(realm="microsoft", subject="s", label="alex@example.org")))
        await seed_connection(self.connections, ALEX, "conn-1", kind="microsoft_onedrive",
                              credential_id=drive_credential, state=ConnectionState.DISCONNECTED, tag="a1")
        self.workspace.seed(ALEX, "notes/plan.md", "# Plan\nOak Street")
        self.workspace.seed(ALEX, "bin/photo.bin", b"\xff\xfe\x00\x01")
        self.workspace.seed(CLARA, "notes/clara.md", "passport renewal")

    async def files(self, user: str = ALEX, account: str = ALEX_ACC) -> Dict[str, bytes]:
        out: Dict[str, bytearray] = {}
        async for chunk in self.service.export(user, account):
            out.setdefault(chunk.name, bytearray()).extend(chunk.data)
        return {name: bytes(data) for name, data in out.items()}

    @staticmethod
    def records(files: Dict[str, bytes], name: str) -> List[Dict[str, Any]]:
        return [json.loads(line) for line in files[name].decode("utf-8").splitlines()]
