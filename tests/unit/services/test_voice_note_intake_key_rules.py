"""The intake's key rules (round-3 audit F3, F4): the capture key is looked up before anything else (the route asks
`check_key` before it reads the body), and a note sealed to a key version other than the configured one is refused with
410 `key_retired` before anything is stored (no KMS call; the version is compared as the number it is)."""
import pytest

from src.services.voice_note_intake_service import VoiceNoteIntakeService
from tests.support.app_key_device import AppKeyDevice
from tests.support.voice_note_sealer import seal
from tests.unit.services.test_passkey_service_app_key import T0 as PASSKEY_T0, w as passkey_world  # noqa: F401
from tests.unit.services.test_voice_note_intake_service import NOW, PCM, Rig, rig  # noqa: F401


async def test_a_registered_capture_key_passes_the_early_check(rig):
    assert await rig.service.check_key(rig.headers(seal(PCM)).key_id) is None


async def test_an_unknown_key_is_refused_by_the_early_check(rig):
    refused = await rig.service.check_key(rig.headers(seal(PCM), device=AppKeyDevice()).key_id)
    assert (refused.status, refused.body) == (401, {"error": "unknown_key"})


async def test_an_app_key_is_refused_by_the_early_check(rig):
    app_device = AppKeyDevice()
    rig.passkeys.clock.now = PASSKEY_T0
    await rig.passkeys.register(app_device)
    refused = await rig.service.check_key(rig.headers(seal(PCM), device=app_device).key_id)
    assert (refused.status, refused.body) == (401, {"error": "unknown_key"})


async def test_a_revoked_key_is_refused_by_the_early_check(rig):
    [cred_hash] = list(rig.passkeys.repo.passkeys)
    await rig.passkeys.repo.revoke_passkey(cred_hash, NOW)
    refused = await rig.service.check_key(rig.headers(seal(PCM)).key_id)
    assert (refused.status, refused.body) == (401, {"error": "capture_key_revoked"})


async def test_a_malformed_key_id_is_unknown(rig):
    refused = await rig.service.check_key("c2hvcnQ")
    assert (refused.status, refused.body) == (401, {"error": "unknown_key"})


def with_version(rig, version):
    rig.service = VoiceNoteIntakeService(passkeys=rig.passkeys.service, inactive=rig.locks, counter=rig.counter,
                                         media=rig.media, inbox=rig.inbox_service, key_version=version,
                                         clock=lambda: NOW)


async def test_a_note_sealed_to_a_retired_version_is_410_and_nothing_is_stored(rig):
    with_version(rig, "2")
    outcome = await rig.upload(seal(PCM, key_version="1"))
    assert (outcome.status, outcome.body) == (410, {"error": "key_retired"})
    assert rig.blobs() == [] and rig.items() == []


@pytest.mark.parametrize("sealed_to", ["3", "10", "01"])
async def test_the_version_is_compared_as_the_exact_number(rig, sealed_to):
    with_version(rig, "1")
    assert (await rig.upload(seal(PCM, key_version=sealed_to))).status == 410


async def test_a_note_sealed_to_the_configured_version_is_accepted(rig):
    with_version(rig, "1")
    assert (await rig.upload(seal(PCM, key_version="1"))).status == 200


async def test_a_note_sealed_to_an_earlier_version_is_accepted_and_the_ack_names_the_current_one(rig):
    with_version(rig, "2")
    outcome = await rig.upload(seal(PCM, key_version="1"))
    assert outcome.status == 200 and outcome.body["key_version"] == "2"
    assert len(rig.blobs()) == 1 and len(rig.items()) == 1


async def test_a_note_sealed_to_a_newer_version_is_410(rig):
    with_version(rig, "2")
    outcome = await rig.upload(seal(PCM, key_version="3"))
    assert (outcome.status, outcome.body) == (410, {"error": "key_retired"})
    assert rig.blobs() == [] and rig.items() == []
