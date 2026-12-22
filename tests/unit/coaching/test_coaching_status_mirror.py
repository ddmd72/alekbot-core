"""The status mirror (COACHING_PLATFORM_RFC §5.4.5, R4; P13): the programme's status, computed from its spans on the
client day, written through the host's Passport writer; after a span write the spans are read first. The mirror never
raises: a failing writer or read is logged and the next run writes it. (The writer itself, which writes nothing when the
Passport already says the status: `tests/unit/services/test_project_passport_status_writer.py`.)"""
from datetime import timedelta

import pytest

from src.services.coaching.status_mirror import StatusMirror
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import SLUG, USER
from tests.unit.coaching.day_world import DAY, DayWorld


@pytest.fixture
def world(kit_db):
    return DayWorld(kit_db)


async def test_after_a_span_write_the_spans_are_read_and_the_status_of_the_day_is_written(world):
    await world.programme()
    await world.pause(DAY - timedelta(days=1), resumes_on=DAY + timedelta(days=2))
    await world.mirror.after_spans(USER, SLUG, toy.PACKAGE, DAY)
    await world.mirror.after_spans(USER, SLUG, toy.PACKAGE, DAY + timedelta(days=2))
    assert world.passport.calls == [(USER, SLUG, "paused"), (USER, SLUG, "active")]


async def test_a_failing_writer_or_spans_read_never_raises(world, monkeypatch):
    async def broken_writer(user_id, slug, status):
        raise RuntimeError("toy passport down")

    await StatusMirror(broken_writer).mirror(USER, SLUG, (), DAY)

    async def broken_read(*args, **kwargs):
        raise RuntimeError("toy store down")

    monkeypatch.setattr(world.store, "read_projection", broken_read)
    await world.mirror.after_spans(USER, SLUG, toy.PACKAGE, DAY)
    assert world.passport.calls == []


async def test_without_a_store_after_spans_does_nothing():
    calls = []

    async def writer(user_id, slug, status):
        calls.append(status)

    await StatusMirror(writer).after_spans(USER, SLUG, toy.PACKAGE, DAY)
    assert calls == []
