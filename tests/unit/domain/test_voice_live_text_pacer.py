"""LiveTextPacer (VOICE_CALL_LIVE_TEXT_RFC §4.2, §4.4, §4.7): Lelik's phrases are released by the played audio, at
their anchors; the caller's lines keep the order the turns happened; `seq` runs across every frame.

The cut, the snapshot, the memory bound and the counts: `test_voice_live_text_pacer_cut.py`."""
import pytest

from src.domain.voice_live_text_pacer import LiveTextPacer

BPM = 8  # μ-law 8 kHz: bytes per ms
_CALLER = "We have a booking under RM-55120."
_P1 = "Abbiamo una prenotazione "
_P2 = "con il codice "
_P3 = "RM-55120."


def _reply(pacer: LiveTextPacer, item: str = "item-a8", start: int = 1000) -> None:
    pacer.reply_started()
    pacer.reply_audio(item, start)


def _ops(frames):
    return [(frame["line"], frame["op"], frame.get("text", frame.get("status"))) for frame in frames]


# ------------------------------------------------------------------ anchors


def test_a_phrase_with_an_offset_is_released_when_its_audio_plays():
    pacer = LiveTextPacer(BPM)
    _reply(pacer, start=1000)
    pacer.reply_delta("item-a8", _P2, 2240, sent_bytes=40_000)
    anchor = 1000 + 2240 * BPM

    assert pacer.tick(anchor - 1) == []
    assert _ops(pacer.tick(anchor)) == [("l1", "append", _P2)]


def test_a_phrase_without_an_offset_is_anchored_where_it_arrived():
    pacer = LiveTextPacer(BPM)
    _reply(pacer, start=1000)
    pacer.reply_delta("item-a8", _P1, None, sent_bytes=5000)

    assert pacer.tick(4999) == []
    assert _ops(pacer.tick(5000)) == [("l1", "append", _P1)]


def test_a_phrase_before_its_items_audio_is_held_then_anchored_at_that_audio():
    pacer = LiveTextPacer(BPM)
    pacer.reply_started()
    pacer.reply_delta("item-a8", _P1, 0, sent_bytes=0)
    pacer.reply_delta("item-a8", _P2, 1920, sent_bytes=0)

    assert pacer.tick(10**9) == []  # held: nothing is known of where its audio starts

    pacer.reply_audio("item-a8", 3000)
    assert _ops(pacer.tick(3000)) == [("l1", "append", _P1)]
    assert pacer.tick(3000 + 1920 * BPM - 1) == []
    assert _ops(pacer.tick(3000 + 1920 * BPM)) == [("l1", "append", _P2)]


def test_a_delta_without_an_item_counts_from_the_lines_first_item():
    pacer = LiveTextPacer(BPM)
    _reply(pacer, "item-a8", start=2000)
    pacer.reply_delta(None, _P1, 100, sent_bytes=0)

    assert pacer.tick(2000 + 100 * BPM - 1) == []
    assert _ops(pacer.tick(2000 + 100 * BPM)) == [("l1", "append", _P1)]


def test_a_second_item_of_the_reply_counts_from_its_own_start():
    pacer = LiveTextPacer(BPM)
    _reply(pacer, "item-a8", start=0)
    pacer.reply_delta("item-a8", _P1, 0, sent_bytes=0)
    pacer.reply_audio("item-a9", 50_000)
    pacer.reply_delta("item-a9", _P3, 0, sent_bytes=0)

    assert _ops(pacer.tick(49_999)) == [("l1", "append", _P1)]
    assert _ops(pacer.tick(50_000)) == [("l1", "append", _P3)]


# ------------------------------------------------------------------ release


def test_nothing_is_released_below_the_anchor():
    pacer = LiveTextPacer(BPM)
    _reply(pacer, start=0)
    pacer.reply_delta("item-a8", _P1, 500, sent_bytes=0)

    for played in (0, 1000, 500 * BPM - 1):
        assert pacer.tick(played) == []


