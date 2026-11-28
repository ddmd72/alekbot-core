"""The CORS headers of the main service's web UI (the OAuth routes and the Cabinet).

The local frontend's origin (`http://localhost:3000`) is allowed only off Cloud Run (`K_SERVICE` unset), as
`AuthConfig.validate` refuses a localhost callback there: a deployed revision answers it as any other origin.
"""
import os
from typing import Any, FrozenSet

from quart import request

DEPLOYED_ORIGINS: FrozenSet[str] = frozenset({"https://app.alekbot.app", "https://dev.alekbot.app"})
LOCAL_ORIGIN = "http://localhost:3000"


def allowed_origins() -> FrozenSet[str]:
    """The origins that get credentialed CORS headers: the deployed ones, plus the local frontend when not on Cloud
    Run."""
    return DEPLOYED_ORIGINS if os.getenv("K_SERVICE") else DEPLOYED_ORIGINS | {LOCAL_ORIGIN}


def install_cors_headers(app: Any) -> None:
    """Add the CORS headers to every response of `app`; the allowed origins are read once, here."""
    origins = allowed_origins()

    @app.after_request
    async def add_cors_headers(response: Any) -> Any:
        """Add CORS headers for OAuth + Cabinet."""
        origin = request.headers.get("Origin", "")
        if origin in origins:
            response.headers["Access-Control-Allow-Origin"] = origin
            response.headers["Access-Control-Allow-Credentials"] = "true"
        response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
        return response
