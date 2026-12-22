"""The project type and module packages shipped under `src/skills/projects/` (PROJECT_CHANNELS_RFC §5.7, "Packages"):
every shipped package loads and composes with every module, the loaded data equals the domain fixtures the fold core
is tested with, the skeletons pass the domain checks, and a broken package fails startup naming its file."""
import shutil
from datetime import date
from pathlib import Path
from typing import Callable, Dict, List, Mapping, Tuple

import pytest

from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
from src.domain.project_composition import (
    HANDOFF_HEADING,
    NEXT_STEP_HEADING,
    ParamValue,
    parse_module_spec,
    parse_type_pack,
)
from src.domain.project import AttachedModule
from src.domain.project_files import creation_files
from src.domain.project_fold import check_state
from src.domain.project_registry import RecordEdit, RecordOp, RegistryInput, apply_registries, check_registry
from src.domain.project_template import FieldKind, ProjectTemplate, ProjectType, RegistryRole, TemplateError
from tests.unit.domain.project_type_fixtures import (
    AREA,
    AREA_TEMPLATE,
    CATALOGUE,
    GOAL,
    GOAL_TEMPLATE,
    LEARNING,
)

SHIPPED = load_project_packages(PROJECT_PACKAGES_ROOT)
# The types that take every module and start each project with a catalogue (the composition tables below run over
# these).
TYPES = (ProjectType.GOAL, ProjectType.AREA)
# Every shipped type package: Learning refuses the learning module (`project_composition.REFUSED_MODULES`) and starts
# with no module, so it stays out of TYPES' tables.
SHIPPED_TYPES = TYPES + (ProjectType.LEARNING,)
# Each type with no module, each module alone, and both (a catalogue under a kind the type expects, or a free one).
MODULE_SETS: Dict[str, Tuple[Tuple[str, Mapping[str, object]], ...]] = {
    "none": (),
    "catalogue": (("catalogue", {"kind": "items", "fields": ("role",)}),),
    "learning": (("learning", {}),),
    "both": (("catalogue", {"kind": "items"}), ("learning", {})),
}


def _copy(tmp_path: Path) -> Path:
    root = tmp_path / "projects"
    shutil.copytree(PROJECT_PACKAGES_ROOT, root)
    for text_file in [*root.glob("*/*/SKILL.md"), *root.glob("*/*/FOLD.md"), *root.glob("*/*/AGENT.md")]:
        text_file.unlink()   # the text files are drafted in parallel; these tests own their presence
    return root


# --- the shipped packages ----------------------------------------------------------------------------------------------

def test_every_shipped_package_loads():
    assert set(SHIPPED.types) == set(SHIPPED_TYPES)
    assert set(SHIPPED.modules) == {"catalogue", "learning"}
    for project_type in SHIPPED_TYPES:
        assert set(SHIPPED.types[project_type].skeleton) == {"state.md", "log.md", "rules.md"}
    assert set(SHIPPED.modules["learning"].skeleton) == {"review.md", "mistakes.md"}
    assert set(SHIPPED.modules["catalogue"].skeleton) == {"{kind}.md"}


def test_every_shipped_text_file_is_present_and_not_empty():
    for project_type in TYPES:
        package = SHIPPED.types[project_type]
        assert package.skill_text.strip() and package.fold_text.strip(), project_type
    for name in ("catalogue", "learning"):
        package = SHIPPED.modules[name]
        assert package.agent_text.strip() and package.fold_text.strip(), name


@pytest.mark.parametrize("loaded, fixture", [
    (lambda: SHIPPED.types[ProjectType.GOAL].pack, lambda: parse_type_pack(GOAL)),
    (lambda: SHIPPED.types[ProjectType.AREA].pack, lambda: parse_type_pack(AREA)),
    (lambda: SHIPPED.modules["catalogue"].spec, lambda: parse_module_spec(CATALOGUE)),
    (lambda: SHIPPED.modules["learning"].spec, lambda: parse_module_spec(LEARNING)),
], ids=["goal", "area", "catalogue", "learning"])
def test_the_shipped_data_equals_the_domain_fixture(loaded: Callable[[], object], fixture: Callable[[], object]):
    assert loaded() == fixture()