def test_one_tick_releases_several_phrases_as_one_append_joined_verbatim():
    pacer = LiveTextPacer(BPM)
    _reply(pacer, start=0)
    pacer.reply_delta("item-a8", _P1, 0, sent_bytes=0)
    pacer.reply_delta("item-a8", _P2, 1000, sent_bytes=0)
    pacer.reply_delta("item-a8", _P3, 2000, sent_bytes=0)

    frames = pacer.tick(1000 * BPM)
    assert _ops(frames) == [("l1", "append", _P1 + _P2)]
    assert frames[0]["who"] == "lelik"
    assert "kind" not in frames[0]
    assert _ops(pacer.tick(2000 * BPM)) == [("l1", "append", _P3)]


def test_the_lag_delays_the_release():
    pacer = LiveTextPacer(BPM, lag_ms=120)
    _reply(pacer, start=0)
    pacer.reply_delta("item-a8", _P1, 1000, sent_bytes=0)

    assert pacer.tick(1000 * BPM) == []
    assert pacer.tick((1000 + 120) * BPM - 1) == []
    assert _ops(pacer.tick((1000 + 120) * BPM)) == [("l1", "append", _P1)]


def test_an_empty_delta_is_ignored():
    pacer = LiveTextPacer(BPM)
    _reply(pacer, start=0)
    pacer.reply_delta("item-a8", "", 0, sent_bytes=0)

    assert pacer.tick(10**6) == []
    assert pacer.stats["phrases"] == 0


def test_a_delta_before_any_reply_is_dropped():
    pacer = LiveTextPacer(BPM)
    pacer.reply_delta("item-a8", _P1, None, sent_bytes=0)

    assert pacer.tick(10**6) == []
    assert pacer.stats["dropped"] == 1


# ------------------------------------------------------------------ end


def test_the_line_ends_done_only_after_its_last_phrase_is_released():
    pacer = LiveTextPacer(BPM)
    _reply(pacer, start=0)
    pacer.reply_delta("item-a8", _P1, 0, sent_bytes=0)
    pacer.reply_delta("item-a8", _P3, 2000, sent_bytes=0)
    pacer.reply_done()

    assert _ops(pacer.tick(0)) == [("l1", "append", _P1)]
    assert pacer.tick(2000 * BPM - 1) == []
    assert _ops(pacer.tick(2000 * BPM)) == [("l1", "append", _P3), ("l1", "end", "done")]
    end = pacer.snapshot()["lines"][0]
    assert end["status"] == "done"
    assert pacer.tick(10**9) == []


def test_an_end_frame_has_no_who():
    pacer = LiveTextPacer(BPM)
    _reply(pacer, start=0)
    pacer.reply_delta("item-a8", _P1, 0, sent_bytes=0)
    pacer.reply_done()

    end = pacer.tick(0)[-1]
    assert end == {"v": 1, "seq": end["seq"], "type": "line", "line": "l1", "op": "end", "status": "done"}


def test_a_held_phrase_is_dropped_when_the_reply_ends():
    pacer = LiveTextPacer(BPM)
    _reply(pacer, "item-a8", start=0)
    pacer.reply_delta("item-a8", _P1, 0, sent_bytes=0)
    pacer.reply_delta("item-a9", _P2, 0, sent_bytes=0)  # item-a9's audio never comes
    pacer.reply_done()

    assert _ops(pacer.tick(0)) == [("l1", "append", _P1), ("l1", "end", "done")]
    assert pacer.stats["dropped"] == 1


def test_a_reply_that_ends_with_no_text_never_reaches_the_page():
    pacer = LiveTextPacer(BPM)
    pacer.reply_started()  # a reply that only calls a tool
    pacer.reply_done()

    assert pacer.tick(10**6) == []
    assert pacer.snapshot()["lines"] == []


