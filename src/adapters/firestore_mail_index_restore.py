"""
FirestoreMailIndexRestore — MailIndexRestorePort on the live mail facts collection (the index restore,
docs/05_building_blocks/user_cabinet/README.md "Import").

The collection and the document ids are `FirestoreIndexedEmailRepository`'s (`{prefix}domain_email_facts_v1`,
`{user_id}_{email_id}`); the card fields and `card_vector` are `FirestoreEmailCardStore`'s, so a restored document
reads like one the indexer wrote. One transaction per chunk of 500: a `get_all` (field `user_id`) of the chunk's ids,
then a `create` of each one not stored. A transaction's reads guard the documents read, absent ones included, so a mail
the indexer stores meanwhile aborts the attempt and the retry reads it as present. Nothing is ever `set` or `update`d.
"""
from typing import Any, Dict, Mapping, Tuple

from google.cloud.firestore_v1.vector import Vector

from ..config.environment import EnvironmentConfig
from ..ports.mail_index_restore_port import MailIndexRestorePort
from ..utils.logger import logger
from ..utils.firestore_transaction import run_transaction

_CHUNK = 500    # Firestore's write limit per transaction


class FirestoreMailIndexRestore(MailIndexRestorePort):

    def __init__(self, db_client: Any, env_config: EnvironmentConfig) -> None:
        self._db = db_client
        self._col = db_client.collection(env_config.domain_email_facts_collection)

    async def insert_absent(self, user_id: str, documents: Mapping[str, Dict[str, Any]]) -> Tuple[int, int]:
        for doc_id, data in documents.items():
            if not doc_id.startswith(f"{user_id}_") or data.get("user_id") != user_id:
                raise ValueError("a restored mail document of another user")
        created = present = 0
        ids = list(documents)
        for i in range(0, len(ids), _CHUNK):
            made, kept = await self._chunk({doc_id: documents[doc_id] for doc_id in ids[i:i + _CHUNK]})
            created, present = created + made, present + kept
        logger.info(f"📥 [MailIndexRestore] user={user_id[:8]} created={created} present={present}")
        return created, present

    async def _chunk(self, documents: Mapping[str, Dict[str, Any]]) -> Tuple[int, int]:
        refs = {doc_id: self._col.document(doc_id) for doc_id in documents}

        async def _write(transaction: Any) -> Tuple[int, int]:
            stored = {snap.id async for snap in self._db.get_all(list(refs.values()), field_paths=["user_id"],
                                                                 transaction=transaction) if snap.exists}
            absent = [doc_id for doc_id in refs if doc_id not in stored]
            for doc_id in absent:
                transaction.create(refs[doc_id], _encoded(documents[doc_id]))
            return len(absent), len(refs) - len(absent)

        result: Tuple[int, int] = await run_transaction(self._db, _write, what="mail index restore")
        return result


def _encoded(data: Mapping[str, Any]) -> Dict[str, Any]:
    out = dict(data)
    vector = out.get("card_vector")
    if vector is not None:
        out["card_vector"] = Vector([float(x) for x in vector])
    return out
