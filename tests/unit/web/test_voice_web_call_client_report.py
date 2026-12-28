"""Playback report route: closed stages and keys, one sorted log line, ownership, size cap; and the page's side
(three stages, keepalive, the report never plays anything, the page's keys equal the server allowlist), and the
explicit start of the remote audio Safari 27 needs."""
import json
import logging
import re
from pathlib import Path

import pytest

from src.web.voice_web_call_app import _CLIENT_REPORT_KEYS, _CLIENT_REPORT_STAGES
from tests.unit.web.test_voice_web_call_app import AUTH, MemoryStore, _app, _room, _start

HTML = (Path(__file__).resolve().parents[3] / "src" / "web" / "static" / "call.html").read_text(encoding="utf-8")
# A play() call in any spelling: with spaces around the dot or the paren, or by bracket access.
_PLAY = r"""\.\s*play\s*\(|\[\s*["']play["']\s*\]"""


def _report_lines(caplog):
    return [r.getMessage() for r in caplog.records if ": client " in r.getMessage()]


async def _started():
    client = _app(MemoryStore(), _room()).test_client()
    _, body = await _start(client)
    return client, body["call_id"]


@pytest.mark.asyncio
async def test_owned_call_logs_one_sorted_line_with_rounding_truncation_and_ua(caplog):
    client, call_id = await _started()
    caplog.set_level(logging.INFO)
    data = {"pc_state": "c" * 60, "el_volume": 0.123456, "el_paused": True, "rx_packets": 7}
    resp = await client.post(f"/api/voice/web-call/{call_id}/client-report", headers={**AUTH, "User-Agent": "u" * 200},
                             json={"stage": "live_3s", "data": data})
    assert resp.status_code == 200 and await resp.get_json() == {"ok": True}
    assert _report_lines(caplog) == [
        f"web call {call_id}: client live_3s el_paused=True el_volume=0.123 pc_state={'c' * 40} rx_packets=7 "
        f"ua={'u' * 120}"]


@pytest.mark.asyncio
async def test_unknown_key_and_structured_values_are_dropped(caplog):
    client, call_id = await _started()
    caplog.set_level(logging.INFO)
    data = {"secret": "x", "tr_muted": {"a": 1}, "rx_bytes": [1], "el_error": 0}
    resp = await client.post(f"/api/voice/web-call/{call_id}/client-report", headers=AUTH,
                             json={"stage": "track", "data": data})
    assert resp.status_code == 200
    line = _report_lines(caplog)[0]
    assert "el_error=0" in line and "secret" not in line and "tr_muted" not in line and "rx_bytes" not in line


@pytest.mark.asyncio
async def test_unknown_stage_is_400():
    client, call_id = await _started()
    resp = await client.post(f"/api/voice/web-call/{call_id}/client-report", headers=AUTH,
                             json={"stage": "later", "data": {}})
    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_not_owned_call_is_404(caplog):
    client = _app(MemoryStore(), _room()).test_client()
    caplog.set_level(logging.INFO)
    resp = await client.post("/api/voice/web-call/deadbeef0123/client-report", headers=AUTH,
                             json={"stage": "track", "data": {}})
    assert resp.status_code == 404 and _report_lines(caplog) == []


@pytest.mark.asyncio
async def test_anonymous_is_refused(caplog):
    client, call_id = await _started()
    caplog.set_level(logging.INFO)
    resp = await client.post(f"/api/voice/web-call/{call_id}/client-report", json={"stage": "track", "data": {}})
    assert resp.status_code == 401 and _report_lines(caplog) == []


@pytest.mark.asyncio
async def test_oversized_body_is_413(caplog):
    client, call_id = await _started()
    caplog.set_level(logging.INFO)
    body = json.dumps({"stage": "track", "data": {"pc_state": "x" * 5000}})
    resp = await client.post(f"/api/voice/web-call/{call_id}/client-report",
                             headers={**AUTH, "Content-Type": "application/json", "Content-Length": str(len(body))},
                             data=body)
    assert resp.status_code == 413 and _report_lines(caplog) == []


def test_the_page_sends_the_three_stages_and_uses_keepalive():
    sent = set(re.findall(r'sendClientReport\("(\w+)"', HTML))
    assert sent == set(_CLIENT_REPORT_STAGES)
    fn = re.search(r"async function sendClientReport.*?\n      }\n", HTML, re.S).group(0)
    assert "keepalive: true" in fn and "await fetch" not in fn


def test_the_report_only_observes_playback():
    fn = re.search(r"async function sendClientReport.*?\n      }\n", HTML, re.S).group(0)
    assert not re.search(_PLAY, fn)
    assert not re.search(r"\.\s*(pause|load)\s*\(", fn)
    assert not re.search(r"remoteAudio\s*\.\s*\w+\s*=(?!=)", fn)


