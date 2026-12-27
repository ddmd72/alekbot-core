"""The learner's button that puts the call's text away, through the real VoiceSessionService, hub and `/ctl` handler
(VOICE_CALL_LIVE_TEXT_RFC §4.13): what Lelik is told and when, and what the call's end report says of it."""
from typing import Any, List, Tuple

import pytest

from src.domain.voice_text_view import TextMark, Words
from tests.support.control_socket_fake import FakeControlSocket
from tests.unit.services.test_voice_session_live_text import _Call


class _TextCall(_Call):
    def __init__(self, mode: str = "tutor", provider: str = "xai") -> None:
        super().__init__(mode, provider)
        self.conversation: List[Tuple[str, str]] = []
        self.requested = 0
        self.cancelled = 0
        self.report: dict = {}

        async def submit_message(role: str, text: str) -> None:
            self.conversation.append((role, text))

        async def request_response() -> None:
            self.requested += 1

        async def cancel_response() -> None:
            self.cancelled += 1

        async def submit_transcript(**kwargs: Any) -> None:
            self.report = kwargs

        self.provider.submit_message = submit_message          # type: ignore[method-assign]
        self.provider.request_response = request_response      # type: ignore[method-assign]
        self.provider.cancel_response = cancel_response        # type: ignore[method-assign]
        self.service._control_plane.submit_transcript = submit_transcript

    async def view(self, away: Any) -> None:
        await self.page_says({"type": "text_view", "away": away})

    async def reply(self, said: str, item: str, n_bytes: int = 800, *, played: bool = True, asked: str = "") -> None:
        if asked:
            await self.says("user_transcript", text=asked, item_id=f"u-{item}")
        await self.says("response_created")
        await self.audio(n_bytes, item_id=item)
        await self.says("model_transcript", text=said)
        await self.says("response_done")
        if played:
            await self.play(self.playback.sent_bytes)

    async def passage(self) -> None:
        """A passage heard with the text away, as turn 1."""
        await self.view(False)
        await self.reply("Toy greeting", "a1")
        await self.view(True)
        await self.reply("Toy passage", "a2", asked="Toy ready")

    def notes(self) -> List[str]:
        return [text for role, text in self.conversation if role == "system" and "text" in text and "nothing to say" in text]

    def marks(self) -> tuple:
        return self.report.get("text_marks", ())


@pytest.mark.asyncio
async def test_lelik_hears_of_the_button_after_his_greeting_and_then_of_every_change_with_no_reply_asked_for():
    call = await _TextCall().start()
    await call.view(False)
    assert call.notes() == []                      # nothing comes between the opening and the greeting
    await call.reply("Toy greeting", "a1")
    [button] = call.notes()
    assert "has a button" in button and "on their screen" in button
    asked = call.requested

    await call.view(True)
    await call.view(True)                          # what is known already is not told again
    await call.view(False)
    _, away, back = call.notes()
    assert "has put the text of the call away" in away and "has brought the text of the call back" in back
    assert (call.requested, call.cancelled) == (asked, 0)
    await call.end()


@pytest.mark.asyncio
async def test_a_note_while_he_speaks_neither_cuts_his_reply_nor_asks_for_one():
    call = await _TextCall(provider="openai").start()
    await call.view(False)
    await call.reply("Toy greeting", "a1")
    await call.says("response_created")
    await call.audio(800, item_id="a2")
    before = (call.requested, call.cancelled, call.playback.played_bytes)
    await call.view(True)
    assert len(call.notes()) == 2 and (call.requested, call.cancelled, call.playback.played_bytes) == before
    await call.end()


@pytest.mark.asyncio
async def test_a_page_without_the_button_leaves_no_note_and_no_mark():
    call = await _TextCall().start()
    await call.reply("Toy greeting", "a1")
    await call.view("yes")                         # not a state
    await call.end()
    assert call.notes() == [] and "text_marks" not in call.report


@pytest.mark.asyncio
async def test_a_text_put_away_during_the_greeting_is_told_with_the_button_and_kept():
    call = await _TextCall().start()
    await call.view(False)
    await call.view(True)
    await call.reply("Toy greeting", "a1")
    await call.end()
    [note] = call.notes()
    assert "has a button" in note and "Now the text is put away" in note
    assert call.marks() == (TextMark(0, False, True),)


