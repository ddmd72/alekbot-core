"""LiveTextPacer — the live call text of one mode call, released in step with the played audio
(VOICE_CALL_LIVE_TEXT_RFC §4.2–§4.4).

Why: the provider streams Lelik's transcript 11–15x faster than the audio plays (RFC §2), so text shown on arrival
would print a whole reply at once, including words a barge-in drops before they are heard. The pacer holds every
phrase of Lelik's reply until the audio it belongs to has been played, and keeps the caller's lines in the order the
turns happened. `VoiceSessionService` feeds it the provider's events and the playback counters and sends the frames it
returns on the control channel (`src/domain/voice_control_protocol.py`, `line` and `snapshot`).

Lines. Ids are `l1`, `l2` ... in allocation order; provider ids never leave the pacer. A caller line is allocated when
the caller's turn ends (`caller_turn`), a Lelik line when a reply starts (`reply_started`), so the caller's line sits
above the reply it caused however late its transcript arrives. A caller line is not paced: it is already said, and its
text goes out (`set`) at the next tick. A Lelik line grows by `append` frames and closes with one `end`.

Anchors. Each Lelik phrase is released once `played_bytes` reaches its anchor, a byte offset in the call's outbound
audio stream (the `PlaybackTracker` counters):
- with the provider's offset (xAI `start_time`): the start byte of the phrase's item (`reply_audio`) plus
  `offset_ms x bytes_per_ms`; a delta without an item id uses the line's first item. A phrase that arrives before its
  item's first audio (xAI can send it first) is held, and anchored when that audio arrives;
- without an offset: `sent_bytes` when the phrase arrived, so the text leads by at most the audio queued before it.
In a reply spoken slower or faster than usual (`stretched`) the offset is held between two things that are certain, since
nobody knows whether the provider's offsets are stretched with the voice: a phrase never starts before the audio that was
sent when it arrived (it comes with or before its own), nor, once the reply has ended, after its last byte.
`lag_ms` delays every release by that much audio (`LIVE_TEXT_LAG_MS`, the ear's lag behind the SFU).

The cut. On barge-in the service calls `cut(played_bytes)` before the outbound audio is cleared: what was played is
released, everything else of the open replies is dropped, and those lines stay closed to every later delta.
`reply_shown` then gives a reply line's text up to the cut, for the call's record of the turn.

Notes. A tutor call's lesson note (`note`) is a Lelik line of kind `note`, allocated when its tool call arrives, so
it sits after the reply that carried it. It is not paced (it is never spoken): its whole text goes out (`set`) with its
`end` at the next tick, and no reply event ever reaches it.

Closed texts. Between `close_text` and `open_text` (a tutor call's listening text, RFC §4.12) every released phrase is
split by `ListeningText` into what may be shown and what repeats the closed text. What repeats it goes to a line of its
own whose words stay here: the page gets only a `closed_text` mark with the line's place, in step with the voice like
any line. The reply goes on in a further line after it, so one reply can be a line, a mark and a line. Opening lets the
kept words out as the ordinary frames of that line. The call's record (`reply_shown`) never knows the difference.

Snapshot. `snapshot()` is what the page holds after every frame sent so far (text queued for the next tick is not in
it), so a (re)connecting page gets the snapshot and then the live frames, with no line doubled.

Pure: no I/O, no clock, no logging. Text is never logged by anyone: `stats` gives counts only.
"""
from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Tuple

from src.domain.voice_control_protocol import (
    KIND_ASK,
    KIND_NOTE,
    LINE_APPEND,
    LINE_DONE,
    LINE_END,
    LINE_INTERRUPTED,
    LINE_SET,
    TEXT_READ,
    TEXT_READING,
    WHO_CALLER,
    WHO_LELIK,
    closed_text_frame,
    encode,
    line_frame,
    snapshot_frame,
)
from src.domain.voice_listening_text import AWAITED, CUT_SHORT, ListeningText

DEFAULT_MAX_LINES = 50                # RFC §4.7: a snapshot holds the last 50 lines
DEFAULT_MAX_SNAPSHOT_BYTES = 20_000   # RFC §4.7: a snapshot frame is at most 20 KB


