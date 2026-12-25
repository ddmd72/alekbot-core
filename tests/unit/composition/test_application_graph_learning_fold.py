"""What the fold of a course writes to its record, over the graph `main()` builds with Learning registered
(`decisions/fold_writes_type_records.md`): from the owner's typed message, through the queued fold and its one scripted answer,
to the course's store. The lever keeps the writing off, and a goal project's fold writes nothing whatever it asks. Every value
is a marker."""
import json
from datetime import date
from typing import Any, Dict, List, Sequence

import pytest

from src.config.settings import load_settings
from src.domain.coaching.records import EvidenceRecord
from tests.support.cloud_tasks_fake import FakeCloudTasksClient
from tests.support.prod_graph import USER_ID
from tests.support.prompt_seed import seed_agent_prompt
from tests.support.scripted_llm import tools
from tests.unit.composition.test_application_graph_learning_course import (  # noqa: F401  (open_chats is a fixture)
    CHAT, SLUG, _Chats, open_chats)
from tests.unit.composition.test_application_graph_learning_runs import _course

pytestmark = pytest.mark.slow       # builds and starts the production graph

GOAL = "shed"
WORDS = "Toy sentence of the learner"
ASKED = {"turn": 2, "kind": "verdict", "quote": WORDS, "why": "toy reason", "item": "G01", "verdict": "right"}
# The course's language, by which the pack that knows the item is chosen.
SPANISH = {"step": "start", "records": [{"op": "set", "attribute": "learning:language", "value": "es", "why": "They said it"}]}


def _folds(slug: str) -> List[Dict[str, Any]]:
    return [body for client in FakeCloudTasksClient.instances for body in client.created_bodies()
            if body["task_type"] == "project_fold" and body["slug"] == slug]


async def _folded(chats: _Chats, slug: str, headings: Sequence[str], asked: Dict[str, Any]) -> None:
    """The project's last queued fold, run on the worker, its answer asking for one record."""
    state = {} if slug == SLUG else {"status": "active"}         # a goal's fold says how the project stands
    chats.script.append(tools(("deliver_response", {"response": json.dumps({
        "full_response": json.dumps({"sections": dict.fromkeys(headings, "Toy status."), **state, "items": [], "records": [],
                                     "log": [], "keep": [], "off_topic": [], "type_writes": [asked]}),
        "response_summary": "Folded.", "rich_content": None, "link_list": []})})))
    before = (await chats.projects.get_project(USER_ID, slug)).session.generation
    assert (await chats.work(_folds(slug)[-1]))["status"] == "folded" and not chats.script
    assert (await chats.projects.get_project(USER_ID, slug)).session.generation == before + 1


async def _evidence(chats: _Chats, slug: str) -> List[EvidenceRecord]:
    return list((await chats.programmes.evidence_since(USER_ID, slug, date.min)).records)


@pytest.fixture
async def chats(open_chats) -> _Chats:  # noqa: F811
    opened = await open_chats()
    await seed_agent_prompt(opened.db, load_settings()["ENVIRONMENT_CONFIG"], "project_fold")
    return opened


async def test_the_fold_of_a_course_puts_what_its_talk_showed_on_record(chats):
    await _course(chats)
    await chats.say(WORDS, tools(("coaching", SPANISH)))
    assert await _evidence(chats, SLUG) == []
    await _folded(chats, SLUG, ("Focus", "Next step", "Handoff"), ASKED)
    [record] = await _evidence(chats, SLUG)
    assert (record.evidence_kind, record.fields["item"], record.fields["verdict"]) == ("learning:verdict", "G01", "right")
    assert record.envelope.actor == "role_agent:fold" and record.answer_text == WORDS


async def test_the_fold_of_a_course_is_given_the_typical_mistakes_with_the_ids_it_may_name(chats):
    await _course(chats)
    told = {**SPANISH, "records": [*SPANISH["records"], {"op": "set", "attribute": "learning:first_language", "value": "uk",
                                                         "why": "They said it"}]}
    await chats.say(WORDS, tools(("coaching", told)))
    chats.requests.clear()
    await _folded(chats, SLUG, ("Focus", "Next step", "Handoff"), ASKED)
    given = "\n".join(p.text or "" for m in chats.requests[0].messages for p in m.parts).split("type_records {")[1]
    assert "# Typical mistakes" in given and "- XL001 G01 · " in given
    assert given.index("- XL001 G01 · ") < given.index("WHERE THE RECORD MAY LACK SOMETHING")


async def test_with_the_lever_off_the_fold_goes_on_and_writes_nothing(chats, monkeypatch, caplog):
    monkeypatch.setenv("PROJECT_FOLD_TYPE_WRITES", "off")
    caplog.set_level("INFO")
    await _course(chats)
    await chats.say(WORDS, tools(("coaching", SPANISH)))
    await _folded(chats, SLUG, ("Focus", "Next step", "Handoff"), ASKED)
    assert await _evidence(chats, SLUG) == [] and "PROJECT_FOLD_TYPE_WRITES is off" in caplog.text


@pytest.mark.parametrize("lever", ["on", "off"])
async def test_the_fold_of_a_goal_writes_no_record_whatever_it_asks(chats, monkeypatch, lever):
    monkeypatch.setenv("PROJECT_FOLD_TYPE_WRITES", lever)
    await chats.send(f"$project {GOAL} goal-dispatcher", CHAT)
    await chats.say(WORDS, room=CHAT)
    await _folded(chats, GOAL, ("Focus", "Progress", "Next step", "Handoff"), {**ASKED, "turn": 1})
    assert await _evidence(chats, GOAL) == []
    assert not any("coaching" in name and collection.docs for name, collection in chats.db.cols.items())
