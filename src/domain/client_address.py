"""The caller's address as Cloud Run's front end reports it: one reading for every limit keyed by address.

`joined_header(lines)` turns the request's `X-Forwarded-For` header lines into one value, all lines in order joined by
commas (RFC 7230 §3.2.2: repeated fields are one comma-separated list); `client_address(value)` takes its rightmost
entry. Every caller passes the header through both, so a forged extra header line can never pick another bucket.
Used by the task API's `401` limit (EXTERNAL_TASK_QUEUE_RFC §5.6) and the public-route limit
(decisions/public_route_rate_limit.md).
"""
import re
from typing import Iterable, Optional

_ADDRESS = re.compile(r"[A-Za-z0-9.:_-]{1,64}")
UNKNOWN_ADDRESS = "unknown"   # no usable header: one shared bucket, so a caller who hides its address is limited together


def joined_header(lines: Iterable[str]) -> Optional[str]:
    """Every line of a repeated header in order, comma-joined; None when there is none."""
    return ",".join(lines) or None


def client_address(forwarded_for: Optional[str]) -> str:
    """The address `401` guesses are counted under: the RIGHTMOST `X-Forwarded-For` entry.

    Google's front end appends the address it saw to the header; every entry to its left was supplied by the client and
    can be forged, so none of them is read. Behind a further proxy this is that proxy's edge address, and the global
    `401` limit still bounds the flood. A missing, empty or odd-looking entry counts under one shared name.
    """
    if not forwarded_for:
        return UNKNOWN_ADDRESS
    last = forwarded_for.rsplit(",", 1)[-1].strip()
    return last if _ADDRESS.fullmatch(last) else UNKNOWN_ADDRESS
