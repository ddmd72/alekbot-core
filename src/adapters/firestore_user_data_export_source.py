"""
FirestoreUserDataExportSource — UserDataExportSource on Firestore (the GDPR data export).

Reads, per `ExportArea`, every document of one user (or account) straight from its collection: an equality query on one
field (no composite index) or a read by document id. Collections come from EnvironmentConfig, so the export follows the
prefix of the environment.

    area                    collection                 selector
    FACTS                   domain_facts               account_id == account
    FACT_DRAFTS             memory_fact_drafts         user_id == user
    PERSON_CARDS            person_cards               account_id == account
    CONFIRMED_PEOPLE        confirmed_people           document id == account
    PROFILE_ANSWERS         profile_answers            document id == account
    MEMORY_INBOX            memory_inbox               user_id == user
    MEMORY_INBOX_STATE      memory_inbox_state         document id == user
    SESSIONS                sessions                   owner_id == user
    REMINDERS               orchestrator_notes         user_id == user
    TASK_INDEX              task_search_index          user_id == user
    TASK_CONFIG             task_config                document id == user
    SKILLS                  skills                     user_id == user   (+ `versions`, `files` subcollections)
    SKILL_DRAFTS            skill_drafts               user_id == user   (+ `draft_files`)
    EMAIL_FACTS             domain_email_facts         user_id == user   (whole, `card_vector` included)
    EMAIL_INDEXING_STATE    email_indexing_state       user_id == user
    DRIVE_SETTINGS          drive_user_settings        document id == user
    DRIVE_INDEX_RECORDS     drive_index_records        user_id == user   (without `card_vector`)
    DRIVE_TRANSCRIPTS       drive_transcripts          user_id == user   (the parts of the head's token folded into `segments`)
    DRIVE_NOTES             drive_notes                user_id == user   (+ `versions`)

A Firestore Vector comes back as a list of floats. A transcript whose head names parts is returned whole: the parts of
its own write token, in index order (a leftover part of another write is ignored, as the store's own read does).
"""
from typing import Any, AsyncIterator, Dict, Optional, Tuple

from google.cloud.firestore import FieldFilter
from google.cloud.firestore_v1.vector import Vector

from ..config.environment import EnvironmentConfig
from ..domain.user_data_export import ExportArea, ExportDocument, ExportScope
from ..ports.user_data_export_source import UserDataExportSource
from ..utils.logger import logger

_USER, _ACCOUNT = "user", "account"


# area -> (EnvironmentConfig collection property, owner the selector takes (user or account), queried field or None for a
# read of the document whose id is the owner, subcollections folded in, fields left off)
_Plan = Tuple[str, str, Optional[str], Tuple[str, ...], Tuple[str, ...]]
_PLANS: Dict[ExportArea, _Plan] = {
    ExportArea.FACTS: ("domain_facts_collection", _ACCOUNT, "account_id", (), ()),
    ExportArea.FACT_DRAFTS: ("memory_fact_drafts_collection", _USER, "user_id", (), ()),
    ExportArea.PERSON_CARDS: ("person_cards_collection", _ACCOUNT, "account_id", (), ()),
    ExportArea.CONFIRMED_PEOPLE: ("confirmed_people_collection", _ACCOUNT, None, (), ()),
    ExportArea.PROFILE_ANSWERS: ("profile_answers_collection", _ACCOUNT, None, (), ()),
    ExportArea.MEMORY_INBOX: ("memory_inbox_collection", _USER, "user_id", (), ()),
    ExportArea.MEMORY_INBOX_STATE: ("memory_inbox_state_collection", _USER, None, (), ()),
    ExportArea.SESSIONS: ("sessions_collection", _USER, "owner_id", (), ()),
    ExportArea.REMINDERS: ("orchestrator_notes_collection", _USER, "user_id", (), ()),
    ExportArea.TASK_INDEX: ("task_search_index_collection", _USER, "user_id", (), ()),
    ExportArea.TASK_CONFIG: ("task_config_collection", _USER, None, (), ()),
    ExportArea.SKILLS: ("skills_collection", _USER, "user_id", ("versions", "files"), ()),
    ExportArea.SKILL_DRAFTS: ("skill_drafts_collection", _USER, "user_id", ("draft_files",), ()),
    ExportArea.EMAIL_FACTS: ("domain_email_facts_collection", _USER, "user_id", (), ()),
    ExportArea.EMAIL_INDEXING_STATE: ("email_indexing_state_collection", _USER, "user_id", (), ()),
    ExportArea.DRIVE_SETTINGS: ("drive_user_settings_collection", _USER, None, (), ()),
    ExportArea.DRIVE_INDEX_RECORDS: ("drive_index_records_collection", _USER, "user_id", (), ("card_vector",)),
    ExportArea.DRIVE_TRANSCRIPTS: ("drive_transcripts_collection", _USER, "user_id", (), ()),
    ExportArea.DRIVE_NOTES: ("drive_notes_collection", _USER, "user_id", ("versions",), ()),
}


def _plain(value: Any) -> Any:
    """Store types to plain ones: a Vector is a list of floats, containers are copied."""
    if isinstance(value, Vector):
        return [float(x) for x in value]
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


class FirestoreUserDataExportSource(UserDataExportSource):

    def __init__(self, db_client: Any, env_config: EnvironmentConfig) -> None:
        self._db = db_client
        self._env = env_config

    async def documents(self, area: ExportArea, scope: ExportScope) -> AsyncIterator[ExportDocument]:  # type: ignore[override]
        collection_name, by, query_field, subs, drop = _PLANS[area]
        owner = scope.user_id if by == _USER else scope.account_id
        collection = self._db.collection(getattr(self._env, collection_name))
        if query_field is None:
            snapshot = await collection.document(owner).get()
            if snapshot.exists:
                yield await self._document(area, subs, drop, snapshot)
            return
        async for snapshot in collection.where(filter=FieldFilter(query_field, "==", owner)).stream():
            yield await self._document(area, subs, drop, snapshot)

    async def _document(self, area: ExportArea, subs: Tuple[str, ...], drop: Tuple[str, ...],
                        snapshot: Any) -> ExportDocument:
        data = _plain(snapshot.to_dict() or {})
        for name in drop:
            data.pop(name, None)
        for sub in subs:
            data[sub] = {child.id: _plain(child.to_dict() or {})
                         async for child in snapshot.reference.collection(sub).stream()}
        if area is ExportArea.DRIVE_TRANSCRIPTS:
            await self._fold_transcript_parts(snapshot, data)
        return ExportDocument(snapshot.id, data)

    async def _fold_transcript_parts(self, snapshot: Any, data: Dict[str, Any]) -> None:
        """The head names its parts (`parts` > 0) and the token of its own write: the segments of those parts, in index
        order, become `segments`. The head's bookkeeping (`token`, `parts`) is not part of the transcript."""
        token, count = data.pop("token", None), int(data.pop("parts", 0) or 0)
        if not count:
            return
        sub = self._env.drive_transcript_parts_subcollection
        found = [(part.get("index", 0), part.get("segments") or [])
                 async for child in snapshot.reference.collection(sub).stream()
                 for part in [_plain(child.to_dict() or {})] if part.get("token") == token]
        if len(found) != count:
            logger.error(f"💥 Export: transcript {snapshot.id[:24]} names {count} parts, found {len(found)}")
            raise RuntimeError("a transcript's parts are incomplete")
        data["segments"] = [segment for _, segments in sorted(found, key=lambda p: p[0]) for segment in segments]
