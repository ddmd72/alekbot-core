import re
from unittest.mock import AsyncMock

import pytest

from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT
from src.adapters.filesystem_skill_loader import SYSTEM_SKILLS_ROOT, load_system_skills
from src.domain.exceptions import SkillValidationError
from src.domain.coaching_types.learning.tutor_call_review_texts import MUST_SAY_HEADING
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


def _body(name):
    return " ".join({s.name: s.body for s in load_system_skills(SYSTEM_SKILLS_ROOT)}[name].split())


def test_the_call_review_and_the_word_round_judge_a_word_by_one_rule():
    review, round_ = _body("lang-call-review"), _body("lang-word-review")

    # A result in a call and in the chat round mean the same thing, so the schedule code computes from them agrees. The
    # two box texts state the rule and the type's own page leaves it to them; none keeps an older call state ("prompted").
    for body in (review, round_):
        assert "A word passes only when the learner produced it without being given it" in body
        assert "is not giving it" in body and "prompted" not in body
    assert "a recast" in review
    # Only the words on the call's must_say_today list get a result (a words.md word off the list gets none); the
    # schedule is code's, so the answer names no day.
    assert "Only the words under must_say_today at the end of the file get a result, one for each the call reached" in review
    assert "no day on which a word comes back" in review


def test_the_call_review_scores_only_the_list_the_call_opened_with_by_who_said_it_first():
    review = _body("lang-call-review")

    # The list is the kept file's last part (`with_must_say`): only its words get a result; no list, no results.
    assert "must_say_today" in MUST_SAY_HEADING and "Only the words under must_say_today at the end of the file" in review
    assert "No list, or an empty one: no results" in review
    # Given means said by Lelik first, anywhere in the call; the closing re-ask is practice, not a second chance.
    assert "in a call given means said by Lelik in any earlier line: the word, its beginning, or a recast" in review
    assert "Once given it is a fail, also when it comes right at the end" in review
    assert "an open slot takes whatever fits" in review
    # Lelik's notes are off the review's evidence: the one note it speaks of is the tutor's own.
    assert "Lelik's note" not in review and "his note" not in review


def test_the_call_review_records_a_standing_wish_as_an_entry_of_how_coached():
    review = _body("lang-call-review")

    # A standing wish is an entry of the record's wishes, which the next call is given (`test_call_desk.py`); a request
    # about one moment is none.
    assert "How they want to be taught or spoken to, said of calls or lessons in general, is a `how_coached` entry" in review
    assert "by `coaching`, step `client_message`" in review


_SKILL_NAME = re.compile(r"(?<![\w-])lang-[a-z]+(?:-[a-z]+)*")


def _learning_texts():
    """Every text a Learning run reads that may send the model to a skill: the cards whose `only` mode list names a
    Learning stage, the type's own texts, and every skill scoped to the type."""
    from src.adapters.filesystem_moment_playbook_loader import MOMENT_PLAYBOOK_PACKAGE_ROOT, load_moment_files
    from src.domain.moment_name import RestrictionKind, parse_moment_name
    files, _ = load_moment_files(MOMENT_PLAYBOOK_PACKAGE_ROOT)
    for path, text in files.items():
        mode = parse_moment_name(path.rsplit("/", 1)[-1]).mode
        if mode.kind is RestrictionKind.ONLY and any(v.startswith("learning-") for v in mode.values):
            yield f"playbook_moments/{path}", text
    for path in sorted(p for p in (PROJECT_PACKAGES_ROOT / "types" / "learning").iterdir() if p.suffix == ".md"):
        yield f"types/learning/{path.name}", path.read_text(encoding="utf-8")
    for skill in load_system_skills(SYSTEM_SKILLS_ROOT):
        if "learning" in skill.project_types:
            yield f"smart/{skill.name}", skill.body


def test_every_skill_a_learning_text_names_is_a_system_skill_scoped_to_learning():
    texts = dict(_learning_texts())
    assert any(source.startswith("playbook_moments/") for source in texts) and "types/learning/SKILL.md" in texts
    named = {name: source for source, text in texts.items() for name in _SKILL_NAME.findall(text)}
    # The loader takes a skill only from `smart/<name>/SKILL.md` whose folder matches its name.
    learning_skills = {s.name for s in load_system_skills(SYSTEM_SKILLS_ROOT) if "learning" in s.project_types}
    missing = {name: source for name, source in named.items() if name not in learning_skills}
    assert not missing, f"named but not a Learning system skill: {missing}"


@pytest.mark.parametrize("name", ["lang-local-contacts", "lang-word-review"])
async def test_a_learning_method_skill_parses_and_is_listed_only_in_a_learning_run(name):
    repo = AsyncMock(spec=SkillRepository)
    repo.list_current.return_value = []
    system = load_system_skills(SYSTEM_SKILLS_ROOT)
    skill = {s.name: s for s in system}[name]
    assert skill.project_types == ["learning"] and skill.description and skill.body.strip()
    skills = SkillService(repo, AsyncMock(spec=SecurityPort), system_skills=system)
    for project_type in (None, "goal"):
        assert name not in {s.name for s in await skills.list_skills("u1", project_type=project_type)}
    assert name in {s.name for s in await skills.list_skills("u1", project_type="learning")}


def test_the_call_review_adds_the_lacked_phrases_by_its_own_rule_and_records_no_pronunciation_score():
    review = _body("lang-call-review")

    # Added by the tutor's rule, never by asking the learner (owner decision): a gap the learner met. How many is the
    # tutor's to weigh, by what the unit needs, since no text of a course sets a number.
    assert "only if the learner says so" not in review
    assert "What they reached for and lacked**, so that Lelik gave it or mended their attempt into it" in review
    assert "What the unit under way needs goes to `client/words.md` first" in review and "the rest is left" in review
    assert "What only Lelik said is no gap of theirs" in review
    # Pronunciation reaches the record as what was heard, never as a score.
    assert "where he asked for a word again or mended a sound, the `note` names the word and the sound" in review
    assert not re.search(r"\b(?:scores?|ratings?|grades?)\b", review)


def test_the_call_review_tells_what_it_added_and_that_it_can_go_as_the_voice_partner_promised():
    """The voice partner tells the learner that a sent call adds the phrases they lacked "which they can remove"
    (`VOICE_PERSONA_LESSON_ES`): they can only do so when the review's answer names them."""
    review = _body("lang-call-review")
    assert re.search(r"phrases (?:you )?added", review) and "removed" in review
