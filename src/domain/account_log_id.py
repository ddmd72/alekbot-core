"""The short form of an account id for log lines and operator texts.

Account ids are `account-<uuid>`, so the first eight characters are `account-` for every account: a log line cut that
way cannot tell two accounts apart. The short form is the first eight characters after that prefix (an id without the
prefix is cut as it is).
"""

ACCOUNT_ID_PREFIX = "account-"
_SHORT = 8


def short_account_id(account_id: str) -> str:
    return account_id.removeprefix(ACCOUNT_ID_PREFIX)[:_SHORT]
