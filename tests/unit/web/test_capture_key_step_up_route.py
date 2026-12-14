"""The capture key's register routes answer `passkey_required` (400) to a session without a fresh app-key step-up
(VOICE_NOTES_RFC §8.3), so the app runs its Face ID and retries; nothing is stored."""
from tests.unit.web.test_device_auth_app_keys import _transactions, w  # noqa: F401


async def test_options_without_a_step_up_ask_for_one(w):
    _, headers = await w.app_session()
    resp = await w.post("/api/user/capture-key/register/options", headers=headers)
    assert resp.status_code == 400 and await resp.get_json() == {"error": "passkey_required"}
    assert w.kit.repo.passkeys == {}


async def test_options_after_the_apps_face_id_are_given(w):
    sid, headers = await w.app_session()
    assert await w.kit.repo.record_passkey_assertion(sid, w.user_id(), w.kit.clock())
    resp = await w.post("/api/user/capture-key/register/options", headers=headers)
    assert resp.status_code == 200