def test_the_composed_templates_equal_the_fixture_templates():
    goal = SHIPPED.compose("demo-project", ProjectType.GOAL,
                           [("catalogue", {"kind": "characters", "fields": ("role",)}), ("learning", {})])
    area = SHIPPED.compose("demo-project", "area", [("catalogue", {"kind": "sources"})])
    assert goal == GOAL_TEMPLATE
    assert area == AREA_TEMPLATE


@pytest.mark.parametrize("modules", list(MODULE_SETS), ids=list(MODULE_SETS))
@pytest.mark.parametrize("project_type", TYPES, ids=[t.value for t in TYPES])
def test_every_type_composes_with_every_module_set(project_type: ProjectType, modules: str):
    template = SHIPPED.compose("demo-project", project_type, list(MODULE_SETS[modules]))
    attached = {name for name, _ in MODULE_SETS[modules]}
    headings = template.headings()
    assert headings[-1] == HANDOFF_HEADING
    tail = [NEXT_STEP_HEADING, "Recurring mistakes", HANDOFF_HEADING] if "learning" in attached \
        else [NEXT_STEP_HEADING, HANDOFF_HEADING]
    assert list(headings[-len(tail):]) == tail
    assert ("items.md" in [ledger.path for ledger in template.ledgers]) is ("catalogue" in attached)
    assert bool(template.ledgers_with_role(RegistryRole.REVIEW)) is ("learning" in attached)


def test_an_expected_catalogue_takes_the_type_prefix():
    area = SHIPPED.compose("demo-project", ProjectType.AREA,
                           [("catalogue", {"kind": "glossary"}), ("catalogue", {"kind": "sources"}), ("learning", {})])
    assert [(ledger.path, ledger.id_prefix) for ledger in area.ledgers_with_role(RegistryRole.CATALOGUE)] == [
        ("glossary.md", "GL"), ("sources.md", "SR")]


@pytest.mark.parametrize("project_type", TYPES, ids=[t.value for t in TYPES])
def test_the_skeleton_state_passes_under_its_bare_template(project_type: ProjectType):
    template = SHIPPED.compose("demo-project", project_type)
    assert check_state(SHIPPED.types[project_type].skeleton["state.md"], template) == []


def _registry_skeletons(own_fields: Tuple[str, ...]) -> Tuple[ProjectTemplate, Dict[str, str]]:
    """A Goal with a catalogue of `items` (with those own fields) and Learning, and the module skeletons' registry
    files under their composed paths, the catalogue's placeholders filled as an attach fills them."""
    params: Dict[str, ParamValue] = {"kind": "items", "fields": own_fields} if own_fields else {"kind": "items"}
    template = SHIPPED.compose("demo-project", ProjectType.GOAL, [("catalogue", params), ("learning", {})])
    files = dict(SHIPPED.modules["learning"].skeleton)
    catalogue = template.ledgers_with_role(RegistryRole.CATALOGUE)[0]
    text = SHIPPED.modules["catalogue"].skeleton["{kind}.md"].replace("{prefix}", catalogue.id_prefix)
    files[catalogue.path] = (text.replace("{fields}", " · ".join(own_fields)) if own_fields
                             else text.replace(" · {fields}", ""))
    return template, files


@pytest.mark.parametrize("own_fields", [("role",), ()], ids=["own-fields", "no-own-fields"])
def test_each_registry_skeleton_heading_names_the_record_fields_in_order(own_fields: Tuple[str, ...]):
    template, files = _registry_skeletons(own_fields)
    for ledger in template.registries():
        first, *rest = files[ledger.path].split("\n")
        assert first.startswith("# ") and rest == [""], ledger.path
        assert first[2:].split(" · ") == [f"{ledger.id_prefix}<n>", *(spec.name for spec in ledger.fields)]