def test_reply_done_leaves_a_closed_line_alone_and_a_late_delta_is_dropped():
    pacer = LiveTextPacer(BPM)
    _reply(pacer, start=0)
    pacer.reply_delta("item-a8", _P1, 0, sent_bytes=0)
    pacer.reply_done()
    pacer.tick(0)
    pacer.reply_done()
    pacer.reply_delta("item-a8", _P2, 10, sent_bytes=0)

    assert pacer.tick(10**6) == []
    assert pacer.stats["dropped"] == 1


# ------------------------------------------------------------------ caller lines


def test_a_caller_line_allocated_before_the_reply_keeps_the_lower_id():
    pacer = LiveTextPacer(BPM)
    pacer.caller_turn("item-u7")       # speech_stopped
    _reply(pacer, "item-a8", start=0)  # xAI: the reply starts before the transcript arrives
    pacer.reply_delta("item-a8", _P1, 0, sent_bytes=0)
    pacer.caller_turn("item-u7")       # turn_committed: the fallback is idempotent
    pacer.caller_text("item-u7", _CALLER)

    frames = pacer.tick(0)
    assert _ops(frames) == [("l1", "set", _CALLER), ("l2", "append", _P1)]
    assert frames[0]["who"] == "caller"


def test_a_caller_line_is_not_paced():
    pacer = LiveTextPacer(BPM)
    pacer.caller_turn("item-u7")
    pacer.caller_text("item-u7", _CALLER)

    assert _ops(pacer.tick(0)) == [("l1", "set", _CALLER)]


def test_a_caller_line_is_never_sent_before_it_has_text():
    pacer = LiveTextPacer(BPM)
    pacer.caller_turn("item-u7")

    assert pacer.tick(10**6) == []
    assert pacer.snapshot()["lines"] == []


def test_an_empty_transcript_removes_the_line_and_sends_nothing():
    pacer = LiveTextPacer(BPM)
    pacer.caller_turn("item-u7")
    pacer.caller_text("item-u7", "  ")
    pacer.caller_turn("item-u8")
    pacer.caller_text("item-u8", _CALLER)

    assert _ops(pacer.tick(0)) == [("l2", "set", _CALLER)]
    assert [line["line"] for line in pacer.snapshot()["lines"]] == ["l2"]


def test_an_empty_transcript_with_no_line_sends_nothing():
    pacer = LiveTextPacer(BPM)
    pacer.caller_text("item-u7", "")
    pacer.caller_text(None, "")

    assert pacer.tick(0) == []
    assert pacer.stats["lines"] == 0


def test_a_transcript_without_an_item_fills_the_oldest_waiting_line():
    pacer = LiveTextPacer(BPM)
    pacer.caller_turn(None)
    pacer.caller_turn(None)
    pacer.caller_text(None, _CALLER)
    pacer.caller_text(None, "Lelik, how do I say thank you in Italian?")

    assert _ops(pacer.tick(0)) == [("l1", "set", _CALLER), ("l2", "set", "Lelik, how do I say thank you in Italian?")]


def test_a_transcript_with_no_line_allocates_one():
    pacer = LiveTextPacer(BPM)
    _reply(pacer, start=0)
    pacer.caller_text("item-u7", _CALLER, ask=True)

    frames = pacer.tick(0)
    assert _ops(frames) == [("l2", "set", _CALLER)]
    assert frames[0]["kind"] == "ask"


def test_the_kind_is_fixed_when_the_line_is_allocated():
    pacer = LiveTextPacer(BPM)
    pacer.caller_turn("item-u7", ask=False)
    pacer.caller_text("item-u7", _CALLER, ask=True)

    assert "kind" not in pacer.tick(0)[0]


# ------------------------------------------------------------------ kind and seq


