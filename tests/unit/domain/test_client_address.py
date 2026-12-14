"""The address a limit counts a caller under: the rightmost `X-Forwarded-For` entry (EXTERNAL_TASK_QUEUE_RFC §5.6,
decisions/public_route_rate_limit.md). Moved with `client_address` from `test_external_task_http.py`."""
import pytest

from src.domain.client_address import UNKNOWN_ADDRESS, client_address, joined_header


def test_the_address_is_the_rightmost_entry_the_front_end_appended():
    assert client_address("203.0.113.9") == "203.0.113.9"
    assert client_address("198.51.100.1, 203.0.113.9") == "203.0.113.9"


def test_a_forged_left_entry_is_ignored():
    assert client_address("10.9.9.9, 192.0.2.77, 203.0.113.9") == "203.0.113.9"
    assert client_address("1.2.3.4, 203.0.113.9") == client_address("5.6.7.8, 203.0.113.9")


def test_an_ipv6_address_is_kept_whole():
    assert client_address("2001:db8::7") == "2001:db8::7"


@pytest.mark.parametrize("header", [None, "", " ", "203.0.113.9,", "a/b", "x" * 65, "ünï"])
def test_a_missing_or_odd_entry_counts_under_one_shared_name(header):
    assert client_address(header) == UNKNOWN_ADDRESS


def test_repeated_header_lines_are_one_list_in_order():
    assert joined_header(["198.51.100.1", "10.0.0.1, 203.0.113.9"]) == "198.51.100.1,10.0.0.1, 203.0.113.9"
    assert client_address(joined_header(["198.51.100.1", "203.0.113.9"])) == "203.0.113.9"
    assert joined_header([]) is None