@pytest.mark.parametrize("own_fields", [("role",), ()], ids=["own-fields", "no-own-fields"])
def test_the_registry_skeletons_pass_the_module_checks(own_fields: Tuple[str, ...]):
    """The heading line is not a record: the checks pass, the fold keeps it (no quarantine, no warning) and its
    first added record lands after it."""
    template, files = _registry_skeletons(own_fields)
    for ledger in template.registries():
        assert check_registry(files[ledger.path], ledger) == [], ledger.path
    edits = [RecordEdit(RecordOp.ADD, f"{ledger.id_prefix}1",
                        {next(s.name for s in ledger.fields if s.kind is FieldKind.TEXT): "Entry one"})
             for ledger in template.registries()]
    result = apply_registries(template, {path: RegistryInput(current=text) for path, text in files.items()}, edits,
                              date(2026, 11, 2))
    assert (result.violations, result.warnings, result.log_lines) == ((), (), ())
    for ledger in template.registries():
        lines = result.texts[ledger.path].split("\n")
        assert lines[0] == files[ledger.path].split("\n")[0], ledger.path
        assert lines[1].startswith(f"{ledger.id_prefix}1 · "), ledger.path
        assert [record_id for record_id, _ in result.records[ledger.path]] == [f"{ledger.id_prefix}1"]


def test_an_unknown_type_or_module_is_refused_with_the_known_ones():
    with pytest.raises(TemplateError, match="known: \\['area', 'goal', 'learning'\\]"):
        SHIPPED.compose("demo-project", "work")
    with pytest.raises(TemplateError, match="known: \\['area', 'goal', 'learning'\\]"):
        SHIPPED.compose("demo-project", "not-a-type")
    with pytest.raises(TemplateError, match="known: \\['catalogue', 'learning'\\]"):
        SHIPPED.compose("demo-project", ProjectType.GOAL, [("register", {})])


# --- text files -------------------------------------------------------------------------------------------------------

def test_absent_text_files_read_as_empty(tmp_path):
    packages = load_project_packages(_copy(tmp_path))
    for package in packages.types.values():
        assert (package.skill_text, package.fold_text) == ("", "")
    for module in packages.modules.values():
        assert (module.agent_text, module.fold_text) == ("", "")


def test_present_text_files_are_carried_whole(tmp_path):
    root = _copy(tmp_path)
    (root / "types/goal/SKILL.md").write_text("Skill line one.\n", encoding="utf-8")
    (root / "types/goal/FOLD.md").write_text("Fold line one.\n", encoding="utf-8")
    (root / "modules/learning/AGENT.md").write_text("Agent line one.\n", encoding="utf-8")
    (root / "modules/learning/FOLD.md").write_text("Fold rule one.\n", encoding="utf-8")
    packages = load_project_packages(root)
    goal, learning = packages.types[ProjectType.GOAL], packages.modules["learning"]
    assert (goal.skill_text, goal.fold_text) == ("Skill line one.\n", "Fold line one.\n")
    assert (learning.agent_text, learning.fold_text) == ("Agent line one.\n", "Fold rule one.\n")
    assert packages.types[ProjectType.AREA].skill_text == ""


def test_a_types_packs_and_coaching_folders_are_carried_as_plain_text_and_parsed_by_none_of_the_host(tmp_path):
    root = _copy(tmp_path)
    shutil.rmtree(root / "types/learning/coaching")          # the shipped data is the next test's
    (root / "types/learning/coaching").mkdir()
    (root / "types/learning/coaching/steps.yaml").write_text("not: [parsed", encoding="utf-8")
    (root / "types/learning/packs/xx").mkdir()
    (root / "types/learning/packs/xx/anything.txt").write_text("plain text\n", encoding="utf-8")
    packages = load_project_packages(root)
    learning, goal = packages.types[ProjectType.LEARNING], packages.types[ProjectType.GOAL]
    assert learning.coaching_files == {"steps.yaml": "not: [parsed"}
    assert learning.pack_files["xx/anything.txt"] == "plain text\n"
    shipped = root / "types/learning/packs/es/pack.yaml"
    assert learning.pack_files["es/pack.yaml"] == shipped.read_text(encoding="utf-8")
    assert (goal.pack_files, goal.coaching_files) == ({}, {})


