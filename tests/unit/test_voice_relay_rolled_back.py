"""The relay can go back to its earlier revision while the main service stays new (decisions/lelik_voice_modes.md § Rolling
the relay back), and the two never deploy at the same moment anyway. So what the main service sends holds for a relay that
has no pace tool and no pause tool, and it takes that relay's reports; and a new relay runs on a main service that knows
nothing of either.

Real on the main side: the call setup, Lelik's session config, the control-plane routes, the lesson call's way into the
owner inbox. What an earlier relay reads and reports is written down here (`_OLD_*`): it is another revision's code, so it
changes only when that revision can no longer be gone back to."""
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Optional
from unittest.mock import AsyncMock, MagicMock

import pytest
from quart import Quart

from src.adapters.http_call_control_plane_adapter import HttpCallControlPlaneAdapter
from src.agents.lelik_agent import LelikAgent
from src.domain.coaching_hooks import Feed
from src.domain.coaching_types.learning.lesson_call import LessonCall
from src.domain.coaching_types.learning.tutor_lesson_opening import OPENING_FIELD
from src.domain.lelik_context import LelikContext
from src.domain.voice_call_buffer import VoiceCallBuffer
from src.domain.voice_call_pace import CallPace
from src.domain.voice_mode import VoiceMode
from src.domain.voice_pace import VoicePace
from src.domain.voice_pace_tool import SET_SPEAKING_PACE
from src.domain.voice_pause import WaitingPause
from src.domain.voice_pause_tool import SET_WAITING_PAUSE
from src.domain.voice_provider_profile import VOICE_PROVIDER_PROFILES
from src.services.voice_call_setup_service import VoiceCallSetupService
from src.services.voice_resume_service import VoiceResumeService
from src.web.voice_control_plane_app import create_voice_control_plane_blueprint
from tests.support.lesson_call_world import ACCOUNT, OPENING, USER, LessonCallWorld, turns
from tests.support.voice_tickets import DIGEST_KEY

ROOT = Path(__file__).resolve().parents[2]
AUTH = {"Authorization": "Bearer x"}
TICKET = "ticket-0007-invented"
OUR_TOOLS = (SET_SPEAKING_PACE, SET_WAITING_PAUSE)

# What an earlier relay knows of `voice`: it raises on another provider or ownership, ignores other keys, and passes the
# voice and the effort on to the provider.
_OLD_VOICES = [
    {"provider": "xai", "turn_ownership": "provider", "voice": "castor", "reasoning_effort": "high"},
    {"provider": "openai", "turn_ownership": "relay", "voice": "verse", "reasoning_effort": "medium"},
]
# Every key of the session config an earlier relay reads or lies idle in it, for these calls, and the new ones it ignores.
_OLD_CONFIG = {"instructions", "tools", "voice", "opening", "user_id", "account_id", "call_kind", "mode",
               "call_local_tools", "resume"}
_NEW_CONFIG = {"voice_pace", "voice_pause", "project"}
_OLD_REPORT = {"call_id", "user_id", "account_id", "transcript_text", "usage_by_model", "turns"}


def _every_call():
    for provider, profile in VOICE_PROVIDER_PROFILES.items():
        for mode in VoiceMode:
            if mode is VoiceMode.LELIK or mode in profile.mode_profiles:
                yield provider, mode, False
        if profile.lesson_profile is not None:
            yield provider, VoiceMode.TUTOR, True


class _Main:
    """The main service's side of a call, new: it remembers `slow` for a tutor call, and a lesson's block asks for
    `very_slow`."""

    def __init__(self, provider: str, lesson: bool) -> None:
        self.world = LessonCallWorld()
        self.summary, self.alerts = AsyncMock(), AsyncMock()
        self.tutor_pace = AsyncMock()
        prompts = AsyncMock()
        prompts.build_for_agent.return_value = "the prompt of the call"
        persona = AsyncMock()
        persona.assemble.return_value = LelikContext(biographical_facts=[], conversation_history=[])
        agent = LelikAgent(config=MagicMock(agent_id="lelik_agent_u1"), telephony=AsyncMock(), from_number="+1",
                           status_callback_url="https://main.example.com/voice/status", prompt_builder=prompts,
                           persona=persona, voice_profile=VOICE_PROVIDER_PROFILES[provider])
        agent.coordinator = None
        fed = {"feed": AsyncMock(return_value=Feed(block="the lesson's block", opening={OPENING_FIELD: OPENING.to_record()},
                                                   pace=VoicePace.VERY_SLOW)),
               "bound_project": AsyncMock(return_value=SimpleNamespace(slug=OPENING.slug))} if lesson else {}
        self.setup = VoiceCallSetupService(self.world.voice, self.alerts, AsyncMock(return_value=agent),
                                           digest_key=DIGEST_KEY, remembered_pace=AsyncMock(return_value=VoicePace.SLOW),
                                           **fed)
        app = Quart(__name__)
        app.register_blueprint(create_voice_control_plane_blueprint(
            ephemeral_store=self.world.voice, quota_service=AsyncMock(), prompt_content_store=AsyncMock(),
            summary_consumer=self.summary, oidc_verifier=AsyncMock(return_value=True), alert_sink=self.alerts,
            digest_key=DIGEST_KEY, resume_service=VoiceResumeService(self.world.voice),
            tutor_handoff=self.world.handoff, tutor_pace=self.tutor_pace))
        self.http = app.test_client()

    async def config(self, mode: VoiceMode) -> Dict[str, Any]:
        await self.setup.prepare(TICKET, USER, ACCOUNT, "web", mode)
        answer = await self.http.post("/voice/session-config", json={"ticket": TICKET}, headers=AUTH)
        assert answer.status_code == 200
        return await answer.get_json()

    async def report(self, said: List[dict], **extra: Any) -> int:
        body = {"call_id": TICKET, "user_id": USER, "account_id": ACCOUNT, "transcript_text": "Guten Morgen",
                "usage_by_model": {}, "turns": said, "provider": "xai", **extra}
        return (await self.http.post("/voice/submit-transcript", json=body, headers=AUTH)).status_code


