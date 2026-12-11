from unittest.mock import AsyncMock

import pytest

from src.adapters.filesystem_skill_loader import SYSTEM_SKILLS_ROOT, load_system_skills
from src.domain.exceptions import SkillValidationError
from src.ports.security_port import SecurityPort
from src.ports.skill_repository import SkillRepository
from src.services.skill_service import SkillService


def _write(root, folder, text):
    d = root / folder
    d.mkdir(parents=True)
    (d / "SKILL.md").write_text(text, encoding="utf-8")


def test_loads_sorted(tmp_path):
    _write(tmp_path, "b-one", "---\nname: b-one\ndescription: Use when b.\n---\nbody b\n")
    _write(tmp_path, "a-one", "---\nname: a-one\ndescription: Use when a.\n---\nbody a\n")
    assert [s.name for s in load_system_skills(tmp_path)] == ["a-one", "b-one"]


def test_folder_name_must_match(tmp_path):
    _write(tmp_path, "folder", "---\nname: other\ndescription: Use when x.\n---\nb\n")
    with pytest.raises(SkillValidationError):
        load_system_skills(tmp_path)


def test_malformed_fails(tmp_path):
    _write(tmp_path, "x", "no frontmatter")
    with pytest.raises(SkillValidationError):
        load_system_skills(tmp_path)


def test_ignores_non_directories(tmp_path):
    """A plain file at root (e.g. README.md) is not a candidate skill and must not affect
    loading — proven by loading successfully alongside a real skill folder. (A root with
    ONLY stray files and zero loadable skills is the separate `test_nothing_loaded_raises`
    case below: that root is a packaging bug, this one is normal.)"""
    _write(tmp_path, "a-one", "---\nname: a-one\ndescription: Use when a.\n---\nbody a\n")
    (tmp_path / "README.md").write_text("x")
    assert [s.name for s in load_system_skills(tmp_path)] == ["a-one"]


def test_root_missing_raises(tmp_path):
    with pytest.raises(SkillValidationError):
        load_system_skills(tmp_path / "does-not-exist")


def test_root_not_a_directory_raises(tmp_path):
    f = tmp_path / "not-a-dir"
    f.write_text("x")
    with pytest.raises(SkillValidationError):
        load_system_skills(f)


def test_subfolder_without_skill_md_raises(tmp_path):
    (tmp_path / "empty-folder").mkdir()
    with pytest.raises(SkillValidationError):
        load_system_skills(tmp_path)


def test_nothing_loaded_raises(tmp_path):
    # Root exists and is a directory, but holds only a plain file — zero skills.
    (tmp_path / "README.md").write_text("x")
    with pytest.raises(SkillValidationError):
        load_system_skills(tmp_path)


def test_every_repo_system_skill_parses():
    names = {s.name for s in load_system_skills(SYSTEM_SKILLS_ROOT)}
    assert {"skill-creator", "domain-competency-research"} <= names


def test_a_skills_project_types_survive_the_load(tmp_path):
    _write(tmp_path, "lang-x", "---\nname: lang-x\ndescription: Use in a Learning project.\nproject_types: [learning]\n"
                               "---\nbody\n")
    (skill,) = load_system_skills(tmp_path)
    assert skill.project_types == ["learning"]


async def test_the_call_review_skill_is_listed_only_in_a_learning_projects_run():
    repo = AsyncMock(spec=SkillRepository)
    repo.list_current.return_value = []
    skills = SkillService(repo, AsyncMock(spec=SecurityPort), system_skills=load_system_skills(SYSTEM_SKILLS_ROOT))

    for project_type in (None, "goal"):
        assert "lang-call-review" not in {s.name for s in await skills.list_skills("u1", project_type=project_type)}
    assert "lang-call-review" in {s.name for s in await skills.list_skills("u1", project_type="learning")}


def test_the_word_round_sends_a_spoken_word_to_the_call_review_a_learning_run_can_load():
    skills = {s.name: s for s in load_system_skills(SYSTEM_SKILLS_ROOT)}
    body = skills["lang-word-review"].body

    # No summary of a call reaches the project any more: the learner sends the conversation, the call review judges it.
    assert "the learner sends the call's conversation to this project" in body and "summary" not in body
    assert "lang-call-review" in body and skills["lang-call-review"].project_types == ["learning"]
