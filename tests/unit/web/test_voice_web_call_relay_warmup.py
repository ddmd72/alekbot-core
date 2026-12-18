"""The web call wakes the voice relay at start and `/connect` waits for it, bounded.

A relay cold start can outlast the SFU's WebSocket handshake, so the dial
(`attach_agent`) must not start before the relay answers.
"""
import asyncio

import pytest
from quart import Quart

from src.domain.media_room_agent_leg import AgentLeg
from src.domain.media_room_caller_leg import CallerLeg
from src.web import voice_web_call_app
from src.web.voice_web_call_app import create_voice_web_call_blueprint
from tests.unit.web.test_voice_web_call_app import AUTH, CIPHER, MemoryStore, _setup, signed_in_verifier


class RecordingRoom:
    def __init__(self, events):
        self.events = events

    async def open_caller(self, sdp, mid):
        return CallerLeg("S1", "ANSWER")

    async def attach_agent(self, session_id, ingest_url, egress_url):
        self.events.append("attach")
        return AgentLeg(["A-in", "A-eg"], "OFFER2")

    async def close(self, adapter_ids):
        pass


def _app(store, room, relay_warmup):
    app = Quart(__name__)
    app.register_blueprint(create_voice_web_call_blueprint(
        cabinet_sessions=signed_in_verifier("u1", "a1"), call_setup=_setup(store), media_room=room,
        ephemeral_store=store, relay_base_url="wss://relay.example.com", cipher=CIPHER, digest_key=b"k" * 32,
        relay_warmup=relay_warmup))
    return app


async def _start(client):
    resp = await client.post("/api/voice/web-call", json={"sdp": "OFFER", "mid": "0"}, headers=AUTH)
    return resp, await resp.get_json()


async def _connect(client, call_id):
    return await client.post(f"/api/voice/web-call/{call_id}/connect", headers=AUTH)


@pytest.mark.asyncio
async def test_start_fires_the_warmup_once_and_does_not_wait_for_it():
    never = asyncio.Event()
    calls = []

    async def warmup():
        calls.append(1)
        await never.wait()  # a cold relay: never answers within the test
        return 200

    resp, body = await asyncio.wait_for(_start(_app(MemoryStore(), RecordingRoom([]), warmup).test_client()), 5)

    assert resp.status_code == 201
    assert "call_id" in body
    assert calls == [1]


@pytest.mark.asyncio
async def test_start_without_a_warmup_is_unchanged():
    resp, body = await _start(_app(MemoryStore(), RecordingRoom([]), None).test_client())

    assert resp.status_code == 201
    assert body["sdp"] == "ANSWER"


@pytest.mark.asyncio
async def test_a_failing_background_warmup_does_not_break_start():
    async def warmup():
        raise OSError("relay down")

    client = _app(MemoryStore(), RecordingRoom([]), warmup).test_client()
    resp, _ = await _start(client)
    await asyncio.sleep(0)  # let the done-callback run

    assert resp.status_code == 201


@pytest.mark.asyncio
async def test_connect_awaits_the_warmup_before_the_sfu_dials():
    events = []

    calls = []

    async def warmup():
        calls.append(1)
        if len(calls) == 1:  # the start's background ping
            return 200
        events.append("warmup-start")
        await asyncio.sleep(0.01)
        events.append("warmup-done")
        return 200

    client = _app(MemoryStore(), RecordingRoom(events), warmup).test_client()
    _, body = await _start(client)

    resp = await _connect(client, body["call_id"])

    assert resp.status_code == 200
    assert events == ["warmup-start", "warmup-done", "attach"]


@pytest.mark.asyncio
async def test_connect_attaches_even_when_the_warmup_raises():
    events = []
    calls = []

    async def warmup():
        calls.append(1)
        if len(calls) > 1:
            raise OSError("relay down")
        return 200

    client = _app(MemoryStore(), RecordingRoom(events), warmup).test_client()
    _, body = await _start(client)

    resp = await _connect(client, body["call_id"])

    assert resp.status_code == 200
    assert events == ["attach"]


@pytest.mark.asyncio
async def test_connect_attaches_when_the_warmup_exceeds_the_bound(monkeypatch):
    monkeypatch.setattr(voice_web_call_app, "_RELAY_WARMUP_WAIT_S", 0.01)
    events = []
    calls = []

    async def warmup():
        calls.append(1)
        if len(calls) > 1:
            await asyncio.Event().wait()
        return 200

    client = _app(MemoryStore(), RecordingRoom(events), warmup).test_client()
    _, body = await _start(client)

    resp = await _connect(client, body["call_id"])

    assert resp.status_code == 200
    assert events == ["attach"]
