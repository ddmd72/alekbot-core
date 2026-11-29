"""Open the 24-hour deletion window on what was disconnected or lost before the windows existed
(`docs/04_solution_strategy/decisions/disconnect_purge_24h.md`).

    python scripts/gdpr/open_legacy_purge_windows.py            # dry run (the default): what would get a window
    python scripts/gdpr/open_legacy_purge_windows.py --apply    # open them; the hourly sweep then alerts and purges

Candidates, each without a window today:
- a Gmail indexing state whose user has no Gmail credential, or one flagged `needs_reconnect`;
- a DISCONNECTED or NEEDS_RECONNECT drive connection not purged yet;
- transcripts an old disconnect marked retained (counted per user; the end of that user's disconnected drive's window
  deletes the ones no record carries).
Prints counts and ids only, to stdout: never a name, an address or any content. Every client is the named database
(`scripts/_firestore.py`). `--apply` writes only through the stores' own window methods, each set once.
"""
import argparse
import asyncio
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from google.cloud.firestore import FieldFilter  # noqa: E402

from src.adapters.firestore_drive_connection_repo import FirestoreDriveConnectionRepository  # noqa: E402
from src.adapters.firestore_drive_index_repo import FirestoreDriveIndexRepository  # noqa: E402
from src.adapters.firestore_indexed_email_repo import FirestoreIndexedEmailRepository  # noqa: E402
from src.domain.data_purge_window import PurgeCause  # noqa: E402
from src.domain.drive_connection_state import ConnectionState  # noqa: E402
from src.domain.email import GMAIL_INDEX_PROVIDER  # noqa: E402

GMAIL_KIND = "gmail"
RETAINED_SCAN = 1000


@dataclass(frozen=True)
class GmailCandidate:
    user_id: str
    cause: PurgeCause
    account: str        # the provider account subject a reconnect is compared with ("" when no credential is left)


@dataclass
class Survey:
    gmail: List[GmailCandidate] = field(default_factory=list)
    drives: List[Tuple[str, str, ConnectionState]] = field(default_factory=list)   # (user, connection, state)
    retained: Dict[str, int] = field(default_factory=dict)                         # user -> retained heads


def stores(db: Any, env: Any) -> Tuple[FirestoreIndexedEmailRepository, FirestoreDriveConnectionRepository,
                                       FirestoreDriveIndexRepository]:
    return (FirestoreIndexedEmailRepository(db, env),
            FirestoreDriveConnectionRepository(db, env.drive_connections_collection, env.drive_user_settings_collection),
            FirestoreDriveIndexRepository(db, env))


async def _gmail_credentials(db: Any, env: Any, user_id: str) -> List[Dict[str, Any]]:
    """The user's Gmail credential records, plaintext fields only (no cipher: `needs_reconnect` and the account
    subject are plaintext, FirestoreCredentialStore)."""
    query = (db.collection(env.credentials_collection).where(filter=FieldFilter("user_id", "==", user_id))
             .where(filter=FieldFilter("kind", "==", GMAIL_KIND)))
    return [snap.to_dict() or {} for snap in await query.get()]


async def _gmail_candidate(db: Any, env: Any, email: FirestoreIndexedEmailRepository,
                           user_id: str) -> Optional[GmailCandidate]:
    """The user's Gmail state, read live, when it qualifies: no window yet, and no Gmail credential or a flagged one."""
    state = await email.get_indexing_state(user_id, GMAIL_INDEX_PROVIDER)
    if state is None or state.purge is not None:
        return None
    creds = await _gmail_credentials(db, env, user_id)
    flagged = [c for c in creds if c.get("needs_reconnect")]
    if creds and not flagged:
        return None
    if not creds:
        cause = PurgeCause.DISCONNECTED if state.disconnected_by_user_at is not None else PurgeCause.ACCESS_LOST
        return GmailCandidate(user_id, cause, "")   # no account known: any Gmail reconnect closes this window
    return GmailCandidate(user_id, PurgeCause.ACCESS_LOST, str((flagged[0].get("account") or {}).get("subject") or ""))


async def survey(db: Any, env: Any) -> Survey:
    email, connections, index = stores(db, env)
    found = Survey()
    for user_id in await email.list_indexing_user_ids(GMAIL_INDEX_PROVIDER):
        candidate = await _gmail_candidate(db, env, email, user_id)
        if candidate is not None:
            found.gmail.append(candidate)
    every = await connections.list_by_state(list(ConnectionState))
    for conn in every:
        if conn.state is not ConnectionState.ACTIVE and conn.purge is None and conn.purged_at is None:
            found.drives.append((conn.user_id, conn.connection_id, conn.state))
    for user_id in sorted({c.user_id for c in every}):
        count = len(await index.retained_transcripts(user_id, RETAINED_SCAN))
        if count:
            found.retained[user_id] = count
    return found


async def apply(db: Any, env: Any, found: Survey, now: datetime) -> Dict[str, int]:
    """Open each candidate's window, re-checking its live state right before (a reconnect since the survey drops it;
    a drive's check is the store's own transaction, `with_window`). Set once: a window opened meanwhile is kept."""
    email, connections, _ = stores(db, env)
    opened = {"gmail": 0, "drives": 0}
    for surveyed in found.gmail:
        candidate = await _gmail_candidate(db, env, email, surveyed.user_id)
        if candidate is None:
            continue
        await email.open_purge_window(candidate.user_id, GMAIL_INDEX_PROVIDER, candidate.cause, now, mailbox="",
                                      account=candidate.account)
        opened["gmail"] += 1
    for user_id, connection_id, _state in found.drives:
        stored = await connections.update_purge(user_id, connection_id, open_at=now)
        if stored is not None and stored.purge is not None:
            opened["drives"] += 1
    return opened


def render(found: Survey, opened: Optional[Dict[str, int]] = None) -> str:
    lines = [f"gmail {c.user_id} cause={c.cause.value}" for c in found.gmail]
    lines += [f"drive {user} {conn} state={state.value}" for user, conn, state in found.drives]
    windowed = {user for user, _, state in found.drives if state is ConnectionState.DISCONNECTED}
    lines += [f"retained {user} heads={n}{'' if user in windowed else ' (no disconnected drive to window)'}"
              for user, n in sorted(found.retained.items())]
    lines.append(f"total gmail={len(found.gmail)} drives={len(found.drives)} "
                 f"retained_users={len(found.retained)} retained_heads={sum(found.retained.values())}")
    lines.append("dry run: nothing written" if opened is None
                 else f"opened gmail={opened['gmail']} drives={opened['drives']}")
    return "\n".join(lines)


async def run(db: Any, env: Any, *, write: bool, now: datetime) -> str:
    found = await survey(db, env)
    return render(found, await apply(db, env, found, now) if write else None)


def main(argv: Optional[List[str]] = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="list what would get a window (the default)")
    mode.add_argument("--apply", action="store_true", help="open the windows")
    args = parser.parse_args(argv)
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from _firestore import async_client  # noqa: E402  (the named database, never `(default)`)
    from src.config.environment import EnvironmentConfig  # noqa: E402
    out = asyncio.run(run(async_client(), EnvironmentConfig(), write=args.apply, now=datetime.now(timezone.utc)))
    sys.stdout.write(out + "\n")


if __name__ == "__main__":
    main()
