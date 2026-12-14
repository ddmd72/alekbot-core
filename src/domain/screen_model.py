"""Screen model hint — which Apple model a signed-in device probably is, read from its screen (CABINET_DEVICE_SESSIONS_RFC
§7.5, amended 2026-12-14). Display only: it tells "MacBook Pro 14″ · Chrome" from "MacBook Air 13″ · Chrome" on the
devices list, and it is never identity (a session's device is its `device_key`).

The Cabinet page sends four numbers once per session: `screen.width`, `screen.height` (CSS points), `devicePixelRatio`
and `navigator.maxTouchPoints`. They are untrusted: `screen_model_hint` clamps them to sane ranges and maps them through
the fixed table below to a label of this module's vocabulary. A Mac with no match becomes "Mac · <W>×<H>" (two
integers); anything else gets no hint. Nothing the client sent is kept as text: the stored hint is a table label or that
fallback, and `is_model_hint` re-checks a stored value before it is shown.

The sizes are Apple's default display points: the "looks like" resolution macOS uses out of the box (what `screen.width`
and `screen.height` report in a browser), and an iPhone's portrait point size with its scale. Several models share a
size; the label names the common one (a 393×852 iPhone is a 14 Pro, 15, 15 Pro or 16, and reads "iPhone 15 Pro").
"""
import re
from typing import Dict, Optional, Tuple

MAX_POINTS = 10_000
MAX_SCALE = 8.0
MAX_TOUCH_POINTS = 20

# (width, height) in points -> label, a Mac's built-in display at its default scale (devicePixelRatio 2, no touch).
MAC_DEFAULT_POINTS: Dict[Tuple[int, int], str] = {
    (1440, 900): "MacBook 13″",          # MacBook Air 13″ (M1) and MacBook Pro 13″ share it
    (1470, 956): "MacBook Air 13″",      # M2 and later
    (1710, 1107): "MacBook Air 15″",
    (1512, 982): "MacBook Pro 14″",
    (1728, 1117): "MacBook Pro 16″",
    (1536, 960): "MacBook Pro 16″",      # the 2019 16″
    (2240, 1260): "iMac 24″",
}

# (portrait width, portrait height, scale) in points -> label, an iPhone (touch).
IPHONE_POINTS: Dict[Tuple[int, int, int], str] = {
    (375, 667, 2): "iPhone SE",
    (375, 812, 3): "iPhone 13 mini",      # also the X, XS and 11 Pro
    (390, 844, 3): "iPhone 14",           # also the 12, 12 Pro, 13 and 13 Pro
    (393, 852, 3): "iPhone 15 Pro",       # also the 14 Pro, 15 and 16
    (402, 874, 3): "iPhone 16 Pro",
    (414, 896, 2): "iPhone 11",           # also the XR
    (414, 896, 3): "iPhone 11 Pro Max",   # also the XS Max
    (420, 912, 3): "iPhone Air",
    (428, 926, 3): "iPhone 14 Plus",      # also the 12 Pro Max and 13 Pro Max
    (430, 932, 3): "iPhone 15 Pro Max",   # also the 14 Pro Max, 15 Plus and 16 Plus
    (440, 956, 3): "iPhone 16 Pro Max",
}

_LABELS = frozenset(MAC_DEFAULT_POINTS.values()) | frozenset(IPHONE_POINTS.values())
_MAC_FALLBACK = re.compile(r"Mac · (\d{3,5})×(\d{3,5})")


def _int(value: object, ceiling: int) -> Optional[int]:
    """`value` as an integer in [0, ceiling]; None for anything else (a bool, a string, a float that is not whole)."""
    if isinstance(value, bool):
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if not isinstance(value, int) or not 0 <= value <= ceiling:
        return None
    return value


def _scale(value: object) -> Optional[float]:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0.5 <= value <= MAX_SCALE:
        return None
    return float(value)


def screen_model_hint(width: object, height: object, pixel_ratio: object, touch_points: object, *,
                      mac: bool) -> Optional[str]:
    """The model hint of a screen, or None. `mac` is whether the session's device is a Mac (its stored label): only a
    Mac gets the "Mac · W×H" fallback, so a desktop of another kind never reads as a Mac."""
    w, h, touch = _int(width, MAX_POINTS), _int(height, MAX_POINTS), _int(touch_points, MAX_TOUCH_POINTS)
    scale = _scale(pixel_ratio)
    if w is None or h is None or touch is None or scale is None or min(w, h) < 200:
        return None
    if touch > 0:
        short, long = sorted((w, h))
        return IPHONE_POINTS.get((short, long, round(scale)))
    if not mac:
        return None
    return MAC_DEFAULT_POINTS.get((w, h)) or f"Mac · {w}×{h}"


def is_model_hint(value: object) -> bool:
    """Whether a stored value is one this module could have written (a table label or the Mac fallback)."""
    if not isinstance(value, str):
        return False
    if value in _LABELS:
        return True
    match = _MAC_FALLBACK.fullmatch(value)
    return match is not None and all(200 <= int(n) <= MAX_POINTS for n in match.groups())
