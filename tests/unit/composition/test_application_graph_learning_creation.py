"""The way into a course (COACHING_PLATFORM_RFC §5.6.2, §5.7), over the graph `main()` builds: from the owner's words in
the ordinary chat, through the projects specialist and his press, to the first question of the intake, with only the
models' answers scripted (the harness of `test_application_graph_learning_course`).

What this walk guards is between the parts: the course asks the learner itself, so nothing before it may ask, guess or
settle what it asks (his stage, his reasons, the model it runs on), and nothing after the press may ask it twice."""
from datetime import datetime, timezone
from typing import Any, Dict, List

import pytest

from src.adapters.claude_adapter import ClaudeAdapter
from src.adapters.openai_adapter import OpenAIAdapter
from src.composition.coaching_setup import LEARNING_EXECUTION, LEARNING_MODEL
from src.composition.project_setup import PROJECT_DEFAULT_EXECUTION
from src.config.settings import load_settings
from src.domain.exceptions import LLMClientError
from src.domain.llm import LLMRequest
from src.domain.project import BACKGROUND_EXECUTION, Project, ProjectExecutionSetting
from src.domain.user import PerformanceTier
from src.utils.logger import logger
from tests.support.cloud_tasks_fake import FakeCloudTasksClient
from tests.support.prod_graph import USER_ID
from tests.support.prompt_seed import seed_agent_prompt
from tests.support.scripted_llm import text, tools
from tests.unit.composition.test_application_graph_learning_course import (  # noqa: F401  (open_chats is a fixture)
    CHAT, PROPOSAL, ROOM, SLUG, _Chats, _names, _reply, _said, open_chats)

pytestmark = pytest.mark.slow       # builds and starts the production graph

ASKED = "I want to learn Spanish, and a toy wish"
_LEFT_OUT = ("mode", "mode_reason", "thinking_effort")
# What the specialist's prompt leads it to for any project: the general default, and nothing the owner did not say.
COURSE = {**{k: v for k, v in PROPOSAL.items() if k not in _LEFT_OUT},
          "brief": "Language: Spanish\nWhy: a toy wish",
          "provider": PROJECT_DEFAULT_EXECUTION.provider, "tier": PROJECT_DEFAULT_EXECUTION.tier.value,
          "thinking_effort": PROJECT_DEFAULT_EXECUTION.thinking_effort, "model_reason": "The default for project work"}


async def _propose(chats: _Chats, args: Dict[str, Any], room: str = ROOM) -> List[str]:
    """The owner asks in `room` and the specialist proposes `args`; what was posted, and the requests stay in `chats`."""
    chats.script.extend([tools(("delegate_to_specialist", {"intent": "manage_project", "query": ASKED})),
                         tools(("propose_new_project", args)), text("Proposed."), _reply("Here it is.")])
    return (await chats.send(ASKED, room)).split("\n")


async def _save(chats: _Chats, posted: List[str], room: str = ROOM) -> str:
    [command] = [line.strip("`") for line in posted if line.strip("`").startswith("$project save")]
    return await chats.send(command, room)


def _specialists(requests: List[LLMRequest]) -> LLMRequest:
    return next(r for r in requests if "propose_new_project" in _names(r))


def _tool_answers(request: LLMRequest) -> str:
    return "\n".join(str(p.tool_response) for m in request.messages for p in m.parts if p.tool_response)


async def _after_the_press(chats: _Chats) -> LLMRequest:
    """The turn the press queued, run as the queue runs it."""
    event = [b for c in FakeCloudTasksClient.instances for b in c.created_bodies()
             if b["task_type"] == "project_draft_event"][-1]
    chats.requests.clear()
    chats.script.append(_reply("Your course is ready, write to me here."))
    assert await chats.work(event) == {"status": "told"}
    [turn] = chats.requests
    return turn


