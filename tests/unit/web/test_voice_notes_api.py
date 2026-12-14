"""The voice notes routes (VOICE_NOTES_RFC §8, §15): steps 1 to 4 of the upload at the route, the key endpoint and the
report, on a Quart app with the real Cabinet gate and device sessions (`CabinetSessionKit`). The intake is a recording
stand-in: its own steps are tested in `test_voice_note_intake_service.py`."""
import base64
import uuid

import pytest
from quart import Quart

from src.domain.device_session import SessionAuthKind, SessionClient
from src.domain.voice_note import MAX_UPLOAD_BYTES, NoteSubmitOutcome
from src.domain.voice_note_envelope import NoteKem
from src.ports.sealed_note_opener_port import SealedNoteKey
from src.web.voice_notes_api import create_voice_notes_blueprint
from tests.support.cabinet_session_kit import CabinetSessionKit
from tests.support.voice_note_sealer import FakeNoteOpener

NOTE_ID = str(uuid.UUID("9f1c2a3b-7d4e-4f5a-8b6c-1d2e3f4a5b6c"))
KEY_ID = base64.urlsafe_b64encode(bytes(32)).rstrip(b"=").decode()
UPLOAD = "/voice-notes/v1/notes"


class RecordingIntake:
    def __init__(self) -> None:
        self.calls = []
        self.key_checks = []
        self.key_refusal = None
        self.answer = NoteSubmitOutcome(200, {"status": "accepted", "note_id": NOTE_ID, "key_version": "1"})

    async def check_key(self, key_id):
        self.key_checks.append(key_id)
        return self.key_refusal

    async def submit(self, headers, body):
        self.calls.append((headers, body))
        return self.answer


def good_headers(**over):
    """The upload's headers; the test client does not set Content-Length, so it is one byte unless a test says."""
    headers = {"Content-Length": "1", "X-Alek-Key-Id": KEY_ID, "X-Alek-Note-Id": NOTE_ID, "X-Alek-Sealed-At": "1797240600",
               "X-Alek-Signature": "c2ln", "X-Alek-Mldsa-Signature": "bWxkc2E", "X-Alek-Queued-Count": "2",
               "X-Alek-Oldest-Queued-S": "90"}
    headers.update(over)
    return {k: v for k, v in headers.items() if v is not None}


class Rig:
    def __init__(self, *, configured: bool = True) -> None:
        self.kit = CabinetSessionKit()
        self.intake = RecordingIntake() if configured else None
        self.opener = FakeNoteOpener() if configured else None
        app = Quart("voice_notes")
        app.register_blueprint(create_voice_notes_blueprint(
            intake=self.intake, opener=self.opener, cabinet_sessions=self.kit.verifier,
            device_sessions=self.kit.device_sessions))
        self.client = app.test_client()

    async def app_headers(self) -> dict:
        from src.domain.billing import AccountTier, BillingAccount
        from src.domain.user import UserProfile
        user = UserProfile(user_id="u1", account_id="a1", email="alex@example.com", external_user_id="firebase|u1")
        account = BillingAccount(account_id="a1", tier=AccountTier.FAMILY, iam_policy={"u1": "owner"})
        _, token, _ = await self.kit.device_sessions.start(
            user, account, label="iPhone", platform_hint="iPhone", auth_kind=SessionAuthKind.GOOGLE,
            client=SessionClient.APP)
        return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def rig():
    return Rig()


async def test_a_good_upload_reaches_the_service_with_the_parsed_headers_and_the_body(rig):
    resp = await rig.client.post(UPLOAD, data=b"sealed-bytes", headers=good_headers(**{"Content-Length": "12"}))

    assert resp.status_code == 200 and await resp.get_json() == rig.intake.answer.body
    [(headers, body)] = rig.intake.calls
    assert body == b"sealed-bytes" and str(headers.note_id) == NOTE_ID and headers.sealed_at == 1797240600
    assert (headers.key_id, headers.signature, headers.queued_count, headers.oldest_queued_s) == (
        KEY_ID, "c2ln", 2, 90)


async def test_a_429_carries_retry_after(rig):
    rig.intake.answer = NoteSubmitOutcome(429, {"error": "rate_limited"}, 120)
    resp = await rig.client.post(UPLOAD, data=b"x", headers=good_headers())
    assert resp.status_code == 429 and resp.headers["Retry-After"] == "120"


async def test_a_body_over_12_mib_is_413_without_reading_it(rig):
    resp = await rig.client.post(UPLOAD, data=b"x", headers=good_headers(**{"Content-Length": str(MAX_UPLOAD_BYTES + 1)}))
    assert resp.status_code == 413 and await resp.get_json() == {"error": "too_large"}
    assert rig.intake.calls == []


