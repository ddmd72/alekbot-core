"""A lesson and its call, over the graph `main()` builds with Learning registered (COACHING_PLATFORM_RFC §5.6.2;
decisions/every_lesson_has_its_call.md): the chat part with the sheet of its call, the voice partner's block with that sheet,
the call kept in the owner inbox and sent, and its review, whose word lets the lesson count.

Four scenes: a call still owed on the next evening, a call rung out of the open lesson, a second lesson on a line whose first
never had its call, and a call broken off and gone on with. Every part has tests of its own; here what joins them is
composition's. Every value is a marker."""
import sys
from datetime import datetime, timedelta, timezone
from types import ModuleType
from typing import Any, Dict, List, Tuple
from unittest.mock import AsyncMock

import pytest

from src.composition.tutor_call_setup import build_tutor_call_handoff
from src.domain.coaching_types.learning.lesson_call import LESSON_CALL_TYPE_ID
from src.domain.coaching_types.learning.tutor_call_block import TUTOR_BLOCK_NAME
from src.domain.coaching_types.learning.tutor_call_review_texts import SHEET_HEADING
from src.domain.coaching_types.learning.tutor_lesson_opening import OPENING_FIELD
from src.domain.owner_inbox import OwnerInboxItem
from tests.support.clock_instants import pin_datetime
from tests.support.prod_graph import ACCOUNT_ID, USER_ID
from tests.support.scripted_llm import tools
from tests.unit.composition.test_application_graph_learning_calls import _block, _planned, _rung
from tests.unit.composition.test_application_graph_learning_course import (  # noqa: F401  (open_chats is a fixture)
    ROOM, _Chats, _reply, _said, open_chats)
from tests.unit.composition.test_application_graph_learning_runs import _reviews
from tests.unit.web.test_voice_web_call_app import MemoryStore

pytestmark = pytest.mark.slow       # builds and starts the production graph

LINES = ({"what": "Toy line one"}, {"what": "Toy line two"})
PLAN = {"why": "Toy reason", "parts": [{"name": "toy part", "text": "Toy sentence.", "turns": 5}]}
HEARD = "Marker of the moment"
SCENE, SECOND = "Toy scene one", "Toy scene two"


def _sheet(scene: str = SCENE) -> Dict[str, Any]:
    return {"call_gives": "Toy aim", "situation": scene, "settled": "Toy end", "look_for": [{"id": "G01", "moment": "Toy moment"}]}


def _lesson(action: str, **args: Any) -> Any:
    return tools(("learner_record", {"op": "lesson", "action": action, **args}))


async def _opens(chats: _Chats, scene: str = SCENE) -> None:
    await chats.say("Shall we begin?", _lesson("open", line="u1:l1", lesson_plan=PLAN, call_sheet=_sheet(scene)))


async def _ends(chats: _Chats, scene: str = SCENE) -> None:
    await chats.say("Enough for today", _lesson("close", line_ran="yes", homework="Ring for the toy scene",
                                                call_sheet=_sheet(scene)))


def _went(chats: _Chats) -> List[Tuple[Any, Any]]:
    """Of each lesson, the oldest first: how it ended, and how it stands with its call."""
    held = [d for name, c in chats.db.cols.items() if name.endswith("coaching_sittings") for d in c.docs.values()]
    return [(d.get("outcome"), d["record"].get("call")) for d in sorted(held, key=lambda d: d["id"])]


@pytest.fixture
def the_day_before(monkeypatch) -> Any:
    """`with the_day_before():` the course's clocks stand a day back."""
    def modules() -> List[ModuleType]:
        return [m for name, m in list(sys.modules.items())
                if name.startswith("src.services.coaching") and hasattr(m, "datetime")]

    class Past:
        def __enter__(self) -> None:
            self.context = monkeypatch.context()
            patch = self.context.__enter__()
            for module in modules():
                pin_datetime(patch, module, datetime.now(timezone.utc) - timedelta(days=1))

        def __exit__(self, *error: Any) -> None:
            self.context.__exit__(*error)
    return Past


@pytest.fixture(autouse=True)
def _files_go_nowhere(monkeypatch) -> None:
    monkeypatch.setattr("slack_sdk.web.async_client.AsyncWebClient.files_upload_v2", AsyncMock(return_value={"ok": True}))