async def test_from_the_owners_request_to_the_intakes_first_question(open_chats):  # noqa: F811
    chats = await open_chats()
    posted = await _propose(chats, COURSE)
    chat, specialist = chats.requests[0], _specialists(chats.requests)
    # The chat model decides on the hand-over from its tools: a course is named there as a kind of project.
    assert "A language he wants to learn" in str(chat.tools) + str(chat.system_instruction)
    learning = str(specialist.system_instruction).split("- type learning")[1].split("Modules (any number")[0]
    assert "needs one thing from him, the language" in learning
    assert "leave mode and mode_reason out" in learning and "learning-words" not in learning
    assert "learning-" not in "\n".join(posted)

    told = await _save(chats, posted)
    assert "is created, and this channel is its workroom" in told
    assert "write your first message in this channel" in told
    project = await chats.projects.get_project(USER_ID, SLUG)
    assert (project.modes, project.execution) == ([], LEARNING_EXECUTION)

    opening = _said(await _after_the_press(chats))
    assert "this turn only opens the door" in opening
    assert "Ask nothing" in opening and "take the next step the two of you agreed" not in opening

    [first] = await chats.say("Hello, shall we begin?")
    assert (first.model_name, first.thinking) == (LEARNING_MODEL, "high")
    assert "step at work: `start`" in _said(first) and "coach-intake" in _said(first)
    assert "a toy wish" in str(first.system_instruction)


async def test_a_course_made_in_the_main_chat_opens_once_in_the_channel_it_is_given(open_chats):  # noqa: F811
    """The usual way: asked for in the main chat, created with no channel, then given one by a second press."""
    chats = await open_chats()
    told = await _save(chats, await _propose(chats, COURSE, "D0OWNER"), "D0OWNER")
    assert "without a channel" in told and "write your first message there" in told
    assert "Ask nothing" in _said(await _after_the_press(chats))

    bound = await chats.propose_and_save("This channel is for the toy course", "propose_bind",
                                         {"project": SLUG, "reason": "The owner asked"})
    assert "was not reopened" not in bound
    assert (await chats.projects.get_project(USER_ID, SLUG)).bound_channel == ROOM
    assert "Ask nothing" in _said(await _after_the_press(chats))
    [first] = await chats.say("Hello, shall we begin?")
    assert "step at work: `start`" in _said(first)


async def test_a_course_waits_for_its_language_and_for_nothing_else(open_chats):  # noqa: F811
    chats = await open_chats()
    posted = await _propose(chats, {**COURSE, "brief": "Language: -\nWhy: -"})
    assert not any("$project save" in line for line in posted)
    answers = _tool_answers(chats.requests[2])
    assert "has not said the Language" in answers and "nothing else" in answers
    assert any("$project save" in line for line in await _propose(chats, {**COURSE, "brief": "Language: Spanish\nWhy: -"}))


_UNSAID, _NO_LINE = "has not said the Language", "the Brief has no 'Language:' line"


async def test_the_language_counts_however_the_brief_writes_it_and_only_when_it_is_there(open_chats):  # noqa: F811
    """What the specialist is told of each Brief, or None where the project is proposed and the owner gets his button."""
    chats, told = await open_chats(), {}
    cases = {"Language: Spanish\nWhy: -": None,
             "Language:\nSpanish\nWhy: -": None,
             "Why: -\nlanguage : Spanish": None,
             "**Language**: Spanish\n**Why**: -": None,
             "- **Language:** Spanish": None,
             "Language: -\nWhy: a toy reason": _UNSAID,
             "Language: \u2014": _UNSAID,
             "**Language**: -\n**Why**: a toy reason": _UNSAID,
             "Language:\n\nWhy:\na toy reason": _UNSAID,
             "He wants a toy talk in Spanish": _NO_LINE,
             "Why: the language: Spanish": _NO_LINE}
    for brief in cases:
        chats.requests.clear()
        posted = await _propose(chats, {**COURSE, "brief": brief})
        answers = _tool_answers(chats.requests[2])
        told[brief] = next((words for words in (_UNSAID, _NO_LINE) if words in answers), None)
        assert any("$project save" in line for line in posted) is (told[brief] is None), (brief, answers)
    assert told == cases


