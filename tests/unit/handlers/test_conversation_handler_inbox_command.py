"""ConversationHandler and the owner inbox (VOICE_NOTES_RFC §9.6, §9.7, §10.6): `$inbox` posts the picker, `$inbox status`
answers the counts, an unknown sub-word the usage, no service the unavailable line, a bound channel the refusal; a reply to a
digest is answered by code, the coordinator is never called and nothing is written to any session.

The real `OwnerInboxChat` over the real stores (`ChatWorld`); a channel that records what was posted."""
from types import SimpleNamespace
from typing import List, Optional
from unittest.mock import AsyncMock, MagicMock

from src.adapters.file_localization_adapter import FileLocalizationAdapter
from src.domain.agent import AgentResponse
from src.domain.messaging import MessageContext, SmartResponse
from src.domain.owner_inbox import OwnerInboxState
from src.domain.settings import ConsolidationSettings
from src.domain.ui_messages import UIMessage
from src.handlers.command_services import CommandServices
from src.handlers.conversation_handler import ConversationHandler
from src.locales import en
from src.services.localization_service import LocalizationService
from tests.support.owner_inbox_chat_world import OWNER, OWNER_ACCOUNT, ChatWorld

SESSION = f"{OWNER}:D001"


def ui(message: UIMessage) -> str:
    return en.UI_STRINGS[message.value]


def channel() -> MagicMock:
    ch = MagicMock()
    ch.platform = "slack"
    ch.channel_id = "D001"
    for name in ("send_message", "send_reply", "send_status_with_phrase", "send_status", "send_chunked_message",
                 "update_message", "send_rich_content", "update_status_with_phrase_and_dots"):
        setattr(ch, name, AsyncMock(return_value=("s1", "thinking") if name == "send_status_with_phrase" else None))
    ch.max_message_length = 4000
    ch.supports_message_editing = True
    return ch


class Bindings:
    def __init__(self, bound: bool) -> None:
        self.bound = bound

    async def get_fresh(self, channel_id):
        return SimpleNamespace(agent_type="drive") if self.bound else None

    get = get_fresh


class Rig:
    def __init__(self, world: Optional[ChatWorld] = None, with_chat: bool = True, bound: Optional[bool] = None) -> None:
        self.world = world or ChatWorld()
        self.sessions = MagicMock()
        self.sessions.append_messages_batch = AsyncMock()
        self.coordinator = MagicMock()
        smart = AgentResponse.success(task_id="t1", agent_id="smart", result=SmartResponse(text="Sure."))
        self.coordinator.route_message = AsyncMock(return_value=smart)
        self.coordinator.handle_delegation = AsyncMock(return_value=smart)
        factory = MagicMock()
        factory.ensure_agents_for_user = AsyncMock()
        factory.get_session_store = MagicMock(return_value=self.sessions)
        factory.user_repo = MagicMock()
        factory.user_repo.get_user = AsyncMock(return_value=None)
        self.handler = ConversationHandler(
            coordinator=self.coordinator, agent_factory=factory,
            global_config=ConsolidationSettings(threshold=50, batch_size=30),
            localization=LocalizationService(FileLocalizationAdapter()),
            channel_binding_service=Bindings(bound) if bound is not None else None,
            commands=CommandServices(owner_inbox=self.world.chat if with_chat else None))
        self.channel = channel()

    @property
    def posted(self) -> List[str]:
        return [c.args[0] for c in (*self.channel.send_message.await_args_list, *self.channel.send_reply.await_args_list)]

    async def command(self, text: str) -> None:
        ctx = MessageContext(text=f"${text}", session_id=SESSION, user_id=OWNER, account_id=OWNER_ACCOUNT, language="en",
                             metadata={"event_type": "command", "platform": "slack", "channel": "D001",
                                       "channel_type": "im", "slack_user_id": "U001"})
        await self.handler.handle_command(text, ctx, self.channel)

    async def reply(self, text: str, to: str) -> None:
        ctx = MessageContext(text=text, session_id=SESSION, user_id=OWNER, account_id=OWNER_ACCOUNT, language="en",
                             thread_id=to, metadata={"event_type": "message", "slack_user_id": "U001", "turn_id": None,
                                                     "channel": "D001", "reply_to_message_id": to})
        await self.handler.handle_message(ctx, self.channel)

    @property
    def model_calls(self) -> int:
        return self.coordinator.route_message.await_count + self.coordinator.handle_delegation.await_count


