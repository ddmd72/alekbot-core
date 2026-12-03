"""The keep-alive ping's payload, deadline, dedup key and cache-miss rule (decisions/project_cache_keepalive.md)."""
from datetime import datetime, timedelta, timezone

import pytest

from src.domain.project_keepalive import CHAIN_SPAN, KEEPALIVE_TASK, KeepalivePing, is_cache_miss

TURN_AT = datetime(2026, 11, 2, 10, 0, tzinfo=timezone.utc)


def _first(**kw) -> KeepalivePing:
    args = dict(user_id="usr-1", slug="garden-shed", generation=2, seq=7, provider="claude", model="claude-opus-5-5",
                interval_s=3300, turn_at=TURN_AT)
    args.update(kw)
    return KeepalivePing.first(**args)


def test_the_first_ping_ends_its_chain_two_hours_after_the_owner_turn():
    ping = _first()
    assert CHAIN_SPAN == timedelta(hours=2)
    assert ping.ping == 1 and ping.deadline == int((TURN_AT + timedelta(hours=2)).timestamp())
    assert _first(turn_at=TURN_AT.replace(tzinfo=None)).deadline == ping.deadline   # a naive instant is UTC


def test_a_next_ping_is_due_only_while_it_still_falls_before_the_deadline():
    ping = _first()
    last_slot = TURN_AT + timedelta(hours=2) - timedelta(seconds=3300)
    assert ping.due_before_deadline(last_slot)
    assert not ping.due_before_deadline(last_slot + timedelta(seconds=1))
    assert not ping.past_deadline(TURN_AT + timedelta(hours=2))
    assert ping.past_deadline(TURN_AT + timedelta(hours=2, seconds=1))


def test_the_next_ping_differs_only_in_its_index():
    ping = _first()
    after = ping.next()
    assert after.ping == 2 and after.model_dump(exclude={"ping"}) == ping.model_dump(exclude={"ping"})


def test_the_dedup_key_names_the_project_the_generation_the_owner_turn_and_the_ping():
    ping = _first()
    assert ping.dedup_key() == f"{KEEPALIVE_TASK}:usr-1:garden-shed:2:7:1"
    assert ping.dedup_key() == _first().dedup_key()                  # deterministic
    assert ping.next().dedup_key() == f"{KEEPALIVE_TASK}:usr-1:garden-shed:2:7:2"
    assert _first(seq=8).dedup_key() != ping.dedup_key()
    assert _first(generation=3).dedup_key() != ping.dedup_key()


def test_the_payload_round_trips_through_the_worker_body_with_its_task_type():
    ping = _first()
    body = {"task_type": KEEPALIVE_TASK, **ping.to_payload()}
    assert KeepalivePing.from_payload(body) == ping
    assert "task_type" not in ping.to_payload()


@pytest.mark.parametrize("change", [
    {"slug": "Garden Shed"}, {"seq": 0}, {"interval_s": 0}, {"ping": 0}, {"user_id": ""}, {"extra": 1},
])
def test_a_malformed_body_is_refused(change):
    body = {**_first().to_payload(), **change}
    assert KeepalivePing.from_payload(body) is None


def test_a_body_missing_a_field_is_refused():
    body = _first().to_payload()
    del body["deadline"]
    assert KeepalivePing.from_payload(body) is None


@pytest.mark.parametrize("read, written, uncached, missed", [
    (40_000, 30, 5, False),        # a hit: the history read, the anchor block written
    (0, 40_000, 5, True),          # the prefix was gone: written whole
    (20_000, 20_000, 5, True),     # half of it matched
    (0, 0, 40_000, True),          # no cache at all
])
def test_a_ping_that_read_no_more_than_it_wrote_or_sent_uncached_missed(read, written, uncached, missed):
    assert is_cache_miss(read, written, uncached) is missed
