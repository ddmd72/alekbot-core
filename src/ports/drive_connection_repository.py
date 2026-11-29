"""DriveConnectionRepository — drive connections and the user's drive settings (MULTI_DRIVE_RFC §3, §4.4).

Connections live at `{prefix}drive_connections/{user_id}:{connection_id}` (`DriveConnection.doc_id`), settings at
`{prefix}drive_user_settings/{user_id}`. Tenancy is structural: every read is addressed by the user, and a stored
document whose `user_id` differs from its address is treated as absent (and logged at ERROR by the adapter).
Connections are never deleted: a DISCONNECTED document keeps its tag reserved forever (§4.4).

Writes:
- `create` refuses (False, nothing written) when the document exists: a connection id is never reused.
- `update` changes only the fields given (None keeps a field); it never touches `state` or `disconnected_at`, so a
  settings write cannot lose a concurrent state transition.
- `transition` moves the state atomically under `can_transition` (domain), stamping `disconnected_at` on
  DISCONNECTED; True only when the state changed (the False->True edge the reconnect notice needs).
- `update_settings` writes the four Cabinet settings whole (MULTI_DRIVE_RFC §11.3, D4, D11), never the state.
- `update_connector_access` writes only the connector access (DRIVE_MCP_CONNECTOR_RFC §7.1), never the state or the
  four settings.
- `rename` validates and writes a new mount name in one transaction over the user's connections (§11.8).
"""
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Callable, List, Optional, Sequence

from src.domain.drive_connection import DriveConnection
from src.domain.drive_connection_state import ConnectionState
from src.domain.drive_connector_access import ConnectorAccess
from src.domain.drive_mount_name_check import MountNameCheck
from src.domain.drive_user_settings import DriveUserSettings
from src.domain.provider_account import ProviderAccount


class DriveConnectionRepository(ABC):

    @abstractmethod
    async def create(self, connection: DriveConnection) -> bool:
        """Store a new connection; False when a document with its id exists (nothing written)."""

    @abstractmethod
    async def get(self, user_id: str, connection_id: str) -> Optional[DriveConnection]:
        """One connection of the user, in any state; None when absent."""

    @abstractmethod
    async def list_for_user(self, user_id: str) -> List[DriveConnection]:
        """Every connection of the user, every state included, oldest `created_at` first."""

    @abstractmethod
    async def list_by_state(self, states: Sequence[ConnectionState], *,
                            indexing_enabled: Optional[bool] = None) -> List[DriveConnection]:
        """Connections of every user in one of `states` (the fan-out, the reconnect sweep), optionally only those whose
        `indexing_enabled` equals the value given. Ordered by `(user_id, created_at)`."""

    @abstractmethod
    async def update(self, user_id: str, connection_id: str, *, credential_id: Optional[str] = None,
                     drive_identity: Optional[str] = None, mount_name: Optional[str] = None,
                     indexing_enabled: Optional[bool] = None,
                     transcribe_enabled: Optional[bool] = None,
                     provider_account: Optional[ProviderAccount] = None) -> Optional[DriveConnection]:
        """Set the fields given (None keeps a field) and return the stored connection after the write; None when the
        connection does not exist (nothing written). Never changes `state` or `disconnected_at`."""

    @abstractmethod
    async def transition(self, user_id: str, connection_id: str, to: ConnectionState, now: datetime) -> bool:
        """Atomically move the connection to `to` when `DriveConnection.can_move(to, now)` holds, writing what
        `with_state` makes of it (the deletion window opened or closed); True only when the state changed. False for an
        absent connection, a move to the state already held, or a move out of DISCONNECTED other than the reopen inside
        its deletion window."""

    @abstractmethod
    async def update_purge(self, user_id: str, connection_id: str, *, alerted_at: Optional[datetime] = None,
                           notified: Optional[bool] = None, purged_at: Optional[datetime] = None,
                           close: bool = False, open_at: Optional[datetime] = None) -> Optional[DriveConnection]:
        """One transaction on the deletion window's marks (`decisions/disconnect_purge_24h.md`): the last ops alert,
        the notice flag, `purged_at` (the drive's data is gone), `close` (the window is removed; `purged_at` stays).
        None leaves a mark as stored; never the state. `open_at` first opens a window on a connection that left ACTIVE
        before the windows existed (`DriveConnection.with_window`; the legacy backfill script). A connection with no
        window is otherwise returned unchanged; None when absent."""

    @abstractmethod
    async def update_settings(self, user_id: str, connection_id: str, *, searched_by_default: bool,
                              write_folder_id: Optional[str], scope_folder_ids: Sequence[str],
                              scope_whole_drive: bool) -> Optional[DriveConnection]:
        """Write the four settings whole (one transaction on the one document; never `state` / `disconnected_at`) and
        return the stored connection; None when absent (nothing written)."""

    @abstractmethod
    async def update_connector_access(self, user_id: str, connection_id: str,
                                      access: Optional[ConnectorAccess]) -> Optional[DriveConnection]:
        """Write the connector access (None: nothing) in one transaction on the one document: only
        `connector_access` and `updated_at`, never `state` / `disconnected_at` or the four settings. Returns the stored
        connection; None when absent (nothing written)."""

    @abstractmethod
    async def rename(self, user_id: str, connection_id: str, at: datetime,
                     check: Callable[[Sequence[DriveConnection]], MountNameCheck]) -> Optional[MountNameCheck]:
        """RFC §11.8: one transaction over every connection document of the user (a query read inside the transaction,
        so uniqueness cannot race). `check(every connection)` is the pure validation; when it is ok and the normalised
        name differs from the current one (exact string), `mount_name = check.name` and the history of
        `drive_mounts.renamed_history(connection, check.name, at)` are written. None when the connection is absent or
        DISCONNECTED (nothing written); else the check (an error: nothing written)."""

    @abstractmethod
    async def get_settings(self, user_id: str) -> Optional[DriveUserSettings]:
        """The user's drive settings; None before the first write."""

    @abstractmethod
    async def save_settings(self, settings: DriveUserSettings) -> None:
        """Write the user's drive settings whole."""