def test_an_ask_exchange_marks_both_lines_and_the_snapshot():
    pacer = LiveTextPacer(BPM)
    question = "Lelik, how do I say thank you in Italian?"
    pacer.caller_turn("item-u7", ask=True)
    pacer.reply_started(ask=True)
    pacer.reply_audio("item-a8", 0)
    pacer.caller_text("item-u7", question)
    pacer.reply_delta("item-a8", _P1, 0, sent_bytes=0)
    pacer.reply_done()

    frames = pacer.tick(0)
    assert [(f["line"], f["op"], f.get("kind")) for f in frames] == [
        ("l1", "set", "ask"), ("l2", "append", "ask"), ("l2", "end", None)]
    assert [line.get("kind") for line in pacer.snapshot()["lines"]] == ["ask", "ask"]

    pacer.caller_turn("item-u9")
    pacer.caller_text("item-u9", _CALLER)
    pacer.reply_started()
    assert "kind" not in pacer.tick(0)[0]


def test_seq_rises_strictly_across_ticks_and_snapshots():
    pacer = LiveTextPacer(BPM)
    pacer.caller_turn("item-u7")
    pacer.caller_text("item-u7", _CALLER)
    _reply(pacer, start=0)
    pacer.reply_delta("item-a8", _P1, 0, sent_bytes=0)
    pacer.reply_delta("item-a8", _P2, 100, sent_bytes=0)
    pacer.reply_done()

    seqs = [frame["seq"] for frame in pacer.tick(0)]
    seqs.append(pacer.snapshot()["seq"])
    seqs += [frame["seq"] for frame in pacer.tick(100 * BPM)]
    seqs.append(pacer.snapshot()["seq"])

    assert seqs == list(range(1, len(seqs) + 1))
    assert len(seqs) == 6  # set, append, snapshot, append, end, snapshot


# ------------------------------------------------------------------ lesson notes (tutor calls)


def test_a_note_is_a_whole_lelik_line_after_its_reply_sent_at_once_while_the_reply_waits_for_its_audio():
    pacer = LiveTextPacer(BPM)
    _reply(pacer, start=0)
    pacer.reply_delta("item-a8", _P1, 0, sent_bytes=0)
    pacer.reply_delta("item-a8", _P2, 500, sent_bytes=0)
    pacer.note("note one")

    frames = pacer.tick(0)
    assert [(f["line"], f["op"], f.get("who"), f.get("kind"), f.get("text", f.get("status"))) for f in frames] == [
        ("l1", "append", "lelik", None, _P1),
        ("l2", "set", "lelik", "note", "note one"), ("l2", "end", None, None, "done")]

    # The reply's later text still lands on the reply's line, not on the note.
    pacer.reply_delta("item-a8", _P3, 600, sent_bytes=0)
    pacer.reply_done()
    assert _ops(pacer.tick(600 * BPM)) == [("l1", "append", _P2 + _P3), ("l1", "end", "done")]
    assert [(line["line"], line.get("kind"), line["text"]) for line in pacer.snapshot()["lines"]] == [
        ("l1", None, _P1 + _P2 + _P3), ("l2", "note", "note one")]


def test_a_cut_keeps_a_note_and_a_blank_note_allocates_nothing():
    pacer = LiveTextPacer(BPM)
    _reply(pacer, start=0)
    pacer.reply_delta("item-a8", _P1, 100, sent_bytes=0)
    pacer.note("   ")
    pacer.note("note one")
    pacer.cut(0)   # the barge-in drops the unplayed reply, which had nothing shown

    assert _ops(pacer.tick(0)) == [("l2", "set", "note one"), ("l2", "end", "done")]


# ------------------------------------------------------------------ closed listening texts (tutor calls, RFC §4.12)

_T1 = "El tren sale de la estación a las ocho de la mañana. "
_T2 = "El viaje dura dos horas y pasa junto al mar. "
_T3 = "El albergue está cerca. "
_TEXT = _T1 + _T2 + _T3
_ASK = "¿A qué hora sale el tren?"


def _say(pacer: LiveTextPacer, item: str, *phrases: str, start: int = 0, done: bool = True) -> int:
    """One generated reply: a phrase every 100 ms from byte `start`. Returns the byte its last phrase starts at."""
    pacer.reply_started()
    pacer.reply_audio(item, start)
    for index, phrase in enumerate(phrases):
        pacer.reply_delta(item, phrase, index * 100, sent_bytes=0)
    if done:
        pacer.reply_done()
    return start + (len(phrases) - 1) * 100 * BPM


