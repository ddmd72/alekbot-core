"""
Repository port (interface) for whitelist data.

Part of Hexagonal Architecture - defines contract for whitelist storage.
"""
from abc import ABC, abstractmethod
from typing import Iterable
from ..domain.whitelist import WhitelistEntry


class WhitelistRepository(ABC):
    """
    Port for the access whitelist: the emails and domains that may use the product.

    The chat gate (IAMService.authorize), the Cabinet sign-in gate (AuthenticationService) and team invites
    (InviteCodeService.consume_team_invite) decide access with WhitelistEntry.is_allowed on get_whitelist.

    Holds for every method:
    - Tenancy: one global whitelist; no account or user scope.
    - Case: entries are lowercase and stripped; callers compare a lowercased email (WhitelistEntry.is_allowed).
    - Errors: backend errors propagate; every caller treats a raise as a refusal, never as access.
    """

    @abstractmethod
    async def get_whitelist(self) -> WhitelistEntry:
        """Return the whitelist as stored now; no cache, so a removal refuses on the next call.

        Missing config: an empty whitelist (no one allowed), never an error.
        Legacy: a missing allowed_emails or allowed_domains reads as empty; a null one raises (observed).
        Case: entries are returned lowercased and stripped (an entry that is blank after stripping is dropped), so one
            written in mixed case outside this port (scripts/admin/init_whitelist.py:22) still matches.
        """
        pass

    @abstractmethod
    async def apply_changes(self, expected: WhitelistEntry, *, add_emails: Iterable[str] = (),
                            remove_emails: Iterable[str] = (), add_domains: Iterable[str] = (),
                            remove_domains: Iterable[str] = ()) -> bool:
        """In one transaction: the stored lists (read as `get_whitelist` reads them) must equal `expected`; then the
        additions are added and the removals removed (each entry lowercased and stripped; an addition already present
        and a removal absent change nothing). The stored lists are written back lowercased. False, and nothing written,
        when the stored whitelist differs from `expected`. A first write creates the config."""
        pass