async def test_a_body_of_exactly_the_cap_is_read_and_reaches_the_service(rig):
    body = bytes(MAX_UPLOAD_BYTES)

    resp = await rig.client.post(UPLOAD, data=body, headers=good_headers(**{"Content-Length": str(len(body))}))

    assert resp.status_code == 200
    [(_, received)] = rig.intake.calls
    assert len(received) == MAX_UPLOAD_BYTES


async def test_a_request_without_content_length_is_411(rig):
    resp = await rig.client.post(UPLOAD, headers=good_headers(**{"Transfer-Encoding": "chunked", "Content-Length": None}))
    assert resp.status_code == 411 and await resp.get_json() == {"error": "length_required"}
    assert rig.intake.calls == []


@pytest.mark.parametrize("key_id", [None, "", "not base64!", "x" * 65])
async def test_a_missing_or_malformed_key_id_is_401(rig, key_id):
    resp = await rig.client.post(UPLOAD, data=b"x", headers=good_headers(**{"X-Alek-Key-Id": key_id}))
    assert resp.status_code == 401 and await resp.get_json() == {"error": "unknown_key"}
    assert rig.intake.calls == []


@pytest.mark.parametrize("header, value", [
    ("X-Alek-Note-Id", None), ("X-Alek-Note-Id", "not-a-uuid"), ("X-Alek-Note-Id", NOTE_ID.upper()),
    ("X-Alek-Sealed-At", None), ("X-Alek-Sealed-At", "12.5"), ("X-Alek-Sealed-At", "-1"),
    ("X-Alek-Signature", None), ("X-Alek-Signature", "a b"), ("X-Alek-Mldsa-Signature", None)])
async def test_another_missing_or_malformed_header_is_400(rig, header, value):
    resp = await rig.client.post(UPLOAD, data=b"x", headers=good_headers(**{header: value}))
    assert resp.status_code == 400 and await resp.get_json() == {"error": "malformed"}
    assert rig.intake.calls == []


async def test_an_unparsable_diagnostic_is_dropped_not_refused(rig):
    resp = await rig.client.post(UPLOAD, data=b"x", headers=good_headers(**{"X-Alek-Queued-Count": "many"}))
    assert resp.status_code == 200 and rig.intake.calls[0][0].queued_count is None


async def test_a_body_shorter_than_its_content_length_is_400(rig):
    resp = await rig.client.post(UPLOAD, data=b"abc", headers=good_headers(**{"Content-Length": "10"}))
    assert resp.status_code in (400,) and rig.intake.calls == []


async def test_without_the_feature_the_upload_is_501():
    rig = Rig(configured=False)
    resp = await rig.client.post(UPLOAD, data=b"x", headers=good_headers())
    assert resp.status_code == 501 and await resp.get_json() == {"error": "not_configured"}


# ---------------------------------------------------------------------------------------------- the key

async def test_the_key_endpoint_answers_the_public_key_cacheable_for_a_day(rig):
    resp = await rig.client.get("/api/voice-notes/key", headers=await rig.app_headers())

    assert resp.status_code == 200 and resp.headers["Cache-Control"] == "private, max-age=86400"
    body = await resp.get_json()
    assert body == {"key_version": "1", "kem": "xwing",
                    "public_key": base64.urlsafe_b64encode(bytes(1216)).rstrip(b"=").decode()}


async def test_an_rsa_key_is_named_by_its_kem(rig):
    async def rsa():
        return SealedNoteKey("2", NoteKem.RSA_OAEP_3072_SHA256, b"\x30\x82")

    rig.opener.public_key = rsa
    body = await (await rig.client.get("/api/voice-notes/key", headers=await rig.app_headers())).get_json()
    assert (body["kem"], body["key_version"]) == ("rsa-oaep-3072-sha256", "2")


async def test_a_key_service_error_is_503(rig):
    async def boom():
        raise PermissionError("no viewPublicKey")

    rig.opener.public_key = boom
    resp = await rig.client.get("/api/voice-notes/key", headers=await rig.app_headers())
    assert resp.status_code == 503 and await resp.get_json() == {"error": "unavailable"}


async def test_the_key_endpoint_needs_a_session_and_an_app_session(rig):
    assert (await rig.client.get("/api/voice-notes/key")).status_code == 401
    web = (await rig.kit.sign_in()).bearer
    resp = await rig.client.get("/api/voice-notes/key", headers=web)
    assert resp.status_code == 400 and await resp.get_json() == {"error": "wrong_client"}


