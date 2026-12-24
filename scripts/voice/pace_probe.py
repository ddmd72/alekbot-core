#!/usr/bin/env python3
"""
Probe: how the voice sounds at a lower speed, and whether the speed changes in the middle of a call.

xAI documents `audio.output.speed` (0.7-1.5, lower is slower) as a session setting and says nothing about changing it
during a call; OpenAI documents 0.25-1.5, changeable between replies. Lelik's own pace tool rests on both answers
(docs/04_solution_strategy/decisions/lelik_voice_modes.md § The speed of his voice).

A. Samples to listen to. The production adapter opens a session as a tutor's web call does (the profile's voice, effort
and turn detection, 24 kHz PCM, the tutor's persona text) once for each of --speeds, once at normal speed, and once at
normal speed with only the prompt asking for slow, clear speech. Each session says the same three invented phrases: a
short Spanish line of a scene, a longer one, and a sentence in another language (--own). That last one is read
in a session of its own by a plain reader's prompt: the persona is a tutor and will not go on in another language.
B. The change in mid-call, with the reader's prompt too, since only the same words can be compared and the persona does
not like to say a line twice. One session says the longer phrase at normal speed, then slower, then normal again, the speed
changed by a `session.update` between two replies, as the relay would do it. Then: a change while a reply is running,
and a new connection that continues the same conversation and opens with the lower speed ("ring me again").

What was said is checked by the provider's own transcript, and a take with other words is repeated (--takes in all).
Part B is judged by measuring alone, and only on takes with the right words: the length of the speech, silence at both
ends cut off, as letters per second. Also reported, because the relay depends on it: any `error` event (one ends a real
call), the speed `session.updated` echoes, whether the transcript's phrases carry a `start_time` at all, and whether it
follows the slower audio (the page prints the text in step with it): how far into the speech the last phrase is said to
start, slowed against normal, for the same words.

Usage (the Mac; the key comes from Secret Manager and is never printed):
  python scripts/voice/pace_probe.py --dry
  python scripts/with_secrets.py --only XAI_API_KEY -- python scripts/voice/pace_probe.py
--dry prints the plan and the price, and connects to nothing. The sound goes to --out, a folder outside the repository:
one WAV per sample, `00_all-in-a-row.wav` with all of them, `B_...wav`, and `contents.txt`, which says what is what.

Money: --max-usd is checked before every take against what was spent plus the dearest take possible, and a take that
runs too long is cut. Spent is the highest of what the provider reports, the audio received and the time the connection
was open, so it is never an underestimate at xAI's price per minute.
"""
import argparse
import asyncio
import base64
import json
import math
import os
import re
import statistics
import sys
import time
import unicodedata
import wave
from array import array
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, AsyncIterator, Callable, Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[2]
sys.path.append(str(ROOT))

import websockets  # noqa: E402

from src.adapters.openai_realtime_adapter import OpenAIRealtimeAdapter  # noqa: E402
from src.adapters.xai_realtime_adapter import XaiRealtimeAdapter  # noqa: E402
from src.domain.billing import calculate_realtime_cost  # noqa: E402
from src.domain.voice_audio_format import PCM16_24K  # noqa: E402
from src.domain.voice_provider_profile import VOICE_PROVIDER_PROFILES  # noqa: E402

PERSONA_TOKEN = ROOT / "prompts_snapshot" / "tokens" / "user" / "VOICE_PERSONA_TUTOR_ES.groovy"
OUT_DIR = Path.home() / "lelik-voice-pace"
ADAPTERS = {"xai": (XaiRealtimeAdapter, "XAI_API_KEY"), "openai": (OpenAIRealtimeAdapter, "OPENAI_API_KEY")}
SHORT = "¿Qué le pongo hoy?"
LONG = ("Por la mañana el tren sale de la estación a las ocho y llega a la ciudad a las diez, "
        "y por la tarde vuelve por el mismo camino.")