async def test_inbox_posts_the_picker_and_says_nothing_else():
    rig = Rig()
    await rig.world.pending("call dad", "n1")
    await rig.command("inbox")
    assert len(rig.world.poster.posted) == 1 and rig.posted == []


async def test_inbox_with_nothing_pending_says_so():
    rig = Rig()
    await rig.command("inbox")
    assert rig.posted == [ui(UIMessage.OWNER_INBOX_PICKER_NOTHING_WAITING)] and rig.world.poster.posted == []


async def test_inbox_status_answers_the_counts():
    rig = Rig()
    await rig.world.pending("call dad", "n1")
    await rig.command("inbox status")
    [line] = rig.posted
    assert line.startswith("Voice notes: 1 new, 0 failed. Next run:")


async def test_an_unknown_sub_word_answers_the_usage():
    rig = Rig()
    await rig.command("inbox later")
    assert rig.posted == [ui(UIMessage.OWNER_INBOX_USAGE)]


async def test_without_the_service_the_unavailable_line_is_sent():
    rig = Rig(with_chat=False)
    await rig.command("inbox")
    assert rig.posted == [ui(UIMessage.OWNER_INBOX_UNAVAILABLE)]


async def test_in_a_bound_channel_the_command_is_refused_and_nothing_is_posted():
    rig = Rig(bound=True)
    await rig.world.pending("call dad", "n1")
    await rig.command("inbox")
    assert rig.posted == [ui(UIMessage.OWNER_INBOX_BOUND_CHANNEL)] and rig.world.poster.posted == []


async def test_a_failing_binding_lookup_refuses_the_command_with_the_bound_channel_line():
    rig = Rig(bound=False)
    rig.handler._binding_for_turn = AsyncMock(side_effect=RuntimeError("binding store down"))
    await rig.world.pending("call dad", "n1")
    await rig.command("inbox")
    assert rig.posted == [ui(UIMessage.OWNER_INBOX_BOUND_CHANNEL)] and rig.world.poster.posted == []


async def test_a_failing_inbox_service_answers_the_unavailable_line():
    rig = Rig()
    rig.world.chat.status = AsyncMock(side_effect=RuntimeError("inbox store down"))
    await rig.command("inbox status")
    assert rig.posted == [ui(UIMessage.OWNER_INBOX_UNAVAILABLE)]


async def test_in_an_ordinary_channel_with_a_binding_service_the_picker_is_posted():
    rig = Rig(bound=False)
    await rig.world.pending("call dad", "n1")
    await rig.command("inbox")
    assert len(rig.world.poster.posted) == 1


async def test_a_reply_to_a_picker_is_answered_by_code_queues_the_run_and_never_reaches_the_model_or_a_session():
    rig = Rig()
    await rig.world.pending("call dad", "n1")
    await rig.command("inbox")
    ref = rig.world.poster.posted[0][0]

    await rig.reply("1", ref.message_id)

    [answer] = rig.posted
    assert answer == ui(UIMessage.OWNER_INBOX_PICKER_QUEUED).format(types=ui(UIMessage.OWNER_INBOX_TYPE_VOICE_NOTE))
    assert [b["type_id"] for kind, b in rig.world.tasks.worker_tasks() if kind == "owner_inbox_process"] == ["voice_note"]
    assert (await rig.world.item("n1")).state is OwnerInboxState.PENDING
    assert rig.model_calls == 0
    rig.sessions.append_messages_batch.assert_not_called()
    rig.channel.send_status_with_phrase.assert_not_called()


async def test_a_reply_to_a_message_that_is_no_picker_goes_on_as_an_ordinary_turn():
    rig = Rig()
    await rig.world.pending("call dad", "n1")
    await rig.command("inbox")

    await rig.reply("thanks", "1699999999.000001")

    assert rig.model_calls == 1
    assert [kind for kind, _ in rig.world.tasks.worker_tasks() if kind == "owner_inbox_process"] == []
