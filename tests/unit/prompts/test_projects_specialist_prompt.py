"""The projects specialist's prompt (profile `projects`) as the production reader assembles it from the snapshot.

The specialist writes the Brief and the reasons the owner reads and saves, from the owner's words relayed in whatever
language he typed them; his response language reaches it only through the profile's overridable language slot, which
his language setting replaces at the user level (`LanguagePreferenceService`). The tests are sync: the assembly runs
in its own event loop."""
import asyncio

import pytest

from src.composition.prompt_assembly_setup import build_prompt_assembly_service
from src.config.environment import EnvironmentConfig
from src.domain.prompt_v3.profile_slot import ProfileToken
from src.domain.prompt_v3.slot import OwnerType
from src.infrastructure.agent_manifest import PROJECTS
from src.ports.llm_port import PROMPT_CACHE_BOUNDARY
from tests.support.firestore_eval import EvalDb
from tests.support.prompt_seed import seed_agent_prompt, seed_tokens


def _static(fixed: str = "") -> str:
    """The static part of the projects prompt for a user whose language is `fixed` ("" = the default, mirroring)."""
    db, env = EvalDb(), EnvironmentConfig()

    async def run() -> str:
        await seed_agent_prompt(db, env, PROJECTS.agent_type)
        service, profiles = build_prompt_assembly_service(db, env)
        if fixed:
            await seed_tokens(db, env, [fixed])
            await profiles.set_override_tokens(OwnerType.USER, "u1", {
                fixed: ProfileToken(token_id=fixed, order=70, non_overridable=False)})
        prompt = await service.assemble(agent_type=PROJECTS.agent_type, user_id="u1", account_id="a1")
        return prompt.split(PROMPT_CACHE_BOUNDARY)[0]

    return asyncio.run(run())


def test_a_user_with_no_fixed_language_gets_the_mirror_rule():
    static = _static()
    assert "Output_Language_Mirror" in static and "COGNITIVE_PROCESS" not in static
    assert "Language: everything you write for the owner" in static


@pytest.mark.parametrize("token, rule", [("LANG_FIXED_UK", "Output_Language_Fixed_UK"),
                                         ("LANG_FIXED_EN", "Output_Language_Fixed_EN")])
def test_the_owners_fixed_response_language_replaces_the_mirror_rule(token, rule):
    static = _static(token)
    assert rule in static and "Output_Language_Mirror" not in static
