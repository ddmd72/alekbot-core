"""Feature flags of the project channels, read from the environment at the call site (optional knobs are never
registered in `load_settings()`; CLAUDE.md `config.get()` vs `os.getenv()`)."""
import os


def tool_result_selection_enabled() -> bool:
    """`PROJECT_TOOL_RESULT_SELECTION` (off unless set to 1/true/yes/on), read at call time."""
    return os.getenv("PROJECT_TOOL_RESULT_SELECTION", "").strip().lower() in ("1", "true", "yes", "on")
