"""project_archive: headings, author kinds, part split at the byte limit (multibyte-safe, oversized turn), names, paths."""
from datetime import datetime, timedelta, timezone

import pytest

from src.domain.project_archive import (
    AUTHOR_ASSISTANT, AUTHOR_MEMBER, AUTHOR_OWNER, MAX_PART_BYTES, ArchiveTurn, archive_base, archive_paths,
    parse_archive, render_archive,
)
from src.domain.workspace import MAX_TEXT_FILE_BYTES

T = datetime(2026, 11, 2, 9, 5, tzinfo=timezone.utc)


def _t(seq, kind, name, text, at=T):
    return ArchiveTurn(seq=seq, at=at, author_kind=kind, author_name=name, text=text)


def test_the_part_limit_is_the_workspace_text_cap():
    assert MAX_PART_BYTES == MAX_TEXT_FILE_BYTES


def test_one_part_has_a_heading_per_turn_with_seq_utc_time_and_author():
    other_zone = T.astimezone(timezone(timedelta(hours=2)))
    parts = render_archive([
        _t(1, AUTHOR_OWNER, "Owner", "Topic alpha"),
        _t(2, AUTHOR_MEMBER, "Member", "the venue changed", at=other_zone),
        _t(3, AUTHOR_ASSISTANT, "Alek", "noted\n\n"),
        _t(4, AUTHOR_MEMBER, "", "naive time", at=datetime(2026, 11, 2, 10, 0)),
    ], generation=3)
    assert [n for n, _ in parts] == ["3.md"]
    text = parts[0][1]
    assert "## Turn 1 · 2026-11-02 09:05 UTC · owner\n\nTopic alpha\n\n" in text
    assert "## Turn 2 · 2026-11-02 09:05 UTC · Member\n\nthe venue changed\n\n" in text
    assert "## Turn 3 · 2026-11-02 09:05 UTC · Alek\n\nnoted\n\n" in text
    assert "## Turn 4 · 2026-11-02 10:00 UTC · member\n" in text


def test_no_turns_no_parts():
    assert render_archive([], 1) == []


def test_turns_split_into_numbered_parts_at_the_limit():
    turns = [_t(i, AUTHOR_OWNER, "Owner", "a" * 100) for i in range(1, 5)]
    one = len(render_archive(turns[:1], 1)[0][1].encode())
    parts = render_archive(turns, 7, max_part_bytes=one * 2 + 1)
    assert [n for n, _ in parts] == ["7/part-001.md", "7/part-002.md"]
    assert all(len(t.encode()) <= one * 2 + 1 for _, t in parts)
    assert parts[0][1].count("## Turn") == 2 and "## Turn 3" in parts[1][1]


def test_an_oversized_turn_continues_across_parts_and_loses_no_text():
    body = "Topic alpha " * 200
    parts = render_archive([_t(5, AUTHOR_ASSISTANT, "Alek", body)], 2, max_part_bytes=500)
    assert len(parts) > 1 and all(len(t.encode()) <= 500 for _, t in parts)
    assert "(continued)" not in parts[0][1] and all("(continued)" in t for _, t in parts[1:])
    joined = "".join(t.split("\n\n", 1)[1] for _, t in parts)
    assert joined.strip() == body.strip()


def test_a_cut_never_lands_inside_a_multibyte_character():
    body = "é" * 400                                  # two bytes each
    parts = render_archive([_t(1, AUTHOR_OWNER, "Owner", body)], 1, max_part_bytes=301)
    for _, t in parts:
        assert len(t.encode()) <= 301
        t.encode().decode("utf-8")
    assert "".join(t.split("\n\n", 1)[1] for _, t in parts).strip() == body


def test_a_limit_too_small_for_a_heading_is_refused():
    with pytest.raises(ValueError):
        render_archive([_t(1, AUTHOR_OWNER, "Owner", "text")], 1, max_part_bytes=10)


def test_paths_use_the_archive_folder_and_the_part_count():
    assert archive_base("demo-project", "2026-11") == "projects/demo-project/archive/2026-11/"
    assert archive_paths("demo-project", "2026-11", 4, 1) == ["projects/demo-project/archive/2026-11/4.md"]
    assert archive_paths("demo-project", "2026-11", 4, 2) == [
        "projects/demo-project/archive/2026-11/4/part-001.md", "projects/demo-project/archive/2026-11/4/part-002.md",
    ]


@pytest.mark.parametrize("limit", [MAX_PART_BYTES, 300])
def test_the_turns_read_back_as_they_were_rendered_a_long_one_over_its_parts_too(limit):
    turns = [_t(4, AUTHOR_OWNER, "owner", "Topic alpha.\n\n## A heading of the owner's own"),
             _t(4, AUTHOR_ASSISTANT, "assistant", "Topic beta " * 60 + "end"),
             _t(5, AUTHOR_MEMBER, "Toy member", "", T + timedelta(minutes=3))]
    parts = render_archive(turns, 2, max_part_bytes=limit)
    assert (len(parts) > 1) is (limit == 300)
    assert parse_archive([text for _, text in parts]) == turns
    assert parse_archive([]) == []
