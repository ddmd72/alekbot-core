"""The packs the repository ships, as the live boot parses them. The pack parser runs at every start of the bot, so a
shipped pack that parses to another object, or not at all, is a bot that behaves differently or does not start."""
import hashlib
import json
from dataclasses import asdict

from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
from src.composition.coaching_setup import learning_packs
from src.domain.coaching_types.learning.course_pack import CoursePack

PACKAGES = load_project_packages(PROJECT_PACKAGES_ROOT)

# The first-layout Spanish pack as the parser of 2026-12 (d356090e7, before it read two layouts) gave it: every field
# of the object. The pack's landing replaces the files and this pin with them.
FIRST_LAYOUT = {
    "code": "es", "language": "Spanish (Spain)",
    "names": ("spanish", "español", "espanol", "castellano", "castilian", "испанский", "іспанська"),
    "stages": (1, 9, 8, 1),
}
WHOLE = "b442a052260e330927fa180a44100f7272a8b438f7af724e4b180e738d36f618"


def test_the_live_pack_parses_to_the_object_it_always_was():
    packs = learning_packs(PACKAGES)
    assert [type(p) for p in packs] == [CoursePack]
    pack = packs[0]
    assert {f: getattr(pack, f) for f in ("code", "language", "names")} == {
        f: FIRST_LAYOUT[f] for f in ("code", "language", "names")}
    assert tuple(len(s.blocks) for s in pack.stages) == FIRST_LAYOUT["stages"]
    whole = json.dumps([asdict(p) for p in packs], ensure_ascii=False, sort_keys=True)
    assert hashlib.sha256(whole.encode()).hexdigest() == WHOLE