def _marks(frames):
    return [(f["line"], f["type"] if f["type"] != "line" else f["op"],
             f.get("state") or f.get("text") or f.get("status")) for f in frames]


def _assert_no_word_of_the_text(*frames_or_snapshots) -> None:
    out = str(frames_or_snapshots)
    for sentence in (_T1, _T2, _T3):
        assert sentence.strip() not in out and sentence.split()[1] + " " + sentence.split()[2] not in out


def _closed_pacer(text: str = _TEXT, **kwargs) -> LiveTextPacer:
    pacer = LiveTextPacer(BPM, **kwargs)
    pacer.reply_started()
    pacer.close_text(text)   # a response that only made the call
    pacer.reply_done()
    pacer.tick(0)
    return pacer


def test_a_closed_text_reaches_the_page_as_a_mark_in_step_with_the_voice_and_its_questions_as_text():
    pacer = _closed_pacer()
    # The third phrase holds the end of the text and the start of the question.
    end = _say(pacer, "item-a8", _T1, _T2, _T3 + "¿A qué ", "hora sale el tren?")

    assert _marks(pacer.tick(0)) == [("l2", "closed_text", "reading")]
    assert pacer.tick(100 * BPM) == []
    assert _marks(pacer.tick(200 * BPM)) == [("l2", "closed_text", "read"), ("l3", "append", "¿A qué ")]
    assert _marks(pacer.tick(end)) == [("l3", "append", "hora sale el tren?"), ("l3", "end", "done")]
    assert pacer.reply_shown("item-a8") == _TEXT + _ASK   # the call's record is whole


def test_a_text_read_on_in_the_reply_that_closed_it_is_its_reading():
    pacer = LiveTextPacer(BPM)
    _reply(pacer, start=0)
    pacer.reply_delta("item-a8", "Ahora escucha. ", 0, sent_bytes=0)
    first = pacer.tick(0)
    assert pacer.close_text(_TEXT) is False
    pacer.reply_delta("item-a8", _TEXT, 100, sent_bytes=0)
    assert pacer.reading_owes_reply() is True       # its last word so far is the text's
    pacer.reply_delta("item-a8", _ASK, 200, sent_bytes=0)
    assert pacer.reading_owes_reply() is False      # it went on to the questions
    pacer.reply_done()

    assert _marks(first + pacer.tick(200 * BPM)) == [
        ("l1", "append", "Ahora escucha. "), ("l1", "end", "done"), ("l2", "closed_text", "read"),
        ("l3", "append", _ASK), ("l3", "end", "done")]
    # The text has been read: a sentence of it said alone in the next reply is shown.
    _say(pacer, "item-a9", "Muy bien. " + _T1, start=8000)
    assert _marks(pacer.tick(8000))[0] == ("l4", "append", "Muy bien. " + _T1)


def test_a_text_closed_only_after_it_was_generated_keeps_back_all_that_has_not_been_played():
    pacer = LiveTextPacer(BPM)
    _reply(pacer, start=0)
    for index, phrase in enumerate((_T1, _T2, _T3)):
        pacer.reply_delta("item-a8", phrase, index * 100, sent_bytes=0)
    pacer.tick(0)                       # the first phrase is out before the call comes

    assert pacer.close_text(_TEXT) is True
    pacer.reply_done()
    assert _marks(pacer.tick(200 * BPM)) == [("l1", "end", "done"), ("l2", "closed_text", "read")]


