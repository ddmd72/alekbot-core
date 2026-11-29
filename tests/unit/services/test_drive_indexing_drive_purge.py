"""The drive purge of a disconnected or lost drive (decisions/disconnect_purge_24h.md): nothing happens inside the
24-hour window; after it the indexer deletes the connection's index and the stored transcripts its records and its
mirror ledger reference (unless another connection's record or another drive's ledger references them), keeps the
drive's ledger and root (the bot's record of its files on the drive), and stamps the connection `purged_at`. The other
connection, its transcripts and its mirror stay.

Two connections on the multi-connection world, the in-memory mirror ledger, windows opened at the world's clock."""
from dataclasses import replace
from datetime import timedelta

from src.adapters.in_memory_drive_mirror_repo import InMemoryDriveMirrorRepository
from src.domain.drive_connection_state import ConnectionState
from src.domain.drive_mirror import KIND_FILE, MIRROR_ACTIVE, MIRROR_ARCHIVED, MirrorDoc, MirrorRoot
from src.domain.drive_transcript import StoredTranscript
from src.services.drive_indexing_service import DriveIndexingService

from .drive_index_fakes import FakeEmbeddings
from .drive_multi_connection_world import USER, MultiWorld

D1, D2 = "fake_a:drive-1", "fake_b:drive-2"


class World(MultiWorld):
    def __init__(self) -> None:
        super().__init__()
        self.mirror = InMemoryDriveMirrorRepository()
        self.svc = DriveIndexingService(self.router, self.repo, FakeEmbeddings(), self.queue, self.users,
                                        lambda lat, lon: None, "test-space/8", connections=self.connections,
                                        clock=self.clock, monotonic=self.clock.monotonic, mirror_repo=self.mirror)

    async def store(self, *keys: str) -> None:
        for key in keys:
            await self.repo.put_transcript(USER, StoredTranscript(content_key=key, transcript=None,
                                                                  last_used_at=self.clock.now))

    async def carry(self, connection_id: str, key: str) -> None:
        rec = self.records(connection_id)["item-1"]
        await self.repo.upsert_records([replace(rec, transcript_key=key)])

    async def ledger(self, drive: str, item: str, key: str, state: str = MIRROR_ACTIVE) -> None:
        await self.mirror.save_doc(MirrorDoc(user_id=USER, drive_identity=drive, kind=KIND_FILE, source_item_id=item,
                                             source_identity=f"{drive}/{item}", content_key=key, state=state))

    async def kept(self, *keys: str) -> list:
        return [k for k in keys if await self.repo.get_transcript(USER, k) is not None]

    async def move(self, connection_id: str, to: ConnectionState) -> None:
        assert await self.connections.repo.transition(USER, connection_id, to, self.clock.now)


async def world() -> World:
    w = World()
    await w.connect("conn-1", ref_tag="a1", drive_identity=D1)
    await w.connect("conn-2", ref_tag="b2", drive_identity=D2)
    for conn in ("conn-1", "conn-2"):
        w.drives[conn].add("call.m4a", item_id="item-1")
        await w.settle(conn)
    await w.carry("conn-1", "own")                 # only drive 1's record carries it
    await w.carry("conn-2", "shared")
    await w.store("own", "shared", "archived-1", "archived-2", "loose")
    await w.ledger(D1, "item-1", "own")
    await w.ledger(D1, "gone-1", "archived-1", MIRROR_ARCHIVED)   # a deleted recording of drive 1: only the ledger pins it
    await w.ledger(D2, "gone-2", "archived-2", MIRROR_ARCHIVED)
    await w.mirror.save_root(MirrorRoot(user_id=USER, drive_identity=D1, root_item_id="r1", root_name="_Transcripts"))
    await w.mirror.save_root(MirrorRoot(user_id=USER, drive_identity=D2, root_item_id="r2", root_name="_Transcripts"))
    return w


async def test_inside_the_window_a_disconnected_drive_is_kept_as_it_is():
    w = await world()
    await w.move("conn-1", ConnectionState.DISCONNECTED)
    w.clock.advance(23 * 3600)
    assert (await w.tick("conn-1")).status == "pending_deletion"
    assert list(w.records("conn-1")) == ["item-1"] and "conn-1" in w.repo.states
    assert await w.kept("own", "archived-1") == ["own", "archived-1"]


