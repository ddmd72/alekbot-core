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
# Each version changed one thing and nothing else, and the digests say so: the first is of the whole object. Version 6
# said when a day of the week takes its article (XL016, XL167): with their old words and version 5 it has the digest
# version 5 had. Version 5
# mended the reason of three errors: with their old words and version 4 it has the digest version 4 had. Version 4
# put the phrases of F01 to F04 in quotes after a description: with the bare phrases and version 3 it has the digest
# version 3 had. Version 3
# added the field `shows in` to some errors: without it and with the version put back to 2, the object has the digest
# version 2 had. Version 2 changed the steps of the order: without them too, and with version 1, it has the landing's.
WHOLE = "7a0d2e42615e69a814c9b8fd6c3597f53a965bdcb3ca55f3b64bd78b42761482"
VERSION_5 = "ba5c88ea2d7dcf05d060a13c8079a0d5d7b816e4e0a07f2fab8dac2e048d09bf"
VERSION_4 = "53b0c7c8bc7ebad3af5d3999b75bc8dc82cb6a73bbfd803d550b977c3ca029cc"
VERSION_3 = "38f48681b78b1b93d30c52fde3abd54061811e2e0c6de4aa82a68060b19a5301"
VERSION_2 = "93d3afdf8c7e89056a652f9470e0e5d13f1928ec92945cef284601c67a63a3d6"
LANDED_WITHOUT_ORDER = "3542f863edb3d565654e8171c9011998715eb52c7ab1637922c2bf082127975e"
BARE = ("F01", "F02", "F03", "F04")        # a bare phrase each, before version 4
THE_DAY = {         # the article told as if every mention of a day took it, or none did, before version 6
    "XL016": ("в / у + the day carried over, and the hour too, which Russian says with в (в десять): *en lunes, *en el "
              "lunes → el lunes; *en las cinco → a las cinco. Ukrainian says the hour with о (о десятій), which matches "
              "a and helps (a las diez): there en can come from the day's в / у (a las cinco horas is timetable style, "
              "not a mistake)"),
    "XL167": ("Dates: the order day, month, year is the same and helps, but spoken dates need de (el seis de enero) and "
              "days take no preposition (el lunes); months and days are written small in both"),
}
ONE_REASON = {      # one first-language reason for both, before version 5
    "XL016": ("в / у + the day and the hour carried over: *en lunes, *en el lunes → el lunes; *en las cinco → "
              "a las cinco (a las cinco horas is timetable style, not a mistake)"),
    "XL048": ("a final d said as t (the first languages devoice final consonants): usted and verdad end in a t "
              "sound; accent, not a mistake"),
    "XL117": ("persona made masculine when it means a man (человек / людина is masculine or common): *un "
              "persona simpático → una persona simpática"),
}


def _digest(packs) -> str:
    whole = json.dumps(packs, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(whole.encode()).hexdigest()


def test_the_live_pack_parses_to_the_object_its_version_names():
    packs = learning_packs(PACKAGES)
    assert [type(p) for p in packs] == [Pack]
    pack = packs[0]
    assert (pack.code, pack.version, pack.names) == ("es", 6, NAMES)
    assert pack.layers == (Layer(name="uk_ru", languages=("uk", "ru"), file="l1/uk_ru.md"),)
    assert [len(records) for records in (pack.items, pack.can_dos, pack.errors, pack.checks, pack.lists)] == [
        298, 220, 188, 28, 766]
    assert Counter(step.half for step in pack.order) == {"A1": 7, "A1+": 9, "A2": 10, "A2+": 10, "B1": 10, "B1+": 7,
                                                         "B2": 6}
    whole = [asdict(p) for p in packs]
    assert _digest(whole) == WHOLE
    fifth = [p | {"version": 5, "errors": [e | {"text": THE_DAY.get(e["id"], e["text"]), "fields": e["fields"] | (
        {"source": "map G29"} if e["id"] == "XL016" else {})} for e in p["errors"]]} for p in whole]
    assert _digest(fifth) == VERSION_5
    fourth = [p | {"version": 4, "errors": [e | {"text": ONE_REASON.get(e["id"], e["text"])} for e in p["errors"]]}
              for p in fifth]
    assert _digest(fourth) == VERSION_4
    third = [p | {"version": 3, "items": [
        i | {"text": i["text"].split('"')[1]} if i["id"] in BARE else i for i in p["items"]]} for p in fourth]
    assert _digest(third) == VERSION_3
    second = [p | {"version": 2, "errors": [
        e | {"fields": {k: v for k, v in e["fields"].items() if k != "shows in"}} for e in p["errors"]]} for p in third]
    assert _digest(second) == VERSION_2
    landed = [{k: v for k, v in p.items() if k != "order"} | {"version": 1} for p in second]
    assert _digest(landed) == LANDED_WITHOUT_ORDER
