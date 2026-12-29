"""A sent call of a course through the composed graph (COACHING_PLATFORM_RFC §5.6.2): its reading is queued in place of the
review, reads the talk (on which model: `test_background_work_policy.py`), writes the places not followed and queues the
review with the marks; with the switch off the review is queued as ever. Every value is a marker."""
import json

import pytest

from src.services.coaching_types.learning.call_read_task import CALL_READ_TASK
from tests.support.scripted_llm import text
from tests.unit.composition.test_application_graph_call_states import _sent
from tests.unit.composition.test_application_graph_learning_calls import REVIEW
from tests.unit.composition.test_application_graph_learning_course import open_chats  # noqa: F401  (a fixture)
from tests.unit.composition.test_application_graph_learning_runs import _bodies
from tests.unit.composition.test_application_graph_lesson_and_its_call import _files_go_nowhere  # noqa: F401  (a fixture)

pytestmark = pytest.mark.slow       # builds and starts the production graph


async def test_the_reading_runs_before_the_review_and_hands_it_the_marks(open_chats, monkeypatch):  # noqa: F811
    chats = await open_chats()
    await _sent(chats)
    [body] = _bodies(CALL_READ_TASK)
    assert _bodies(REVIEW) == []
    requests = []

    async def answer(adapter, request):
        requests.append(request.model_copy(deep=True))
        return text(json.dumps({"answers": [
            {"n": 1, "followed": "no", "helped": "repeated", "said": "nothing", "mistakes": []}]}))
    for adapter in ("claude_adapter.ClaudeAdapter", "gemini_adapter.GeminiAdapter", "openai_adapter.OpenAIAdapter",
                    "grok_adapter.GrokAdapter"):
        monkeypatch.setattr(f"src.adapters.{adapter}.generate_content", answer)
    assert await chats.work(body) == {"status": "read"}
    [request] = requests
    assert "has had a voice call with a tutor" in str(request.system_instruction)
    assert "LEARNER 1: " in request.messages[0].parts[0].text
    [review] = _bodies(REVIEW)
    assert review["marks"] == [[1, "no", "nothing", [], "repeated"]] and review["path"] == body["path"]
    kept = [d for name, c in chats.db.cols.items() if name.endswith("coaching_evidence") for d in c.docs.values()]
    assert [d["fields"]["answer"] for d in kept if d["evidence_kind"] == "learning:not_followed"] == [1]


async def test_with_the_switch_off_the_send_queues_the_review_itself(open_chats, monkeypatch):  # noqa: F811
    chats = await open_chats()
    monkeypatch.setenv("COACHING_TALK_READ", "off")
    await _sent(chats)
    [review] = _bodies(REVIEW)
    assert _bodies(CALL_READ_TASK) == [] and set(review) == {"task_type", "user_id", "slug", "path"}