def test_the_shipped_coaching_data_is_carried_whole_and_neither_its_text_nor_its_absence_refuses_the_load(tmp_path):
    root = _copy(tmp_path)
    folder = root / "types/learning/coaching"
    on_disk = {p.relative_to(folder).as_posix(): p.read_text(encoding="utf-8") for p in folder.rglob("*") if p.is_file()}
    assert "vocabulary.yaml" in on_disk
    assert load_project_packages(root).types[ProjectType.LEARNING].coaching_files == on_disk
    (folder / "vocabulary.yaml").write_text("attributes: [", encoding="utf-8")
    assert load_project_packages(root).types[ProjectType.LEARNING].coaching_files["vocabulary.yaml"] == "attributes: ["
    shutil.rmtree(folder)
    assert load_project_packages(root).types[ProjectType.LEARNING].coaching_files == {}


def test_the_common_text_is_read_whole_and_reads_as_empty_without_its_file(tmp_path):
    root = _copy(tmp_path)
    (root / "common/SKILL.md").write_text("Common line one.\n", encoding="utf-8")
    assert load_project_packages(root).common_text == "Common line one.\n"
    shutil.rmtree(root / "common")
    assert load_project_packages(root).common_text == ""


def test_the_shipped_common_text_is_present_and_carried_by_every_type():
    common = SHIPPED.common_text
    assert common.strip()
    for project_type in TYPES:
        assert common.strip() in SHIPPED.skill_text(project_type)
        assert common.strip() not in SHIPPED.types[project_type].skill_text


def test_dot_entries_and_plain_files_beside_packages_are_skipped(tmp_path):
    root = _copy(tmp_path)
    (root / "types/README.md").write_text("x", encoding="utf-8")
    (root / "types/.cache").mkdir()
    (root / "types/goal/.DS_Store").write_bytes(b"\x00\xff")
    (root / "types/goal/skeleton/.gitkeep").write_text("", encoding="utf-8")
    (root / "types/goal/skeleton/.hidden").mkdir()
    (root / "types/goal/skeleton/.hidden/notes.md").write_text("x", encoding="utf-8")
    (root / "types/goal/skeleton/topics").mkdir()
    (root / "types/goal/skeleton/topics/hub.md").write_text("# Hub\n", encoding="utf-8")
    packages = load_project_packages(root)
    assert set(packages.types) == set(SHIPPED_TYPES)
    assert set(packages.types[ProjectType.GOAL].skeleton) == {"state.md", "log.md", "rules.md", "topics/hub.md"}


def test_a_module_needs_no_skeleton_and_no_module_is_needed(tmp_path):
    root = _copy(tmp_path)
    shutil.rmtree(root / "modules/catalogue")
    # The shipped types start every project with a materials catalogue: without that module they fail, naming it.
    with pytest.raises(TemplateError, match="no module 'catalogue'"):
        load_project_packages(root)
    for project_type in TYPES:                     # a type that starts with no module needs none
        template = root / "types" / project_type.value / "template.yaml"
        text = template.read_text(encoding="utf-8")
        assert "\nstart_modules:" in text
        template.write_text(text[:text.index("\nstart_modules:") + 1], encoding="utf-8")
    learning = root / "types" / ProjectType.LEARNING.value / "template.yaml"
    assert "start_modules:" not in learning.read_text(encoding="utf-8")   # Learning starts with no module as shipped
    shutil.rmtree(root / "modules/learning/skeleton")
    assert load_project_packages(root).modules["learning"].skeleton == {}
    shutil.rmtree(root / "modules/learning")
    packages = load_project_packages(root)
    assert packages.modules == {} and set(packages.types) == set(SHIPPED_TYPES)


# --- a broken package fails startup naming its file -------------------------------------------------------------------

def _edit(path: str, old: str, new: str) -> Callable[[Path], List[str]]:
    def apply(root: Path) -> List[str]:
        target = root / path
        text = target.read_text(encoding="utf-8")
        assert old in text
        target.write_text(text.replace(old, new, 1), encoding="utf-8")
        return [path]
    return apply