def test_opening_sends_the_whole_text_in_its_place_and_the_snapshot_holds_it_from_then_on():
    pacer = _closed_pacer()
    _say(pacer, "item-a8", _T1, _T2, _T3, _ASK)
    frames = pacer.tick(300 * BPM)
    closed = pacer.snapshot()
    _assert_no_word_of_the_text(frames, closed)
    assert closed["closed_texts"] == [{"line": "l2", "state": "read"}]
    assert [line["line"] for line in closed["lines"]] == ["l3"]

    pacer.caller_turn("item-u7")
    pacer.caller_text("item-u7", "A las ocho.")
    assert pacer.open_text() is True

    assert _marks(pacer.tick(300 * BPM)) == [
        ("l2", "append", _TEXT), ("l2", "end", "done"), ("l4", "set", "A las ocho.")]
    opened = pacer.snapshot()
    assert "closed_texts" not in opened
    assert opened["lines"][0] == {"line": "l2", "who": "lelik", "text": _TEXT, "status": "done"}


def test_a_snapshot_taken_while_the_text_is_read_or_queued_holds_no_word_of_it():
    pacer = _closed_pacer()
    _say(pacer, "item-a8", _T1, _T2, _T3)
    before = pacer.snapshot()           # generated, not played
    pacer.tick(0)
    during = pacer.snapshot()

    _assert_no_word_of_the_text(before, during)
    assert "closed_texts" not in before
    assert during["closed_texts"] == [{"line": "l2", "state": "reading"}]


def test_a_barge_in_leaks_nothing_and_the_reading_that_goes_on_is_kept_back_too():
    pacer = _closed_pacer()
    _say(pacer, "item-a8", _T1, _T2, _T3)
    frames = pacer.tick(0)
    pacer.cut(100 * BPM)
    pacer.reply_delta("item-a8", _T3, 300, sent_bytes=0)     # a late delta of the cut reply
    pacer.caller_turn("item-u7")
    frames += pacer.tick(10**6)
    _say(pacer, "item-a9", "Sigo. ", "dura dos horas y pasa junto al mar. " + _T3, start=8000)
    frames += pacer.tick(10**6)

    _assert_no_word_of_the_text(frames, pacer.snapshot())
    assert _marks(frames) == [("l2", "closed_text", "reading"), ("l2", "closed_text", "read"),
                              ("l4", "append", "Sigo. "), ("l4", "end", "done"), ("l5", "closed_text", "read")]
    assert pacer.reply_shown("item-a8") == _T1 + _T2          # the record: what was played

    pacer.caller_turn("item-u8")
    pacer.open_text()
    assert _marks(pacer.tick(10**6))[:2] == [("l2", "append", _T1 + _T2), ("l2", "end", "interrupted")]


def test_a_reading_cut_before_it_was_heard_is_still_awaited():
    pacer = _closed_pacer()
    _say(pacer, "item-a8", "Escucha. ", _T1, _T2, _T3, start=800)
    pacer.cut(800)                                  # only the introduction was heard
    # Read again with words changed: only the rule for the reading itself keeps those back.
    _say(pacer, "item-a9", "El autobús sale por la tarde. ", _T2, _T3, start=8000)
    frames = pacer.tick(10**6)

    assert "autobús" not in str(frames) and "autobús" not in str(pacer.snapshot())


def test_an_answer_given_while_the_reading_is_awaited_is_shown_and_the_reading_stays_awaited():
    pacer = _closed_pacer()
    pacer.caller_turn("item-u7")
    _say(pacer, "item-a8", "Claro, hablo más despacio. ", "¿Seguimos?", done=False)
    assert pacer.tick(0) == []                      # not known yet; the voice does not wait for it
    pacer.reply_done()
    assert _marks(pacer.tick(100 * BPM)) == [
        ("l3", "append", "Claro, hablo más despacio. ¿Seguimos?"), ("l3", "end", "done")]

    _say(pacer, "item-a9", "Vale, escucha. ", "El autobús sale por la tarde. ", _T2, _T3, _ASK, start=8000)
    assert _marks(pacer.tick(10**6)) == [
        ("l4", "closed_text", "read"), ("l5", "append", _ASK), ("l5", "end", "done")]


