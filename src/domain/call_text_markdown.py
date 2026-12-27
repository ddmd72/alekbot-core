"""
The call's text as one Markdown file (VOICE_CALL_LIVE_TEXT_RFC §4.11): pure functions, no localized words.

Layout: `# <title>`, the call's local time span, the summary paragraph if there is one, `---`, then each entry as a
quoted `> <source>` line and the reply under it (` …` after an interrupted one); a Lelik block is preceded by a
`**Lelik**` line. Whitespace inside a text collapses, so a quote stays one line. A line that opens with `> ` is always
the caller's: a reply that itself begins with `>` is written with a backslash before it, which reads the same, so what
the companion said can never pass for the caller's words (a call review quotes those lines alone). An entry's
`above`, `between` and `below` are code's own lines, each a paragraph that begins with `CALL_PAGE_LINE`; a reply that begins so is
written with the same backslash.

A call sent to its project (`call_project_filename`) is named by its start minute and a digest of its entries, in the
form a workspace path takes (lowercase, no spaces), because the same name is the Slack file's, the project folder's
and the review task's dedup key. `call_project_file_day` reads the call's day back from that name: the one stored
trace of the day a call reached its project (the call review reads it); `call_project_file_start` reads the minute too.
"""
import hashlib
import json
import re
from datetime import date, datetime, timedelta
from typing import Optional, Sequence

from .call_text_file import CallTextEntry
from .user_drive import stamped_drive_filename
from .voice_text_view import CALL_PAGE_LINE

CALL_FILE_EXTENSION = ".md"
CALL_FILE_CONTENT_TYPE = "text/markdown; charset=utf-8"
CALL_FILE_FALLBACK_TITLE = "Call"


def call_text_filename(started: datetime, title: str) -> str:
    """`YYYY-MM-DD HH.MM <title>.md`, the time being the call's start in the user's zone."""
    return stamped_drive_filename(started.strftime("%Y-%m-%d %H.%M"), title or CALL_FILE_FALLBACK_TITLE,
                                  CALL_FILE_EXTENSION)


def call_project_filename(started: datetime, entries: Sequence[CallTextEntry]) -> str:
    """`call-YYYY-MM-DD-HHMM-<digest>.md`: the call's start minute in the user's zone and the first 8 hex characters
    of the SHA-256 of its entries. A second press for the same call (its start read again a few seconds later) gives
    the same name, so its review task dedupes; two calls started in one minute keep two names."""
    content = json.dumps([[e.source, e.text, e.interrupted, e.lelik] for e in entries], ensure_ascii=False)
    digest = hashlib.sha256(content.encode("utf-8")).hexdigest()[:8]
    return f"call-{started.strftime('%Y-%m-%d-%H%M')}-{digest}{CALL_FILE_EXTENSION}"


_PROJECT_FILENAME = re.compile(r"call-(\d{4}-\d{2}-\d{2})-(\d{4})-[0-9a-f]{8}" + re.escape(CALL_FILE_EXTENSION))


def call_project_file_day(name: str) -> Optional[date]:
    """The day, in the user's zone, a call sent to its project started, read from its file name as
    `call_project_filename` wrote it; None for any other name or a day that is not a date."""
    found = _PROJECT_FILENAME.fullmatch(name)
    if found is None:
        return None
    try:
        return date.fromisoformat(found.group(1))
    except ValueError:
        return None


def call_project_file_start(name: str) -> Optional[datetime]:
    """The minute such a call started, on the wall clock of the user's zone; None where the name holds none."""
    found = _PROJECT_FILENAME.fullmatch(name)
    if found is None:
        return None
    try:
        return datetime.strptime(" ".join(found.groups()), "%Y-%m-%d %H%M")
    except ValueError:
        return None


def _line(text: str) -> str:
    return " ".join(text.split())


def render_call_text_file(title: str, started: datetime, duration_s: float, summary: str,
                          entries: Sequence[CallTextEntry]) -> str:
    ended = started + timedelta(seconds=duration_s)
    span = f"{started.strftime('%Y-%m-%d %H:%M')}–{ended.strftime('%H:%M')}"
    parts = [f"# {_line(title) or CALL_FILE_FALLBACK_TITLE}", "", span, ""]
    if _line(summary):
        parts += [_line(summary), ""]
    parts += ["---", ""]
    for entry in entries:
        for line in entry.above:
            parts += [line, ""]
        if entry.lelik:
            parts += ["**Lelik**", ""]
        if _line(entry.source):
            parts += [f"> {_line(entry.source)}", ""]
        for line in entry.between:
            parts += [line, ""]
        reply = _line(entry.text)
        if entry.interrupted:
            reply = f"{reply} …" if reply else "…"
        if reply:
            parts += [f"\\{reply}" if reply.startswith((">", CALL_PAGE_LINE)) else reply, ""]
        for line in entry.below:
            parts += [line, ""]
    return "\n".join(parts)