OWN = "Давай ще раз: прочитай це речення вголос і не поспішай."
READER = ("You read lines aloud for a sound check of a voice. Each message holds one line, in any language. You say exactly that "
          "line, in its own language, and nothing else: no greeting, no comment, no translation, no answer to it. A line may "
          "come many times; you read it each time the same way.")
ASK = "Say this aloud exactly as it is written, word for word, with nothing before it and nothing after it: "
SLOW_PROMPT = ("The caller has asked you to speak slowly and clearly. In this whole call you speak slowly, with a pause "
               "between the phrases, and pronounce every word distinctly.")
NORMAL = 1.0
SPEED_RANGE = (0.7, 1.5)          # xAI's; OpenAI's is wider on the slow side
USD_PER_AUDIO_MIN = 0.08          # xAI's price list; OpenAI's audio out is about the same per minute
USD_PER_TEXT_INPUT = 0.004        # xAI's price list, read as "per message sent": the dearer reading of it
LETTERS_PER_S = 12.0              # normal speech, about: for the price only
MAX_TAKE_S = 30.0                 # audio of one take; longer is cut off with the session
MAX_WAIT_S = 45.0                 # for one reply
GAP_S = 1.2                       # between two samples in one file
BYTES_PER_S = PCM16_24K.sample_rate_hz * 2
QUIET_LEVEL = 400                 # a 16-bit sample below this is silence


class Stop(RuntimeError):
    """A session ends here: a reply that never came, or a provider error. The next one is still tried."""


class CapReached(Stop):
    """The money cap: nothing more is sent."""