def test_the_remote_audio_is_started_explicitly_when_the_track_arrives():
    # Safari 27 never autoplays an <audio> with no renderer (WebKit 326969): ontrack must call play() itself,
    # right after attaching the stream, with the rejection handled.
    handler = re.search(r"pc\.ontrack = \(ev\) => \{.*?\n          \};", HTML, re.S).group(0)
    attach = handler.index("remoteAudio.srcObject = new MediaStream([ev.track]);")
    play = handler.index("remoteAudio.play().catch(")
    assert attach < play
    assert len(re.findall(_PLAY, handler)) == 1
    # The page's one other play() is the interpreter speaker bridge's own hidden <audio>, on the tap
    # (lelik_voice_modes.md § "Speaker switch (interpreter)"); remoteAudio is started nowhere else.
    bridge = re.search(r"async function speakerToLoud\(\) \{.*?\n      }\n", HTML, re.S).group(0)
    assert re.findall(_PLAY, bridge) == [".play("] and "await speaker.el.play();" in bridge
    assert len(re.findall(_PLAY, HTML)) == 2


def test_the_page_keys_equal_the_server_allowlist():
    fn = re.search(r"async function sendClientReport.*?\n      }\n", HTML, re.S).group(0)
    keys = set(re.findall(r'put\("(\w+)"', fn)) | set(re.findall(r'take\("(\w+)"', fn))
    assert keys == set(_CLIENT_REPORT_KEYS)
    json.dumps(sorted(keys))


def test_the_route_stage_and_its_keys_are_allowed():
    assert "route" in _CLIENT_REPORT_STAGES
    assert {"route", "ok", "err", "outs", "ctx_state"} <= _CLIENT_REPORT_KEYS


@pytest.mark.asyncio
async def test_a_route_report_logs_one_sorted_line_with_its_fields(caplog):
    client, call_id = await _started()
    caplog.set_level(logging.INFO)
    data = {"route": "speaker", "ok": True, "err": "", "outs": 4, "ctx_state": "running"}
    resp = await client.post(f"/api/voice/web-call/{call_id}/client-report", headers=AUTH,
                             json={"stage": "route", "data": data})
    assert resp.status_code == 200
    assert _report_lines(caplog) == [
        f"web call {call_id}: client route ctx_state=running err= ok=True outs=4 route=speaker ua=Quart"]


@pytest.mark.asyncio
async def test_a_failed_route_report_keeps_the_rejection_name(caplog):
    client, call_id = await _started()
    caplog.set_level(logging.INFO)
    resp = await client.post(f"/api/voice/web-call/{call_id}/client-report", headers=AUTH,
                             json={"stage": "route", "data": {"route": "phones", "ok": False, "err": "NotAllowedError",
                                                              "outs": 3, "extra": "dropped"}})
    assert resp.status_code == 200
    line = _report_lines(caplog)[0]
    assert "err=NotAllowedError ok=False outs=3 route=phones" in line and "extra" not in line


@pytest.mark.asyncio
async def test_the_negotiated_crypto_keys_pass_through_capped_like_any_string(caplog):
    client, call_id = await _started()
    caplog.set_level(logging.INFO)
    data = {"dtls_cipher": "TLS_ECDHE_ECDSA_WITH_AES_128_GCM_SHA256", "srtp_cipher": "AEAD_AES_128_GCM",
            "tls_version": "FEFD", "pc_state": "connected"}
    resp = await client.post(f"/api/voice/web-call/{call_id}/client-report", headers=AUTH,
                             json={"stage": "live_3s", "data": {**data, "dtls_cipher": data["dtls_cipher"] + "x" * 30}})
    assert resp.status_code == 200
    assert _report_lines(caplog) == [
        f"web call {call_id}: client live_3s dtls_cipher={(data['dtls_cipher'] + 'x' * 30)[:40]} pc_state=connected "
        f"srtp_cipher=AEAD_AES_128_GCM tls_version=FEFD ua=Quart"]


@pytest.mark.asyncio
async def test_an_app_report_of_the_position_at_start_logs_its_outcome_and_never_a_position(caplog):
    client, call_id = await _started()
    caplog.set_level(logging.INFO)
    data = {"geo_outcome": "denied", "geo_attempt": 1, "app_active": False, "latitude": 40.2, "longitude": -8.4}
    resp = await client.post(f"/api/voice/web-call/{call_id}/client-report", headers=AUTH,
                             json={"stage": "geo_start", "data": data})
    assert resp.status_code == 200
    assert _report_lines(caplog) == [
        f"web call {call_id}: client geo_start app_active=False geo_attempt=1 geo_outcome=denied ua=Quart"]


@pytest.mark.asyncio
async def test_the_position_keys_belong_to_their_own_stage_only(caplog):
    client, call_id = await _started()
    caplog.set_level(logging.INFO)
    resp = await client.post(f"/api/voice/web-call/{call_id}/client-report", headers=AUTH,
                             json={"stage": "live_3s", "data": {"geo_outcome": "denied", "rx_packets": 7}})
    assert resp.status_code == 200
    assert "geo_outcome" not in _report_lines(caplog)[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", [["geo_start"], {"a": 1}, None])
async def test_a_stage_that_is_no_word_is_400(stage):
    client, call_id = await _started()
    resp = await client.post(f"/api/voice/web-call/{call_id}/client-report", headers=AUTH,
                             json={"stage": stage, "data": {}})
    assert resp.status_code == 400
