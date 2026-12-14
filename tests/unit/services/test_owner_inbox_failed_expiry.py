"""A `failed` item expires with the same `expire_days` deadline as a deferred one, counted from when it failed, and its
type's `on_final` runs (VOICE_NOTES_RFC §6.3; round-3 audit F4): a note nobody retried does not keep its blob forever."""
from datetime import timedelta

from src.domain.owner_inbox import MAX_ATTEMPTS, OwnerInboxState, item_id_for
from tests.unit.services.test_owner_inbox_service import NOON, VOICE, World


async def _failed_world() -> World:
    world = World()
    world.voice.prepare_fails = MAX_ATTEMPTS
    await world.received()
    for _ in range(MAX_ATTEMPTS):
        await world.svc.prepare(item_id_for("u1", VOICE, "n1"))
    assert (await world.item()).state is OwnerInboxState.FAILED
    return world


async def test_a_failed_item_expires_after_expire_days_and_its_type_cleans_up():
    world = await _failed_world()

    early = await world.svc.tick(NOON + timedelta(days=90) - timedelta(minutes=1))
    assert early.expired == 0 and (await world.item()).state is OwnerInboxState.FAILED and world.voice.finals == []

    report = await world.svc.tick(NOON + timedelta(days=90))

    gone = await world.item()
    assert report.expired == 1 and world.voice.finals == ["n1"]
    assert gone.state is OwnerInboxState.EXPIRED and gone.failed_step is None
    assert gone.purge_after == NOON + timedelta(days=120)


async def test_an_expired_failed_item_is_not_expired_twice():
    world = await _failed_world()
    await world.svc.tick(NOON + timedelta(days=90))
    again = await world.svc.tick(NOON + timedelta(days=91))
    assert again.expired == 0 and world.voice.finals == ["n1"]
