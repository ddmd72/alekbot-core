"""The system owner's user id: the one reader of `DOCS_OWNER_USER_ID` (Secret Manager in production), shared by the web
owner gate (`web/cabinet_owner.py`) and the composition of `ConfigAdminService`, so the gate and the service never
disagree. An optional knob read with `os.getenv`, not a `load_settings()` key."""
import os
from typing import Optional

OWNER_ENV_KEY = "DOCS_OWNER_USER_ID"


def owner_user_id() -> Optional[str]:
    """The system owner's user id, None when not configured (the owner-only features are then off)."""
    return os.getenv(OWNER_ENV_KEY) or None
