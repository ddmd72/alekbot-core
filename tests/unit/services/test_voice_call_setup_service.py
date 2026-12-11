from unittest.mock import AsyncMock, MagicMock

import pytest

from src.services.voice_call_setup_service import VoiceCallSetupError, VoiceCallSetupService
from tests.support.voice_tickets import call_kind_key, ticket_key


def _service(store=None, agent=None):
    store = store or AsyncMock()
    alert = AsyncMock()
    provider = AsyncMock(return_value=agent)
    return VoiceCallSetupService(store, alert, provider, digest_key=b"k" * 32), store, alert


@pytest.mark.asyncio
async def test_claim_refuses_when_a_call_is_in_flight():
    store = AsyncMock()
    store.set_if_absent.return_value = False  # a live marker is there: the store's atomic claim refuses
    service, _, _ = _service(store)
    assert await service.claim("u1", {"call_id": "c1"}, ttl_s=300) is False
    store.set_if_absent.assert_awaited_once_with("voice_one_call:u1", {"in_flight": True, "call_id": "c1"}, ttl_s=300)
    store.set.assert_not_called()


@pytest.mark.asyncio
async def test_claim_writes_the_holder_into_the_marker():
    store = AsyncMock()
    store.set_if_absent.return_value = True  # no live marker: the store's atomic claim stores it
    service, _, _ = _service(store)
    assert await service.claim("u1", {"call_id": "c1"}, ttl_s=300) is True
    store.set_if_absent.assert_awaited_once_with("voice_one_call:u1", {"in_flight": True, "call_id": "c1"}, ttl_s=300)
    store.set.assert_not_called()  # the claim is the marker's only write


@pytest.mark.asyncio
async def test_prepare_stores_session_identity_and_kind_on_the_ticket():
    agent = MagicMock()
    agent.session_config = AsyncMock(return_value={"instructions": "you are Lelik", "tools": []})
    service, store, _ = _service(agent=agent)
    await service.prepare("t1", "u1", "a1", "web")
    writes = {c.args[0]: c.args[1] for c in store.set.await_args_list}
    assert writes[ticket_key("t1")] == {"instructions": "you are Lelik", "tools": [],
                                          "user_id": "u1", "account_id": "a1", "call_kind": "web", "mode": "lelik"}
    assert writes[call_kind_key("t1")] == {"call_kind": "web", "mode": "lelik"}


@pytest.mark.asyncio
async def test_the_location_flag_rides_on_the_ticket_only_when_set():
    from src.domain.voice_control_protocol import LOCATION_AT_START_FIELD
    agent = MagicMock()
    agent.session_config = AsyncMock(return_value={"instructions": "you are Lelik", "tools": []})
    service, store, _ = _service(agent=agent)
    await service.prepare("t1", "u1", "a1", "web", location_at_start=True)
    await service.prepare("t2", "u1", "a1", "web")
    writes = {c.args[0]: c.args[1] for c in store.set.await_args_list}
    assert writes[ticket_key("t1")][LOCATION_AT_START_FIELD] is True
    assert LOCATION_AT_START_FIELD not in writes[ticket_key("t2")]


@pytest.mark.asyncio
async def test_prepare_failure_releases_alerts_and_raises():
    agent = MagicMock()
    agent.session_config = AsyncMock(side_effect=RuntimeError("no prompt"))
    service, store, alert = _service(agent=agent)
    with pytest.raises(VoiceCallSetupError):
        await service.prepare("t1", "u1", "a1", "web")
    deleted = {c.args[0] for c in store.delete.await_args_list}
    assert deleted == {ticket_key("t1"), "voice_one_call:u1"}
    alert.post.assert_awaited_once()


@pytest.mark.asyncio
async def test_prepare_without_a_configured_lelik_fails_closed():
    service, store, alert = _service(agent=None)
    with pytest.raises(VoiceCallSetupError):
        await service.prepare("t1", "u1", "a1", "web")
    alert.post.assert_awaited_once()
