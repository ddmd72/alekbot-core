"""The `$skill` command words are not skill names: `draft`, `save_draft` and `save` refuse them."""
from unittest.mock import AsyncMock

import pytest

from src.adapters.filesystem_skill_loader import SYSTEM_SKILLS_ROOT, load_system_skills
from src.domain.exceptions import SkillNameReserved
from src.domain.prompt_v3.security import RiskLevel, TrustZone, ValidationResult
from src.domain.skill import SKILL_VERBS, Skill
from src.ports.security_port import SecurityPort
from src.ports.skill_repository import SkillRepository
from src.services.skill_service import SkillService


@pytest.fixture
def repo():
    r = AsyncMock(spec=SkillRepository)
    r.list_current.return_value = []
    r.create_draft.return_value = True
    return r


@pytest.fixture
def service(repo):
    security = AsyncMock(spec=SecurityPort)
    security.validate.side_effect = lambda text, context, zone=TrustZone.UNTRUSTED: ValidationResult(
        sanitized_text=text, risk_level=RiskLevel.SAFE, risk_score=0.0, patterns_detected=[],
        action_taken="passed", metadata={})
    return SkillService(repo, security)


def test_verbs_are_the_three_skill_subcommands():
    assert SKILL_VERBS == ("save", "list", "delete")


def test_no_built_in_skill_is_named_like_a_verb():
    assert not {s.name for s in load_system_skills(SYSTEM_SKILLS_ROOT)} & set(SKILL_VERBS)


@pytest.mark.parametrize("verb", SKILL_VERBS)
async def test_save_refuses_a_verb_name(service, repo, verb):
    with pytest.raises(SkillNameReserved, match="command word"):
        await service.save("u1", "a1", Skill(name=verb, description="Use when x.", body="1. Open."))

    repo.save_version.assert_not_awaited()


@pytest.mark.parametrize("verb", SKILL_VERBS)
async def test_draft_refuses_a_verb_name(service, repo, verb):
    with pytest.raises(SkillNameReserved, match="command word"):
        await service.draft("u1", Skill(name=verb, description="Use when x.", body="1. Open."))

    repo.create_draft.assert_not_awaited()


@pytest.mark.parametrize("verb", SKILL_VERBS)
async def test_save_draft_refuses_a_verb_name(service, repo, verb):
    repo.get_draft.return_value = Skill(name=verb, description="Use when x.", body="1. Open.")
    repo.get_draft_files.return_value = {}

    with pytest.raises(SkillNameReserved, match="command word"):
        await service.save_draft("u1", "a1", "7f3a")

    repo.save_version.assert_not_awaited()
