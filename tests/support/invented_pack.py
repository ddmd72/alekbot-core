"""An invented course pack in the record layout (COACHING_PLATFORM_RFC §5.6.4), about twenty short records of a language
that does not exist: the files of one `packs/<code>/` folder. Nothing here is taken from a shipped pack.

    pack_files(changes) -> {path inside the folder: text}
    replaced(name, old, new) -> the same with one text of one file changed
    under(files, code) -> {`<code>/<path>`: text}      as `TypePackage.pack_files` carries them
    LADDER, ladder_files(code, halves)                 a pack of half-levels of its own choice, with gaps, A0 to C2+
"""
from types import MappingProxyType
from typing import Dict, Mapping, Tuple

MANIFEST = """code: tt
version: 3
names: [testish, Testisch]
layers:
  uk_ru: {languages: [uk, ru], file: l1/uk_ru.md}
"""

FILES: Mapping[str, str] = {
    "pack.yaml": MANIFEST,
    "course_map.md": """# Toy map

Words for the tutor · not a record.
- a plain list line

## Grammar
- G01 · toy item one · appears A1 · correct from A1, in toy frames · check: say toy one · source: toy book
- G02 · toy item two · appears A1 · correct from A2 · counts from B2
- G03 · toy item three · never corrected · note: kept · as text
- G04 · toy item four · correct from B1-B2 · retired: 2027-01-05 · merged into G02
## Sounds
- S01 · toy sound one · from A2 · call
- H01 · toy sound two · recognise from A1
## Phrases
- F01 · toy phrases one · correct from B1+ · see: F02
- F02 · toy phrases two · source: toy book
""",
    "registers.md": """## Groups
- FG1: toy group one
- FN001: toy function one
- FN002: toy function two
- TG001: toy genre one
- OR01: toy spelling one
""",
    "levels/a1.md": """## Can-dos
- CD001 · do toy thing one · skill: listening · half: A1 · cells: FG1.A1 · prompts: p1 a toy till; p2 a toy note · uses: G01, F01 · life: everyday · source: toy list
- CD002 · do toy thing two · skill: reading · half: A1 · genres: TG001 · prompts: p1 a toy sign; p2 a toy page; p3 a real page
## Items
- G01 · toy item one
- H01 · toy sound two
- FN001, FN002: the toy forms
- TG001: very short
""",
    "levels/a1plus.md": """- CD003 · do toy thing three · skill: speaking · half: A1+ · cells: FG1.A1, FG2.A1 · prompts: p1 a toy desk; p2 a toy call
- G02 · toy item two
""",
    "levels/a2.md": """- CD004 · do toy thing four · skill: writing · half: A2 · genres: TG001 · prompts: p1 a toy card; p2 a toy form
- S01 · toy sound one
- G04 · toy item four
""",
    "levels/a2plus.md": "- G03 · toy item three\n",
    "levels/b1.md": """- CD005 · do toy thing five · skill: listening · half: B1 · retired: 2027-01-05 · said by CD001
- F01 · toy phrases one
""",
    "levels/b1plus.md": """- CD006 · do toy thing six · skill: listening · half: B1+ · cells: FG1.B1 · prompts: p1 a toy tale; p2 a toy report
- F02 · toy phrases two
""",
    "levels/b2.md": "Nothing at this toy level.\n",
    "l1/uk_ru.md": """- XL001 · toy error one · l1: uk, ru · item: G01 · appears: A1 · correct from: A1, prompt · counts from: B2 (inferred)
- XL002 · toy error two · l1: uk · item: G02 (nearest) · correct from: when the word is taught
- XL003 · toy error three · item: none (toy list) · appears: B1
- XL004 · toy error four · item: OR01 · appears: A1+ · counts from: never
""",
    "checks.md": """- CHK01 · a toy text read for its facts · check: both · skill: reading · covers: A1 toy task: CD002, CD004; block only: CD002
- CHK02 · a toy grammar gap · check: level · covers: none
""",
    "ids.lock": """# every id the toy pack ever had
CD001
CD002
CD003
CD004
CD005
CD006
CHK01
CHK02
F01
F02
FN001
FN002
G01
G02
G03
G04
H01
OR01
S01
TG001
XL001
XL002
XL003
XL004   # the newest
""",
}


def pack_files(changes: Mapping[str, str] = MappingProxyType({})) -> Dict[str, str]:
    """The invented pack's files, those of `changes` in place of or beside its own."""
    return {**FILES, **changes}


def replaced(name: str, old: str, new: str) -> Dict[str, str]:
    """The invented pack with `old` (there once) as `new` in the file `name`."""
    assert FILES[name].count(old) == 1, f"{old!r} is in {name} {FILES[name].count(old)} times"
    return pack_files({name: FILES[name].replace(old, new)})


def under(files: Mapping[str, str], code: str = "tt") -> Dict[str, str]:
    """The files as a type's `packs/` folder carries them."""
    return {f"{code}/{name}": text for name, text in files.items()}


# A pack that starts from nothing, leaves out A1+, B1+ and B2+, and ends above C2. Its ids have four digits.
LADDER = ("A0", "A1", "A2", "A2+", "B1", "B2", "C1", "C2", "C2+")


def ladder_files(code: str = "tt", halves: Tuple[str, ...] = LADDER) -> Dict[str, str]:
    """An invented pack of the half-levels `halves`: at the nth of them the grammar item G100n, the can-dos CD100n (reading)
    and CD101n (speaking), the typical error XL100n and one step that teaches them."""
    names = {half: f"levels/{half.lower().replace('+', 'plus')}.md" for half in halves}
    whole = {half: half.rstrip("+") for half in halves}
    places = list(enumerate(halves))
    ids = [f"{kind}{n}" for n, _ in places for kind in ("G100", "CD100", "CD101", "XL100")]
    return {
        "pack.yaml": MANIFEST.replace("code: tt", f"code: {code}").replace("[testish, Testisch]", f"[{code}ish]"),
        "course_map.md": "".join(f"- G100{n} · toy item {half} · correct from {whole[half]}\n" for n, half in places),
        "registers.md": "- FG1: toy group one\n- TG001: toy genre one\n",
        **{names[half]: f"""- CD100{n} · read toy thing {half} · skill: reading · half: {half} · genres: TG001 · prompts: p1 a toy sign; p2 a toy page · uses: G100{n}
- CD101{n} · say toy thing {half} · skill: speaking · half: {half} · cells: FG1.{whole[half]} · prompts: p1 a toy desk; p2 a toy call
- G100{n} · toy item {half}
## Order inside the half-level
1. Toy step, G100{n} → CD100{n}, CD101{n}
""" for n, half in places},
        "l1/uk_ru.md": "".join(f"- XL100{n} · toy error {half} · item: none (toy list) · appears: {half} · correct from: "
                               f"{whole[half]}, prompt\n" for n, half in places),
        "checks.md": f"- CHK01 · a toy text · check: both · covers: {', '.join(f'CD100{n}' for n, _ in places)}\n",
        "ids.lock": "".join(f"{id_}\n" for id_ in (*ids, "CHK01", "TG001"))}
