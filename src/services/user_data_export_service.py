"""
UserDataExportService — what the GDPR data export puts into the archive (docs/05_building_blocks/user_cabinet/README.md
"Data export").

`export(user_id, account_id)` is an async generator of `ExportChunk`s: the files of the archive one after another, each
written record by record, so memory stays bounded by the largest single record (a workspace file, a transcript) and
never by the user's data. The archive builder (`utils/zip_stream.py`) frames the chunks; the manifest comes last because
its counts are known only then.

Files: `profile.json`, `settings.json` (feature switches), `consents.json` (consent records), one `jsonl` file per `ExportArea` (every line `{"id", "data"}`), the projects' files (records, turns, inbox, awaiting answers, coaching programmes), the workspace
(`workspace/files.jsonl`), the uploaded files' metadata (`uploads/files.jsonl`), the drive connections
(`drive/connections.jsonl`) and `manifest.json`. Every record passes `strip_secrets` and `to_jsonable`.

Secrets are never read into the export: a credential is read only for its non-secret identity (kind, address),
a drive connection loses its `credential_id`, and the stores' own secret fields (`SECRET_FIELDS`) are stripped at every
depth. The export reads the stores as they are, so a drive or Gmail index in its deletion window is exported as long as
it still exists. A store a deployment does not have (workspace bucket, uploads, drive) is listed in the manifest's
`unavailable`, never silently absent.
"""
import base64
import json
from dataclasses import asdict
from datetime import datetime, timezone
from typing import Any, AsyncIterator, Callable, Dict, List, Optional, Tuple

from ..domain.exceptions import WorkspaceRefused
from ..domain.integration import Integration
from ..domain.user_data_export import (
    CONSENTS_FILE, SETTINGS_FILE, EXPORT_FORMAT, EXPORT_VERSION, MANIFEST_FILE, PROFILE_FILE, RECORD_FORMAT, ExportArea, ExportChunk,
    ExportScope, strip_secrets, to_jsonable,
)
from ..ports.account_repository import AccountRepository
from ..ports.drive_connection_repository import DriveConnectionRepository
from ..ports.oauth_credentials_port import OAuthCredentialsPort
from ..ports.project_awaiting_answers_port import ProjectAwaitingAnswersPort
from ..ports.project_inbox_port import ProjectInboxPort
from ..ports.project_store_port import ProjectStorePort
from ..ports.user_data_export_source import UserDataExportSource
from ..ports.user_file_listing_port import UserFileListingPort
from ..ports.user_repository import UserRepository
from ..ports.workspace_store_port import WorkspaceStorePort
from ..utils.logger import logger

CONNECTIONS_FILE = "drive/connections.jsonl"
WORKSPACE_FILE = "workspace/files.jsonl"
UPLOADS_FILE = "uploads/files.jsonl"
PROJECTS_FILE = "projects/projects.jsonl"          # one record per project: the record, its state snapshot
PROJECT_TURNS_FILE = "projects/turns.jsonl"        # the stored turns of every project's current generation
PROJECT_INBOX_FILE = "projects/inbox.jsonl"        # the items waiting in each project's inbox (PROJECT_INBOX_RFC §4.3)
PROJECT_AWAITING_ANSWERS_FILE = "projects/awaiting_answers.jsonl"    # every entry of each project's awaiting-answers list, open and closed
PROJECT_COACHING_FILE = "projects/coaching.jsonl"  # each coaching programme's root and records (COACHING_PLATFORM_RFC §5.7)
# The coaching source (the export's twelfth, a plain callable, no protocol: composition's `coaching_export`): for one
# project, `(path, data)` per stored record of its programme, nothing for a project that is no programme.
CoachingSource = Callable[[str, str], AsyncIterator[Tuple[str, Dict[str, Any]]]]
# A binary workspace file is exported as base64 up to this size; a larger one is listed without its content.
BINARY_FILE_CAP_BYTES = 5 * 1024 * 1024
# What is deliberately not exported (the manifest says so): derived, operational or ephemeral, or a secret.
NOT_EXPORTED = (
    "credentials and OAuth tokens, PIN digests, passkeys, device sessions, MCP clients, codes and refresh tokens, "
    "external worker keys, short-link and geo one-time tokens",
    "derived or operational stores: consolidation and extraction queues, event and task dedup, fact lifecycle counters, "
    "fact review questions, the biographical cache, drive chunks, hints, sync state, transcript jobs, mirror ledgers, "
    "model usage, audio transcript cache, long turn registry, companion call records",
    "a project's pending fold output and request frame (derived; the state snapshot and the stored turns are exported)",
    "the bytes of uploaded files (their metadata is in uploads/files.jsonl)",
    "the account's iam_policy (it names the other members of a family account, not this user's data)",
    "email exclusion rules (the user's own mail filters, an operational setting rebuilt in the Cabinet) and the last-channel "
    "notification state (an operational pointer, not user content)",
    "the drive index records' card_vector (derived from the card text; the cards themselves are exported)",
)


