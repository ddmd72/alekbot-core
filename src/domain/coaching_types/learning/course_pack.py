"""A language's course pack (alek-ops `designs/learning_cycle_plan.md` unit Ю1). Pure: stdlib and domain, no I/O (the
host's template loader reads the files as plain text, composition parses them).

A pack is a folder `src/skills/projects/types/learning/packs/<code>/`, in one of two layouts (COACHING_PLATFORM_RFC §5.6.4,
§13 P16b: the parser reads both, so that it is deployed before the content changes):
- **the first**, `pack.yaml` (the language it serves, the names it goes by and the phrase stages) and `course_map.md`
  (the course map, `course_map`), parsed here to a `CoursePack`: no shipped pack is in it any more;
- **the records**, whose manifest carries `code`, `version` and `layers` and whose files `pack_parse` lists, parsed there
  to a `Pack`.
A folder is one or the other, never read half: any file or manifest key of the record layout makes it a pack of records,
which then needs every file and key of it and takes none of the first layout's own (`language`, `stages`).

A Learning pack lists the names its language goes by (case folded); two packs claiming one name are refused.
Nothing seeds a project from a pack (COACHING_PLATFORM_RFC §6.3 P5b2). The host's loader carries the type's `packs/`
folder as plain text (`TypePackage.pack_files`); the upload command parses a folder with `parse_packs` and refuses
one that does not parse, and the main service reads what it stored (decisions/coaching_packs_in_firestore.md).

The module holds the pack and its stage on purpose (one concept), waiving the one-public-class rule.

Public interface:
    PACK_FILE, PackStage, CoursePack
    parse_course_pack(code, raw, map_text) -> CoursePack     TemplateError naming the field at fault
    check_pack_names(packs)                                  TemplateError when two packs claim one name
    AnyPack                                                  a pack of either layout: `code` and `names`
    parse_packs(files, load) -> Tuple[AnyPack, ...]          every pack of a `packs/` folder's text files, by code
"""
import re
from dataclasses import dataclass
from typing import Any, Callable, Dict, Final, List, Mapping, Sequence, Tuple, Union

from .course_map import COURSE_MAP_FILE, CourseMapError, parse_course_map
from .pack import Pack
from .pack_parse import PACK_FILE, RECORD_KEYS, is_record_file, parse_pack
from .vocabulary import SKILLS
from ...project_template import FIELD_SEPARATOR, TemplateError, breaks_fields

_CODE = re.compile(r"[a-z]{2,3}(?:-[a-z]{2,4})?")
_WORD = re.compile(r"\w+")
_PACK_KEYS = frozenset({"language", "names", "stages"})
_STAGE_KEYS = frozenset({"topic", "blocks"})
_FIRST_LAYOUT: Final[Tuple[str, ...]] = (PACK_FILE, COURSE_MAP_FILE)


@dataclass(frozen=True)
class PackStage:
    """One phrase stage: the topic it becomes in topics.md and its blocks' names, in the order they are worked."""

    topic: str
    blocks: Tuple[str, ...]


@dataclass(frozen=True)
class CoursePack:
    """A language's pack: its folder's code, the language as the pack names it, the names a profile may give it
    (case folded), its map's text and its phrase stages, the first stage first."""

    code: str
    language: str
    names: Tuple[str, ...]
    map_text: str
    stages: Tuple[PackStage, ...]


AnyPack = Union[CoursePack, Pack]