@pytest.mark.parametrize("text,last", [(_TEXT, _T3), ("Me llamo Ana. Tengo un libro. ", "Tengo un libro. ")])
def test_a_resumed_reading_is_kept_back_however_short_until_the_last_sentence_was_heard(text, last):
    pacer = _closed_pacer(text=text)
    _say(pacer, "item-a8", text[:-len(last)], last)
    pacer.tick(0)
    pacer.cut(0)
    pacer.caller_turn("item-u7")
    _say(pacer, "item-a9", "Sigo. ", last, _ASK, start=8000)
    assert last.strip() not in str(pacer.tick(10**6))

    # Heard to its end now: the same sentence as a comment on an answer is shown.
    pacer.caller_turn("item-u8")
    _say(pacer, "item-b1", "Muy bien. ", last, "¿Y qué más?", start=16000)
    assert last.strip() in str(pacer.tick(10**6))


def test_a_cut_keeps_back_a_phrase_nobody_could_judge_yet():
    pacer = _closed_pacer()
    _say(pacer, "item-a8", _T1, _T2, _T3)
    pacer.tick(10**6)
    _say(pacer, "item-a9", "Otra vez. ", "El tren sale de ", start=8000, done=False)
    assert "El tren" not in str(pacer.tick(10**6))
    pacer.cut(10**6)

    assert _marks(pacer.tick(10**6))[-1] == ("l4", "closed_text", "read")


def test_a_phrase_waits_behind_one_that_is_undecided():
    pacer = _closed_pacer()
    _say(pacer, "item-a8", _T1, _T2, _T3)
    pacer.tick(10**6)
    # The first item has no audio yet; what was said after it must not come out before it.
    pacer.reply_started()
    pacer.reply_delta("item-a9", "Primero. ", 0, sent_bytes=8000)
    pacer.reply_delta("item-b1", "Después. ", None, sent_bytes=8000)
    assert pacer.tick(10**6) == []
    pacer.reply_audio("item-a9", 8000)
    pacer.reply_done()
    assert _marks(pacer.tick(10**6))[0][1:] == ("append", "Primero. Después. ")


def test_a_second_reading_nobody_closed_is_kept_back_and_leaves_a_mark_of_its_own():
    pacer = _closed_pacer()
    _say(pacer, "item-a8", _T1, _T2, _T3, _ASK)
    pacer.tick(300 * BPM)
    pacer.caller_turn("item-u7")
    _say(pacer, "item-a9", "Claro. " + _T1, _T2, _T3, start=8000)
    frames = pacer.tick(10**6)

    _assert_no_word_of_the_text(frames, pacer.snapshot())
    assert _marks(frames) == [("l5", "append", "Claro. "), ("l5", "end", "done"), ("l6", "closed_text", "read")]
    pacer.caller_turn("item-u8")
    pacer.open_text()
    assert [m for m in _marks(pacer.tick(10**6)) if m[1] == "append"] == [
        ("l2", "append", _TEXT), ("l6", "append", _TEXT)]


def test_a_sentence_still_being_generated_waits_for_its_end():
    pacer = _closed_pacer()
    _say(pacer, "item-a8", _T1, _T2, _T3)
    pacer.tick(10**6)
    _say(pacer, "item-a9", "El tren ", start=8000, done=False)

    assert pacer.tick(8000) == []        # the start of a second reading, or of an ordinary sentence
    pacer.reply_delta("item-a9", "sale de la estación a las ocho de la mañana. ", 100, sent_bytes=0)
    assert pacer.tick(8000) == []        # one sentence of the text: a comment, or a second reading
    pacer.reply_delta("item-a9", _T2, 200, sent_bytes=0)
    assert _marks(pacer.tick(8000)) == [("l3", "closed_text", "reading")]


def test_a_transcript_whose_turn_was_never_announced_is_a_turn_of_the_caller_too():
    pacer = _closed_pacer()
    _say(pacer, "item-a8", _T1, _T2, _T3 + _ASK)
    pacer.tick(10**6)
    assert pacer.open_text() is False
    pacer.caller_text("item-u7", "A las ocho.")
    assert pacer.open_text() is True


