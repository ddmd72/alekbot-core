"""Feature flags of the project channels, read from the environment at the call site (optional knobs are never
registered in `load_settings()`; CLAUDE.md `config.get()` vs `os.getenv()`)."""
import os


def cache_keepalive_enabled() -> bool:
    """`PROJECT_CACHE_KEEPALIVE` (on unless set to 0/false/no/off), read at call time: the kill switch of the project
    cache keep-alive (decisions/project_cache_keepalive.md). Off, no owner turn schedules a ping, and a ping already
    queued sends nothing and schedules no next one."""
    return os.getenv("PROJECT_CACHE_KEEPALIVE", "").strip().lower() not in ("0", "false", "no", "off")


def fold_type_writes_enabled() -> bool:
    """`PROJECT_FOLD_TYPE_WRITES` (on unless set to 0/false/no/off), read at each fold: off, what a fold asks to be written to
    the records of the project's type is not written, and nothing else changes (decisions/fold_writes_type_records.md)."""
    return os.getenv("PROJECT_FOLD_TYPE_WRITES", "").strip().lower() not in ("0", "false", "no", "off")


def _talk_read() -> str:
    """`COACHING_TALK_READ`; unset on Cloud Run (`K_SERVICE` set) it is `lessons`, elsewhere the default, `assessments`."""
    return os.getenv("COACHING_TALK_READ", "").strip().lower() or ("lessons" if os.getenv("K_SERVICE") else "assessments")


def talk_read_enabled() -> bool:
    """`COACHING_TALK_READ` (`assessments`: the finished assessment meetings of a course; `lessons`: its ordinary lessons
    too, `lessons_read_enabled`; `off`, or 0/false/no; unset: `_talk_read`), read at each fold and at each reading: off, a folded talk is not
    kept to be read once more, and one kept already is deleted unread (`services/coaching/talk_read_task.py`)."""
    return _talk_read() not in ("0", "false", "no", "off")


def lessons_read_enabled() -> bool:
    """Whether `COACHING_TALK_READ` is `lessons`. Read by composition when it builds a coaching type, since the same word decides what
    the type's summary, its cards and its fold say (`coaching_setup.py`); a new value on Cloud Run is a new process anyway."""
    return _talk_read() == "lessons"


def playbook_pilot_enabled() -> bool:
    """`PROJECT_PLAYBOOK_PILOT` (off unless set to 1/true/yes/on): the playbook engine of the project pilot (alek-ops
    design `project_pm_concept.md`, "Pilot"). Read once, by composition (`playbook_pilot_setup.install_playbook_pilot`);
    off, every pilot object is None and every path runs as without the pilot."""
    return os.getenv("PROJECT_PLAYBOOK_PILOT", "").strip().lower() in ("1", "true", "yes", "on")


def playbook_ranking_enabled() -> bool:
    """`PROJECT_PLAYBOOK_RANKING` (off unless set to 1/true/yes/on): under the playbook pilot, the owner's turn is ranked
    by the chain ranking service (one decisions-API call over the cut chains) instead of the selector. Read once, by
    composition (`playbook_pilot_setup.install_playbook_pilot`); off, the selector path runs unchanged."""
    return os.getenv("PROJECT_PLAYBOOK_RANKING", "").strip().lower() in ("1", "true", "yes", "on")