async def test_after_the_window_everything_derived_from_the_drive_goes_and_the_other_drive_stays():
    w = await world()
    await w.move("conn-1", ConnectionState.DISCONNECTED)
    w.clock.advance(24 * 3600)
    assert (await w.settle("conn-1")).status == "purged"
    assert w.records("conn-1") == {} and "conn-1" not in w.repo.states
    assert await w.kept("own", "shared", "archived-1", "archived-2", "loose") == ["shared", "archived-2", "loose"]
    assert sorted(d.drive_identity for d in w.mirror.docs.values()) == [D1, D1, D2]   # the ledger stays
    assert [r.drive_identity for r in await w.mirror.roots(USER)] == [D1, D2]
    assert (await w.connections.get(USER, "conn-1")).purged_at == w.clock.now
    assert list(w.records("conn-2")) == ["item-1"] and (await w.connections.get(USER, "conn-2")).purged_at is None


async def test_a_lost_grant_is_recorded_inside_its_window_and_purged_after_it():
    w = await world()
    await w.move("conn-1", ConnectionState.NEEDS_RECONNECT)
    w.clock.advance(3600)
    assert (await w.tick("conn-1")).status == "access_lost"
    w.clock.advance(23 * 3600)
    assert (await w.settle("conn-1")).status == "purged"
    assert await w.kept("own", "archived-1", "shared") == ["shared"]
    assert (await w.connections.get(USER, "conn-1")).purged_at is not None


async def test_the_purge_of_a_user_s_only_drive_deletes_the_whole_store():
    w = World()
    await w.connect("conn-1", ref_tag="a1", drive_identity=D1)
    w.drives["conn-1"].add("call.m4a", item_id="item-1")
    await w.settle("conn-1")
    await w.store("loose", "archived-1")
    await w.ledger(D1, "gone-1", "archived-1", MIRROR_ARCHIVED)
    await w.move("conn-1", ConnectionState.DISCONNECTED)
    w.clock.advance(timedelta(days=2).total_seconds())
    assert (await w.settle("conn-1")).status == "purged"
    assert await w.kept("loose", "archived-1") == [] and len(w.mirror.docs) == 1


async def test_a_disconnect_with_no_window_keeps_the_old_purge_and_its_transcripts():
    """A legacy disconnect (no deletion window): purged at once as before, every head its records carry retained (I8),
    nothing of the store or the mirror deleted, no `purged_at`."""
    from src.domain.drive_transcript import RETAINED_DISCONNECT
    w = await world()
    await w.move("conn-1", ConnectionState.DISCONNECTED)
    await w.connections.repo.update_purge(USER, "conn-1", close=True)       # as stored before the windows
    assert (await w.settle("conn-1")).status == "purged"
    assert w.records("conn-1") == {}
    assert await w.kept("own", "shared", "archived-1", "archived-2", "loose") == [
        "own", "shared", "archived-1", "archived-2", "loose"]
    own = await w.repo.get_transcript(USER, "own")
    assert own.retained_reason == RETAINED_DISCONNECT and len(w.mirror.docs) == 3
    assert (await w.connections.get(USER, "conn-1")).purged_at is None


async def test_the_tick_re_reads_the_connection_after_its_lease_so_a_reconnect_at_the_end_stops_the_purge():
    w = await world()
    await w.move("conn-1", ConnectionState.NEEDS_RECONNECT)
    inside = w.clock.now + timedelta(hours=23, minutes=59)
    w.clock.advance(24 * 3600)                          # the tick's gate reads a lost grant past its window
    real = w.repo.acquire_lease

    async def reconnect_then_lease(*args, **kwargs):   # the consent, stamped inside the window by the main service's
        assert await w.connections.repo.transition(USER, "conn-1", ConnectionState.ACTIVE, inside)   # clock, lands
        return await real(*args, **kwargs)              # between the gate and the lease

    w.repo.acquire_lease = reconnect_then_lease
    result = await w.tick("conn-1")
    assert result.status != "purged" and list(w.records("conn-1")) == ["item-1"]
    assert await w.kept("own", "archived-1") == ["own", "archived-1"]
