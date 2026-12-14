"""The screen model hint: Apple's default display points map to a vocabulary label, a Mac without a match to
"Mac · W×H", anything else and every hostile value to nothing; a stored value is shown only when it is one the module
could have written."""
import pytest

from src.domain.screen_model import IPHONE_POINTS, MAC_DEFAULT_POINTS, is_model_hint, screen_model_hint


@pytest.mark.parametrize("size, label", sorted(MAC_DEFAULT_POINTS.items()))
def test_every_mac_size_of_the_table_maps_to_its_label(size, label):
    assert screen_model_hint(size[0], size[1], 2, 0, mac=True) == label


@pytest.mark.parametrize("size, label", sorted(IPHONE_POINTS.items()))
def test_every_iphone_size_of_the_table_maps_to_its_label_in_either_orientation(size, label):
    width, height, scale = size
    assert screen_model_hint(width, height, float(scale), 5, mac=False) == label
    assert screen_model_hint(height, width, scale, 5, mac=False) == label


@pytest.mark.parametrize("width, height, scale, touch, mac, label", [
    (1512, 982, 2, 0, True, "MacBook Pro 14″"),
    (1728, 1117, 2, 0, True, "MacBook Pro 16″"),
    (1470, 956, 2, 0, True, "MacBook Air 13″"),
    (1710, 1107, 2, 0, True, "MacBook Air 15″"),
    (2240, 1260, 2, 0, True, "iMac 24″"),
    (393, 852, 3, 5, False, "iPhone 15 Pro"),
    (430, 932, 3, 5, False, "iPhone 15 Pro Max"),
    (375, 812, 3, 5, False, "iPhone 13 mini"),
    (1920, 1080, 1, 0, True, "Mac · 1920×1080"),       # an outside display: the numbers only
    (1920, 1080, 1, 0, False, None),                   # not a Mac: no fallback
    (393, 852, 2, 5, False, None),                     # a touch screen of no listed size and scale
])
def test_the_listed_sizes_and_the_fallback(width, height, scale, touch, mac, label):
    assert screen_model_hint(width, height, scale, touch, mac=mac) == label


@pytest.mark.parametrize("width, height, scale, touch", [
    (-1512, 982, 2, 0), (1512, 10**9, 2, 0), (1512, 982, 0, 0), (1512, 982, 1e9, 0), (1512, 982, 2, 999),
    ("1512", 982, 2, 0), (1512, "<script>", 2, 0), (True, 982, 2, 0), (1512.5, 982, 2, 0), (None, 982, 2, 0),
    (1512, 982, float("nan"), 0), (1512, 982, "2", 0), (10, 10, 2, 0), ([1512], 982, 2, 0), ({"w": 1}, 982, 2, 0),
])
def test_hostile_values_give_no_hint(width, height, scale, touch):
    assert screen_model_hint(width, height, scale, touch, mac=True) is None


@pytest.mark.parametrize("value, shown", [
    ("MacBook Pro 14″", True), ("iPhone 15 Pro", True), ("Mac · 1920×1080", True),
    ("Mac · 19×10", False), ("Mac · 1920×1080 <b>", False), ("MacBook Pro 15″", False), ("<img src=x>", False),
    (None, False), (14, False),
])
def test_only_a_value_the_module_writes_is_shown(value, shown):
    assert is_model_hint(value) is shown
