"""
The call's text as one Markdown file (VOICE_CALL_LIVE_TEXT_RFC §4.11): pure functions, no localized words.

Layout: `# <title>`, the call's local time span, the summary paragraph if there is one, `---`, then each entry as a
quoted `> <source>` line and the reply under it (` …` after an interrupted one); a Lelik block is preceded by a
`**Lelik**` line; one of Lelik's private notes is one line starting with `NOTE_LABEL`. Whitespace inside a text
collapses, so a quote stays one line.

A call sent to its project (`call_project_filename`) is named by its start minute and a digest of its entries, in the
form a workspace path takes (lowercase, no spaces), because the same name is the Slack file's, the project folder's
and the review task's dedup key.
"""
import hashlib
import json
from datetime import datetime, timedelta
from typing import Sequence

from .call_text_file import CallTextEntry
from .user_drive import stamped_drive_filename

CALL_FILE_EXTENSION = ".md"
CALL_FILE_CONTENT_TYPE = "text/markdown; charset=utf-8"
CALL_FILE_FALLBACK_TITLE = "Call"
NOTE_LABEL = "*Lelik's note:*"


def call_text_filename(started: datetime, title: str) -> str:
    """`YYYY-MM-DD HH.MM <title>.md`, the time being the call's start in the user's zone."""
    return stamped_drive_filename(started.strftime("%Y-%m-%d %H.%M"), title or CALL_FILE_FALLBACK_TITLE,
                                  CALL_FILE_EXTENSION)


def call_project_filename(started: datetime, entries: Sequence[CallTextEntry]) -> str:
    """`call-YYYY-MM-DD-HHMM-<digest>.md`: the call's start minute in the user's zone and the first 8 hex characters
    of the SHA-256 of its entries. A second press for the same call (its start read again a few seconds later) gives
    the same name, so its review task dedupes; two calls started in one minute keep two names."""
    content = json.dumps([[e.source, e.text, e.interrupted, e.lelik, e.note] for e in entries], ensure_ascii=False)
    digest = hashlib.sha256(content.encode("utf-8")).hexdigest()[:8]
    return f"call-{started.strftime('%Y-%m-%d-%H%M')}-{digest}{CALL_FILE_EXTENSION}"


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
        if entry.note:
            if _line(entry.text):
                parts += [f"{NOTE_LABEL} {_line(entry.text)}", ""]
            continue
        if entry.lelik:
            parts += ["**Lelik**", ""]
        if _line(entry.source):
            parts += [f"> {_line(entry.source)}", ""]
        reply = _line(entry.text)
        if entry.interrupted:
            reply = f"{reply} …" if reply else "…"
        if reply:
            parts += [reply, ""]
    return "\n".join(parts)
