"""The call file's name and Markdown layout (pure functions)."""
import re
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from src.domain.call_text_file import CallTextEntry
from src.domain.call_text_markdown import (
    CALL_FILE_FALLBACK_TITLE,
    call_project_file_day,
    call_project_file_start,
    call_project_filename,
    call_text_filename,
    render_call_text_file,
)
from src.domain.local_time import local_moment
from tests.support.clock_instants import BERLIN, NEW_YORK, UTC_MIDNIGHT

START = datetime(2025, 8, 10, 14, 5, tzinfo=ZoneInfo("UTC"))


def test_the_name_is_the_call_start_in_the_users_zone():
    assert call_text_filename(START, "Check-in at Albergo Immaginario") == "2025-08-10 14.05 Check-in at Albergo Immaginario.md"
    berlin = local_moment(UTC_MIDNIGHT.utc, BERLIN)
    new_york = local_moment(UTC_MIDNIGHT.utc, NEW_YORK)
    assert call_text_filename(berlin, "Check-in at Albergo Immaginario") == "2026-10-27 01.00 Check-in at Albergo Immaginario.md"
    assert call_text_filename(new_york, "Check-in at Albergo Immaginario") == "2026-10-26 20.00 Check-in at Albergo Immaginario.md"


def test_an_empty_title_falls_back():
    assert call_text_filename(START, "") == f"2025-08-10 14.05 {CALL_FILE_FALLBACK_TITLE}.md"


def test_the_layout_with_a_summary():
    entries = [CallTextEntry("We have a booking under RM-55120.", "Abbiamo una prenotazione con il codice RM-55120."),
               CallTextEntry("Quisiera un café con leche", "A coffee with milk, please", interrupted=True)]
    text = render_call_text_file("Check-in at Albergo Immaginario", START, 600, "Alex Doe checked in at Albergo Immaginario with booking RM-55120.", entries)
    assert text == (
        "# Check-in at Albergo Immaginario\n\n"
        "2025-08-10 14:05–14:15\n\n"
        "Alex Doe checked in at Albergo Immaginario with booking RM-55120.\n\n"
        "---\n\n"
        "> We have a booking under RM-55120.\n\n"
        "Abbiamo una prenotazione con il codice RM-55120.\n\n"
        "> Quisiera un café con leche\n\n"
        "A coffee with milk, please …\n"
    )


def test_no_summary_leaves_no_paragraph():
    text = render_call_text_file("Call", START, 60, "  ", [CallTextEntry("a", "b")])
    assert text == "# Call\n\n2025-08-10 14:05–14:06\n\n---\n\n> a\n\nb\n"


def test_a_lelik_block_is_labelled():
    text = render_call_text_file("Call", START, 60, "", [CallTextEntry("How do I say it?", "Like this", lelik=True)])
    assert text.endswith("---\n\n**Lelik**\n\n> How do I say it?\n\nLike this\n")


def test_an_empty_source_has_no_quote_line():
    text = render_call_text_file("Call", START, 60, "", [CallTextEntry("", "Hello")])
    assert text.endswith("---\n\nHello\n")
    assert ">" not in text


def test_an_interrupted_empty_reply_is_an_ellipsis():
    text = render_call_text_file("Call", START, 60, "", [CallTextEntry("a", "", interrupted=True)])
    assert text.endswith("> a\n\n…\n")


def test_whitespace_collapses_so_a_quote_stays_one_line():
    text = render_call_text_file("A\nB", START, 60, "x\n\ny", [CallTextEntry("one\ntwo\n\nthree", "a\tb")])
    assert "# A B\n" in text and "x y\n" in text
    assert "> one two three\n" in text and "\na b\n" in text


def test_a_reply_that_begins_as_a_quote_does_not_read_as_the_callers_line():
    text = render_call_text_file("Call", START, 60, "", [CallTextEntry("a > b", "> c"), CallTextEntry("", ">d > e")])
    assert text.endswith("---\n\n> a > b\n\n\\> c\n\n\\>d > e\n")


PROJECT_ENTRIES = [CallTextEntry("a", "b"), CallTextEntry("", "a note")]


def test_a_project_file_is_named_by_the_call_start_minute_and_its_entries_as_a_workspace_name():
    name = call_project_filename(START, PROJECT_ENTRIES)
    assert re.fullmatch(r"call-2025-08-10-1405-[0-9a-f]{8}\.md", name)
    assert call_project_filename(local_moment(UTC_MIDNIGHT.utc, BERLIN), PROJECT_ENTRIES).startswith("call-2026-10-27-0100-")
    # A second press reads the start again seconds later: the same call keeps its name.
    assert call_project_filename(START.replace(second=40), PROJECT_ENTRIES) == name


@pytest.mark.parametrize("other", [
    [CallTextEntry("a", "c"), CallTextEntry("", "a note")],                   # another reply
    [CallTextEntry("a", "b", interrupted=True), CallTextEntry("", "a note")],  # cut off
    [CallTextEntry("a", "b", lelik=True), CallTextEntry("", "a note")],       # an aside to Lelik
], ids=["text", "interrupted", "lelik"])
def test_two_calls_started_in_one_minute_keep_two_names(other):
    assert call_project_filename(START, other) != call_project_filename(START, PROJECT_ENTRIES)


def test_a_call_across_midnight_ends_on_the_next_day_clock():
    started = datetime(2026, 11, 16, 23, 50, tzinfo=ZoneInfo("UTC"))
    text = render_call_text_file("Call", started, 1200, "", [CallTextEntry("a", "b")])
    assert "2026-11-16 23:50–00:10" in text


def test_the_call_file_day_reads_back_the_name_the_call_is_kept_under():
    assert call_project_file_day(call_project_filename(datetime(2026, 12, 4, 18, 30), [])) == date(2026, 12, 4)
    assert call_project_file_day("call-2026-12-04-1830-0a1b2c3d.md") == date(2026, 12, 4)
    assert call_project_file_day("call-2026-13-04-1830-0a1b2c3d.md") is None
    assert call_project_file_day("2026-12-04 18.30 Call.md") is None


def test_the_minute_a_call_started_reads_back_from_its_name():
    name = call_project_filename(datetime(2025, 8, 10, 0, 5), [CallTextEntry("a", "b")])
    assert call_project_file_start(name) == datetime(2025, 8, 10, 0, 5)
    for other in ("notes.md", "call-2025-08-10-2460-0a1b2c3d.md", "call-2025-02-30-1200-0a1b2c3d.md"):
        assert call_project_file_start(other) is None
