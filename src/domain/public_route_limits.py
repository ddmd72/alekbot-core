"""The per-client limit of the routes a stranger can call before authenticating (decisions/public_route_rate_limit.md).

Every route of every web app of the main image belongs to one `RouteClass` (the table is `src/web/public_rate_limit.py`,
a test fails on a route it does not classify). Only the public classes are limited, each in buckets of its own per
client, so a flood of one class never uses up another's. The other three are exempt: a signed webhook comes from a
provider's shared address ranges and proves itself by signature, an authenticated route has its own credential check
and limits, a static page or health check costs nothing.

The limits are per client address and per instance. They are sized so a household behind one address (several people
signing in, reloading pages, several connectors refreshing tokens) never meets them, and scripted guessing or flooding
is slowed to a few calls a minute.

`client_key` names the client: on Cloud Run the rightmost `X-Forwarded-For` entry, the one Google's front end appends
(`client_address`; every entry to its left is client-supplied and never read), locally the socket peer. An IPv6 address
counts as its /64: one subscriber holds a whole /64 and could otherwise rotate through it. Grouping wider (a /48) is not
done: an attacker with many addresses gets many buckets; client registration, the one class whose call writes a lasting
record, also has an all-clients ceiling (`ALL_CLIENTS_LIMITS`).
"""
import ipaddress
from enum import Enum
from typing import Mapping, Optional

from .client_address import UNKNOWN_ADDRESS, client_address
from .token_bucket import BucketRate


class RouteClass(str, Enum):
    SIGN_IN = "sign_in"                          # public: sign-in starts, callbacks, credential checks, consent, invite
    SESSION = "session"                          # public: the session refresh and logout every page load may call
    CLIENT_REGISTRATION = "client_registration"  # public: OAuth dynamic client registration (writes a client record)
    OAUTH_TOKEN = "oauth_token"                  # public: OAuth token exchange and revocation
    CAPABILITY_LINK = "capability_link"          # public: one-time and capability links (/f, /s, /d, /geo)
    NOTE_UPLOAD = "note_upload"                  # public: voice-note upload, its signature checked after the body
    SIGNED_WEBHOOK = "signed_webhook"            # exempt: Slack, Telegram, Twilio, Microsoft callbacks
    AUTHENTICATED = "authenticated"              # exempt: OIDC, Cabinet session, bearer key or token checked first
    STATIC_HEALTH = "static_health"              # exempt: fixed pages, assets, metadata, health


# A sign-in is 2-5 calls (start, callback or options + verify, consent); 30 at once covers a household signing in
# together, then one call every 20 s (3 a minute) leaves scripted guessing nowhere.
SIGN_IN_RATE = BucketRate(burst=30, refill_per_s=1 / 20)
# Every Cabinet load and every device refreshes its session: 60 at once and one every 5 s keep several tabs and
# devices behind one address clear.
SESSION_RATE = BucketRate(burst=60, refill_per_s=1 / 5)
# A client registers once per connector it adds; each registration writes a record, so 10 at once and 10 an hour.
CLIENT_REGISTRATION_RATE = BucketRate(burst=10, refill_per_s=1 / 360)
# The connectors' platform refreshes tokens for every user from its own shared addresses: 60 at once, then 30 a minute.
OAUTH_TOKEN_RATE = BucketRate(burst=60, refill_per_s=1 / 2)
# Chat platforms fetch previews and images of the links they show from shared addresses: 60 at once, then one a
# second; the links carry 60+ bits of randomness, so this bounds a flood, not a feasible guess.
CAPABILITY_LINK_RATE = BucketRate(burst=60, refill_per_s=1.0)
# A phone sends its queued notes at once when it is back online, at most 30 an hour per capture key: the same 30 at once
# and 30 an hour per address bound the bodies a stranger can make the server read before any key is checked.
NOTE_UPLOAD_RATE = BucketRate(burst=30, refill_per_s=1 / 120)

# Every client together, checked after the client's own bucket: a registration writes a client record that stays, and
# one attacker can hold thousands of IPv6 /64 keys; 30 an hour per instance still covers every connector a household adds.
CLIENT_REGISTRATION_ALL_CLIENTS_RATE = BucketRate(burst=30, refill_per_s=1 / 120)

PUBLIC_LIMITS: Mapping[RouteClass, BucketRate] = {
    RouteClass.SIGN_IN: SIGN_IN_RATE,
    RouteClass.SESSION: SESSION_RATE,
    RouteClass.CLIENT_REGISTRATION: CLIENT_REGISTRATION_RATE,
    RouteClass.OAUTH_TOKEN: OAUTH_TOKEN_RATE,
    RouteClass.CAPABILITY_LINK: CAPABILITY_LINK_RATE,
    RouteClass.NOTE_UPLOAD: NOTE_UPLOAD_RATE,
}

# Classes with an all-clients ceiling on top of the per-client bucket.
ALL_CLIENTS_LIMITS: Mapping[RouteClass, BucketRate] = {
    RouteClass.CLIENT_REGISTRATION: CLIENT_REGISTRATION_ALL_CLIENTS_RATE,
}

# Clients tracked at once per instance (a bucket is ~200 bytes: a few MB at most); the least recently used go first.
MAX_TRACKED_CLIENTS = 10_000


def client_key(forwarded_for: Optional[str], peer: Optional[str], *, on_cloud_run: bool) -> str:
    """The address the client's buckets are kept under. An address that does not parse counts under one shared name."""
    raw = client_address(forwarded_for) if on_cloud_run else (peer or "")
    try:
        address = ipaddress.ip_address(raw)
    except ValueError:
        return UNKNOWN_ADDRESS
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped is not None:
            return str(address.ipv4_mapped)
        return str(ipaddress.IPv6Network((address, 64), strict=False))
    return str(address)