def _write(path: str, data: bytes, named: str = "") -> Callable[[Path], List[str]]:
    def apply(root: Path) -> List[str]:
        (root / path).write_bytes(data)
        return [named or path]
    return apply


def _remove(path: str, named: str = "") -> Callable[[Path], List[str]]:
    def apply(root: Path) -> List[str]:
        target = root / path
        shutil.rmtree(target) if target.is_dir() else target.unlink()
        return [named or path]
    return apply


def _link(path: str) -> Callable[[Path], List[str]]:
    def apply(root: Path) -> List[str]:
        (root / path).symlink_to(root / "types/goal/template.yaml")
        return [path]
    return apply


def _empty_types(root: Path) -> List[str]:
    shutil.rmtree(root / "types")
    (root / "types").mkdir()
    return ["types"]


BROKEN: Dict[str, Callable[[Path], List[str]]] = {
    "yaml syntax": _edit("types/goal/template.yaml", "max_items: 20", "max_items: [20"),
    "key written twice": _edit("types/goal/template.yaml", "max_chars: 12000", "max_chars: 12000\nmax_chars: 9000"),
    "unknown pack field": _edit("types/area/template.yaml", "brief_heading:", "brief_title:"),
    "bad module field": _edit("modules/learning/module.yaml", "brings_due: true", "brings_due: yes-please"),
    "type folder mismatch": _edit("types/goal/template.yaml", "type: goal", "type: case"),
    "module folder mismatch": _edit("modules/learning/module.yaml", "name: learning", "name: review"),
    "unknown top file": _write("types/goal/NOTES.md", b"x"),
    "symlink at the top": _link("modules/learning/FOLD.md"),
    "symlink in a skeleton": _link("types/area/skeleton/extra.md"),
    "not utf-8 text": _write("types/goal/FOLD.md", b"\xff\xfe\x00"),
    "not utf-8 skeleton": _write("modules/learning/skeleton/review.md", b"\xff\xfe\x00"),
    "unknown common file": _write("common/NOTES.md", b"x"),
    # A type's own data folders are carried as text (COACHING_PLATFORM_RFC §6.2 row 1): what the loader refuses there
    # is what it refuses in a skeleton.
    "not utf-8 pack file": _write("types/learning/packs/es/course_map.md", b"\xff\xfe\x00"),
    "symlink in the packs": _link("types/learning/packs/es/extra.md"),
    "not utf-8 common text": _write("common/SKILL.md", b"\xff\xfe\x00"),
    "template missing": _remove("types/area/template.yaml"),
    "module file missing": _remove("modules/catalogue/module.yaml"),
    "skeleton state missing": _remove("types/goal/skeleton/state.md"),
    "skeleton state off its template": _edit("types/area/skeleton/state.md", "## Ideas\n", "## Idea list\n"),
    "types folder missing": _remove("types"),
    "modules folder missing": _remove("modules"),
    "no type package": _empty_types,
    "start module unknown": _edit("types/goal/template.yaml", "  - name: catalogue", "  - name: catalog"),
    "start module parameter unknown": _edit("types/area/template.yaml", "params: {kind: materials,",
                                            "params: {genre: x, kind: materials,"),
    # A ledger's rules are resolved from the type's code (COACHING_PLATFORM_RFC §7.1 rule 7): a name the type's rules
    # module does not hold, a code naming no type package, and rules with no code refuse startup.
    "ledger rules unknown": _edit("types/learning/template.yaml", "    rules: words\n", "    rules: sentences\n"),
    "type code unknown": _edit("types/learning/template.yaml", "code: learning\n", "code: nosuch\n"),
    "type code not a package name": _edit("types/learning/template.yaml", "code: learning\n", "code: ../learning\n"),
    "ledger rules without a code": _edit("types/learning/template.yaml", "code: learning\n", ""),
    # A type's own record tools (COACHING_PLATFORM_RFC §6.2 row 9): a declaration that does not parse names the file;
    # one that clashes with a general tool names the types folder.
    "tools not parsed": _edit("types/learning/template.yaml", "learner_record: [words, blocks]",
                              "learner_record: [sentences]"),
    "tools clash": lambda root: [*_edit("types/learning/template.yaml", "learner_record: [words, blocks]",
                                        "catalogue: [words]")(root)[:0], "types"],
    # A module whose prefix collides with a pack's: both files are named.
    "composition refused": lambda root: [*_edit("modules/learning/module.yaml", "id_prefix: M\n",
                                                "id_prefix: MS\n")(root), "types/goal/template.yaml"],
}


