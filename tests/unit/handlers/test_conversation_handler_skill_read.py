"""
`$skill NAME` (the whole skill as files) and the shortened `$skill list`, through
`ConversationHandler.handle_command`.

The reader is a real `SkillFileResolver` over a mocked repository; the channel is a small fake that records
every file and message in order, so the tests assert on what the owner would receive.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from src.domain.messaging import MessageContext
from src.domain.settings import ConsolidationSettings
from src.domain.skill import Skill, SkillFile, render_skill_md, sha256_text
from src.domain.ui_messages import UIMessage
from src.handlers.command_services import CommandServices
from src.handlers.conversation_handler import ConversationHandler
from src.locales import uk as uk_locale
from src.ports.skill_repository import SkillRepository
from src.services.skill_file_resolver import SkillFileResolver

_USER_ID = "user-test"


def _ui(message: UIMessage, **fmt) -> str:
    template = uk_locale.UI_STRINGS[message.value]
    return template.format(**fmt) if fmt else template


def _context(text: str) -> MessageContext:
    return MessageContext(text=text, session_id="sess-test", user_id=_USER_ID, account_id="acc-test",
                          attachments=[], metadata={})


class FakeChannel:
    """Records what the owner receives; `fail_file_at` makes that (0-based) send_file raise."""

    def __init__(self, fail_file_at=None):
        self.files = []        # (filename, title, bytes)
        self.messages = []     # text of send_message
        self.long_texts = []   # text of send_long_text
        self._fail_file_at = fail_file_at

    async def send_message(self, text, thread_id=None, **_):
        self.messages.append(text)

    async def send_long_text(self, text, link_list=None, thread_id=None):
        self.long_texts.append(text)

    async def send_file(self, content, filename, title=None, thread_id=None, **_):
        if self._fail_file_at is not None and len(self.files) == self._fail_file_at:
            raise RuntimeError("post failed")
        self.files.append((filename, title, content))


def _file(path: str, content: str) -> SkillFile:
    return SkillFile(path=path, sha256=sha256_text(content), size=len(content.encode("utf-8")))


_CUSTOM_CONTENTS = {"references/a.md": "first reference", "b.txt": "second file"}
CUSTOM = Skill(
    name="flight-status", description="Use when x.", body="1. Open.", version=2,
    files=[_file(p, c) for p, c in _CUSTOM_CONTENTS.items()],
)
BUILT_IN = Skill(
    name="skill-creator", description="Builds skills", body="System body.",
    files=[_file("ref.md", "bundle text")],
)


def _repo(custom: dict[str, Skill], contents=None) -> AsyncMock:
    repo = AsyncMock(spec=SkillRepository)
    repo.get_current.side_effect = lambda user_id, name: custom.get(name)
    by_sha = {sha256_text(c): c for c in (contents if contents is not None else _CUSTOM_CONTENTS).values()}
    repo.get_file.side_effect = lambda user_id, name, sha: by_sha.get(sha)
    return repo


def _handler(custom=None, contents=None, system=(BUILT_IN,), service=None) -> tuple:
    repo = _repo(custom or {}, contents)
    reader = SkillFileResolver(repo, system, {"skill-creator": {sha256_text("bundle text"): "bundle text"}})
    skill_service = service or MagicMock()
    session_store = MagicMock()
    session_store.append_messages_batch = AsyncMock()
    agent_factory = MagicMock()
    agent_factory.get_session_store = MagicMock(return_value=session_store)
    handler = ConversationHandler(
        coordinator=MagicMock(), agent_factory=agent_factory,
        global_config=ConsolidationSettings(threshold=50, batch_size=30),
        commands=CommandServices(skills=skill_service, skill_reader=reader),
    )
    return handler, repo, skill_service


# ---------------------------------------------------------------------------
# $skill NAME: dispatch
# ---------------------------------------------------------------------------

class TestDispatch:
    async def test_name_sends_the_skill_files(self):
        handler, _, _ = _handler({"flight-status": CUSTOM})
        channel = FakeChannel()

        await handler.handle_command("skill flight-status", _context("skill flight-status"), channel)

        assert len(channel.files) == 3 and channel.messages == []

    async def test_capitalised_name_reaches_the_same_skill(self):
        handler, repo, _ = _handler({"flight-status": CUSTOM})
        channel = FakeChannel()

        await handler.handle_command("skill Flight-Status", _context("skill Flight-Status"), channel)

        assert [f[0] for f in channel.files][0] == "flight-status.SKILL.md"
        repo.get_current.assert_awaited_once_with(_USER_ID, "flight-status")

    async def test_list_still_lists(self):
        service = MagicMock()
        service.list_owned = AsyncMock(return_value=([CUSTOM], [BUILT_IN]))
        handler, repo, _ = _handler(service=service)
        channel = FakeChannel()

        await handler.handle_command("skill list", _context("skill list"), channel)

        assert "- flight-status — Use when x." in channel.long_texts[0]
        assert channel.files == []
        repo.get_current.assert_not_awaited()

    @pytest.mark.parametrize("command", ["skill save", "skill delete"])
    async def test_verb_without_argument_is_usage_and_never_a_lookup(self, command):
        handler, repo, _ = _handler({"flight-status": CUSTOM})
        channel = FakeChannel()

        await handler.handle_command(command, _context(command), channel)

        assert channel.messages == [_ui(UIMessage.SKILL_USAGE)]
        assert channel.files == []
        repo.get_current.assert_not_awaited()

    async def test_name_with_extra_words_is_usage(self):
        handler, repo, _ = _handler({"flight-status": CUSTOM})
        channel = FakeChannel()

        await handler.handle_command("skill flight-status extra", _context("skill flight-status extra"), channel)

        assert channel.messages == [_ui(UIMessage.SKILL_USAGE)]
        repo.get_current.assert_not_awaited()

    async def test_bare_skill_usage_mentions_the_name_form(self):
        handler, _, _ = _handler()
        channel = FakeChannel()

        await handler.handle_command("skill", _context("skill"), channel)

        assert channel.messages == [_ui(UIMessage.SKILL_USAGE)]
        assert "$skill NAME" in channel.messages[0]

    async def test_invalid_name_answers_not_found_without_a_lookup(self):
        handler, repo, _ = _handler()
        channel = FakeChannel()

        await handler.handle_command("skill a/b", _context("skill a/b"), channel)

        assert channel.messages == [_ui(UIMessage.SKILL_NOT_FOUND, name="a/b")]
        repo.get_current.assert_not_awaited()


# ---------------------------------------------------------------------------
# $skill NAME: files
# ---------------------------------------------------------------------------

class TestFiles:
    async def test_custom_skill_sends_skill_md_then_each_file_in_order(self):
        handler, _, _ = _handler({"flight-status": CUSTOM})
        channel = FakeChannel()

        await handler.handle_command("skill flight-status", _context("skill flight-status"), channel)

        assert [f[0] for f in channel.files] == [
            "flight-status.SKILL.md", "flight-status.references__a.md", "flight-status.b.txt",
        ]
        assert [f[1] for f in channel.files] == [
            _ui(UIMessage.SKILL_FILE_TITLE, name="flight-status", path=p)
            for p in ("SKILL.md", "references/a.md", "b.txt")
        ]
        assert channel.files[0][2] == render_skill_md(CUSTOM).encode("utf-8")
        assert channel.files[1][2] == b"first reference"
        assert channel.files[2][2] == b"second file"

    async def test_built_in_skill_is_served_from_the_bundle(self):
        handler, repo, _ = _handler()
        channel = FakeChannel()

        await handler.handle_command("skill skill-creator", _context("skill skill-creator"), channel)

        assert [f[0] for f in channel.files] == ["skill-creator.SKILL.md", "skill-creator.ref.md"]
        assert channel.files[1][2] == b"bundle text"
        repo.get_file.assert_not_awaited()

    async def test_custom_skill_shadows_the_built_in_of_the_same_name(self):
        own = Skill(name="skill-creator", description="My own version", body="Mine.", version=1)
        handler, _, _ = _handler({"skill-creator": own})
        channel = FakeChannel()

        await handler.handle_command("skill skill-creator", _context("skill skill-creator"), channel)

        assert [f[0] for f in channel.files] == ["skill-creator.SKILL.md"]
        assert channel.files[0][2] == render_skill_md(own).encode("utf-8")

    async def test_unknown_name_answers_not_found(self):
        handler, _, _ = _handler()
        channel = FakeChannel()

        await handler.handle_command("skill ghost", _context("skill ghost"), channel)

        assert channel.messages == [_ui(UIMessage.SKILL_NOT_FOUND, name="ghost")]
        assert channel.files == []

    async def test_second_post_failing_stops_and_answers_unavailable(self):
        handler, _, _ = _handler({"flight-status": CUSTOM})
        channel = FakeChannel(fail_file_at=1)

        await handler.handle_command("skill flight-status", _context("skill flight-status"), channel)

        assert [f[0] for f in channel.files] == ["flight-status.SKILL.md"]
        assert channel.messages == [_ui(UIMessage.SKILL_UNAVAILABLE)]

    async def test_missing_content_answers_unavailable_and_sends_nothing(self):
        handler, _, _ = _handler({"flight-status": CUSTOM}, contents={"b.txt": "second file"})
        channel = FakeChannel()

        await handler.handle_command("skill flight-status", _context("skill flight-status"), channel)

        assert channel.files == []
        assert channel.messages == [_ui(UIMessage.SKILL_UNAVAILABLE)]


# ---------------------------------------------------------------------------
# $skill list
# ---------------------------------------------------------------------------

class TestShortList:
    async def test_long_descriptions_are_cut_and_every_name_is_sent_in_one_long_text(self):
        long_description = " ".join(["Use when the owner asks about flights"] * 7)[:250]
        assert len(long_description) == 250
        custom = [Skill(name=f"flight-status-{i}", description=long_description, body="b") for i in range(12)]
        service = MagicMock()
        service.list_owned = AsyncMock(return_value=(custom, [BUILT_IN]))
        handler, _, _ = _handler(service=service)
        channel = FakeChannel()

        await handler.handle_command("skill list", _context("skill list"), channel)

        assert channel.messages == []
        assert len(channel.long_texts) == 1
        text = channel.long_texts[0]
        for skill in custom:
            assert f"- {skill.name} — " in text
        lines = [ln for ln in text.splitlines() if ln.startswith("- flight-status-")]
        assert len(lines) == 12
        assert all(ln.endswith("…") for ln in lines)
        assert long_description not in text
        assert "- skill-creator" in text

    async def test_a_short_description_is_unchanged(self):
        service = MagicMock()
        service.list_owned = AsyncMock(return_value=([CUSTOM], []))
        handler, _, _ = _handler(service=service)
        channel = FakeChannel()

        await handler.handle_command("skill list", _context("skill list"), channel)

        assert "- flight-status — Use when x. (" in channel.long_texts[0]
        assert "…" not in channel.long_texts[0]

    async def test_header_addresses_the_owner_informally(self):
        service = MagicMock()
        service.list_owned = AsyncMock(return_value=([], []))
        handler, _, _ = _handler(service=service)
        channel = FakeChannel()

        await handler.handle_command("skill list", _context("skill list"), channel)

        assert channel.long_texts[0].startswith("Твої навички:")
