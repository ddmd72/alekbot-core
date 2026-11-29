from abc import ABC, abstractmethod
from typing import List, Optional, Tuple

from ..domain.billing import DEFAULT_DAILY_COST_LIMIT, BillingAccount, UsageIncrement
from ..domain.field_update import FieldUpdates


class AccountRepository(ABC):
    """Billing accounts by account_id.

    - Tenancy: the account id is the scope; no user filter.
    - Legacy: get_account and list_all_accounts build BillingAccount: a missing field takes the model default; unknown
      fields are dropped. An unknown `tier`: no writer produces one; behaviour pending the data audit.
    - Errors: backend errors propagate.
    """

    @abstractmethod
    async def get_account(self, account_id: str) -> Optional[BillingAccount]:
        """The account, or None when absent."""
        pass

    @abstractmethod
    async def create_account(self, account: BillingAccount) -> BillingAccount:
        """Store the account as given, replacing any document with the same id. Returns it."""
        pass

    @abstractmethod
    async def update_account(self, account: BillingAccount) -> BillingAccount:
        """Store the account's fields as given, except usage and iam_policy, which are kept as stored: a usage
        increment or a member (set_member_role) that landed since the caller's get_account is kept. Members change only
        through set_member_role. Errors: an absent account raises (NotFound)."""
        pass

    @abstractmethod
    async def compare_and_set_fields(self, account_id: str, updates: FieldUpdates) -> bool:
        """In one transaction: every dotted path's stored value (None when the field is absent or null) must equal its
        expected value; then each path is written with its new value, or removed for `UNSET` (domain/field_update.py).
        Only the named paths are written (usage and iam_policy are never named). False, and nothing written, when the
        account is missing or any stored value differs."""
        pass

    @abstractmethod
    async def set_member_role(self, account_id: str, user_id: str, role: str) -> None:
        """Store `role` as user_id's entry of the account's iam_policy; every other entry and field is kept as stored.

        Atomicity: one entry is written, never the whole map, so concurrent calls for different members of one account
        all land (two team invites accepted at once). Idempotency: a repeat with the same role changes nothing.
        Errors: an absent account raises (NotFound), nothing written.
        """
        pass

    @abstractmethod
    async def increment_account_usage(
        self, account_id: str, tokens: int, cost: float, *, inherited_daily_cost_limit: float = DEFAULT_DAILY_COST_LIMIT
    ) -> UsageIncrement:
        """Add tokens, cost and one request to the account's total, daily and monthly counters.

        Atomicity: no concurrent increment is lost. When the UTC day or month has turned since the stored reset stamp,
        the window rotates exactly once under concurrent callers (prev_daily_* snapshot of the ended day, its date in
        prev_daily_date; prev_monthly_* snapshot of the ended month, its month in
        prev_monthly_month) and this increment is applied to the new window.
        Returns the day's spend before and after this increment, so concurrent callers get disjoint, ordered slices
        and a caller can detect a budget limit crossing without re-reading the account.
        The returned `daily_cost_limit` is the account's own threshold (`BillingAccount.daily_cost_limit`, read in the
        same read as the counters) when it stores one the registry honours (at least one cent), else
        `inherited_daily_cost_limit`: what the account inherits (the resolved SYSTEM level, else the built-in $5;
        CONFIG_OVERRIDE_HIERARCHY_RFC §5 S5).
        Legacy: an account without `usage` starts its windows on this call. A non-datetime reset stamp: no writer
        produces one; behaviour pending the data audit.
        Errors: ValueError, nothing written, for an absent account.
        """
        pass

    @abstractmethod
    async def check_quota(self, account_id: str) -> Tuple[bool, str]:
        """Return (has_quota, reason) based on account usage vs limits.

        Dead by decision (no caller in src/; the hard cap was dropped 2026-07-26).
        """
        pass

    @abstractmethod
    async def list_all_accounts(self) -> List[BillingAccount]:
        """Accounts whose stored is_active is true. Order: none promised. No limit. A document without is_active:
        no writer produces one; behaviour pending the data audit."""
        pass
