"""A language's course pack (alek-ops `designs/learning_cycle_plan.md` unit Ю1). Pure: stdlib and domain, no I/O (the
host's template loader reads the files as plain text, composition parses them).

A pack is `src/skills/projects/types/learning/packs/<code>/`: `pack.yaml` (the language it serves, the names a learner's
profile may give that language, and the phrase stages) and `course_map.md` (the course map, `course_map`). A Learning
pack lists the names its language goes by (case folded); two packs claiming one name are refused at startup. Nothing
seeds a project from a pack any more: the seed, run by a Learning profile's write, went with the profile
(COACHING_PLATFORM_RFC §6.3 P5b2). The host's loader carries the type's `packs/` folder as plain text
(`TypePackage.pack_files`, generic since P8, §6.2 rows 1 and 10); composition parses it at startup with `parse_packs`
and refuses to start on a pack that does not parse. Learning's pack code (P16) reads them.

The module holds the pack and its stage on purpose (one concept), waiving the one-public-class rule.

Public interface:
    PACK_FILE, PackStage, CoursePack
    parse_course_pack(code, raw, map_text) -> CoursePack     TemplateError naming the field at fault
    check_pack_names(packs)                                  TemplateError when two packs claim one name
    parse_packs(files, load) -> Tuple[CoursePack, ...]        every pack of a `packs/` folder's text files, by code
"""
import re
from dataclasses import dataclass
from typing import Any, Callable, Dict, Final, List, Mapping, Sequence, Tuple

from .course_map import COURSE_MAP_FILE, CourseMapError, parse_course_map
from ...project_template import FIELD_SEPARATOR, TemplateError, breaks_fields

PACK_FILE: Final[str] = "pack.yaml"
_CODE = re.compile(r"[a-z]{2,3}(?:-[a-z]{2,4})?")
_WORD = re.compile(r"\w+")
_PACK_KEYS = frozenset({"language", "names", "stages"})
_STAGE_KEYS = frozenset({"topic", "blocks"})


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


def check_pack_names(packs: Sequence[CoursePack]) -> None:
    """TemplateError when two packs claim one name: a profile's language would then match both."""
    owner: Dict[str, str] = {}
    for pack in packs:
        for name in pack.names:
            if name in owner and owner[name] != pack.code:
                raise TemplateError(f"packs/{pack.code}/{PACK_FILE}.names: {name!r} is already a name of the "
                                    f"{owner[name]} pack")
            owner[name] = pack.code


def parse_packs(files: Mapping[str, str], load: Callable[[str, str], Any]) -> Tuple[CoursePack, ...]:
    """Every pack of a type's `packs/` folder, by code: `files` is the folder's text files by path relative to it
    (`es/pack.yaml`), `load(text, where)` the host's YAML reader (it raises TemplateError naming `where`). Each
    `<code>/` holds exactly `pack.yaml` and `course_map.md`; a file elsewhere or of another name, a missing one, a pack
    that does not parse and two packs claiming one name raise TemplateError naming the file."""
    by_code: Dict[str, Dict[str, str]] = {}
    for path in sorted(files):
        parts = path.split("/")
        if len(parts) != 2 or parts[1] not in (PACK_FILE, COURSE_MAP_FILE):
            raise TemplateError(f"packs/{path}: unknown file in a project package; known: "
                                f"{[PACK_FILE, COURSE_MAP_FILE]}")
        by_code.setdefault(parts[0], {})[parts[1]] = files[path]
    packs: List[CoursePack] = []
    for code, pack_files in by_code.items():
        for name in (COURSE_MAP_FILE, PACK_FILE):
            if name not in pack_files:
                raise TemplateError(f"packs/{code}/{name}: missing")
        where = f"packs/{code}/{PACK_FILE}"
        try:
            packs.append(parse_course_pack(code, load(pack_files[PACK_FILE], where), pack_files[COURSE_MAP_FILE]))
        except TemplateError as e:
            raise TemplateError(f"{where}: {e}") from e
    check_pack_names(packs)
    return tuple(packs)