@pytest.mark.parametrize("breaks", list(BROKEN.values()), ids=list(BROKEN))
def test_a_broken_package_fails_naming_its_file(tmp_path, breaks: Callable[[Path], List[str]]):
    root = _copy(tmp_path)
    named = breaks(root)
    with pytest.raises(TemplateError) as raised:
        load_project_packages(root)
    for path in named:
        assert str(root / path) in str(raised.value)


def test_an_expected_kind_is_composed_at_load(tmp_path):
    """The free-kind sample composes; only the Area's expected `sources` catalogue collides (prefix `Q`), so the load
    fails on that one attachment."""
    root = _copy(tmp_path)
    _edit("types/area/template.yaml", "sources: SR", "sources: QQ")(root)
    _edit("modules/learning/module.yaml", "id_prefix: Q\n", "id_prefix: QQ\n")(root)
    with pytest.raises(TemplateError, match="'kind': 'sources'"):
        load_project_packages(root)


# --- C2: the files a project starts with, over the shipped packages -------------------------------------------------

_C2_MODULES = {
    "none": [],
    "catalogue": [AttachedModule(name="catalogue", params={"kind": "people", "fields": ["role"]})],
    "learning": [AttachedModule(name="learning")],
    "both": [AttachedModule(name="catalogue", params={"kind": "people", "fields": ["role"]}),
             AttachedModule(name="learning")],
}


@pytest.mark.parametrize("modules", list(_C2_MODULES), ids=list(_C2_MODULES))
@pytest.mark.parametrize("project_type", TYPES, ids=[t.value for t in TYPES])
def test_the_creation_files_pass_the_state_and_registry_checks(project_type: ProjectType, modules: str):
    attached = _C2_MODULES[modules]
    template = SHIPPED.compose("demo-project", project_type, [(m.name, m.composition_params()) for m in attached])
    files = creation_files(SHIPPED, "demo-project", project_type.value, attached, template)
    assert check_state(files["projects/demo-project/state.md"], template) == []
    assert "projects/demo-project/rules.md" not in files
    for ledger in template.registries():
        assert check_registry(files[f"projects/demo-project/{ledger.path}"], ledger) == [], ledger.path


@pytest.mark.parametrize("module", sorted(SHIPPED.modules))
def test_every_shipped_module_brings_at_least_one_skeleton_file(module: str):
    assert SHIPPED.modules[module].skeleton


def test_a_catalogue_of_kind_rules_is_refused_by_the_composition():
    with pytest.raises(TemplateError, match="rules.md"):
        SHIPPED.compose("demo-project", ProjectType.GOAL, [("catalogue", {"kind": "rules"})])


def test_a_goal_closes_as_reached_or_dropped_and_an_area_as_closed():
    # The owner's close records where the work ended; an Area's `dormant` stays a pause he can wake (owner decision).
    assert SHIPPED.types[ProjectType.GOAL].pack.close_statuses == ("reached", "dropped")
    area = SHIPPED.types[ProjectType.AREA].pack
    assert (area.status_values, area.close_statuses) == (("active", "dormant", "closed"), ("closed",))
    assert "closed" in SHIPPED.compose("demo-project", "area", []).status_values


def test_the_learning_type_ships_its_text_files():
    package = SHIPPED.types[ProjectType.LEARNING]
    assert package.skill_text.strip() and package.fold_text.strip()


def test_the_learning_skeleton_state_passes_under_its_bare_template():
    template = SHIPPED.compose("demo-project", ProjectType.LEARNING)
    assert check_state(SHIPPED.types[ProjectType.LEARNING].skeleton["state.md"], template) == []