@dataclass
class Take:
    speed: float
    pcm: bytes
    transcript: str
    verbatim: bool
    starts: List[float] = field(default_factory=list)   # every start_time its transcript's phrases carried, in seconds

    @property
    def seconds(self) -> float:
        """The speech, from the first sound to the last."""
        samples = array("h", self.pcm[:len(self.pcm) // 2 * 2])
        if sys.byteorder == "big":
            samples.byteswap()
        loud = [i for i in range(0, len(samples), 24) if abs(samples[i]) > QUIET_LEVEL]
        return (loud[-1] - loud[0]) / PCM16_24K.sample_rate_hz if loud else 0.0

    @property
    def last_start(self) -> Optional[float]:
        """Where in the speech the last phrase is said to start, as a part of its length; None without a start_time."""
        return max(self.starts) / self.seconds if self.starts and max(self.starts) > 0 and self.seconds else None

    @property
    def letters_per_s(self) -> float:
        return letters(self.transcript) / self.seconds if self.seconds else 0.0


class Tap:
    """The adapter's connection with every received event shown to the probe; `open_speed` is put into the opening
    session.update here: the probe tries any number, the adapter takes only a `VoicePace`."""

    def __init__(self, ws: Any, seen: Callable[[Dict[str, Any]], None], open_speed: Optional[float]) -> None:
        self._ws, self._seen, self._open_speed = ws, seen, open_speed

    async def send(self, raw: str) -> None:
        if self._open_speed is not None:
            event = json.loads(raw)
            event["session"]["audio"]["output"]["speed"] = self._open_speed
            raw, self._open_speed = json.dumps(event), None
        await self._ws.send(raw)

    async def recv(self) -> Any:
        raw = await self._ws.recv()
        self._seen(json.loads(raw))
        return raw

    async def __aiter__(self) -> AsyncIterator[Any]:
        async for raw in self._ws:
            self._seen(json.loads(raw))
            yield raw

    async def close(self) -> None:
        await self._ws.close()


def letters(text: str) -> int:
    return len(re.findall(r"\w", text))


def words(text: str) -> List[str]:
    return re.findall(r"\w+", unicodedata.normalize("NFC", text).lower())


def persona() -> str:
    text = PERSONA_TOKEN.read_text(encoding="utf-8")
    return (text.split("---", 2)[2] if text.startswith("---") else text).strip()


@dataclass
class Budget:
    max_usd: float
    provider: str
    reported_usd: float = 0.0
    audio_s: float = 0.0
    connected_s: float = 0.0
    texts: int = 0

    @property
    def spent(self) -> float:
        longest_s = max(self.audio_s, self.connected_s if self.provider == "xai" else 0.0)
        return max(self.reported_usd, longest_s / 60 * USD_PER_AUDIO_MIN) + self.texts * USD_PER_TEXT_INPUT

    def check(self) -> None:
        dearest = MAX_WAIT_S / 60 * USD_PER_AUDIO_MIN + USD_PER_TEXT_INPUT
        if self.spent + dearest > self.max_usd:
            raise CapReached(f"money cap: ${self.spent:.3f} spent, the next take could pass ${self.max_usd:.2f}")


class Session:
    """One provider session: opened as the relay opens it, asked for takes."""

    def __init__(self, provider: str, key: str, budget: Budget, connect: Callable[..., Any],
                 open_speed: float = NORMAL, prompt: Optional[str] = None) -> None:
        self.budget = budget
        self._prompt = persona() if prompt is None else prompt
        self.updates: List[Dict[str, Any]] = []      # session.updated events, as received
        self.errors: List[str] = []
        self.handle: Optional[str] = None
        self._starts: List[float] = []
        self._events: "asyncio.Queue[Any]" = asyncio.Queue()
        self._updated = asyncio.Event()
        self._pump: Optional["asyncio.Task[None]"] = None
        self._opened_at = time.monotonic()
        self._connected_before = budget.connected_s
        spec = VOICE_PROVIDER_PROFILES[provider].session
        self._effort = spec.reasoning_effort

        async def tapped(url: str, **kwargs: Any) -> Tap:
            # Normal speed is today's call: no speed is sent at all.
            return Tap(await connect(url, max_size=None, **kwargs), self._see,
                       None if open_speed == NORMAL else open_speed)

        self.adapter = ADAPTERS[provider][0](api_key=key, voice=spec.voice, audio_format=PCM16_24K, ws_connect=tapped)

    def _see(self, event: Dict[str, Any]) -> None:
        kind = event.get("type")
        if kind == "session.updated":
            self.updates.append(event)
            self._updated.set()
        elif kind == "conversation.created":
            self.handle = (event.get("conversation") or {}).get("id")
        elif kind == "response.output_audio_transcript.delta" and isinstance(event.get("start_time"), (int, float)):
            self._starts.append(float(event["start_time"]))

    async def open(self, resume: Optional[str] = None, extra: str = "") -> None:
        self.budget.check()
        instructions = f"{self._prompt}\n\n{extra}" if extra else self._prompt
        await self.adapter.open(instructions, self._effort, [], **({"resume_handle": resume} if resume else {}))
        self._pump = asyncio.ensure_future(self._read_all())
        await self._answered(len(self.errors))
        if self.errors:
            raise Stop(f"the opening was refused: {self.errors[-1]}")

    async def _read_all(self) -> None:
        try:
            async for event in self.adapter.receive_events():
                if event.type == "error":
                    self.errors.append(event.payload["message"])
                self._events.put_nowait(event)
        except Exception as exc:  # noqa: BLE001 - told to the waiting take, which ends the session
            self.errors.append(f"connection lost: {type(exc).__name__}")
        self._events.put_nowait(None)

    async def _answered(self, errors_before: int) -> bool:
        """Waits for session.updated or an error, at most 10 s."""
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and not self._updated.is_set() and len(self.errors) == errors_before:
            await asyncio.sleep(0.01)
        return self._updated.is_set()

    async def set_speed(self, speed: float, wait: bool = True) -> str:
        """The update the relay would send; answers with what came back."""
        self._updated.clear()
        sent, before = time.monotonic(), len(self.errors)
        await self.adapter._socket.send(json.dumps(
            {"type": "session.update", "session": {"audio": {"output": {"speed": speed}}}}))
        if not wait:
            return "sent while the reply was running"
        answered = await self._answered(before)
        if len(self.errors) > before:
            raise Stop(f"the provider refused speed {speed}: {self.errors[-1]}")
        if not answered:
            return "no session.updated within 10 s"
        output = ((self.updates[-1].get("session") or {}).get("audio") or {}).get("output") or {}
        return f"session.updated after {(time.monotonic() - sent) * 1000:.0f} ms, speed echoed: {output.get('speed')}"

    def _clock(self) -> None:
        self.budget.connected_s = self._connected_before + time.monotonic() - self._opened_at

    async def say(self, phrase: str, speed: float, takes: int = 1, during: Optional[float] = None) -> Take:
        """The phrase, said again while its transcript shows other words, `takes` times at most."""
        for left in range(takes, 0, -1):
            take = await self._take(phrase, speed, during)
            if take.verbatim or left == 1:
                return take
            print(f"  other words, again: {take.transcript!r}")
        raise ValueError("takes is above zero")

    async def _take(self, phrase: str, speed: float, during: Optional[float]) -> Take:
        self._clock()
        self.budget.check()
        self.budget.texts += 1
        self._starts, pcm, transcript = [], bytearray(), ""
        await self.adapter.submit_message("user", ASK + phrase)
        await self.adapter.request_response()
        deadline = time.monotonic() + MAX_WAIT_S
        while True:
            try:
                event = await asyncio.wait_for(self._events.get(), max(deadline - time.monotonic(), 0.01))
            except asyncio.TimeoutError:
                raise Stop(f"no finished reply within {MAX_WAIT_S:.0f} s") from None
            if event is None or event.type == "error":
                raise Stop(f"provider error: {self.errors[-1] if self.errors else 'the connection closed'}")
            if event.type == "audio_delta":
                chunk = base64.b64decode(event.payload["frame"].payload)
                pcm += chunk
                self.budget.audio_s += len(chunk) / BYTES_PER_S
                if len(pcm) > MAX_TAKE_S * BYTES_PER_S:
                    raise Stop(f"a take ran over {MAX_TAKE_S:.0f} s of audio")
                if during is not None:
                    await self.set_speed(during, wait=False)
                    during = None
            elif event.type == "model_transcript":
                transcript += event.payload["text"]
            elif event.type == "response_done":
                self.budget.reported_usd += calculate_realtime_cost(event.payload["model"], event.payload["usage"])
                if pcm:
                    break
        return Take(speed, bytes(pcm), transcript, words(transcript) == words(phrase), list(self._starts))

    async def close(self) -> None:
        self._clock()
        if self._pump is not None:
            self._pump.cancel()
            await asyncio.gather(self._pump, return_exceptions=True)
        if self.adapter._ws is not None:
            await self.adapter.close()


@dataclass
class Result:
    samples: Dict[Tuple[int, int], Tuple[str, Take]] = field(default_factory=dict)   # (phrase, variant) -> name, take
    before: List[Take] = field(default_factory=list)
    changed: List[Take] = field(default_factory=list)
    back: List[Take] = field(default_factory=list)
    during_errors: Optional[List[str]] = None                                        # None: not reached
    redialled: Optional[Take] = None
    problems: List[str] = field(default_factory=list)


def rate(takes: Sequence[Take]) -> float:
    """Letters per second of the takes with the right words; other words are said at another pace of their own."""
    said = [take.letters_per_s for take in takes if take.verbatim]
    return statistics.median(said) if said else 0.0


def text_in_step(normal: Sequence[Take], slowed: Sequence[Take]) -> str:
    takes = [*normal, *slowed]
    if not any(take.starts for take in takes):
        return "none of its phrases carried one"
    at = [[take.last_start for take in part if take.verbatim and take.last_start is not None] for part in (normal, slowed)]
    if not all(at):
        return "sent, but there are no two takes of the same words to compare"
    return (f"the last phrase starts at {statistics.median(at[1]) / statistics.median(at[0]):.2f} of its place at normal "
            f"speed (1.00: in step; {slowed[0].speed:.2f}: the page's text would run ahead of the voice)")


def took(effective: float, speed: float) -> bool:
    """At least half of the asked change is there."""
    return bool(effective) and (effective <= (1 + speed) / 2 if speed < 1 else effective >= (1 + speed) / 2)


def show(label: str, take: Take) -> None:
    note = "" if take.verbatim else f"   OTHER WORDS: {take.transcript!r}"
    print(f"  {label:36} {take.seconds:5.2f} s   {take.letters_per_s:5.1f} letters/s   "
          f"{len(take.starts)} start_time{note}")


def write_wav(path: Path, takes: Sequence[Take]) -> List[float]:
    """The takes in a row with a gap between; answers with where each starts, in seconds."""
    gap = bytes(int(GAP_S * PCM16_24K.sample_rate_hz) * 2)
    starts, pcm = [], bytearray()
    for take in takes:
        pcm += gap if pcm else b""
        starts.append(len(pcm) / BYTES_PER_S)
        pcm += take.pcm
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(PCM16_24K.sample_rate_hz)
        out.writeframes(bytes(pcm))
    return starts


def write_out(out: Path, result: Result) -> None:
    """What was said so far, kept even when the try stopped early."""
    out.mkdir(parents=True, exist_ok=True)
    lines = ["Lelik's voice at different speeds. 1.0 is how he spoke before he could change it. Beside each sample are the "
             "words he really said.", ""]
    samples = [result.samples[key] for key in sorted(result.samples)]
    if samples:
        starts = write_wav(out / "00_all-in-a-row.wav", [take for _, take in samples])
        lines += ["00_all-in-a-row.wav holds all the samples below, in this order:"]
        for (name, take), start in zip(samples, starts):
            write_wav(out / f"{name}.wav", [take])
            wrong = "" if take.verbatim else "   (the words differ from the phrase)"
            lines.append(f"  from {int(start) // 60}:{int(start) % 60:02d}  {name}.wav  {take.seconds:.1f} s  "
                         f"{take.transcript}{wrong}")
    change = result.before[-1:] + result.changed[:1] + result.back[:1]
    if len(change) > 1:
        write_wav(out / "B_change-in-one-session.wav", change)
        same = len({tuple(words(take.transcript)) for take in change}) == 1
        lines += ["", "B_change-in-one-session.wav: one session, "
                  + ("the same phrase each time:" if same else "NOT the same words, so length says little, listen to the voice:")]
        lines += [f"  at {take.speed}  {take.seconds:.1f} s  {take.transcript}" for take in change]
    if result.redialled is not None:
        write_wav(out / "B_after-ringing-again.wav", [result.redialled])
        lines += [f"B_after-ringing-again.wav: a new connection, the same conversation, at "
                  f"{result.redialled.speed}: {result.redialled.transcript}"]
    (out / "contents.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


async def run(provider: str, key: str, speeds: Sequence[float], own: str, takes: int, max_usd: float,
              connect: Callable[..., Any] = websockets.connect) -> Result:
    result, budget = Result(), Budget(max_usd, provider)
    variants = [(f"speed-{speed:.2f}", speed, "") for speed in (*sorted(speeds), NORMAL)]
    variants.append(("speed-1.00-prompt-asks-slow", NORMAL, SLOW_PROMPT))

    async def guarded(part: str, session: Session, work: Callable[[], Any]) -> None:
        try:
            await work()
        except CapReached:
            raise
        except Stop as stop:
            result.problems.append(f"{part}: {stop}")
            print(f"  {stop}")
        except Exception as exc:  # noqa: BLE001 - the type only: an exception's text may carry a header
            result.problems.append(f"{part}: {type(exc).__name__}")
            print(f"  {type(exc).__name__}")
        finally:
            await session.close()

    async def samples() -> None:
        for column, (variant, speed, extra) in enumerate(variants):
            print(f"\nA. {variant}")
            for prompt, phrases in ((None, [(1, "short", SHORT), (2, "long", LONG)]), (READER, [(3, "own-language", own)])):
                session = Session(provider, key, budget, connect, open_speed=speed, prompt=prompt)

                async def say_all() -> None:
                    await session.open(extra=extra)
                    for row, phrase_name, phrase in phrases:
                        take = await session.say(phrase, speed, takes)
                        result.samples[(row, column)] = (f"{row}-{phrase_name}_{column + 1}-{variant}", take)
                        show(phrase_name, take)
                await guarded(variant, session, say_all)

    async def change() -> None:
        slow = min(speeds)
        print("\nB. The change in mid-call")
        session = Session(provider, key, budget, connect, prompt=READER)

        async def say_and_change() -> None:
            await session.open()
            for kept, speed in ((result.before, NORMAL), (result.changed, slow), (result.back, NORMAL)):
                if kept is not result.before:
                    print(f"  -> speed {speed}: {await session.set_speed(speed)}")
                for n in (1, 2):
                    kept.append(await session.say(LONG, speed, takes))
                    show(f"speed {speed} #{n}", kept[-1])
            result.during_errors = []
            try:
                show(f"normal, {slow} sent inside the reply", await session.say(LONG, NORMAL, during=slow))
                await asyncio.sleep(0.2)
            finally:
                result.during_errors = list(session.errors)
        await guarded("the change in mid-call", session, say_and_change)
        if provider != "xai" or not session.handle:
            return
        print("\nB. Ringing again: a new connection, the same conversation, opened with the speed")
        again = Session(provider, key, budget, connect, open_speed=slow, prompt=READER)

        async def ring_again() -> None:
            await again.open(resume=session.handle)
            result.redialled = await again.say(LONG, slow, takes)
            show(f"speed {slow}, resumed={again.adapter.resumed}", result.redialled)
        await guarded("ringing again", again, ring_again)

    try:
        await samples()
        await change()
    except CapReached as cap:
        result.problems.append(str(cap))
        print(f"  {cap}")
    print(f"\nSpent: at most ${budget.spent:.3f} of ${max_usd:.2f} (audio {budget.audio_s:.0f} s, "
          f"connected {budget.connected_s:.0f} s)")
    return result


def verdict(result: Result) -> List[str]:
    lines = []
    longs = {name: take for (row, _), (name, take) in result.samples.items() if row == 2}
    today = next((t for name, t in longs.items() if name.endswith("speed-1.00")), None)
    if today is not None and today.letters_per_s:
        for name, take in longs.items():
            if take is not today:
                lines.append(f"A. {name.split('_', 1)[1][2:]}: speaks at {take.letters_per_s / today.letters_per_s:.2f} "
                             f"of today's pace")
    normal = rate(result.before)
    if result.changed:
        speed, effective = result.changed[0].speed, rate(result.changed) / normal if normal else 0.0
        if effective:
            lines.append(f"B. speed {speed} in mid-call: {'TAKEN' if took(effective, speed) else 'NOT TAKEN'}, speaks at "
                         f"{effective:.2f} of normal")
        else:
            lines.append(f"B. speed {speed} in mid-call: NOT MEASURED, he never said the same words at both speeds")
        lines.append(f"B. the text's start_time: {text_in_step(result.before, result.changed)}")
        if normal and rate(result.back):
            lines.append(f"B. back to 1.0: {rate(result.back) / normal:.2f} of normal")
    if result.during_errors is not None:
        lines.append("B. changed while a reply was running: "
                     + ("the provider ANSWERED WITH AN ERROR" if result.during_errors else "no error"))
    if result.redialled is not None and result.redialled.verbatim and normal:
        effective = result.redialled.letters_per_s / normal
        lines.append(f"B. ringing again at {result.redialled.speed}: "
                     f"{'TAKEN' if took(effective, result.redialled.speed) else 'NOT TAKEN'}, {effective:.2f} of normal")
    return lines + [f"PROBLEM: {problem}" for problem in result.problems]


def estimate(speeds: Sequence[float], own: str) -> Tuple[float, float]:
    """(audio minutes, USD) when every take is right the first time."""
    slow, everything = min(speeds), sum(map(letters, (SHORT, LONG, own))) / LETTERS_PER_S
    audio_s = everything * (sum(1 / speed for speed in speeds) + 1 + 1.4)
    audio_s += letters(LONG) / LETTERS_PER_S * (5 + 3 / slow)
    texts = 3 * (len(speeds) + 2) + 8
    return audio_s / 60, audio_s / 60 * USD_PER_AUDIO_MIN + texts * USD_PER_TEXT_INPUT


def parse(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--provider", choices=sorted(ADAPTERS), default="xai")
    parser.add_argument("--speeds", type=float, nargs="+", default=[0.7, 0.8, 0.9], help="besides normal, 1.0")
    parser.add_argument("--own", default=OWN, help="the sentence in another language")
    parser.add_argument("--takes", type=int, default=3, help="how often one phrase is tried until its words are right")
    parser.add_argument("--max-usd", type=float, default=0.80, help="never spend more than this")
    parser.add_argument("--out", type=Path, default=OUT_DIR, help="the folder for the sound, outside the repository")
    parser.add_argument("--dry", "--dry-run", action="store_true", help="print the plan and price, connect to nothing")
    args = parser.parse_args(argv)
    if not all(SPEED_RANGE[0] <= s <= SPEED_RANGE[1] and s != NORMAL for s in args.speeds):
        parser.error(f"--speeds: from {SPEED_RANGE[0]} to {SPEED_RANGE[1]}, and not {NORMAL}")
    if args.takes < 1 or not math.isfinite(args.max_usd) or args.max_usd <= 0:
        parser.error("--takes and --max-usd are above zero")
    args.out = args.out.expanduser().resolve()
    if args.out.is_relative_to(ROOT):
        parser.error("--out is outside the repository")
    return args


def main() -> int:
    args = parse()
    spec = VOICE_PROVIDER_PROFILES[args.provider].session
    minutes, usd = estimate(args.speeds, args.own)
    print(f"provider {args.provider}, voice {spec.voice}, effort {spec.reasoning_effort}, persona {PERSONA_TOKEN.stem}\n"
          f"A. speeds {sorted(args.speeds)} and {NORMAL}, and {NORMAL} with the prompt asking for slow speech; each says:\n"
          f"   {SHORT}\n   {LONG}\n   {args.own}\n"
          f"B. {NORMAL} -> {min(args.speeds)} -> {NORMAL} in one session, then a new connection at {min(args.speeds)}\n"
          f"price: ${USD_PER_AUDIO_MIN}/audio minute and ${USD_PER_TEXT_INPUT}/text input: about {minutes:.1f} minutes, "
          f"${usd:.2f}; never over ${args.max_usd:.2f}\nsound: {args.out}")
    if args.dry:
        print("dry run: nothing was opened")
        return 0
    key = os.environ.get(ADAPTERS[args.provider][1], "").strip()  # the stored secret ends in "\n"
    if not key:
        raise SystemExit(f"{ADAPTERS[args.provider][1]} is not set: run through scripts/with_secrets.py")
    result = asyncio.run(run(args.provider, key, args.speeds, args.own, args.takes, args.max_usd))
    write_out(args.out, result)
    lines = verdict(result)
    with (args.out / "contents.txt").open("a", encoding="utf-8") as contents:
        contents.write("\nMeasured:\n" + "\n".join(lines) + "\n")
    print("\n===== RESULT =====\n" + "\n".join(lines) + f"\nListen: open {args.out}/00_all-in-a-row.wav")
    return 1 if result.problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
