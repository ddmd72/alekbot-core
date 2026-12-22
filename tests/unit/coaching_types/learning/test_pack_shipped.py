"""The packs the repository ships, as the live boot parses them. The pack parser runs at every start of the bot, so a
shipped pack that parses to another object, or not at all, is a bot that behaves differently or does not start."""
import hashlib
import json
from collections import Counter
from dataclasses import asdict

from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
from src.composition.coaching_setup import learning_packs
from src.domain.coaching_types.learning.pack import Layer, Pack

PACKAGES = load_project_packages(PROJECT_PACKAGES_ROOT)

# The shipped Spanish pack. A change of its content changes the digest, and every change raises `version` (RFC §5.6.4):
# the two are pinned together, so one is not edited without the other in sight.
NAMES = ("spanish", "español", "espanol", "castellano", "castilian", "испанский", "іспанська")
# Version 2 changed the steps of the order and nothing else, and the two digests say so: the first is of the whole
# object; the second, of the object without its order and with the version put back to 1, is the one the landing had.
WHOLE = "1023d2a46a76f501e625c6295602e5c8bcf16f0916db9c96aec245e5e795406d"
LANDED_WITHOUT_ORDER = "3542f863edb3d565654e8171c9011998715eb52c7ab1637922c2bf082127975e"


def _digest(packs) -> str:
    whole = json.dumps(packs, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(whole.encode()).hexdigest()


def test_the_live_pack_parses_to_the_object_its_version_names():
    packs = learning_packs(PACKAGES)
    assert [type(p) for p in packs] == [Pack]
    pack = packs[0]
    assert (pack.code, pack.version, pack.names) == ("es", 2, NAMES)
    assert pack.layers == (Layer(name="uk_ru", languages=("uk", "ru"), file="l1/uk_ru.md"),)
    assert [len(records) for records in (pack.items, pack.can_dos, pack.errors, pack.checks, pack.lists)] == [
        298, 220, 188, 28, 766]
    assert Counter(step.half for step in pack.order) == {"A1": 7, "A1+": 9, "A2": 10, "A2+": 10, "B1": 10, "B1+": 7,
                                                         "B2": 6}
    whole = [asdict(p) for p in packs]
    assert _digest(whole) == WHOLE
    landed = [{k: v for k, v in p.items() if k != "order"} | {"version": 1} for p in whole]
    assert _digest(landed) == LANDED_WITHOUT_ORDER
