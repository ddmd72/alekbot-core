"""The speaking-speed probe end to end on a scripted xAI socket: no network, no paid call. The socket speaks what
it is asked to as audio whose length follows the session's speed, so the samples, the measurement, the verdict and the
money cap are all exercised through the production adapter."""
import asyncio
import base64
import json
import wave
from typing import Any, List, Optional

import pytest

from scripts.voice import pace_probe as probe

SPEEDS = [0.8, 0.7]


class _Socket:
    """One scripted connection. `takes_changes`: a session.update in mid-call changes the speed."""

    def __init__(self, takes_changes: bool, refuses: bool = False, start_time_scaled: bool = True,
                 billed_per_reply: float = 0.0, slips: int = 0) -> None:
        self.takes_changes, self.refuses, self.start_time_scaled = takes_changes, refuses, start_time_scaled
        self.billed_per_reply, self.billed = billed_per_reply, 0.0
        self.speed: float = 1.0
        self.slips = slips      # the first replies that say other words
        self.asked = ""
        self.sent: List[dict] = []
        self._out: "asyncio.Queue[Optional[str]]" = asyncio.Queue()

    def _emit(self, event: dict) -> None:
        self._out.put_nowait(json.dumps(event))

    async def send(self, raw: str) -> None:
        event = json.loads(raw)
        self.sent.append(event)
        if event["type"] == "session.update":
            speed = event["session"].get("audio", {}).get("output", {}).get("speed")
            opening = "instructions" in event["session"]
            if speed is not None and self.refuses and not opening:
                self._emit({"type": "error", "error": {"message": "speed cannot be changed"}})
                return
            if speed is not None and (opening or self.takes_changes):
                self.speed = speed
            if opening:
                self._emit({"type": "conversation.created", "conversation": {"id": "conv_1"}})
            self._emit({"type": "session.updated", "session": {"audio": {"output": {"speed": self.speed}}}})
        elif event["type"] == "conversation.item.create":
            self.asked = event["item"]["content"][0]["text"].removeprefix(probe.ASK)
        elif event["type"] == "response.create":
            self._speak()

    def _speak(self) -> None:
        seconds = 3.0 / self.speed
        said = self.asked if self.slips <= 0 else "Claro, vamos."
        self.slips -= 1
        self._emit({"type": "response.created"})
        tone = b"\x00\x20" * int(24000 * seconds / 4)
        silence = b"\x00\x00" * 12000
        for part in range(4):
            start = 3.0 / 4 * part / (self.speed if self.start_time_scaled else 1.0)
            self._emit({"type": "response.output_audio_transcript.delta", "item_id": "i", "delta": "…",
                        "start_time": start})
            self._emit({"type": "response.output_audio.delta", "item_id": "i",
                        "delta": base64.b64encode(tone).decode()})
        self._emit({"type": "response.output_audio.delta", "item_id": "i", "delta": base64.b64encode(silence).decode()})
        self._emit({"type": "response.output_audio_transcript.done", "transcript": said})
        self.billed += self.billed_per_reply or seconds
        self._emit({"type": "response.done", "response": {"status": "completed"},
                    "usage": {"billable_audio_seconds": self.billed}})

    async def recv(self) -> str:
        raw = await self._out.get()
        assert raw is not None
        return raw

    async def __aiter__(self) -> Any:
        while (raw := await self._out.get()) is not None:
            yield raw

    async def close(self) -> None:
        self._out.put_nowait(None)


def _connect(sockets: List[_Socket], urls: List[str]) -> Any:
    left = list(sockets)

    async def connect(url: str, **_: Any) -> _Socket:
        urls.append(url)
        return left.pop(0)
    return connect


async def _run(sockets: List[_Socket], max_usd: float = 5.0) -> tuple:
    urls: List[str] = []
    result = await probe.run("xai", "not-a-key", SPEEDS, probe.OWN, 3, max_usd, connect=_connect(sockets, urls))
    return result, urls


def _samples(**kwargs: Any) -> List[_Socket]:
    """The sessions of part A: two speeds, normal, and normal with the prompt asking, each with the persona and then with
    the reader's prompt for the learner's own language."""
    return [_Socket(takes_changes=True, **kwargs) for _ in range(8)]


def _opening_speed(socket: _Socket) -> Any:
    return socket.sent[0]["session"]["audio"]["output"].get("speed")


