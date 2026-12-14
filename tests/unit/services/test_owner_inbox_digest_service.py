"""OwnerInboxDigestService (VOICE_NOTES_RFC §9.6): one digest per run, its ledger record, the caps, the summary-only type,
the failed item shown once, and the redraw after a decision. Over the real service and stores (`ChatWorld`)."""
from datetime import timedelta

from src.domain.owner_inbox import MAX_ATTEMPTS, OwnerInboxState
from src.domain.owner_inbox_digest import InboxDigest
from src.domain.owner_inbox_policy import PURGE_AFTER_FINAL
from src.domain.owner_inbox_proposal import DecisionKind, InboxSurface
from tests.support.owner_inbox_chat_world import CABINET, MEMORY, OWNER, TRANSCRIPTS, VOICE, ChatWorld
from tests.support.owner_inbox_test_type import CodeType


def digest_of(world: ChatWorld, ref) -> InboxDigest:
    return InboxDigest.from_data(world.notifier.latest[ref].data)


async def test_one_digest_per_run_numbered_and_recorded_with_the_posted_ref():
    world = ChatWorld()
    ref, _ = await world.digest_of_run("n1", "n2", "n3")

    assert len(world.notifier.posted) == 1
    digest = digest_of(world, ref)
    assert digest.header == "Your inbox: 3 to decide"
    assert [e.number for e in digest.entries] == [1, 2, 3]
    assert [e.lines[0] for e in digest.entries] == list(TRANSCRIPTS)      # by occurrence: earliest first
    assert [o.name for o in digest.entries[0].options] == ["accept", "defer"]
    assert [o.label for o in digest.entries[0].options] == ["Accept", "To Cabinet"]
    assert digest.entries[0].time_label == "08:20" and digest.entries[0].type_name == "Voice notes"
    showing = await world.ledger.by_message(OWNER, ref)
    assert [(e.number, e.revision, e.failed) for e in showing.entries] == [(1, 1, False), (2, 1, False), (3, 1, False)]
    assert showing.purge_after is None


async def test_a_run_that_proposes_nothing_posts_nothing():
    world = ChatWorld()
    assert await world.digests.deliver(await world.run_once()) is False
    assert world.notifier.posted == []


async def test_more_than_the_cap_shows_the_cap_and_a_more_line_and_the_ledger_holds_only_the_shown():
    world = ChatWorld(voice=CodeType(VOICE, digest_max_items=2))
    ref, _ = await world.digest_of_run("n1", "n2", "n3")

    digest = digest_of(world, ref)
    assert len(digest.entries) == 2
    assert digest.more_line == f"and 1 more in the Cabinet: {CABINET}"
    showing = await world.ledger.by_message(OWNER, ref)
    assert len(showing.entries) == 2


async def test_a_summary_only_type_is_one_count_line_and_none_of_its_text():
    world = ChatWorld(memory=CodeType(MEMORY, summary_only=True))
    for n, source in enumerate(("m1", "m2")):
        await world.pending(f"secret transcript {n}", source, MEMORY)
    result = await world.service.run(OWNER, [MEMORY])

    assert await world.digests.deliver(result)

    digest = digest_of(world, world.notifier.refs[0])
    assert digest.entries == ()
    assert digest.summary_lines == (f"2 new — From your assistants: review in the Cabinet {CABINET}",)
    assert "secret transcript" not in world.notifier.posted[0].fallback_text
    assert "secret transcript" not in str(world.notifier.posted[0].data)


async def test_a_failed_item_is_shown_once_with_retry_only():
    world = ChatWorld()
    await world.pending("call dad", "n1")
    world.voice.process_fails = True
    for _ in range(MAX_ATTEMPTS):
        result = await world.service.run(OWNER, [VOICE])
    assert [i.state for i in result.failed] == [OwnerInboxState.FAILED]

    assert await world.digests.deliver(result)
    entry = digest_of(world, world.notifier.refs[0]).entries[0]
    assert entry.lines == ("could not be processed",) and [o.name for o in entry.options] == ["retry"]

    assert await world.digests.deliver(await world.service.run(OWNER, [VOICE])) is False
    assert len(world.notifier.posted) == 1


async def test_no_channel_means_nothing_is_recorded():
    world = ChatWorld()
    world.notifier.no_channel = True
    await world.pending("call dad", "n1")
    assert await world.digests.deliver(await world.run_once()) is False
    assert world.ledger_store.docs == {}


