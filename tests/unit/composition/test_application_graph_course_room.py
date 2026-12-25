"""What a course's turn sends the model over the graph `main()` builds (decisions/course_own_room.md): the prompt is the
real one, assembled from the uploaded documents, so what is left out of it, and what must not be, is read in the request
itself. The harness is the learning course's (`test_application_graph_learning_course.py`)."""
import re
from typing import Any

import pytest

from src.config.settings import load_settings
from src.infrastructure.hand_over_tool import HAND_OVER_SKILLS
from tests.support import prod_graph
from tests.support.denied_profile import delegate_tool
from tests.support.prod_graph import ACCOUNT_ID, USER_ID
from tests.support.prompt_seed import seed_agent_prompt
from tests.support.scripted_llm import tools
from tests.unit.composition.test_application_graph_learning_course import (  # noqa: F401  (open_chats is a fixture)
    CHAT, _by_command, _names, _said, open_chats)

pytestmark = pytest.mark.slow       # builds and starts the production graph

FACT, DIRECTIVE, PLACE = "Alex lives at 12 Oak Street in Springfield", "Answer in short paragraphs", "Springfield"
OWN_ROOM = "smart_course"


@pytest.fixture
async def chats(open_chats, monkeypatch) -> Any:  # noqa: F811
    """The course's chats, of an account with a fact, a standing directive and a place; `smart_course` not uploaded."""
    from src.domain.billing import BillingAccount
    from src.domain.user import UserBotConfig, UserProfile

    async def seed(app: Any) -> None:
        await app.account_repo.create_account(BillingAccount(account_id=ACCOUNT_ID))
        await app.user_repo.create_user(UserProfile(user_id=USER_ID, account_id=ACCOUNT_ID,
                                                    config=UserBotConfig(location=PLACE)))

    async def known(self: Any, owner_id: str, limit: int = 100) -> list:
        return [{"text": FACT, "type": "STATE", "tags": []}, {"text": DIRECTIVE, "type": "PRINCIPLE", "directive": True}]
    monkeypatch.setattr(prod_graph, "seed", seed)
    monkeypatch.setattr("src.adapters.firestore_repo.FirestoreFactRepository.get_biographical_context_cached", known)
    opened = await open_chats()
    environment = load_settings()["ENVIRONMENT_CONFIG"]
    opened.db.collection(environment.domain_prompt_profiles_collection).docs.pop(OWN_ROOM, None)
    opened.tokens = opened.db.collection(f"{environment.domain_prompt_tokens_collection}_system")
    opened.upload = lambda: seed_agent_prompt(opened.db, environment, OWN_ROOM)
    await _by_command(opened)
    return opened


async def test_a_courses_request_is_the_short_one_and_the_main_chats_is_not(chats):
    await chats.upload()
    [course] = await chats.say("Hello, shall we begin?")
    [chat] = await chats.say("What should I cook tonight?", room=CHAT)
    system, ordinary = course.system_instruction, chat.system_instruction

    assert FACT not in system and FACT in ordinary
    for kept in (DIRECTIVE, f"user_location: '{PLACE}'"):
        assert kept in system and kept in ordinary
    assert system.count("output_format {") == 1 and "sitting_state:" in system
    for gone in ("project_answer_keys", "output_schema", "few_shot_examples {", "cognitive_process {", "delegation_rules"):
        assert gone not in system, gone

    listed = set(re.findall(r"^    - ([a-z-]+) — ", system[system.index("available_skills {"):], re.MULTILINE))
    assert "coach-lesson" in listed and not listed & {*HAND_OVER_SKILLS, "skill-creator"}
    assert "skill-creator" in ordinary and "The step texts of this course" not in ordinary

    assert not {"draft_skill", "awaiting_answers"} & set(_names(course))
    assert {"propose_project_text", "coaching", "learner_record", "workspace", "use_skill"} <= set(_names(course))
    assert "What you asked and are waiting on" not in _said(course)
    short, long = delegate_tool(course.tools)["description"], delegate_tool(chat.tools)["description"]
    assert "`hand-over-files`" in short and "`hand-over-files`" not in long and len(short) < len(long) / 3


@pytest.mark.parametrize("missing", ["the profile", "the answer form"])
async def test_a_course_with_a_part_of_its_prompt_not_uploaded_never_reaches_the_model_and_runs_once_it_is(
        chats, missing):
    if missing == "the answer form":
        await chats.upload()
        chats.tokens.docs.pop("OUTPUT_FORMAT_JSON_COURSE")
    await chats.send("Hello, shall we begin?")
    assert chats.requests == []
    await chats.upload()
    [course] = await chats.say("Hello again")               # the template the assembly kept is not served
    assert "sitting_state:" in course.system_instruction


async def test_the_hand_over_texts_load_in_a_course(chats):
    await chats.upload()
    *_, last = await chats.say("Is there a letter about the shed?", tools(("use_skill", {"name": "hand-over-mail"})))
    [result] = [p.tool_response["response"]["result"] for p in last.messages[-1].parts if p.tool_response]
    assert "**search_emails.**" in result
