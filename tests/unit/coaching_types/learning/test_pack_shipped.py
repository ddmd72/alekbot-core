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

# The Spanish pack as its landing gave it. A change of its content changes the digest, and every change raises `version`
# (RFC §5.6.4): the two are pinned together, so one is not edited without the other in sight.
NAMES = ("spanish", "español", "espanol", "castellano", "castilian", "испанский", "іспанська")
# What the parse reads of the pack grew by its order (P16e) with no change of its files: the two digests say so, the
# first of the whole object, the second of the object without the order, which is the one the landing had.
WHOLE = "96aa039c59ac709f09f34d80ad970ae01c3a796538ab46307d0f02632e2c11c5"
WITHOUT_ORDER = "3542f863edb3d565654e8171c9011998715eb52c7ab1637922c2bf082127975e"


def _digest(packs) -> str:
    whole = json.dumps(packs, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(whole.encode()).hexdigest()


def test_the_live_pack_parses_to_the_object_it_always_was():
    packs = learning_packs(PACKAGES)
    assert [type(p) for p in packs] == [Pack]
    pack = packs[0]
    assert (pack.code, pack.version, pack.names) == ("es", 1, NAMES)
    assert pack.layers == (Layer(name="uk_ru", languages=("uk", "ru"), file="l1/uk_ru.md"),)
    assert [len(records) for records in (pack.items, pack.can_dos, pack.errors, pack.checks, pack.lists)] == [
        298, 220, 188, 28, 766]
    assert Counter(step.half for step in pack.order) == {"A1": 7, "A1+": 9, "A2": 10, "A2+": 10, "B1": 10, "B1+": 7,
                                                         "B2": 6}
    whole = [asdict(p) for p in packs]
    assert _digest(whole) == WHOLE
    assert _digest([{k: v for k, v in p.items() if k != "order"} for p in whole]) == WITHOUT_ORDER