# --- a type's ledger rules are found from its code (COACHING_PLATFORM_RFC §6.2 row 11, §7.1 rule 7) -----------------

TOY_RULES_MODULE = "src.domain.coaching_types.toy.ledger_rules"
TOY_RAW = {"type": "goal", "code": "toy", "ledgers": [{"path": "items.md", "id_prefix": "IT", "rules": "items"},
                                                       {"path": "notes.md", "id_prefix": "NT"}]}


def _toy_types(tmp_path: Path, monkeypatch, **module_attrs) -> Path:
    """A types root holding one invented type package, `toy`, whose `ledger_rules` module is `module_attrs`."""
    import sys
    import types
    (tmp_path / "toy").mkdir()
    module = types.ModuleType(TOY_RULES_MODULE)
    for name, value in module_attrs.items():
        setattr(module, name, value)
    monkeypatch.setitem(sys.modules, TOY_RULES_MODULE, module)
    return tmp_path


def test_a_types_ledger_rules_are_taken_from_its_own_rules_module_by_name(tmp_path, monkeypatch):
    from src.adapters.filesystem_project_template_loader import with_ledger_rules
    rules = object()
    resolved = with_ledger_rules(TOY_RAW, _toy_types(tmp_path, monkeypatch, LEDGER_RULES={"items": rules}))
    assert "code" not in resolved and resolved["type"] == "goal"
    assert resolved["ledgers"][0] == {"path": "items.md", "id_prefix": "IT", "rules": rules}
    assert resolved["ledgers"][1] == TOY_RAW["ledgers"][1]
    assert TOY_RAW["ledgers"][0]["rules"] == "items"            # the loaded mapping is not changed in place


def test_a_pack_with_neither_code_nor_rules_comes_back_as_it_is():
    from src.adapters.filesystem_project_template_loader import with_ledger_rules
    raw = {"type": "goal", "ledgers": [{"path": "notes.md", "id_prefix": "NT"}]}
    assert with_ledger_rules(raw) is raw


@pytest.mark.parametrize("raw, module_attrs, message", [
    (TOY_RAW, {}, "holds no LEDGER_RULES mapping"),
    (TOY_RAW, {"LEDGER_RULES": ("items",)}, "holds no LEDGER_RULES mapping"),
    (TOY_RAW, {"LEDGER_RULES": {"other": object()}}, "'items' is not one of the rules of 'toy'"),
    ({**TOY_RAW, "code": "Toy"}, {"LEDGER_RULES": {}}, "'Toy' is not a type package"),
    ({**TOY_RAW, "code": "toy.x"}, {"LEDGER_RULES": {}}, "'toy.x' is not a type package"),
    ({**TOY_RAW, "code": "absent"}, {"LEDGER_RULES": {}}, "'absent' is not a type package"),
    ({**TOY_RAW, "code": 3}, {"LEDGER_RULES": {}}, "3 is not a type package"),
])
def test_rules_the_loader_cannot_find_refuse_startup_naming_the_field(tmp_path, monkeypatch, raw, module_attrs,
                                                                      message):
    from src.adapters.filesystem_project_template_loader import with_ledger_rules
    with pytest.raises(TemplateError, match=message):
        with_ledger_rules(raw, _toy_types(tmp_path, monkeypatch, **module_attrs))


def test_a_type_package_folder_without_a_rules_module_refuses_startup(tmp_path):
    from src.adapters.filesystem_project_template_loader import with_ledger_rules
    (tmp_path / "toy").mkdir()                                   # a folder, and no module of that name anywhere
    with pytest.raises(TemplateError, match="ledger_rules module does not import"):
        with_ledger_rules(TOY_RAW, tmp_path)


def test_rules_with_no_code_to_find_them_in_refuse_startup():
    from src.adapters.filesystem_project_template_loader import with_ledger_rules
    raw = {key: value for key, value in TOY_RAW.items() if key != "code"}
    with pytest.raises(TemplateError, match=r"pack.ledgers\[0\].rules: names rules, and the pack names no code"):
        with_ledger_rules(raw)
