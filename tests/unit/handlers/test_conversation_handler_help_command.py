"""`$help`, the unknown-command pointer to it, and the `$new` acknowledgement that tells the truth."""
import ast
import inspect
import textwrap
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.adapters.file_localization_adapter import FileLocalizationAdapter
from src.domain.language import LanguageCode
from src.domain.messaging import MessageContext
from src.domain.settings import ConsolidationSettings
from src.domain.ui_messages import UIMessage
from src.handlers.command_services import CommandServices
from src.handlers.conversation_handler import ConversationHandler
from src.services.localization_service import LocalizationService
from src.utils.capabilities import CAPABILITIES_TEXT

_LOC = LocalizationService(FileLocalizationAdapter())


def _text(lang: str, message: UIMessage, **fmt) -> str:
    template = _LOC.get_ui_string(LanguageCode.from_str(lang), message)
    return template.format(**fmt) if fmt else template


def _handler(binding=None) -> ConversationHandler:
    return ConversationHandler(
        coordinator=MagicMock(), agent_factory=MagicMock(),
        global_config=ConsolidationSettings(threshold=50, batch_size=30),
        localization=_LOC, commands=CommandServices(), channel_binding_service=binding)


async def _reply(command: str, *, lang="en", platform="slack", binding=None) -> str:
    channel = MagicMock()
    channel.send_message = AsyncMock()
    context = MessageContext(text=f"${command}", session_id="user-alex:C-chat", user_id="user-alex",
                             account_id="acct-alex", language=lang, attachments=[],
                             metadata={"platform": platform, "channel": "C-chat"})
    await _handler(binding).handle_command(command, context, channel)
    return channel.send_message.await_args_list[0].args[0]


@pytest.mark.parametrize("lang", ["uk", "en", "fr", "es"])
async def test_help_sends_the_localized_reference(lang):
    assert await _reply("help", lang=lang) == _text(lang, UIMessage.COMMANDS_HELP)


async def test_unknown_command_echoes_and_points_to_help():
    reply = await _reply("geography")
    assert "`geography`" in reply and "$help" in reply


def _binding(companion_config):
    store = MagicMock()
    store.get = AsyncMock(return_value=SimpleNamespace(companion_config=companion_config))
    return store


async def test_new_without_binding_changes_nothing():
    store = MagicMock()
    store.get = AsyncMock(return_value=None)
    assert await _reply("new", binding=store) == _text("en", UIMessage.NEW_TOPIC_NO_EFFECT)


async def test_new_without_binding_service_changes_nothing():
    assert await _reply("reset") == _text("en", UIMessage.NEW_TOPIC_NO_EFFECT)


async def test_new_in_slack_bound_channel_acknowledges():
    assert await _reply("new", binding=_binding(None)) == _text("en", UIMessage.NEW_TOPIC_ACK)


async def test_new_in_slack_companion_channel_changes_nothing():
    assert await _reply("new", binding=_binding({"voice": "x"})) == _text("en", UIMessage.NEW_TOPIC_NO_EFFECT)


async def test_new_on_telegram_changes_nothing():
    assert await _reply("new", platform="telegram", binding=_binding(None)) == _text("en", UIMessage.NEW_TOPIC_NO_EFFECT)


async def test_new_survives_a_failing_binding_lookup():
    store = MagicMock()
    store.get = AsyncMock(side_effect=RuntimeError("store down"))
    assert await _reply("new", binding=store) == _text("en", UIMessage.NEW_TOPIC_NO_EFFECT)


def _dispatched_command_names() -> set:
    tree = ast.parse(textwrap.dedent(inspect.getsource(ConversationHandler.handle_command)))
    names: set = set()

    def strings(node):
        return [e.value for e in getattr(node, "elts", []) if isinstance(e, ast.Constant) and isinstance(e.value, str)]

    for node in ast.walk(tree):
        if isinstance(node, ast.Compare) and len(node.ops) == 1:
            left, op, right = node.left, node.ops[0], node.comparators[0]
            if isinstance(left, ast.Name) and left.id == "command":
                if isinstance(op, ast.Eq) and isinstance(right, ast.Constant) and isinstance(right.value, str):
                    names.add(right.value)
                elif isinstance(op, ast.In):
                    names.update(strings(right))
            elif (isinstance(left, ast.Subscript) and isinstance(left.value, ast.Call)
                  and isinstance(left.value.func, ast.Attribute) and left.value.func.attr == "split"
                  and isinstance(op, ast.Eq)):
                names.update(strings(right))
        elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
              and node.func.attr == "startswith" and isinstance(node.func.value, ast.Name)
              and node.func.value.id == "command" and node.args
              and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
            names.add(node.args[0].value.strip())
    return names


def test_the_dispatch_parser_finds_the_commands():
    names = _dispatched_command_names()
    assert {"help", "consolidate", "geo", "devices", "new", "reset", "admin_cache_reset"} <= names
    assert len(names) >= 12


@pytest.mark.parametrize("lang", ["uk", "en", "fr", "es"])
def test_every_dispatched_command_is_documented(lang):
    help_text = _text(lang, UIMessage.COMMANDS_HELP)
    missing = sorted(n for n in _dispatched_command_names() if "$" + n not in help_text)
    assert not missing


def test_the_user_guide_ends_with_the_english_reference():
    assert CAPABILITIES_TEXT.endswith(_text("en", UIMessage.COMMANDS_HELP))
    assert "Commands (type these to me directly)" not in CAPABILITIES_TEXT