def _line(record_id: str, data: Any) -> bytes:
    return (json.dumps({"id": record_id, "data": to_jsonable(strip_secrets(data))}, ensure_ascii=False,
                       separators=(",", ":")) + "\n").encode("utf-8")


def _json(value: Any) -> bytes:
    return json.dumps(to_jsonable(strip_secrets(value)), ensure_ascii=False, indent=2).encode("utf-8")


class UserDataExportService:

    def __init__(self, *, source: UserDataExportSource, users: UserRepository, accounts: AccountRepository,
                 drive_connections: Optional[DriveConnectionRepository] = None,
                 credentials: Optional[OAuthCredentialsPort] = None, workspace: Optional[WorkspaceStorePort] = None,
                 uploads: Optional[UserFileListingPort] = None, projects: Optional[ProjectStorePort] = None,
                 inbox: Optional[ProjectInboxPort] = None, awaiting_answers: Optional[ProjectAwaitingAnswersPort] = None,
                 coaching: Optional[CoachingSource] = None,
                 clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)) -> None:
        self._source, self._users, self._accounts = source, users, accounts
        self._connections, self._credentials = drive_connections, credentials
        self._workspace, self._uploads, self._clock = workspace, uploads, clock
        self._projects = projects
        self._awaiting_answers = awaiting_answers   # every entry of each project's awaiting-answers list; without it the file is left out
        self._inbox = inbox   # the open items of each project; without it the inbox file is left out
        self._coaching = coaching   # each project's coaching programme, its records whole; without it the file is left out

    async def export(self, user_id: str, account_id: str) -> AsyncIterator[ExportChunk]:
        """The archive's files in order, `manifest.json` last. A failed read raises: the archive is then never closed
        properly, so a client cannot mistake a partial export for a whole one."""
        exported_at = self._clock()
        scope = ExportScope(user_id, account_id)
        counts: Dict[str, int] = {}
        unavailable: List[str] = []
        user = await self._users.get_user(user_id)
        account = await self._accounts.get_account(account_id)

        yield ExportChunk(PROFILE_FILE, _json({
            "user": user.model_dump(mode="json") if user else None,
            "account": account.model_dump(mode="json", exclude={"iam_policy"}) if account else None}))
        identities = await self._accounts_connected(user_id)
        connections = await self._connections_of(user_id, identities, unavailable)
        yield ExportChunk(SETTINGS_FILE, _json(self._settings(user, connections)))
        yield ExportChunk(CONSENTS_FILE, _json(self._consent_records(user)))

        for area in ExportArea:
            counts[area.value] = 0
            yield ExportChunk(area.value, b"")
            async for document in self._source.documents(area, scope):
                counts[area.value] += 1
                yield ExportChunk(area.value, _line(document.doc_id, document.data))

        counts[CONNECTIONS_FILE] = len(connections)
        yield ExportChunk(CONNECTIONS_FILE, b"".join(_line(c["connection_id"], c) for c in connections))
        async for chunk in self._workspace_files(user_id, counts, unavailable):
            yield chunk
        async for chunk in self._project_records(user_id, counts, unavailable):
            yield chunk
        async for chunk in self._uploaded_files(user_id, counts, unavailable):
            yield chunk

        yield ExportChunk(MANIFEST_FILE, _json(self._manifest(
            exported_at, user_id, account_id, identities, connections, counts, unavailable)))
        logger.info(f"📦 Data export finished: user={user_id[:8]} files={len(counts)} "
                    f"records={sum(counts.values())}")

    async def _accounts_connected(self, user_id: str) -> List[Dict[str, Any]]:
        """Each connected provider account by non-secret identity only: the credential itself is never kept."""
        if self._credentials is None:
            return []
        return [{"credential_id": c.credential_id, "kind": c.kind, "label": c.account.label,
                 "integration": c.integration.value if c.integration else None}
                for c in await self._credentials.list_for_user(user_id)]

    async def _connections_of(self, user_id: str, identities: List[Dict[str, Any]],
                              unavailable: List[str]) -> List[Dict[str, Any]]:
        if self._connections is None:
            unavailable.append(CONNECTIONS_FILE)
            return []
        label = {i["credential_id"]: i["label"] for i in identities}
        return [{**{k: v for k, v in asdict(c).items() if k != "credential_id"}, "label": label.get(c.credential_id, "")}
                for c in await self._connections.list_for_user(user_id)]

    @staticmethod
    def _consent_records(user: Any) -> List[Dict[str, Any]]:
        """The consents the user accepted: kind, version of the text and when (from the user document)."""
        return [{"kind": kind, "version": record.version, "accepted_at": record.accepted_at}
                for kind, record in sorted((user.consents if user else {}).items())]

    @staticmethod
    def _settings(user: Any, connections: List[Dict[str, Any]]) -> Dict[str, Any]:
        config = user.config if user else None
        names = ("gmail_auto_index", "gmail_daily_review", "drive_copy_deep_research", "deep_research_second_pass")
        return {
            "settings": {name: getattr(config, name, None) for name in names},
            "drive_connections": [{"connection_id": c["connection_id"], "kind": c["kind"], "state": c["state"],
                                   "indexing_enabled": c["indexing_enabled"],
                                   "transcribe_enabled": c["transcribe_enabled"],
                                   "connector_access": c.get("connector_access")} for c in connections]}

    async def _workspace_files(self, user_id: str, counts: Dict[str, int],
                               unavailable: List[str]) -> AsyncIterator[ExportChunk]:
        counts[WORKSPACE_FILE] = 0
        yield ExportChunk(WORKSPACE_FILE, b"")
        if self._workspace is None:
            unavailable.append(WORKSPACE_FILE)
            return
        for entry in sorted(await self._workspace.list(user_id, ""), key=lambda e: e.path):
            record: Dict[str, Any] = {"path": entry.path, "generation": entry.generation, "size": entry.size,
                                      "updated": entry.updated, "origin": entry.origin}
            try:
                data = (await self._workspace.read(user_id, entry.path, entry.generation)).data
            except FileNotFoundError:
                continue    # replaced or deleted since the listing: it is not the user's file any more
            except WorkspaceRefused as exc:
                record["omitted"] = str(exc)
            else:
                record.update(self._content(data))
            counts[WORKSPACE_FILE] += 1
            yield ExportChunk(WORKSPACE_FILE, _line(entry.path, record))

    async def _project_records(self, user_id: str, counts: Dict[str, int],
                               unavailable: List[str]) -> AsyncIterator[ExportChunk]:
        """The user's projects (without a project store the area is left out; the provenance key stripped as a secret field) and the stored turns of each project's
        current generation; the turns of earlier generations are the archive files of the workspace. A record carries
        its subprojects and structure events, and the state snapshot of each open subproject beside the project's."""
        if self._projects is None:    # a graph without the project store has no projects area at all
            return
        counts[PROJECTS_FILE] = counts[PROJECT_TURNS_FILE] = 0
        yield ExportChunk(PROJECTS_FILE, b"")
        yield ExportChunk(PROJECT_TURNS_FILE, b"")
        for project in sorted(await self._projects.list_projects(user_id), key=lambda p: p.slug):
            session = await self._projects.load_session(project.user_id, project.slug)
            record = project.model_dump(mode="json")
            record["state_snapshot"] = session.state_snapshot if session else ""
            # Each open subproject's state as the last fold left it; the subprojects themselves, their closes and the
            # structure events are on the record (dumped above); their state files are workspace files.
            record["subproject_snapshots"] = dict(session.subproject_snapshots) if session else {}
            counts[PROJECTS_FILE] += 1
            yield ExportChunk(PROJECTS_FILE, _line(project.slug, record))
            for turn in (session.turns if session else []):
                counts[PROJECT_TURNS_FILE] += 1
                yield ExportChunk(PROJECT_TURNS_FILE, _line(f"{project.slug}:{turn.seq}",
                                                            {"slug": project.slug, **turn.model_dump(mode="json", exclude={"native"})}))
        async for chunk in self._project_inbox(user_id, counts):
            yield chunk
        async for chunk in self._project_awaiting_answers(user_id, counts):
            yield chunk
        async for chunk in self._project_coaching(user_id, counts):
            yield chunk

    async def _project_coaching(self, user_id: str, counts: Dict[str, int]) -> AsyncIterator[ExportChunk]:
        """Each project's coaching programme: its root and every record (values, evidence, notes, plans, sittings and
        the code kinds), one line each, `<slug>:<path under the project record>`; a project with no programme adds
        nothing, and a failed read raises, as every read of the export does."""
        if self._projects is None or self._coaching is None:
            return
        counts[PROJECT_COACHING_FILE] = 0
        yield ExportChunk(PROJECT_COACHING_FILE, b"")
        for project in sorted(await self._projects.list_projects(user_id), key=lambda p: p.slug):
            async for path, data in self._coaching(project.user_id, project.slug):
                counts[PROJECT_COACHING_FILE] += 1
                yield ExportChunk(PROJECT_COACHING_FILE, _line(f"{project.slug}:{path}", {"slug": project.slug, **data}))

    async def _project_awaiting_answers(self, user_id: str, counts: Dict[str, int]) -> AsyncIterator[ExportChunk]:
        """Every awaiting-answers entry of each project, open and closed; a failed read raises, as every read of the export does."""
        if self._projects is None or self._awaiting_answers is None:
            return
        counts[PROJECT_AWAITING_ANSWERS_FILE] = 0
        yield ExportChunk(PROJECT_AWAITING_ANSWERS_FILE, b"")
        for project in sorted(await self._projects.list_projects(user_id), key=lambda p: p.slug):
            for entry in await self._awaiting_answers.list_all(project.user_id, project.slug):
                counts[PROJECT_AWAITING_ANSWERS_FILE] += 1
                yield ExportChunk(PROJECT_AWAITING_ANSWERS_FILE, _line(f"{project.slug}:{entry.entry_id}",
                                                              {"slug": project.slug, **entry.model_dump(mode="json")}))

    async def _project_inbox(self, user_id: str, counts: Dict[str, int]) -> AsyncIterator[ExportChunk]:
        """The items still waiting in each project's inbox (a taken item lives on in the turn that showed it, a dropped
        one was withdrawn); a failed read raises, as every read of the export does."""
        if self._projects is None or self._inbox is None:
            return
        counts[PROJECT_INBOX_FILE] = 0
        yield ExportChunk(PROJECT_INBOX_FILE, b"")
        for project in sorted(await self._projects.list_projects(user_id), key=lambda p: p.slug):
            for item in await self._inbox.list_open(project.user_id, project.slug):
                counts[PROJECT_INBOX_FILE] += 1
                yield ExportChunk(PROJECT_INBOX_FILE, _line(f"{project.slug}:{item.item_id}",
                                                            {"slug": project.slug, **item.model_dump(mode="json")}))

    @staticmethod
    def _content(data: bytes) -> Dict[str, Any]:
        try:
            return {"encoding": "utf-8", "content": data.decode("utf-8")}
        except UnicodeDecodeError:
            if len(data) > BINARY_FILE_CAP_BYTES:
                return {"encoding": "omitted", "omitted": f"binary file over {BINARY_FILE_CAP_BYTES} bytes"}
            return {"encoding": "base64", "content": base64.b64encode(data).decode("ascii")}

    async def _uploaded_files(self, user_id: str, counts: Dict[str, int],
                              unavailable: List[str]) -> AsyncIterator[ExportChunk]:
        counts[UPLOADS_FILE] = 0
        yield ExportChunk(UPLOADS_FILE, b"")
        if self._uploads is None:
            unavailable.append(UPLOADS_FILE)
            return
        for info in await self._uploads.list_files(user_id):
            counts[UPLOADS_FILE] += 1
            yield ExportChunk(UPLOADS_FILE, _line(info.name, asdict(info)))

    def _manifest(self, exported_at: datetime, user_id: str, account_id: str, identities: List[Dict[str, Any]],
                  connections: List[Dict[str, Any]], counts: Dict[str, int], unavailable: List[str]) -> Dict[str, Any]:
        return {
            "format": EXPORT_FORMAT, "version": EXPORT_VERSION, "exported_at": exported_at,
            "user_id": user_id, "account_id": account_id,
            "record_format": RECORD_FORMAT,
            "mail_addresses": [i["label"] for i in identities if i["integration"] == Integration.MAIL.value],
            "connected_accounts": [{"kind": i["kind"], "label": i["label"]} for i in identities],
            "drive_connections": [{"connection_id": c["connection_id"], "kind": c["kind"], "label": c["label"],
                                   "mount_name": c["mount_name"], "drive_identity": c["drive_identity"],
                                   "state": c["state"], "disconnected_at": c["disconnected_at"]} for c in connections],
            "files": [{"name": PROFILE_FILE, "format": "json"}, {"name": SETTINGS_FILE, "format": "json"},
                      {"name": CONSENTS_FILE, "format": "json"},
                      *({"name": name, "format": "jsonl", "records": n} for name, n in counts.items()),
                      {"name": MANIFEST_FILE, "format": "json"}],
            "workspace_binary_cap_bytes": BINARY_FILE_CAP_BYTES,
            "unavailable": unavailable, "not_exported": list(NOT_EXPORTED),
        }
