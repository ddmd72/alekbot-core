"""The catalogue tool's `member_word` flag (decision `project_catalogue_tool.md`): the model flags a member's word, code
stores the provenance `member`; only a real boolean true counts, and only the catalogue tool has the flag."""
import pytest

from src.domain.project_catalogue_write import MEMBER_PROVENANCE
from src.infrastructure.project_catalogue_tools import build_catalogue_declaration, build_learning_declaration
from tests.unit.domain.test_project_catalogue_write import FELT, LATER, MATERIALS_HEAD, TEMPLATE, _write


def _provenance(line: str) -> str:
    return line.split(" · ")[-1]


def test_an_add_with_member_word_stores_member_instead_of_the_runs_provenance():
    out = _write("materials.md", "", {"op": "add", "name": "Shed plan", "member_word": True}, provenance="worker")
    assert _provenance(out.line) == MEMBER_PROVENANCE


def test_an_add_without_member_word_stores_the_runs_provenance():
    out = _write("materials.md", "", {"op": "add", "name": "Shed plan"}, provenance="worker")
    assert _provenance(out.line) == "worker"
    flagged_off = _write("materials.md", "", {"op": "add", "name": "Shed plan", "member_word": False})
    assert _provenance(flagged_off.line) == "owner"


def test_an_update_with_member_word_makes_the_provenance_member():
    out = _write("materials.md", MATERIALS_HEAD + FELT + "\n",
                 {"op": "update", "id": "MA1", "use": "order the felt", "member_word": True}, today=LATER)
    assert _provenance(out.line) == MEMBER_PROVENANCE


def test_an_update_without_member_word_leaves_the_provenance():
    out = _write("materials.md", MATERIALS_HEAD + FELT + "\n", {"op": "update", "id": "MA1", "use": "order the felt"},
                 today=LATER, provenance="worker")
    assert _provenance(out.line) == "owner"


@pytest.mark.parametrize("value", ["true", "True", 1, "yes", None])
def test_a_value_that_is_not_a_real_boolean_true_is_ignored(value):
    out = _write("materials.md", "", {"op": "add", "name": "Shed plan", "member_word": value}, provenance="worker")
    assert _provenance(out.line) == "worker"


def test_member_word_is_never_a_record_field():
    out = _write("materials.md", "", {"op": "add", "name": "Shed plan", "member_word": True})
    assert "member_word" not in out.line and "True" not in out.line


def test_the_catalogue_schema_has_member_word_as_an_optional_boolean():
    decl = build_catalogue_declaration(TEMPLATE.registries())
    prop = decl["parameters"]["properties"]["member_word"]
    assert prop["type"] == "boolean" and prop["description"].startswith("true when what you write rests on the word")
    assert "member_word" not in decl["parameters"]["required"]


def test_the_learning_schema_has_no_member_word():
    assert "member_word" not in build_learning_declaration(TEMPLATE.registries())["parameters"]["properties"]