_OWNERS = ProjectExecutionSetting(provider="gemini", tier=PerformanceTier.BALANCED, thinking_effort="low")


@pytest.mark.parametrize("named, asked, runs_on", [
    (False, PROJECT_DEFAULT_EXECUTION, LEARNING_EXECUTION),
    # The prompt calls the general default the owner's choice, so a claim that he named it proves nothing.
    (True, PROJECT_DEFAULT_EXECUTION, LEARNING_EXECUTION),
    (False, _OWNERS, LEARNING_EXECUTION),
    (True, _OWNERS, _OWNERS),
])
async def test_a_course_starts_on_its_types_model_unless_the_owner_named_another(
        open_chats, named, asked, runs_on):  # noqa: F811
    chats = await open_chats()
    posted = await _propose(chats, {**COURSE, **asked.model_dump(mode="json", exclude_none=True),
                                    "model_reason": "An argument for it", "owner_named_model": named})
    argued = "An argument for it" in "\n".join(posted)       # a reason for the other model is not shown with this one
    assert argued is (runs_on is asked)
    assert ("not the one you named" in _tool_answers(chats.requests[2])) is (runs_on is not asked)
    await _save(chats, posted)
    assert (await chats.projects.get_project(USER_ID, SLUG)).execution == runs_on


async def test_a_type_without_a_model_of_its_own_is_proposed_as_asked(open_chats):  # noqa: F811
    chats = await open_chats()
    goal = {**COURSE, "project_type": "goal", "mode": "goal-dispatcher", "mode_reason": "The way is clear",
            "brief": "A shed that locks by June", **_OWNERS.model_dump(mode="json")}
    posted = await _propose(chats, goal)
    await _save(chats, posted)
    project = await chats.projects.get_project(USER_ID, SLUG)
    assert (project.execution, project.mode) == (_OWNERS, "goal-dispatcher")
    assert "take the next step the two of you agreed" in _said(await _after_the_press(chats))


async def test_the_command_creates_a_course_by_its_type_alone(open_chats):  # noqa: F811
    chats = await open_chats()
    told = await chats.send(f"$project {SLUG} learning")
    assert "is created" in told and "write your first message in this channel" in told
    assert (await chats.projects.get_project(USER_ID, SLUG)).mode is None
    status = await chats.send("$project")
    assert SLUG in status and "none yet" not in status
    assert "is created with its mode" in await chats.send("$project shed goal", CHAT)


async def test_an_open_learning_project_from_before_the_programmes_gets_no_channel(open_chats):  # noqa: F811
    """The same refusal as a closed one's reopen, by command and by proposal; one that has a programme is bound."""
    chats = await open_chats()
    old = Project(user_id=USER_ID, slug="old-spanish", template="learning", provenance_key="toy-key",
                  created_at=datetime(2027, 1, 4, tzinfo=timezone.utc), execution=PROJECT_DEFAULT_EXECUTION)
    await chats.projects.create_project(old)
    by_command = await chats.send("$project old-spanish")
    by_proposal = await chats.propose_and_save("Take the toy project here", "propose_bind",
                                               {"project": "old-spanish", "reason": "The owner asked"})
    for answer in (by_command, by_proposal):
        assert "was not reopened" in answer and "create a new project" in answer
    assert await chats.projects.get_project(USER_ID, "old-spanish") == old
    [request] = await chats.say("Hello")
    assert "step at work" not in _said(request)


