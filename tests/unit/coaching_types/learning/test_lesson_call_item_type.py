"""LessonCallItemType (decisions/lesson_calls_in_owner_inbox.md): the title written after receipt and never needed for a
send, the send as the call page's button always sent a call, the card the Cabinet shows. Run over the lesson call's world
(`tests/support/lesson_call_world.py`): items received through the real handoff into the real store, the call-file
service's two calls scripted."""
from typing import Any, Mapping

from src.domain.call_text_file import CallTextFileOutcome
from src.domain.coaching_types.learning.lesson_call import LessonCall
from src.domain.owner_inbox import InboxRunContext, OwnerInboxItem
from src.domain.owner_inbox_cabinet_view import InboxCardLine, Speaker
from src.services.coaching_types.learning.lesson_call_item_type import LessonCallItemType
from tests.support.lesson_call_world import NOW, OPENING, USER, ACCOUNT, Files, LessonCallWorld


def _with(item: OwnerInboxItem, payload: Mapping[str, Any]) -> OwnerInboxItem:
    return item.model_copy(update={"payload": dict(payload)})


def _context() -> InboxRunContext:
    return InboxRunContext(user_id=USER, account_id=ACCOUNT, zone="Europe/Berlin", now=NOW)


async def test_the_prepare_writes_the_summarizers_title_from_the_call_and_keeps_the_call_as_reported():
    world = LessonCallWorld()
    await world.ended("t1")
    item = await world.item("t1")

    payload = await world.type.prepare(item)

    assert payload["title"] == "Greetings in the morning"
    assert {k: v for k, v in payload.items() if k != "title"} == dict(item.payload)
    asked = world.files.titled[0]
    assert [e.source for e in asked.entries] == ["", "Guten Morgen"] and asked.opening == OPENING


async def test_a_call_with_a_title_already_asks_no_second_title():
    world = LessonCallWorld()
    await world.ended("t1")
    item = await world.item("t1")
    titled = _with(item, await world.type.prepare(item))

    again = await world.type.prepare(titled)

    assert again == dict(titled.payload) and len(world.files.titled) == 1


async def test_a_failed_title_leaves_none_and_the_card_shows_no_title_for_the_page_to_make_its_own_line():
    world = LessonCallWorld(files=Files(title=""))      # the service's answer when the summary failed or ran late
    await world.ended("t1")
    item = await world.item("t1")

    payload = await world.type.prepare(item)
    card = await world.type.render(_with(item, payload))

    assert "title" not in payload
    assert card.title == ""


async def test_the_card_is_the_title_who_said_what_in_order_and_the_calls_length():
    world = LessonCallWorld()
    await world.ended("t1", minutes=6)
    item = await world.item("t1")

    card = await world.type.render(_with(item, await world.type.prepare(item)))

    assert card.title == "Greetings in the morning"
    assert card.lines == (InboxCardLine(Speaker.LELIK, "Hallo Alex!"), InboxCardLine(Speaker.OWNER, "Guten Morgen"),
                          InboxCardLine(Speaker.LELIK, "Sehr gut."))
    assert card.duration_s == 360.0
    assert card.text == () and card.sender is None


async def test_a_sent_call_is_handed_with_its_files_path_and_the_request_is_the_call_verbatim_to_its_opening():
    world = LessonCallWorld(files=Files(CallTextFileOutcome(saved=True, path="/projects/vokabeln/call.md")))
    await world.ended("t1")
    item = await world.item("t1")
    titled = _with(item, await world.type.prepare(item))

    outcome = await world.type.hand([titled], _context())

    assert outcome.started and outcome.refs == {item.item_id: "/projects/vokabeln/call.md"} and outcome.left == {}
    request = world.files.sent[0]
    assert request == LessonCall.from_payload(item.payload).request()
    assert request.target == "project" and request.opening == OPENING
    assert "Greetings" not in repr(request)                        # the title never enters what is sent


async def test_a_call_that_did_not_go_is_left_out_with_the_saves_reason_and_an_unreadable_one_as_failed():
    world = LessonCallWorld(files=Files(CallTextFileOutcome(saved=False, reason="no_project"),
                                        CallTextFileOutcome(saved=False)))
    await world.ended("t1")
    await world.ended("t2", said="Guten Abend")
    await world.ended("t3", said="Gute Nacht")
    one, two, three = [await world.item(t) for t in ("t1", "t2", "t3")]
    broken = _with(three, {"turns": "not a call"})

    outcome = await world.type.hand([one, two, broken], _context())

    assert outcome.started and outcome.refs == {}
    assert outcome.left == {one.item_id: "no_project", two.item_id: "failed", three.item_id: "failed"}
    assert world.sent_said() == ["Guten Morgen", "Guten Abend"]


async def test_the_card_names_the_course_the_call_opened_with_and_a_failed_read_costs_only_the_name():
    world = LessonCallWorld()
    await world.ended("t1")
    item = await world.item("t1")
    asked = []

    async def name(user_id, slug):
        asked.append((user_id, slug))
        if len(asked) > 1:
            raise RuntimeError("store down")
        return "German"
    named = LessonCallItemType(files=world.files, course_name=name)

    first, second = await named.render(item), await named.render(item)

    assert first.course == "German" and asked[0] == (USER, "vokabeln")
    assert second.course is None and second.lines == first.lines
    assert (await world.type.render(item)).course is None