def test_a_cut_in_an_older_text_leaves_the_reading_of_the_next_one_awaited():
    pacer = _closed_pacer()
    _say(pacer, "item-a8", _T1, _T2, _T3)
    pacer.reply_started()                  # generated while the first text still plays: it only closes a second one
    pacer.close_text("La playa es larga y tranquila. Hace frío.")
    pacer.reply_done()
    pacer.tick(0)
    pacer.cut(0)
    _say(pacer, "item-b1", "Escucha, la costa. ", "La playa es larga y tranquila. ", "Hace frío. ", start=16000)

    assert "costa" not in str(pacer.tick(10**6))   # the introduction too: this is the reading


def test_a_reading_resumed_in_part_is_still_cut_short_until_its_last_sentence():
    pacer = _closed_pacer()
    _say(pacer, "item-a8", _T1, _T2, _T3)
    pacer.tick(0)
    pacer.cut(0)
    _say(pacer, "item-a9", "Sigo. ", _T2, "¿Bien hasta aquí?", start=8000)   # said to its end, not cut
    pacer.tick(10**6)
    pacer.caller_turn("item-u7")
    _say(pacer, "item-b1", "Vale. ", _T3, _ASK, start=10**6)

    frames = pacer.tick(2 * 10**6)
    assert _T3.strip() not in str(frames) and _ASK in str(frames)


def test_the_text_opens_only_after_the_caller_had_a_turn_since_it_was_heard():
    pacer = _closed_pacer()
    assert pacer.open_text() is False
    _say(pacer, "item-a8", _T1, _T2, _T3)
    pacer.tick(0)
    pacer.caller_turn("item-u7")          # a cough: the reading goes on
    pacer.tick(200 * BPM)

    assert pacer.open_text() is False
    pacer.caller_turn("item-u8")
    assert pacer.open_text() is True


def test_the_end_of_the_call_opens_a_text_nobody_opened():
    pacer = _closed_pacer()
    _say(pacer, "item-a8", _T1, _T2, _T3)
    pacer.tick(0)
    pacer.cut(100 * BPM)
    pacer.open_text(call_over=True)

    assert _marks(pacer.tick(100 * BPM)) == [("l2", "append", _T1 + _T2), ("l2", "end", "interrupted")]


def test_a_closed_text_outlives_the_line_limit_and_the_snapshot_cap():
    pacer = _closed_pacer(max_lines=3, max_snapshot_bytes=400)
    _say(pacer, "item-a8", _T1, _T2, _T3)
    pacer.tick(10**6)
    for index in range(6):
        pacer.caller_turn(f"item-u{index}")
        pacer.caller_text(f"item-u{index}", "Una respuesta bastante larga. " * 4)
    pacer.tick(10**6)

    assert pacer.snapshot()["closed_texts"] == [{"line": "l2", "state": "read"}]
    pacer.open_text()
    for index in range(6):                 # opened, and pushed over the limit before the next beat
        pacer.caller_turn(f"item-v{index}")
    assert _marks(pacer.tick(10**6))[0] == ("l2", "append", _TEXT)


def test_with_no_text_closed_an_opening_changes_nothing():
    pacer = LiveTextPacer(BPM)
    _say(pacer, "item-a8", _T1, _T2)

    assert pacer.open_text() is True
    assert _ops(pacer.tick(10**6)) == [("l1", "append", _T1 + _T2), ("l1", "end", "done")]


def test_a_reply_generated_while_the_reading_still_plays_lets_none_of_it_out():
    pacer = _closed_pacer()
    # Only the rule for the reading itself keeps back an introduction and a changed sentence.
    _say(pacer, "item-a8", "Escucha, la costa. ", _T1, "Dura la costa entera. ", _T3)
    frames = pacer.tick(0)
    _say(pacer, "item-a9", _ASK, start=8000)       # the next reply arrives before the reading has been played
    frames += pacer.tick(10**6)

    _assert_no_word_of_the_text(frames, pacer.snapshot())
    assert "costa" not in str(frames)
    assert _marks(frames)[-2:] == [("l3", "append", _ASK), ("l3", "end", "done")]