async def test_a_model_the_provider_does_not_know_does_not_lock_the_course(open_chats, monkeypatch):  # noqa: F811
    chats, errors = await open_chats(), []
    await chats.send(f"$project {SLUG} learning")
    monkeypatch.setenv("LEARNING_PROJECT_MODEL", "toy-model-gone")
    monkeypatch.setattr(logger, "error", lambda message, *args, **kwargs: errors.append(str(message)))
    refused, scripted = [], ClaudeAdapter.generate_content

    async def answer(self: Any, request: LLMRequest) -> Any:
        if request.model_name == "toy-model-gone":
            refused.append(request.model_name)
            raise LLMClientError("model: toy-model-gone not found", http_status=404)
        return await scripted(self, request)
    monkeypatch.setattr(ClaudeAdapter, "generate_content", answer)
    [served] = await chats.say("Hello, shall we begin?")
    assert refused == ["toy-model-gone"] and served.model_name not in ("toy-model-gone", LEARNING_MODEL)
    assert any("llm_model_unknown" in line for line in errors)
    assert (await chats.projects.get_project(USER_ID, SLUG)).execution == LEARNING_EXECUTION

    monkeypatch.delenv("LEARNING_PROJECT_MODEL")        # nothing stored: the next message is on the type's model again
    [healed] = await chats.say("And now?")
    assert healed.model_name == LEARNING_MODEL


async def test_the_courses_background_work_asks_for_its_types_model_and_falls_with_it(open_chats, monkeypatch):  # noqa: F811
    """The fold and the plan check a turn queued, run as the queue runs them: on the project's setting each asks the
    type's model first, on a prefix or a plan of the course, and goes to the tier's when the provider does not know it. The
    fold is on that setting from its first delivery; the check from its second, after the background setting's model."""
    chats = await open_chats()
    for profile in ("project_fold", "coaching_plan_checker"):
        await seed_agent_prompt(chats.db, load_settings()["ENVIRONMENT_CONFIG"], profile)
    await chats.send(f"$project {SLUG} learning")
    await chats.say(
        "Shall we start?",
        tools(("coaching", {"step": "start", "records": [
            {"op": "set", "attribute": "bound_for", "value": "plan", "why": "The next step"}]})),
        tools(("coaching", {"step": "plan", "records": [
            {"op": "plan", "kind": "programme_plan", "for": "A1", "outline": [{"what": "Toy unit"}], "why": "Toy"}]})))
    asked: List[str] = []

    async def refuse(self: Any, request: LLMRequest) -> Any:
        asked.append(request.model_name)
        raise LLMClientError(f"model: {request.model_name}", http_status=404)
    for adapter in (ClaudeAdapter, OpenAIAdapter):
        monkeypatch.setattr(adapter, "generate_content", refuse)
    queued = {b["task_type"]: b for c in FakeCloudTasksClient.instances for b in c.created_bodies()}
    types_then_tiers = [LEARNING_MODEL, ClaudeAdapter.MODEL_TIERS[LEARNING_EXECUTION.tier]]
    await chats.app.worker_handler.handle(queued["project_fold"])
    assert asked[:2] == types_then_tiers, asked
    asked.clear()
    first, again = ({"X-CloudTasks-TaskName": "toy-check", "X-CloudTasks-TaskRetryCount": n} for n in ("0", "1"))
    assert (await chats.app.worker_handler.handle(queued["coaching_plan_check"], headers=first))[1] == 503
    assert asked == [OpenAIAdapter.MODEL_TIERS[BACKGROUND_EXECUTION.tier]]
    asked.clear()
    await chats.app.worker_handler.handle(queued["coaching_plan_check"], headers=again)
    assert asked[:2] == types_then_tiers, asked


async def test_the_block_says_who_keeps_the_mode(open_chats):  # noqa: F811
    chats = await open_chats()
    await chats.send(f"$project {SLUG} learning-words")
    await chats.send("$project shed goal-dispatcher", CHAT)
    [course], [goal] = await chats.say("Hello"), await chats.say("Hello", room=CHAT)
    assert "Only the owner changes it" not in str(course.system_instruction)
    assert "programme sets it" in str(course.system_instruction)
    assert "Only the owner changes it" in str(goal.system_instruction)