def _text(value: Any, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise TemplateError(f"{where}: a non-empty text")
    return " ".join(value.split())


def _field_text(value: Any, where: str) -> str:
    text = _text(value, where)
    if breaks_fields(text):
        raise TemplateError(f"{where}: {text!r} holds the field separator {FIELD_SEPARATOR.strip()!r}")
    return text


def parse_course_pack(code: str, raw: Any, map_text: str) -> CoursePack:
    """The pack of folder `code` from its loaded `pack.yaml` mapping and its `course_map.md` text; TemplateError naming
    the field at fault (unknown keys are refused, so a typo never passes silently)."""
    if not _CODE.fullmatch(code):
        raise TemplateError(f"packs/{code}: a pack folder is a language code (es, pt-br)")
    if not isinstance(raw, Mapping):
        raise TemplateError(f"{PACK_FILE}: a mapping")
    unknown = set(raw) - _PACK_KEYS
    if unknown:
        raise TemplateError(f"{PACK_FILE}: unknown keys {sorted(unknown)}; known: {sorted(_PACK_KEYS)}")
    language = _text(raw.get("language"), f"{PACK_FILE}.language")
    names_raw = raw.get("names")
    if not isinstance(names_raw, list) or not names_raw:
        raise TemplateError(f"{PACK_FILE}.names: a list of the names the language goes by")
    names: List[str] = []
    for index, name in enumerate(names_raw):
        word = _text(name, f"{PACK_FILE}.names[{index}]").casefold()
        if not _WORD.fullmatch(word):
            raise TemplateError(f"{PACK_FILE}.names[{index}]: one word, {word!r} is not")
        if word not in names:
            names.append(word)
    stages_raw = raw.get("stages")
    if not isinstance(stages_raw, list) or not stages_raw:
        raise TemplateError(f"{PACK_FILE}.stages: a list of the phrase stages, the first stage first")
    stages: List[PackStage] = []
    for index, stage in enumerate(stages_raw):
        where = f"{PACK_FILE}.stages[{index}]"
        if not isinstance(stage, Mapping) or set(stage) - _STAGE_KEYS:
            raise TemplateError(f"{where}: a mapping of {sorted(_STAGE_KEYS)}")
        blocks_raw = stage.get("blocks")
        if not isinstance(blocks_raw, list) or not blocks_raw:
            raise TemplateError(f"{where}.blocks: a list of the stage's block names")
        stages.append(PackStage(_field_text(stage.get("topic"), f"{where}.topic"),
                                tuple(_field_text(b, f"{where}.blocks[{n}]") for n, b in enumerate(blocks_raw))))
    try:
        parse_course_map(map_text)
    except CourseMapError as e:
        raise TemplateError(f"packs/{code}/{COURSE_MAP_FILE}: {e}") from e
    return CoursePack(code, language, tuple(names), map_text, tuple(stages))


def check_pack_names(packs: Sequence[AnyPack]) -> None:
    """TemplateError when two packs claim one name: a profile's language would then match both."""
    owner: Dict[str, str] = {}
    for pack in packs:
        for name in pack.names:
            if name in owner and owner[name] != pack.code:
                raise TemplateError(f"packs/{pack.code}/{PACK_FILE}.names: {name!r} is already a name of the "
                                    f"{owner[name]} pack")
            owner[name] = pack.code


def _parse_one(code: str, files: Mapping[str, str], load: Callable[[str, str], Any]) -> AnyPack:
    records = any(is_record_file(name) for name in files)
    for name in (PACK_FILE,) if records else (COURSE_MAP_FILE, PACK_FILE):
        if name not in files:
            raise TemplateError(f"packs/{code}/{name}: missing")
    where = f"packs/{code}/{PACK_FILE}"
    try:
        manifest = load(files[PACK_FILE], where)
        if records or (isinstance(manifest, Mapping) and set(manifest) & RECORD_KEYS):
            if not _CODE.fullmatch(code) or not isinstance(manifest, Mapping):
                raise TemplateError("a mapping, in a folder named by its language code (es, pt-br)")
        else:
            return parse_course_pack(code, manifest, files[COURSE_MAP_FILE])
    except TemplateError as e:
        raise TemplateError(f"{where}: {e}") from e
    return parse_pack(code, manifest, files, SKILLS)


def parse_packs(files: Mapping[str, str], load: Callable[[str, str], Any]) -> Tuple[AnyPack, ...]:
    """Every pack of a type's `packs/` folder, by code, each in its layout (module docstring): `files` is the folder's
    text files by path relative to it (`es/pack.yaml`), `load(text, where)` the host's YAML reader (it raises
    TemplateError naming `where`). A file neither layout has, a missing one, a pack that does not parse and two packs
    claiming one name raise TemplateError naming the file."""
    by_code: Dict[str, Dict[str, str]] = {}
    for path in sorted(files):
        code, _, name = path.partition("/")
        if name not in _FIRST_LAYOUT and not is_record_file(name):
            raise TemplateError(f"packs/{path}: unknown file in a project package; known: {list(_FIRST_LAYOUT)} and the "
                                "record layout's files")
        by_code.setdefault(code, {})[name] = files[path]
    packs = [_parse_one(code, pack_files, load) for code, pack_files in by_code.items()]
    check_pack_names(packs)
    return tuple(packs)
