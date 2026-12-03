"""Feature flags of the project channels, read from the environment at the call site (optional knobs are never
registered in `load_settings()`; CLAUDE.md `config.get()` vs `os.getenv()`)."""
import os


def tool_result_selection_enabled() -> bool:
    """`PROJECT_TOOL_RESULT_SELECTION` (off unless set to 1/true/yes/on), read at call time."""
    return os.getenv("PROJECT_TOOL_RESULT_SELECTION", "").strip().lower() in ("1", "true", "yes", "on")


def cache_keepalive_enabled() -> bool:
    """`PROJECT_CACHE_KEEPALIVE` (on unless set to 0/false/no/off), read at call time: the kill switch of the project
    cache keep-alive (decisions/project_cache_keepalive.md). Off, no owner turn schedules a ping, and a ping already
    queued sends nothing and schedules no next one."""
    return os.getenv("PROJECT_CACHE_KEEPALIVE", "").strip().lower() not in ("0", "false", "no", "off")