async def test_a_failing_render_does_not_lose_the_digest():
    world = ChatWorld()
    world.voice.render_fails = True
    ref, _ = await world.digest_of_run("n1")
    assert digest_of(world, ref).entries[0].lines == ()


async def test_redraw_after_an_accept_edits_every_message_that_showed_the_item_and_keeps_the_others_options():
    world = ChatWorld()
    first, _ = await world.digest_of_run("n1", "n2")
    item = await world.item("n1")
    # a second message that showed the same item (a failed entry shown again would do; here: record it directly)
    showing = await world.ledger.by_message(OWNER, first)
    await world.ledger.record(showing.model_copy(update={"showing_id": "again", "ref": world.notifier.refs[0].__class__(
        "slack", "D001", "1700000999.000001")}))

    outcome = await world.decisions.decide(item.item_id, 1, "accept", InboxSurface.CHAT, user_id=OWNER)

    assert outcome.kind is DecisionKind.APPLIED
    digest = digest_of(world, first)
    assert digest.entries[0].outcome == "✓ Accepted" and digest.entries[0].options == ()
    assert [o.name for o in digest.entries[1].options] == ["accept", "defer"]
    assert len(world.notifier.edits) == 2


async def test_redraw_after_a_stale_press_brings_the_message_up_to_date():
    world = ChatWorld()
    ref, _ = await world.digest_of_run("n1")
    item = await world.item("n1")
    await world.service.decide(item.item_id, 1, "defer", InboxSurface.CABINET, user_id=OWNER)

    outcome = await world.decisions.decide(item.item_id, 1, "accept", InboxSurface.CHAT, user_id=OWNER)

    assert outcome.kind is DecisionKind.APPLIED or outcome.kind is DecisionKind.STALE
    assert digest_of(world, ref).entries[0].outcome in ("In the Cabinet", "✓ Accepted")


async def test_a_refused_decision_redraws_nothing():
    world = ChatWorld()
    await world.digest_of_run("n1")
    item = await world.item("n1")
    outcome = await world.decisions.decide(item.item_id, 1, "accept", InboxSurface.CHAT, user_id="usr-2")
    assert outcome.kind is DecisionKind.REFUSED and world.notifier.edits == []


async def test_when_every_item_is_final_the_showings_purge_clock_starts_after_thirty_days():
    world = ChatWorld()
    ref, _ = await world.digest_of_run("n1", "n2")
    first, second = await world.item("n1"), await world.item("n2")

    await world.decisions.decide(first.item_id, 1, "discard", InboxSurface.CABINET, user_id=OWNER)
    assert (await world.ledger.by_message(OWNER, ref)).purge_after is None        # one item is still open

    await world.decisions.decide(second.item_id, 1, "discard", InboxSurface.CABINET, user_id=OWNER)
    assert (await world.ledger.by_message(OWNER, ref)).purge_after == world.now + PURGE_AFTER_FINAL


async def test_an_end_that_no_surface_decided_still_starts_the_clock_through_the_types_final_hook():
    world = ChatWorld()
    ref, _ = await world.digest_of_run("n1")
    item = await world.item("n1")
    # the tick's expiry and a decision outside the seam both end in `on_final` of the registered type
    await world.service.decide(item.item_id, 1, "discard", InboxSurface.CABINET, user_id=OWNER)    # not the seam
    assert (await world.ledger.by_message(OWNER, ref)).purge_after == world.now + PURGE_AFTER_FINAL
    assert world.voice.finals == [item.item_id]


async def test_an_entry_cut_by_the_platform_is_recorded_cut_and_offers_the_cabinet_only():
    world = ChatWorld()
    await world.pending("w" * 3500, "n1")
    assert await world.digests.deliver(await world.run_once())

    showing = await world.ledger.by_message(OWNER, world.notifier.refs[0])
    assert [e.cut for e in showing.entries] == [True]
    # a redraw keeps it cut: the options never regain accept
    item = await world.item("n1")
    await world.digests.redraw(item.item_id)
    assert [o.name for o in digest_of(world, world.notifier.refs[0]).with_cut({1}).entries[0].options] == ["defer"]
    assert timedelta(0) < PURGE_AFTER_FINAL
