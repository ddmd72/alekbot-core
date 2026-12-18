"""A language's course pack (alek-ops `designs/learning_cycle_plan.md` unit Ю1) and what it seeds into a Learning project.
Pure: stdlib and domain, no I/O (the loader reads the files, a service or a script writes the project's).

A pack is `src/skills/projects/types/learning/packs/<code>/`: `pack.yaml` (the language it serves, the names a learner's
profile may give that language, and the phrase stages) and `course_map.md` (the course map, `course_map`). A Learning
project gets the pack of its language, so a language with no pack gets no map and its project works as before.

Which pack: the pack lists the names its language goes by (case folded), and a pack serves a project when the
profile's whole `language` field, case and surrounding spaces ignored, is one of them (`pack_for_language`). A field
that says more ("Portuguese (close to Spanish)") selects nothing: a seed cannot be undone, so a word of a longer
text never picks a pack; the one-off script's `--pack` names a pack explicitly. Two packs claiming one name are refused
at load.

What a pack seeds (`seed_course`), into a project that holds no `course_map.md` yet: the map as `course_map.md`, the
targets registry's file (its heading line naming the fields, as a module skeleton's registry file does) when it is
absent, and the pack's phrase stages as topics of `topics.md`, each stage a topic and its blocks in the pack's order,
the first stage first: a block already held (its topic and name, case and spaces ignored) is not added again, so a seed
that stopped half way and runs again adds only what is missing. A project's own topics stay as they are.

The module holds the pack, its stage and the seed on purpose (one concept), waiving the one-public-class rule.

Public interface:
    PACK_FILE, PackStage, CoursePack, CourseSeed
    parse_course_pack(code, raw, map_text) -> CoursePack     TemplateError naming the field at fault
    pack_for_language(packs, language) -> Optional[CoursePack]
    check_pack_names(packs)                                  TemplateError when two packs claim one name
    targets_heading(targets) -> str
    seed_course(pack, template, files, log_text, today) -> CourseSeed
"""
import re
from dataclasses import dataclass
from datetime import date
from typing import Any, Dict, Final, List, Mapping, Optional, Sequence, Tuple

from .course_map import COURSE_MAP_FILE, CourseMapError, parse_course_map
from .project_fold_inputs import next_free_id
from .project_registry import RecordEdit, RecordOp, apply_record_edit, read_registry
from .project_template import (
    BLOCK_NAME_FIELD,
    BLOCK_PLAN_FIELD,
    BLOCK_TOPIC_FIELD,
    FIELD_SEPARATOR,
    LedgerFile,
    ProjectTemplate,
    RegistryRole,
    TemplateError,
    breaks_fields,
)

PACK_FILE: Final[str] = "pack.yaml"
_CODE = re.compile(r"[a-z]{2,3}(?:-[a-z]{2,4})?")
_WORD = re.compile(r"\w+")
_PACK_KEYS = frozenset({"language", "names", "stages"})
_STAGE_KEYS = frozenset({"topic", "blocks"})
_OPEN_PLAN = "open"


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


@dataclass(frozen=True)
class CourseSeed:
    """What a seed writes, by path relative to the project's folder (only the files it changes or creates), and how many
    blocks it added to topics.md."""

    files: Mapping[str, str]
    blocks_added: int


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


def pack_for_language(packs: Sequence[CoursePack], language: str) -> Optional[CoursePack]:
    """The pack serving a profile's `language`: the pack one of whose names is the whole field, case folded and its
    spaces normalised; None when no pack serves it (a field that says more than the name included)."""
    wanted = " ".join((language or "").split()).casefold()
    return next((p for p in packs if wanted in p.names), None) if wanted else None


def targets_heading(targets: LedgerFile) -> str:
    """The first line of a new targets file: a `#` heading naming the record's fields in order (the registry reader
    reads a `#` line as no record), so the model learns the line's shape from the file."""
    return f"# {targets.id_prefix}<n>{FIELD_SEPARATOR}" + FIELD_SEPARATOR.join(f.name for f in targets.fields) + "\n"


def _name_key(text: str) -> str:
    return " ".join(text.split()).casefold()


def seed_course(pack: CoursePack, template: ProjectTemplate, files: Mapping[str, str], log_text: str,
                today: date) -> CourseSeed:
    """What seeding `pack` into a Learning project writes (module docstring); `files` are the project's current texts
    by relative path, an absent file read as missing. Nothing at all when the project already holds a course map.
    TemplateError when the template holds no topics registry or a block line does not write."""
    if files.get(COURSE_MAP_FILE):
        return CourseSeed({}, 0)
    blocks = next(iter(template.ledgers_with_role(RegistryRole.BLOCKS)), None)
    if blocks is None:
        raise TemplateError("the project keeps no topics registry to seed the phrase stages into")
    out: Dict[str, str] = {}
    topics_text = files.get(blocks.path, "")
    held = {(_name_key(r.fields.get(BLOCK_TOPIC_FIELD, "")), _name_key(r.fields.get(BLOCK_NAME_FIELD, "")))
            for r in read_registry(topics_text, blocks) if r.fields is not None}
    added = 0
    for stage in pack.stages:
        for name in stage.blocks:
            if (_name_key(stage.topic), _name_key(name)) in held:
                continue
            record_id = next_free_id(template, blocks, topics_text, log_text)
            edit = RecordEdit(RecordOp.ADD, record_id, {BLOCK_TOPIC_FIELD: stage.topic, BLOCK_NAME_FIELD: name,
                                                        BLOCK_PLAN_FIELD: _OPEN_PLAN})
            topics_text, violations = apply_record_edit(topics_text, blocks, edit, today)
            if violations:
                raise TemplateError(f"{blocks.path}: the block {name!r} does not write: {violations[0].detail}")
            held.add((_name_key(stage.topic), _name_key(name)))
            added += 1
    if added:
        out[blocks.path] = topics_text
    targets = next(iter(template.ledgers_with_role(RegistryRole.TARGETS)), None)
    if targets is not None and not files.get(targets.path):
        out[targets.path] = targets_heading(targets)
    out[COURSE_MAP_FILE] = pack.map_text
    return CourseSeed(out, added)