async def _ended(chats: _Chats, opening: Dict[str, Any], ticket: str, *said: str, ago: int = 5, send: bool = False) -> None:
    """The voice side's report of a call that began `ago` minutes ago and took two."""
    handoff = build_tutor_call_handoff(store=MemoryStore(), digest_key=chats.app.digest_key,
                                       inbox=chats.app.owner_inbox.service)
    began = datetime.now(timezone.utc) - timedelta(minutes=ago)
    await handoff.call_ended(USER_ID, ACCOUNT_ID, ticket, opening, [
        {"request_text": line, "response_text": "Partner marker", "started_at": (began + timedelta(seconds=n)).isoformat(),
         "ended_at": (began + timedelta(minutes=2)).isoformat()} for n, line in enumerate(said)], send)


async def _kept(chats: _Chats) -> List[OwnerInboxItem]:
    return await chats.app.owner_inbox.service.items_of(USER_ID, LESSON_CALL_TYPE_ID)


async def _reviewed(chats: _Chats, ran: str = "yes") -> Any:
    """The queued review of the one sent call reads it, says how it went, and answers; the request it was given."""
    [body] = await _reviews(chats)
    chats.requests.clear()
    chats.script.extend([_lesson("close", line_ran=ran, evidence=[
        {"kind": "verdict", "quote": HEARD, "fields": {"item": "G01", "skill": "speaking", "verdict": "right"}}]),
        _reply("I read it.")])
    assert await chats.work(body) == {"status": "reviewed"}
    assert "I read it." in "\n".join(chats.posted[ROOM].texts)
    return chats.requests[0]


async def test_a_call_owed_on_the_next_evening_is_said_first_and_its_review_lets_the_lesson_count(
        open_chats, the_day_before):  # noqa: F811
    chats = await open_chats()
    with the_day_before():
        await _planned(chats, *LINES)
        await _opens(chats)
        await _ends(chats)
    assert _went(chats) == [("partial", "owed")]
    [request] = await chats.say("Hello again")
    assert "nobody has rung for it yet" in _said(request) and SCENE not in _said(request)

    given, opening = await _rung(chats)
    assert any(SCENE in line for line in _block(given))
    await _ended(chats, opening, "t1", HEARD, send=True)
    [request] = await chats.say("I rang him")
    assert "being read now" in _said(request)
    request = await _reviewed(chats)
    assert SHEET_HEADING in _said(request) and SCENE in _said(request)
    assert _went(chats) == [("done", "in")]


async def test_a_call_rung_out_of_the_open_lesson_settles_it_before_its_goodbye(open_chats):  # noqa: F811
    chats = await open_chats()
    await _planned(chats, *LINES)
    await _opens(chats)
    given, opening = await _rung(chats)
    assert any(SCENE in line for line in _block(given))
    await _ended(chats, opening, "t1", HEARD, send=True)
    await _reviewed(chats)
    assert _went(chats) == [(None, "in")]
    await chats.say("Enough for today", _lesson("close", line_ran="yes"))
    assert _went(chats) == [("done", "in")]


async def test_a_second_lesson_on_a_line_whose_first_had_no_call_brings_its_own(open_chats, the_day_before):  # noqa: F811
    chats = await open_chats()
    with the_day_before():
        await _planned(chats, *LINES)
        await _opens(chats)
        await _ends(chats)
    await _opens(chats, SECOND)
    await _ends(chats, SECOND)
    assert _went(chats) == [("partial", "owed")] * 2
    given, opening = await _rung(chats)
    block = "\n".join(_block(given))
    assert SECOND in block and SCENE not in block
    await _ended(chats, opening, "t1", HEARD, send=True)
    await _reviewed(chats)
    assert _went(chats) == [("partial", "owed"), ("done", "in")]
    given, opening = await _rung(chats)       # the line is done and the first's call owed no more: the last scene once again
    assert 'repeat: "yes"' in _block(given) and SCENE not in given and "sheet" not in opening[OPENING_FIELD]


async def test_a_call_broken_off_and_gone_on_with_is_read_as_one(open_chats):  # noqa: F811
    chats = await open_chats()
    await _planned(chats, *LINES)
    await _opens(chats)
    await _ends(chats)
    _, opening = await _rung(chats)
    await _ended(chats, opening, "t1", "Marker before the break", ago=9)
    [request] = await chats.say("It broke off")
    assert "not sent" in _said(request) and len(await _kept(chats)) == 1 and await _reviews(chats) == []

    given, opening = await _rung(chats)
    assert any(SCENE in line for line in _block(given)) and TUTOR_BLOCK_NAME in given
    await _ended(chats, opening, "t2", HEARD, ago=5, send=True)
    assert len(await _kept(chats)) == 1
    said = _said(await _reviewed(chats))
    assert said.index("Marker before the break") < said.index(HEARD)
    assert _went(chats) == [("done", "in")]
