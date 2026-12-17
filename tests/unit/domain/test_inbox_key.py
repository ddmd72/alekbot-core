"""An inbox key's shape, its label, its source name and the once-a-day stamp (`domain/inbox_key.py`)."""
from datetime import datetime, timedelta, timezone

import pytest

from src.domain.external_worker_key import has_key_shape
from src.domain.inbox_key import key_connection_of
from src.domain.inbox_key import (
    INBOX_KEY_LENGTH,
    INBOX_KEY_PREFIX,
    LABEL_MAX_CHARS,
    has_inbox_key_shape,
    key_source_name,
    label_of,
    used_on,
)

GOOD = INBOX_KEY_PREFIX + "A" * 21 + "-_" + "z9" * 10
UTC = timezone.utc


@pytest.mark.parametrize("value, ok", [
    (GOOD, True),
    (GOOD[:-1], False),                                       # too short
    (GOOD + "x", False),                                      # too long
    ("alekwk_" + GOOD[len(INBOX_KEY_PREFIX):], False),        # a worker key's prefix
    ("ALEKIK_" + GOOD[len(INBOX_KEY_PREFIX):], False),
    (GOOD[:-1] + "=", False),                                 # padding is not in the alphabet
    (GOOD[:-1] + "+", False),                                 # standard base64 is not URL-safe
    ("", False),
])
def test_the_shape_is_the_prefix_the_length_and_the_url_safe_alphabet(value, ok):
    assert len(GOOD) == INBOX_KEY_LENGTH == 50
    assert has_inbox_key_shape(value) is ok


def test_an_inbox_key_is_never_a_worker_key_and_back():
    assert not has_key_shape(GOOD)
    assert not has_inbox_key_shape("alekwk_" + GOOD[len(INBOX_KEY_PREFIX):])


@pytest.mark.parametrize("raw, label", [
    ("bank-sync", "bank-sync"),
    ("  sms   forward\t", "sms forward"),
    ("x" * LABEL_MAX_CHARS, "x" * LABEL_MAX_CHARS),
    ("x" * (LABEL_MAX_CHARS + 1), None),
    ("   ", None),
    ("", None),
    (None, None),
    (42, None),
    ("bank\x00sync", None),
    ("bank\x7fsync", None),
])
def test_a_label_is_collapsed_bounded_and_printable(raw, label):
    assert label_of(raw) == label


def test_the_source_name_is_fixed_text_and_the_connection():
    assert key_source_name("c0ffee12") == "inbox key c0ffee12"


def test_the_last_use_is_stamped_once_a_utc_day():
    now = datetime(2026, 12, 15, 10, 0, tzinfo=UTC)
    assert used_on(None, now) is False
    assert used_on(now - timedelta(hours=9), now) is True               # 01:00 the same day
    assert used_on(now - timedelta(hours=11), now) is False             # 23:00 the day before


@pytest.mark.parametrize("name, connection", [
    (key_source_name("c0ffee12"), "c0ffee12"), ("inbox key ", None), ("Claude", None), ("", None),
])
def test_the_connection_is_read_back_from_a_key_items_source_name_only(name, connection):
    assert key_connection_of(name) == connection