class LiveTextPacer:
    """The live text of one call: line ids, paced release of Lelik's phrases, the barge-in cut and the snapshot."""

    def __init__(self, bytes_per_ms: int, lag_ms: int = 0, max_lines: int = DEFAULT_MAX_LINES,
                 max_snapshot_bytes: int = DEFAULT_MAX_SNAPSHOT_BYTES) -> None:
        """`bytes_per_ms`: the outbound audio format's bytes per millisecond (`PlaybackTracker.bytes_per_ms`)."""
        self._bytes_per_ms = bytes_per_ms
        self._lag_bytes = max(lag_ms, 0) * bytes_per_ms
        self._max_lines = max_lines
        self._max_snapshot_bytes = max_snapshot_bytes
        self._lines: Dict[int, _Line] = {}      # kept lines by number, oldest first
        self._item_line: Dict[str, int] = {}    # provider item id -> line number (kept or forgotten)
        self._next_number = 1
        self._latest_lelik: Optional[int] = None
        self._seq = 0
        # The closed listening texts (None: nothing is kept back, and every phrase goes out whole).
        self._listening: Optional[ListeningText] = None
        self._reading: Optional[str] = None  # AWAITED or CUT_SHORT; None once the text was read to its end
        self._closed_at = 0                  # the reply line the last close came in: older ones read other texts
        self._caller_spoke = False           # the caller has had a turn since the text was last heard
        self._stats = {"lines": 0, "phrases": 0, "phrases_with_offset": 0, "released": 0, "dropped": 0}

    def caller_turn(self, item_id: Optional[str], *, ask: bool = False) -> None:
        """The caller's turn ended (`speech_stopped`; `turn_committed` as a fallback): allocate its line. Idempotent
        per non-None item id. `ask`: the turn is the question of an "Ask Lelik" exchange."""
        if item_id is not None and self._caller_line(item_id) is not None:
            return
        self._caller_spoke = True
        self._allocate(WHO_CALLER, ask, item_id)

    def caller_text(self, item_id: Optional[str], text: str, *, ask: bool = False) -> None:
        """The caller's transcript (`user_transcript`): queue `set` for the next tick. Blank text removes a line the
        page has not seen yet and sends nothing. `item_id=None` fills the oldest caller line still waiting for text.
        A transcript with no line allocates one now, with `ask`."""
        line = self._oldest_waiting_caller_line() if item_id is None else self._caller_line(item_id)
        if not text.strip():
            if line is not None and not line.shown_text:
                del self._lines[line.number]
            return
        if line is None:
            self._caller_spoke = True
            line = self._allocate(WHO_CALLER, ask, item_id)
        line.out_set = text

    def reply_started(self, *, ask: bool = False, stretched: bool = False) -> None:
        """A reply started (`response_created`): allocate a new Lelik line. `ask`: the reply answers an "Ask Lelik"
        question. `stretched`: it is spoken at another speed than the usual (§ Anchors)."""
        line = self._allocate(WHO_LELIK, ask, None)
        line.stretched = stretched
        self._latest_lelik = line.number
        line.reading = self._reading

    def note(self, text: str) -> None:
        """A lesson note (the relay's `lesson_note` call): a closed Lelik line of kind `note`, queued whole for the next
        tick with its `done` end. Never the latest Lelik line: a reply's later deltas do not land on it. Blank text
        allocates nothing."""
        if not text.strip():
            return
        line = self._allocate(WHO_LELIK, False, None)
        line.kind = KIND_NOTE
        line.closed = True
        line.released = True
        line.out_set = text
        line.out_end = LINE_DONE

    def close_text(self, text: str) -> bool:
        """The partner closes a listening text (`text`: its words as they will be read): from now on they are kept back
        until `open_text`, and the reading is awaited, in the reply still open or a later one. True when the open reply
        has read the text already. A text closed while another one is joins it."""
        if self._listening is None:
            self._listening = ListeningText()
        self._listening.add(text)
        self._reading = AWAITED
        self._caller_spoke = False
        self._closed_at = self._latest_lelik or 0
        line = self._kept(self._latest_lelik)
        if line is None or line.reply_done:
            return False
        line.reading = AWAITED
        return self._listening.end_in(line.received) is not None

    def reading_owes_reply(self) -> bool:
        """Asked when a reply that closed a text has ended: must another one follow it? No when it read the text and
        went on after it (the questions); yes when the text is still to be read, or was the last thing said."""
        line = self._kept(self._latest_lelik)
        end = self._listening.end_in(line.received) if self._listening is not None and line is not None else None
        return line is None or end is None or not line.received[end:].strip()

    def open_text(self, *, call_over: bool = False) -> bool:
        """The closed texts go out at the next tick, each in its place. Refused (False) while the caller has had no turn
        since a text was last heard, since nothing on it can have been answered; never at the call's end."""
        if self._listening is None:
            return True
        if not self._caller_spoke and not call_over:
            return False
        self._listening = None
        self._reading = None
        for line in self._lines.values():
            line.kept_back = False
            line.reading = None
        return True

    def reply_audio(self, item_id: Optional[str], start_bytes: int) -> None:
        """The first audio of a reply item arrived; `start_bytes` is `sent_bytes` where it starts. Anchors the
        phrases held for that item."""
        line = self._lelik_line_for(item_id)
        if line is None:
            return
        if item_id is not None:
            line.item_starts[item_id] = start_bytes
        if line.first_start is None:
            line.first_start = start_bytes
        if line.closed:
            return
        for phrase in line.phrases:
            if phrase.anchor is None and phrase.offset_ms is not None:
                base = line.base(phrase.item_id)
                if base is not None:
                    phrase.anchor = base + phrase.offset_ms * self._bytes_per_ms

    def reply_delta(self, item_id: Optional[str], text: str, offset_ms: Optional[int], sent_bytes: int) -> None:
        """One phrase of Lelik's transcript (`model_transcript_delta`). `offset_ms`: where it starts in its item's
        audio, None when the provider gives none; `sent_bytes`: the outbound counter now. Empty text is ignored."""
        if not text:
            return
        self._stats["phrases"] += 1
        if offset_ms is not None:
            self._stats["phrases_with_offset"] += 1
        line = self._lelik_line_for(item_id)
        if line is None or line.closed:
            self._stats["dropped"] += 1
            return
        phrase = _Phrase(text=text, item_id=item_id, offset_ms=offset_ms, start=len(line.received))
        line.received += text
        if offset_ms is None:
            phrase.anchor = sent_bytes
        else:
            base = line.base(item_id)
            if base is not None:
                phrase.anchor = base + offset_ms * self._bytes_per_ms
                if line.stretched:
                    phrase.anchor = max(phrase.anchor, sent_bytes)
        line.phrases.append(phrase)

    def reply_done(self, sent_bytes: Optional[int] = None) -> None:
        """The reply ended (`response_done`): the latest Lelik line ends `done` once all its text is released. A line
        already closed is not touched. `sent_bytes`: the outbound counter now, where the reply's audio ends."""
        line = self._kept(self._latest_lelik)
        if line is not None and not line.closed:
            line.reply_done = True
            for phrase in line.phrases:
                if line.stretched and sent_bytes is not None and phrase.anchor is not None:
                    phrase.anchor = min(phrase.anchor, sent_bytes)
            self._settle_reading(line, line.received, cut=False)

    def cut(self, played_bytes: int) -> None:
        """Barge-in (called BEFORE the outbound audio is cleared) or teardown: every open Lelik line releases what was
        played (the lag ignored: that audio was heard), drops the rest and closes. It ends `interrupted` when anything
        was dropped or the reply had not ended, else `done`; a line with no text released is dropped silently. The
        frames go out at the next `tick`."""
        for line in list(self._lines.values()):
            if line.who != WHO_LELIK or line.closed:
                continue
            dropped = False
            for phrase in line.phrases:
                if phrase.anchor is not None and phrase.anchor <= played_bytes:
                    self._release(line, phrase, cut=True)
                else:
                    self._stats["dropped"] += 1
                    dropped = True
            line.phrases = []
            line.closed = True
            interrupted = dropped or not line.reply_done
            self._settle_reading(line, line.said, cut=interrupted)
            if not line.released:
                del self._lines[line.number]
                continue
            line.tail.out_end = LINE_INTERRUPTED if interrupted else LINE_DONE

    def tick(self, played_bytes: int) -> List[Dict[str, Any]]:
        """The frames to send now: per line (in id order) one `set` or `append` with everything released since the
        last tick, joined verbatim, then its `end` when the line has finished. Each frame takes the next `seq`."""
        threshold = played_bytes - self._lag_bytes
        frames: List[Dict[str, Any]] = []
        for line in list(self._lines.values()):
            if line.who == WHO_LELIK and not line.closed:
                self._advance(line, threshold)
        for line in self._lines.values():
            frames.extend(self._flush(line))
        return frames

    def reply_shown(self, item_id: Optional[str]) -> Optional[str]:
        """The text of the Lelik reply line bound to `item_id` (None: the latest reply's line) that the page holds or
        gets at the next tick, the words of a closed listening text included, which it gets when the text opens. After
        `cut` that is exactly what was played up to the cut, so a barged-in turn records only what was heard. "" when
        the line was dropped with nothing released; None when no reply line is bound to the item (or none exists
        yet)."""
        number = self._item_line.get(item_id) if item_id is not None else self._latest_lelik
        if number is None:
            return None
        line = self._lines.get(number)
        if line is None:
            return ""  # dropped by the cut or the reply's end with nothing released
        if line.who != WHO_LELIK:
            return None
        return line.said

    def snapshot(self) -> Dict[str, Any]:
        """A `snapshot` frame (a fresh `seq`) of what the page holds now: the kept lines that have text, oldest first,
        trimmed to `max_snapshot_bytes` by dropping the oldest lines, and the end of the one left if it alone is over;
        and the marks of the closed texts, never their words."""
        entries = [line.snapshot_entry() for line in self._lines.values() if line.shown_text]
        closed = [{"line": line.name, "state": line.shown_mark} for line in self._lines.values()
                  if line.kept_back and line.shown_mark is not None]
        seq = self._next_seq()
        frame = snapshot_frame(seq, entries, closed)
        while len(entries) > 1 and self._over_cap(frame):
            entries.pop(0)
            frame = snapshot_frame(seq, entries, closed)
        if entries and self._over_cap(frame):
            frame = self._trimmed(seq, entries[0], closed)
        return frame

    @property
    def stats(self) -> Mapping[str, int]:
        """Counts for one log line, never text: lines allocated, phrases received (and with an offset), phrases
        released and dropped."""
        return dict(self._stats)

    # ------------------------------------------------------------------ internals

    def _allocate(self, who: str, ask: bool, item_id: Optional[str]) -> "_Line":
        line = _Line(number=self._next_number, who=who, kind=KIND_ASK if ask else None)
        self._next_number += 1
        self._lines[line.number] = line
        if item_id is not None:
            self._item_line[item_id] = line.number
        self._stats["lines"] += 1
        self._forget_old()
        return line

    def _forget_old(self) -> None:
        """Keeps the last `max_lines` lines, and a closed text however old it is until its words are sent. Item ids of
        forgotten lines stay mapped a while longer, so their late events are dropped instead of landing on a newer
        line."""
        while len(self._lines) > self._max_lines:
            number = next((number for number, line in self._lines.items() if not line.words_to_come), None)
            if number is None:
                break
            oldest = self._lines.pop(number)
            self._stats["dropped"] += len(oldest.phrases)
        if self._lines and len(self._item_line) > 4 * self._max_lines:
            floor = next(iter(self._lines)) - self._max_lines
            self._item_line = {item: number for item, number in self._item_line.items() if number >= floor}

    def _kept(self, number: Optional[int]) -> Optional["_Line"]:
        return self._lines.get(number) if number is not None else None

    def _caller_line(self, item_id: str) -> Optional["_Line"]:
        line = self._kept(self._item_line.get(item_id))
        return line if line is not None and line.who == WHO_CALLER else None

    def _oldest_waiting_caller_line(self) -> Optional["_Line"]:
        for line in self._lines.values():
            if line.who == WHO_CALLER and line.out_set is None and not line.shown_text:
                return line
        return None

    def _lelik_line_for(self, item_id: Optional[str]) -> Optional["_Line"]:
        """The line an item's events go to: the one bound to the item, else the latest Lelik line, bound to it now.
        None when the item's line is forgotten or no Lelik line exists."""
        if item_id is not None and item_id in self._item_line:
            line = self._kept(self._item_line[item_id])
            return line if line is not None and line.who == WHO_LELIK else None
        line = self._kept(self._latest_lelik)
        if line is not None and item_id is not None:
            self._item_line[item_id] = line.number
        return line

    def _advance(self, line: "_Line", threshold: int) -> None:
        """Releases what has played on an open Lelik line and closes it once the reply ended and nothing is left; a line
        that ended with nothing ever released is dropped."""
        if line.reply_done:
            held = [phrase for phrase in line.phrases if phrase.anchor is None]
            self._stats["dropped"] += len(held)
        remaining: List[_Phrase] = []
        for phrase in line.phrases:
            waits = self._listening is not None and bool(remaining)  # behind one whose sentence is still undecided
            played = phrase.anchor is not None and phrase.anchor <= threshold
            if played and not waits and self._release(line, phrase):
                continue
            if phrase.anchor is not None or not line.reply_done:
                remaining.append(phrase)
        line.phrases = remaining
        if line.reply_done and not remaining:
            line.closed = True
            if not line.released:
                del self._lines[line.number]
                return
            line.tail.out_end = LINE_DONE

    def _release(self, line: "_Line", phrase: "_Phrase", *, cut: bool = False) -> bool:
        """A phrase whose audio has played goes out, or is kept back where it repeats a closed text. False: that is not
        known yet, and the phrase waits."""
        parts = self._parts(line, phrase, cut)
        if parts is None:
            return False
        for text, kept_back in parts:
            self._line_for(line, kept_back).out_text += text
            if kept_back:
                self._caller_spoke = False
        line.said += phrase.text
        line.released = True
        self._stats["released"] += 1
        return True

    # Closed listening texts

    def _settle_reading(self, line: "_Line", heard: str, *, cut: bool) -> None:
        """Where the reading stands after a reply that could be it. Asked when the reply ended, for all of it, and again
        at a cut, for what was heard."""
        listening = self._listening
        if listening is None or line.reading is None or line.number < self._closed_at:
            return
        if listening.end_in(heard) is not None:
            self._reading = None
        elif not listening.holds_part_of(heard):
            self._reading = line.reading  # an answer to the caller, an introduction, or nothing at all
        else:
            self._reading = CUT_SHORT if cut or line.reading == CUT_SHORT else None

    def _parts(self, line: "_Line", phrase: "_Phrase", cut: bool) -> Optional[List[Tuple[str, bool]]]:
        """The phrase as (text, kept back) parts, cut at the sentences of its reply; None while one is undecided."""
        if self._listening is None:
            return [(phrase.text, False)]
        parts: List[Tuple[str, bool]] = []
        start, end = phrase.start, phrase.start + len(phrase.text)
        for sentence_end, kept_back in self._listening.judge(line.received, reading=line.reading,
                                                             finished=line.reply_done, cut=cut):
            if sentence_end <= start:
                continue
            if kept_back is None:
                return None
            stop = min(sentence_end, end)
            parts.append((line.received[start:stop], kept_back))
            start = stop
            if start == end:
                break
        return parts

    def _line_for(self, line: "_Line", kept_back: bool) -> "_Line":
        """The line the next words of a reply go to: its current one, or a new one after it where the reply passes from
        shown words to a closed text or back."""
        tail = line.tail
        if not (tail.out_text or tail.shown_text):
            tail.kept_back = kept_back
        if tail.kept_back == kept_back:
            return tail
        tail.out_end = LINE_DONE
        follower = self._allocate(WHO_LELIK, False, None)
        follower.kept_back = kept_back
        follower.closed = True  # the reply's events stay with its first line
        line.follower = follower
        return follower

    def _flush(self, line: "_Line") -> List[Dict[str, Any]]:
        frames: List[Dict[str, Any]] = []
        if line.kept_back:
            mark = TEXT_READING if line.out_end is None else TEXT_READ
            if line.out_text and line.shown_mark != mark:
                frames.append(closed_text_frame(self._next_seq(), line.name, mark))
                line.shown_mark = mark
            return frames
        if line.out_set is not None:
            frames.append(line_frame(self._next_seq(), line.name, LINE_SET, who=line.who, text=line.out_set,
                                     kind=line.kind))
            line.shown_text, line.out_set = line.out_set, None
        if line.out_text:
            frames.append(line_frame(self._next_seq(), line.name, LINE_APPEND, who=line.who, text=line.out_text,
                                     kind=line.kind))
            line.shown_text += line.out_text
            line.out_text = ""
        if line.out_end is not None:
            frames.append(line_frame(self._next_seq(), line.name, LINE_END, status=line.out_end))
            line.shown_status, line.out_end = line.out_end, None
        return frames

    def _next_seq(self) -> int:
        self._seq += 1
        return self._seq

    def _over_cap(self, frame: Mapping[str, Any]) -> bool:
        return len(encode(frame).encode("utf-8")) > self._max_snapshot_bytes

    def _trimmed(self, seq: int, entry: Dict[str, Any], closed: List[Dict[str, Any]]) -> Dict[str, Any]:
        """The snapshot of one line whose text alone is over the cap: the longest end of its text that fits (no line
        when not even an empty text fits)."""
        text = str(entry["text"])

        def frame_keeping(chars: int) -> Dict[str, Any]:
            return snapshot_frame(seq, [{**entry, "text": text[len(text) - chars:]}], closed)

        if self._over_cap(frame_keeping(0)):
            return snapshot_frame(seq, [], closed)
        low, high = 0, len(text)  # frame_keeping(low) fits; find the largest that does
        while low < high:
            middle = (low + high + 1) // 2
            if self._over_cap(frame_keeping(middle)):
                high = middle - 1
            else:
                low = middle
        return frame_keeping(low)


