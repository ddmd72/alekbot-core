"""A pack's stored shape and back (`src/domain/coaching_types/learning/pack_stored.py`): nothing of a pack is lost, what
this code cannot read is refused by name, and a changed shape is red until `PACK_LAYOUT` is raised."""
import json
from dataclasses import fields, replace

import pytest

from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_text_folder, load_yaml_text
from src.domain.coaching.stored_pack import StoredPack
from src.domain.coaching_types.learning import pack as records
from src.domain.coaching_types.learning.course_pack import parse_packs
from src.domain.coaching_types.learning.pack_stored import PACK_LAYOUT, pack_of, stored_of
from tests.support.invented_pack import ladder_files, pack_files, replaced, under

SHIPPED = PROJECT_PACKAGES_ROOT / "types" / "learning" / "packs"


def _parsed(files=None):
    pack, = parse_packs(under(files or pack_files()), load_yaml_text)
    return pack


PACK = _parsed()
STORED = stored_of(PACK)


def _through_a_store(stored: StoredPack) -> StoredPack:
    """The stored pack as a store hands it back: lists for tuples, a map's keys in an order of its own."""
    def back(value):
        return json.loads(json.dumps(value, sort_keys=True))
    return replace(stored, about=back(stored.about), parts={name: tuple(back(r)) for name, r in stored.parts.items()})


def _with(part, n, **changes):
    changed = [dict(r) for r in STORED.parts[part]]
    changed[n] = {k: v for k, v in {**changed[n], **changes}.items() if v is not None}
    return replace(STORED, parts={**STORED.parts, part: tuple(changed)})


def _packs():
    # An error of a later half-level first in its file, and a retired task of no kind: what the parts alone would lose.
    late_first = replaced("l1/uk_ru.md", "- XL001 · toy error one",
                          "- XL010 · toy error none · item: F02\n- XL001 · toy error one")
    late_first["ids.lock"] += "XL010\n"
    no_kind = replaced("checks.md", "- CHK02 · a toy grammar gap · check: level · covers: none",
                       "- CHK02 · a toy grammar gap · retired: 2027-01-05")
    return [PACK, _parsed(late_first), _parsed(no_kind), *parse_packs(load_text_folder(SHIPPED), load_yaml_text)]


@pytest.mark.parametrize("pack", _packs(), ids=("invented", "errors out of order", "a task of no kind", "shipped"))
def test_a_pack_comes_back_from_the_store_as_it_was(pack):
    stored = stored_of(pack)
    assert pack_of(_through_a_store(stored)) == pack
    assert stored.parts == records.parts_of(pack) and list(stored.parts) == list(records.parts_of(pack))


def test_a_pack_of_the_longer_scale_comes_back_and_one_stored_in_the_first_layout_is_still_read():
    long = _parsed(ladder_files())
    assert stored_of(long).layout == 2 and pack_of(_through_a_store(stored_of(long))) == long
    assert pack_of(replace(_through_a_store(STORED), layout=1)) == PACK


def test_every_record_is_named_once_in_the_packs_order():
    assert STORED.ids == ("G01", "G02", "G03", "G04", "S01", "H01", "F01", "F02", "CD001", "CD002", "CD003", "CD004",
                          "CD005", "CD006", "XL001", "XL002", "XL003", "XL004", "CHK01", "CHK02", "FG1", "FN001", "FN002",
                          "TG001", "OR01")
    assert STORED.about == {"layers": [{"name": "uk_ru", "languages": ["uk", "ru"], "file": "l1/uk_ru.md"}]}


@pytest.mark.parametrize("stored, why", [
    (replace(STORED, layout=PACK_LAYOUT + 1), f"stored in layout {PACK_LAYOUT + 1}, this code reads up to {PACK_LAYOUT}"),
    (_with("grammar-a1", 0, colour="red"), "grammar-a1: a record holds 'colour'"),
    (_with("cando-a1", 0, skill=None), f"not the shape of layout {PACK_LAYOUT}.*skill"),
    (replace(STORED, parts={**STORED.parts, "songs": ()}), f"not the shape of layout {PACK_LAYOUT}.*songs"),
    (replace(STORED, about={}), f"not the shape of layout {PACK_LAYOUT}.*layers"),
    (replace(STORED, parts={k: v for k, v in STORED.parts.items() if k != "checks"}), "differ: CHK01, CHK02"),
    (replace(STORED, ids=STORED.ids[1:]), "differ: G01"),
    (replace(STORED, ids=STORED.ids + ("G01",)), "differ: one twice"),
])
def test_what_this_code_cannot_read_is_refused_by_name(stored, why):
    with pytest.raises(ValueError, match=f"^tt, version 3.*{why}"):
        pack_of(stored)


# Red here: the shape a stored pack has was changed, and code already deployed reads the old one. Raise `PACK_LAYOUT` and
# add the new shape under the new number; the line of an older number is what is stored, and is never edited.
SHAPES = {
    1: {
        "PackItem": "id part half text correct_from check retired fields",
        "CanDo": "id skill half text cells genres prompts uses life source retired fields",
        "CheckTask": "id kind text covers retired fields",
        "L1Error": "id layer languages half text item correct_from counts_from retired fields",
        "ListEntry": "id text half",
        "OrderStep": "id half text items can_dos reason",
        "Layer": "name languages file",
        "StoredPack": "code version names layout about ids parts",
        "id": r"[A-Z]{1,3}\d{2,3}[a-z]?",
        "halves": "A1 A1+ A2 A2+ B1 B1+ B2",
        "parts": "grammar-<half> sounds phrases cando-<half> errors-<layer>-<half> checks lists-<half> registers order-<half>",
    },
}
SHAPES[2] = {**SHAPES[1], "id": r"[A-Z]{1,3}\d{2,4}[a-z]?", "halves": "A0 A1 A1+ A2 A2+ B1 B1+ B2 B2+ C1 C2 C2+"}


def test_the_stored_shape_is_the_one_its_layout_number_names():
    kinds = (records.PackItem, records.CanDo, records.CheckTask, records.L1Error, records.ListEntry, records.OrderStep,
             records.Layer, StoredPack)
    now = {kind.__name__: " ".join(f.name for f in fields(kind)) for kind in kinds}
    assert SHAPES[PACK_LAYOUT] == {**now, "id": records.PACK_ID.pattern, "halves": " ".join(records.HALVES),
                                   "parts": " ".join(records.PACK_PARTS)}
    assert max(SHAPES) == PACK_LAYOUT