async def test_the_samples_are_the_same_phrases_at_every_speed_and_with_the_prompt_alone(tmp_path):
    sockets = _samples()
    result, _ = await _run([*sockets, _Socket(True), _Socket(True)])
    probe.write_out(tmp_path, result)

    assert [_opening_speed(s) for s in sockets] == [0.7, 0.7, 0.8, 0.8, None, None, None, None]
    prompts = [s.sent[0]["session"]["instructions"] for s in sockets]
    assert [probe.SLOW_PROMPT in prompt for prompt in prompts] == [False] * 6 + [True] * 2
    assert [prompt.startswith(probe.READER) for prompt in prompts] == [False, True] * 4
    assert sorted(p.name for p in tmp_path.glob("*.wav")) == [
        "00_all-in-a-row.wav",
        "1-short_1-speed-0.70.wav", "1-short_2-speed-0.80.wav", "1-short_3-speed-1.00.wav",
        "1-short_4-speed-1.00-prompt-asks-slow.wav",
        "2-long_1-speed-0.70.wav", "2-long_2-speed-0.80.wav", "2-long_3-speed-1.00.wav",
        "2-long_4-speed-1.00-prompt-asks-slow.wav",
        "3-own-language_1-speed-0.70.wav", "3-own-language_2-speed-0.80.wav", "3-own-language_3-speed-1.00.wav",
        "3-own-language_4-speed-1.00-prompt-asks-slow.wav",
        "B_after-ringing-again.wav", "B_change-in-one-session.wav"]
    contents = (tmp_path / "contents.txt").read_text(encoding="utf-8")
    assert "from 0:00  1-short_1-speed-0.70.wav" in contents and probe.LONG in contents
    with wave.open(str(tmp_path / "2-long_1-speed-0.70.wav")) as sound:
        assert (sound.getnchannels(), sound.getsampwidth(), sound.getframerate()) == (1, 2, 24000)


async def test_a_take_with_other_words_is_said_again():
    sockets = _samples()
    sockets[0].slips = 1
    result, _ = await _run([*sockets, _Socket(True), _Socket(True)])

    assert all(take.verbatim for _, take in result.samples.values())
    assert len([e for e in sockets[0].sent if e["type"] == "response.create"]) == 3


async def test_a_change_taken_in_mid_call_is_measured():
    middle, again = _Socket(takes_changes=True), _Socket(takes_changes=True)
    result, urls = await _run([*_samples(), middle, again])

    text = "\n".join(probe.verdict(result))
    assert "speed 0.7 in mid-call: TAKEN, speaks at 0.70 of normal" in text
    assert "back to 1.0: 1.00 of normal" in text
    assert "the last phrase starts at 1.0" in text
    assert "changed while a reply was running: no error" in text
    assert "ringing again at 0.7: TAKEN" in text
    assert not result.problems
    changes = [e["session"]["audio"]["output"]["speed"] for e in middle.sent[1:] if e["type"] == "session.update"]
    assert changes == [0.7, 1.0, 0.7]
    assert middle.sent[0]["session"]["instructions"] == again.sent[0]["session"]["instructions"] == probe.READER
    assert "conversation_id=conv_1" in urls[9] and _opening_speed(again) == 0.7


async def test_a_change_without_effect_and_a_start_time_that_ignores_the_speed_are_told():
    result, _ = await _run([*_samples(), _Socket(takes_changes=False), _Socket(True)])
    assert "speed 0.7 in mid-call: NOT TAKEN" in "\n".join(probe.verdict(result))

    result, _ = await _run([*_samples(), _Socket(True, start_time_scaled=False), _Socket(True)])
    assert "the last phrase starts at 0.70" in "\n".join(probe.verdict(result))
    for take in result.before + result.changed:
        take.starts.clear()
    assert "start_time: none of its phrases carried one" in "\n".join(probe.verdict(result))


async def test_other_words_are_neither_measured_nor_called_the_same_phrase(tmp_path):
    middle = _Socket(takes_changes=True, slips=99)
    result, _ = await _run([*_samples(), middle, _Socket(True)])
    result.changed[0].transcript = "Bueno, otra cosa."
    probe.write_out(tmp_path, result)

    text = "\n".join(probe.verdict(result))
    assert "speed 0.7 in mid-call: NOT MEASURED" in text and "TAKEN, speaks" not in text
    contents = (tmp_path / "contents.txt").read_text(encoding="utf-8")
    assert "NOT the same words" in contents and "at 0.7  4.3 s  Bueno, otra cosa." in contents


async def test_a_refused_change_is_told_and_ringing_again_is_still_tried():
    result, _ = await _run([*_samples(), _Socket(takes_changes=True, refuses=True), _Socket(True)])

    text = "\n".join(probe.verdict(result))
    assert "refused speed 0.7" in text and "speed cannot be changed" in text
    assert "ringing again at 0.7: TAKEN" in text


async def test_the_money_cap_stops_before_the_take_that_could_pass_it_and_what_was_said_is_kept(tmp_path):
    sockets = _samples(billed_per_reply=60.0)
    result, urls = await _run(sockets, max_usd=0.20)
    probe.write_out(tmp_path, result)

    assert "money cap" in result.problems[-1] and len(urls) == 1
    # Two takes of a billed minute each (0.084 with the text); a third could have passed 0.20.
    assert len([e for e in sockets[0].sent if e["type"] == "response.create"]) == 2
    assert len(list(tmp_path.glob("*-speed-0.70.wav"))) == 2


def test_the_dry_run_opens_nothing_and_names_the_price(monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["pace_probe.py", "--dry"])
    monkeypatch.setattr(probe, "run", lambda *a, **k: pytest.fail("a dry run connects to nothing"))

    assert probe.main() == 0
    assert "never over $0.80" in capsys.readouterr().out


def test_the_sound_never_goes_into_the_repository():
    with pytest.raises(SystemExit):
        probe.parse(["--out", str(probe.ROOT / "docs")])