@dataclass
class _Phrase:
    text: str
    item_id: Optional[str]
    offset_ms: Optional[int]
    start: int  # where it stands in its reply's received text
    anchor: Optional[int] = None  # None while held: its item's audio has not arrived


@dataclass
class _Line:
    number: int
    who: str
    kind: Optional[str]
    # Lelik lines
    phrases: List[_Phrase] = field(default_factory=list)  # received, not released, in arrival order
    item_starts: Dict[str, int] = field(default_factory=dict)
    first_start: Optional[int] = None
    reply_done: bool = False
    stretched: bool = False  # spoken at another speed than the usual
    closed: bool = False     # takes no more deltas (cut, or ended)
    released: bool = False   # some text was released (sent or queued)
    received: str = ""       # everything the provider sent for the reply, played or not
    said: str = ""           # everything released, whichever line it went to
    follower: Optional["_Line"] = None  # where the reply goes on after passing to or from a closed text
    reading: Optional[str] = None  # where the reading of a closed text stood when the reply started
    kept_back: bool = False  # words of a closed listening text: they queue in `out_text` and only a mark is sent
    # Queued for the next tick
    out_set: Optional[str] = None
    out_text: str = ""
    out_end: Optional[str] = None
    # What the page holds after every frame sent
    shown_text: str = ""
    shown_status: Optional[str] = None
    shown_mark: Optional[str] = None  # the state of the closed text the page was last told

    @property
    def words_to_come(self) -> bool:
        """The page has a mark in the line's place and not yet its words."""
        return self.kept_back or (self.shown_mark is not None and not self.shown_text)

    @property
    def tail(self) -> "_Line":
        """The line the reply's words go to now: itself unless a closed text split it."""
        return self.follower if self.follower is not None else self

    @property
    def name(self) -> str:
        return f"l{self.number}"

    def base(self, item_id: Optional[str]) -> Optional[int]:
        """Where the audio a phrase's offset counts from starts: its item's first byte, or the line's first item's
        when the phrase names no item. None while that audio has not arrived."""
        return self.item_starts.get(item_id) if item_id is not None else self.first_start

    def snapshot_entry(self) -> Dict[str, Any]:
        entry: Dict[str, Any] = {"line": self.name, "who": self.who, "text": self.shown_text}
        if self.shown_status is not None:
            entry["status"] = self.shown_status
        if self.kind is not None:
            entry["kind"] = self.kind
        return entry