@pytest.mark.asyncio
async def test_the_report_has_each_change_where_it_was_heard_and_not_where_it_was_made():
    call = await _TextCall().start()
    await call.view(False)
    await call.reply("Toy greeting", "a1")
    await call.view(True)                          # after the greeting, before the learner's words
    await call.reply("Toy passage", "a2", played=False, asked="Toy ready")
    await call.play(1200)                          # made whole, half of it heard
    await call.view(False)
    await call.play(1600)
    await call.view(True)                          # heard whole, not answered yet
    await call.reply("Toy reply", "a3", asked="Toy answer")
    await call.view(False)
    await call.end()
    assert [turn.response_text for turn in call.report["buffer"].turns] == ["Toy greeting", "Toy passage", "Toy reply"]
    assert call.marks() == (TextMark(1, False, True), TextMark(1, True, False), TextMark(2, False, True),
                            TextMark(3, False, False))


@pytest.mark.asyncio
async def test_a_reply_made_while_the_one_before_still_plays_is_not_taken_for_the_one_heard():
    call = await _TextCall().start()
    await call.view(False)
    await call.reply("Toy passage", "a1", played=False)
    await call.reply("Toy question", "a2", played=False)
    await call.play(400)
    await call.view(True)
    await call.play(1200)
    await call.view(False)
    await call.end()
    assert call.marks() == (TextMark(0, True, True), TextMark(1, True, False))


@pytest.mark.asyncio
async def test_a_page_back_on_the_channel_says_again_how_it_is_and_only_a_change_counts():
    call = await _TextCall().start()
    await call.view(False)
    await call.reply("Toy greeting", "a1")
    await call.view(True)
    call.page.page_leaves()
    call.page = FakeControlSocket()
    await call.attach(call.page)
    assert "text_view" in call.page.frames()[0]["features"]
    await call.view(True)
    told = len(call.notes())
    await call.view(False)
    await call.end()
    assert (told, len(call.notes())) == (2, 3)
    assert call.marks() == (TextMark(1, False, True), TextMark(1, False, False))


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["interpreter", "lelik"])
async def test_only_a_tutor_call_takes_the_frame(mode):
    call = await _TextCall(mode).start()
    await call.reply("Toy greeting", "a1")
    await call.view(True)
    await call.end()
    assert "text_view" not in call.page.frames()[0]["features"]
    assert call.notes() == [] and "text_marks" not in call.report


@pytest.mark.asyncio
@pytest.mark.parametrize("late", [False, True])
async def test_a_press_right_after_the_answer_stands_after_it_whenever_its_text_comes(late):
    call = await _TextCall().start()
    await call.passage()
    await call.says("speech_started", item_id="u3")
    await call.says("speech_stopped", item_id="u3")
    if not late:
        await call.says("user_transcript", text="Toy answer", item_id="u3")
    await call.view(False)
    await call.reply("Toy reply", "a3", asked="Toy answer" if late else "")
    await call.end()
    assert call.report["buffer"].turns[2].request_text == "Toy answer"
    assert call.marks() == (TextMark(1, False, True), TextMark(2, False, False, Words.AFTER))


@pytest.mark.asyncio
async def test_a_press_when_the_reply_is_made_and_not_yet_heard_stands_after_the_answer_too():
    call = await _TextCall().start()
    await call.passage()
    await call.says("speech_started", item_id="u3")
    await call.says("speech_stopped", item_id="u3")
    await call.reply("Toy reply", "a3", played=False, asked="Toy answer")
    await call.view(False)
    await call.end()
    assert call.marks()[1:] == (TextMark(2, False, False, Words.AFTER),)


@pytest.mark.asyncio
async def test_a_press_while_they_speak_and_one_they_speak_on_after_are_within_their_words():
    call = await _TextCall().start()
    await call.passage()
    await call.says("speech_started", item_id="u3")
    await call.view(False)                         # still speaking
    await call.says("speech_stopped", item_id="u3")
    await call.view(True)                          # said, as it seems
    await call.says("speech_started", item_id="u4")
    await call.says("speech_stopped", item_id="u4")
    await call.reply("Toy reply", "a3", asked="Toy answer")
    await call.end()
    assert call.marks()[1:] == (TextMark(2, False, False, Words.WITHIN), TextMark(2, False, True, Words.WITHIN))


@pytest.mark.asyncio
async def test_the_words_of_an_earlier_turn_place_nothing_in_the_next_one():
    call = await _TextCall().start()
    await call.passage()
    await call.says("speech_started", item_id="u3")
    await call.says("speech_stopped", item_id="u3")
    await call.reply("Toy passage two", "a3", asked="Toy answer")
    await call.view(False)                         # heard, and not answered yet
    await call.says("speech_started", item_id="u4")
    await call.says("speech_stopped", item_id="u4")
    await call.reply("Toy reply", "a4", asked="Toy answer two")
    await call.end()
    assert call.marks()[1:] == (TextMark(3, False, False),)
