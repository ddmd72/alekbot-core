"""Feature flags of the project channels, read from the environment at the call site (optional knobs are never
registered in `load_settings()`; CLAUDE.md `config.get()` vs `os.getenv()`)."""
import os


def cache_keepalive_enabled() -> bool:
    """`PROJECT_CACHE_KEEPALIVE` (on unless set to 0/false/no/off), read at call time: the kill switch of the project
    cache keep-alive (decisions/project_cache_keepalive.md). Off, no owner turn schedules a ping, and a ping already
    queued sends nothing and schedules no next one."""
    return os.getenv("PROJECT_CACHE_KEEPALIVE", "").strip().lower() not in ("0", "false", "no", "off")


def playbook_pilot_enabled() -> bool:
    """`PROJECT_PLAYBOOK_PILOT` (off unless set to 1/true/yes/on): the playbook engine of the project pilot (alek-ops
    design `project_pm_concept.md`, "Pilot"). Read once, by composition (`playbook_pilot_setup.install_playbook_pilot`);
    off, every pilot object is None and every path runs as without the pilot."""
    return os.getenv("PROJECT_PLAYBOOK_PILOT", "").strip().lower() in ("1", "true", "yes", "on")