@pytest.mark.parametrize("provider, mode, lesson", list(_every_call()))
async def test_an_earlier_relay_is_given_nothing_it_cannot_do(provider, mode, lesson):
    main = _Main(provider, lesson)
    config = await main.config(mode)

    assert not set(config) - _OLD_CONFIG - _NEW_CONFIG
    assert ("voice_pace" in config) is (mode is VoiceMode.TUTOR)              # the call has something new to ignore
    assert {key: config["voice"].get(key) for key in _OLD_VOICES[0]} in _OLD_VOICES
    # It offers the model every tool it is given and hands an unknown one to the main service as a delegation, and it says
    # to the model every text it is given.
    sent = json.dumps(config, ensure_ascii=False)
    assert not [name for name in OUR_TOOLS if name in sent]


def test_only_the_relays_own_code_and_no_text_of_the_main_service_names_the_two_tools():
    """Prompts, skills, a type's block and Lelik's tool list are the main service's: a promise there would outlive the
    tool when the relay goes back."""
    relays = {"src/domain/voice_pace_tool.py", "src/domain/voice_pause_tool.py", "src/services/voice_session_service.py",
              "src/adapters/xai_realtime_adapter.py"}
    marks = (*OUR_TOOLS, "voice_pace_tool import", "voice_pause_tool import", "voice_tools_in_translation import")
    texts = [path for folder in ("src", "prompts_snapshot") for path in (ROOT / folder).rglob("*")
             if path.suffix in {".py", ".md", ".groovy", ".json", ".yaml", ".js", ".html"}]
    assert len(texts) > 500
    named = {path.relative_to(ROOT).as_posix() for path in texts
             if any(mark in path.read_text(encoding="utf-8") for mark in marks)}
    assert named == relays


@pytest.mark.parametrize("mode, lesson", [(VoiceMode.LELIK, False), (VoiceMode.INTERPRETER, False),
                                          (VoiceMode.TUTOR, False), (VoiceMode.TUTOR, True)])
async def test_an_earlier_relays_report_is_taken_whole(mode, lesson):
    """No `pace` and no `pause` in it: the summary, the lesson and the resume record are what they were."""
    main = _Main("xai", lesson)
    await main.config(mode)

    assert await main.report(turns(), resume_handle="conv-0001-invented", resume_provider="xai") == 200

    main.alerts.post.assert_not_awaited()
    main.tutor_pace.remember.assert_not_awaited()                             # what was remembered stays
    assert main.summary.await_count == (1 if mode is VoiceMode.LELIK else 0)
    if lesson:
        kept = LessonCall.from_payload((await main.world.item(TICKET)).payload)
        assert kept.pace is None and [entry.source for entry in kept.request().entries][-1] == "Guten Morgen"
    assert main.world.voice.data[f"voice_resume:{USER}"] == {
        "handle": "conv-0001-invented", "mode": mode.value, "provider": "xai",
        **({"project": OPENING.slug} if lesson else {})}                      # the main service's own, not the report's
    assert f"voice_one_call:{USER}" not in main.world.voice.data


@pytest.mark.parametrize("pace, pause, new", [
    (None, None, set()), (CallPace(VoicePace.SLOW), WaitingPause.LONG, {"pace", "voice_pause"})])
async def test_a_new_relay_only_adds_to_the_report_an_earlier_main_service_reads(pace, pause, new):
    client = AsyncMock()
    client.post.return_value = MagicMock()
    relay = HttpCallControlPlaneAdapter("https://main.example.com", lambda: "tok", http_client=client)
    said: Dict[str, Optional[Any]] = {key: value for key, value in (("pace", pace), ("pause", pause)) if value is not None}

    await relay.submit_transcript(call_id=TICKET, user_id=USER, account_id=ACCOUNT,
                                  buffer=VoiceCallBuffer(call_id=TICKET), **said)

    assert set(client.post.await_args.kwargs["json"]) == _OLD_REPORT | new
