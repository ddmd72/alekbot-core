"""The client key of the public-route limit, and which route classes are limited."""
import pytest

from src.domain.client_address import UNKNOWN_ADDRESS
from src.domain.public_route_limits import ALL_CLIENTS_LIMITS, PUBLIC_LIMITS, RouteClass, client_key


@pytest.mark.parametrize("forwarded,expected", [
    ("203.0.113.7", "203.0.113.7"),
    ("198.51.100.1, 203.0.113.7", "203.0.113.7"),            # a forged leftmost entry is never read
    ("198.51.100.1,203.0.113.7", "203.0.113.7"),
    ("2001:db8:1:2:3:4:5:6", "2001:db8:1:2::/64"),           # IPv6 counts as its /64
    ("2001:db8:1:2:ffff::9", "2001:db8:1:2::/64"),
    ("::ffff:203.0.113.7", "203.0.113.7"),                    # an IPv4-mapped address is its IPv4
    ("203.0.113.7, not-an-address", UNKNOWN_ADDRESS),
    ("", UNKNOWN_ADDRESS),
    (None, UNKNOWN_ADDRESS),
])
def test_on_cloud_run_the_key_is_the_rightmost_forwarded_entry(forwarded, expected):
    assert client_key(forwarded, "198.51.100.99", on_cloud_run=True) == expected


@pytest.mark.parametrize("peer,expected", [
    ("198.51.100.99", "198.51.100.99"), (None, UNKNOWN_ADDRESS), ("<local>", UNKNOWN_ADDRESS)])
def test_off_cloud_run_the_key_is_the_socket_peer_and_the_header_is_ignored(peer, expected):
    assert client_key("203.0.113.7", peer, on_cloud_run=False) == expected


def test_only_the_public_classes_are_limited():
    exempt = {RouteClass.SIGNED_WEBHOOK, RouteClass.AUTHENTICATED, RouteClass.STATIC_HEALTH}
    assert set(PUBLIC_LIMITS) == set(RouteClass) - exempt


def test_an_all_clients_ceiling_sits_only_on_a_public_class_and_above_its_client_burst():
    assert set(ALL_CLIENTS_LIMITS) <= set(PUBLIC_LIMITS)
    for route_class, ceiling in ALL_CLIENTS_LIMITS.items():
        assert ceiling.burst > PUBLIC_LIMITS[route_class].burst
