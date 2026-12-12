from datetime import datetime, timezone
from src.domain.voice_call_buffer import VoiceCallBuffer, VoiceTurnSegment


def test_add_turn_appends_and_extends_transcript():
    buf = VoiceCallBuffer(call_id="c1", turns=[], usage_by_model={}, transcript_text="")
    seg = VoiceTurnSegment(
        request_text="hello",
        response_text="hi there",
        started_at=datetime(2026, 9, 21, tzinfo=timezone.utc),
        ended_at=datetime(2026, 9, 21, 0, 0, 2, tzinfo=timezone.utc),
    )
    buf.add_turn(seg)
    assert buf.turns == [seg]
    assert "hello" in buf.transcript_text and "hi there" in buf.transcript_text


def test_add_usage_accumulates_per_model():
    buf = VoiceCallBuffer(call_id="c1", turns=[], usage_by_model={}, transcript_text="")
    buf.add_usage("gpt-realtime-2.1", audio_input_tokens=100, audio_output_tokens=50)
    buf.add_usage("gpt-realtime-2.1", audio_input_tokens=20, text_output_tokens=5)
    assert buf.usage_by_model["gpt-realtime-2.1"] == {
        "audio_input_tokens": 120,
        "audio_output_tokens": 50,
        "text_output_tokens": 5,
    }


def _two_turns() -> "tuple[VoiceCallBuffer, VoiceTurnSegment]":
    buf = VoiceCallBuffer(call_id="c1")
    at = datetime(2026, 9, 21, tzinfo=timezone.utc)
    buf.add_turn(VoiceTurnSegment(request_text="", response_text="Hola.", started_at=at, ended_at=at))
    cut = VoiceTurnSegment(request_text="otra vez", response_text="Muy bien, otra vez despacio.", started_at=at,
                           ended_at=at)
    buf.add_turn(cut)
    return buf, cut


def test_a_reply_cut_after_it_was_recorded_keeps_what_was_shown_in_the_turn_and_the_transcript():
    buf, cut = _two_turns()

    buf.cut_reply(cut, "Muy bien, ")

    assert (cut.response_text, cut.finish_reason) == ("Muy bien, ", "interrupted")
    assert buf.transcript_text == "\nUser: \nLelik: Hola.\nUser: otra vez\nLelik: Muy bien, "


def test_a_reply_cut_with_no_live_text_keeps_its_text_and_says_it_was_interrupted():
    buf, cut = _two_turns()
    before = buf.transcript_text

    buf.cut_reply(cut, None)

    assert (cut.response_text, cut.finish_reason) == ("Muy bien, otra vez despacio.", "interrupted")
    assert buf.transcript_text == before