async def test_the_key_endpoint_without_the_feature_is_501():
    rig = Rig(configured=False)
    resp = await rig.client.get("/api/voice-notes/key", headers=await rig.app_headers())
    assert resp.status_code == 501


# ---------------------------------------------------------------------------------------------- the report

def event(**over):
    return {"at": 1797240600, "note": "9f1c2a3b", "event": "attempt", "path": 2, "status": 503, "error": "timeout",
            "bytes": 1200, "backoff_s": 30, **over}


async def test_a_report_is_accepted_and_logged_as_one_line_without_the_note_id(rig, caplog):
    caplog.set_level("INFO")
    body = {"events": [event(), event(event="ack", status=200, error=None)], "queued": 3, "quarantined": 0}

    resp = await rig.client.post("/api/voice-notes/report", json=body, headers=await rig.app_headers())

    assert resp.status_code == 200 and await resp.get_json() == {"accepted": 2}
    lines = [r.getMessage() for r in caplog.records if "VoiceNoteReport" in r.getMessage()]
    assert len(lines) == 1 and "events=2" in lines[0] and "9f1c2a3b" not in lines[0]


async def test_an_event_tied_to_no_note_is_accepted(rig):
    body = {"events": [event(note="", event="key_fetch")], "queued": 0, "quarantined": 0}
    resp = await rig.client.post("/api/voice-notes/report", json=body, headers=await rig.app_headers())
    assert resp.status_code == 200 and await resp.get_json() == {"accepted": 1}


async def test_a_report_of_201_events_is_400(rig):
    body = {"events": [event()] * 201, "queued": 0, "quarantined": 0}
    resp = await rig.client.post("/api/voice-notes/report", json=body, headers=await rig.app_headers())
    assert resp.status_code == 400 and await resp.get_json() == {"error": "malformed"}


@pytest.mark.parametrize("bad", [
    {"note": "9F1C2A3B"}, {"note": "9f1c2a3b0"}, {"event": "other"}, {"path": 6}, {"error": "Bad Error"},
    {"error": "x" * 33}, {"extra": 1}])
async def test_a_malformed_event_is_400(rig, bad):
    body = {"events": [event(**bad)], "queued": 0, "quarantined": 0}
    resp = await rig.client.post("/api/voice-notes/report", json=body, headers=await rig.app_headers())
    assert resp.status_code == 400


async def test_a_report_needs_an_app_session(rig):
    body = {"events": [], "queued": 0, "quarantined": 0}
    assert (await rig.client.post("/api/voice-notes/report", json=body)).status_code == 401
    resp = await rig.client.post("/api/voice-notes/report", json=body, headers=(await rig.kit.sign_in()).bearer)
    assert resp.status_code == 400


# ---------------------------------------------------------------------------------------------- the key before the body
# (round-3 audit F3) and a retired key version (F4)

async def test_a_body_is_never_read_for_an_unknown_key(rig, monkeypatch):
    from quart.wrappers.request import Request

    async def read(self, *args, **kwargs):
        raise AssertionError("the body was read for a key the server does not know")

    monkeypatch.setattr(Request, "get_data", read)
    rig.intake.key_refusal = NoteSubmitOutcome(401, {"error": "unknown_key"})

    resp = await rig.client.post(UPLOAD, data=b"x" * 5000, headers=good_headers(**{"Content-Length": "5000"}))

    assert resp.status_code == 401 and await resp.get_json() == {"error": "unknown_key"}
    assert rig.intake.key_checks == [KEY_ID] and rig.intake.calls == []


async def test_a_revoked_key_is_401_without_reading_the_body(rig, monkeypatch):
    from quart.wrappers.request import Request

    async def read(self, *args, **kwargs):
        raise AssertionError("the body was read for a revoked key")

    monkeypatch.setattr(Request, "get_data", read)
    rig.intake.key_refusal = NoteSubmitOutcome(401, {"error": "capture_key_revoked"})
    resp = await rig.client.post(UPLOAD, data=b"x", headers=good_headers())
    assert resp.status_code == 401 and await resp.get_json() == {"error": "capture_key_revoked"}


async def test_a_410_key_retired_from_the_service_is_passed_through(rig):
    rig.intake.answer = NoteSubmitOutcome(410, {"error": "key_retired"})
    resp = await rig.client.post(UPLOAD, data=b"x", headers=good_headers())
    assert resp.status_code == 410 and await resp.get_json() == {"error": "key_retired"}
