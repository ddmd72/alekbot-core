"""The index restore end to end (tests/support/user_data_import_world.py): export, purge, reconnect, then every batch the
Cabinet sends (`batches`) through the real service. What comes back (the mail documents with identical vectors, the
cursors, the transcripts readable by the store), what never does (anything outside the two parts), what is never
overwritten, and every refusal, checked per batch with no state between batches."""
import json
from dataclasses import replace

import pytest

from src.domain.data_purge_window import PurgeCause
from src.domain.drive_connection_state import ConnectionState
from src.domain.email import GMAIL_INDEX_PROVIDER, IndexingState
from src.domain.user import UserProfile
from src.domain.user_data_import import IMPORT_BATCH_MAX_LINES, ImportRefusal, ImportRefused, parse_batch
from tests.support.oauth_credentials_store import delete_kind
from tests.support.user_data_import_world import (
    ALEX, ALEX_ACC, CLARA_MAIL, LONG, LONG_KEY, ORPHAN_KEY, OTHER_DRIVE, SHORT, SHORT_KEY, T_EXPORT, T_IMPORT,
    VECTORS, ImportWorld, batches,
)


@pytest.fixture
async def world():
    w = ImportWorld()
    await w.seed()
    return w


async def purged(world, **reconnect):
    """The world before the import: archive taken, both windows passed, the mailbox and drive connected again."""
    before = world.mail_docs()
    archive = await world.archive()
    await world.purge()
    await world.reconnect(**reconnect)
    return archive, before


async def send(world, body, service=None):
    return await (service or world.service).import_batch(ALEX, ALEX_ACC, parse_batch(body))


async def test_the_round_trip_restores_mail_with_identical_vectors_cursors_and_transcripts(world):
    archive, before = await purged(world)
    assert world.mail_docs() == {} and await world.drive_index.get_transcript(ALEX, SHORT_KEY) is None
    assert [b["part"] for b in batches(archive)] == ["mail", "mail_state", "transcripts"]

    totals = await world.run(archive)

    assert (totals["mail"]["imported"], totals["mail"]["present"], totals["mail"]["skipped"]) == (2, 0, None)
    assert world.mail_docs() == before
    assert {k: v["card_vector"] for k, v in world.mail_docs().items()} == {f"{ALEX}_{e}": v for e, v in VECTORS.items()}
    assert totals["mail_state"]["imported"] == 1
    state = await world.mail.get_indexing_state(ALEX, GMAIL_INDEX_PROVIDER)
    assert (state.indexed_through, state.purge) == (T_EXPORT.replace(tzinfo=None), None)
    assert totals["transcripts"]["imported"] == 2 and totals["transcripts"]["skipped_counts"] == {"no_drive": 1}
    for stored in (SHORT, LONG):
        back = await world.drive_index.get_transcript(ALEX, stored.content_key)
        assert back == replace(stored, last_used_at=back.last_used_at)
        assert back.last_used_at.replace(tzinfo=None) == T_IMPORT.replace(tzinfo=None)
    assert await world.drive_index.get_transcript(ALEX, ORPHAN_KEY) is None
    assert [(d["kind"], d["result"]) for d in totals["drives"]] == [("fake_a", "matched")]


async def test_mail_split_across_batches_comes_back_whole(world):
    archive, before = await purged(world)
    split = batches(archive, max_lines=1)
    mail = [b for b in split if b["part"] == "mail"]
    assert len(mail) == 2 and all(b["states"] == mail[0]["states"] and b["states"] for b in mail)

    answers = [await send(world, body) for body in mail]

    assert [a.mail.imported for a in answers] == [1, 1] and world.mail_docs() == before
    assert world.state_doc() is None            # the cursors ride their own batch, after the mail


async def test_a_sharded_transcript_comes_back_as_head_and_parts_of_one_write(world):
    archive, _ = await purged(world)
    await world.run(archive)

    heads = world.db.collection(world.env.drive_transcripts_collection).docs
    [head] = [h for h in heads.values() if h["content_key"] == LONG_KEY]
    assert head["parts"] > 1 and "segments" not in head
    [inline] = [h for h in heads.values() if h["content_key"] == SHORT_KEY]
    assert inline["parts"] == 0 and len(inline["segments"]) == 2


async def test_nothing_outside_the_two_parts_is_written(world):
    archive, _ = await purged(world)
    before = world.snapshot()

    await world.run(archive)

    after = world.snapshot()
    allowed = {world.env.domain_email_facts_collection, world.env.email_indexing_state_collection,
               world.env.drive_transcripts_collection}
    changed = {name for name in set(before) | set(after) if before.get(name, {}) != after.get(name, {})}
    parts = f"/{world.env.drive_transcript_parts_subcollection}"
    assert changed and {n for n in changed - allowed if not n.endswith(parts)} == set()
    assert after.get(world.env.domain_facts_collection, {}) == {}          # the fact deleted meanwhile stays deleted
    assert after.get(world.env.drive_index_records_collection, {}) == {}   # records are never sent nor written


async def test_what_the_live_index_holds_is_never_overwritten(world):
    archive, _ = await purged(world)
    live = f"{ALEX}_e1"
    world.db.collection(world.env.domain_email_facts_collection).docs[live] = {"user_id": ALEX, "subject": "Live"}
    await world.mail.update_indexing_state(IndexingState(user_id=ALEX, provider=GMAIL_INDEX_PROVIDER,
                                                         indexed_through=T_IMPORT))
    await world.drive_index.put_transcript(ALEX, replace(SHORT, summary="Live summary"))

    totals = await world.run(archive)

    assert world.mail_docs()[live] == {"user_id": ALEX, "subject": "Live"}
    assert (totals["mail"]["imported"], totals["mail"]["present"]) == (1, 1)
    assert totals["mail_state"]["skipped"] == "already_present"
    assert (await world.mail.get_indexing_state(ALEX, GMAIL_INDEX_PROVIDER)).indexed_through == T_IMPORT.replace(tzinfo=None)
    assert (await world.drive_index.get_transcript(ALEX, SHORT_KEY)).summary == "Live summary"
    assert (totals["transcripts"]["imported"], totals["transcripts"]["present"]) == (1, 1)


async def test_a_second_run_finds_everything_present_and_writes_nothing(world):
    archive, _ = await purged(world)
    await world.run(archive)
    snapshot = world.snapshot()

    totals = await world.run(archive)

    assert [(totals[p]["imported"], totals[p]["present"]) for p in ("mail", "mail_state", "transcripts")] \
        == [(0, 2), (0, 1), (0, 2)]
    assert world.snapshot() == snapshot


async def test_an_export_made_inside_the_window_still_matches_its_mailbox(world):
    """The usual order: disconnect (the credential goes, the window opens), download, the purge, reconnect."""
    await world.mail.open_purge_window(ALEX, GMAIL_INDEX_PROVIDER, PurgeCause.DISCONNECTED, T_EXPORT,
                                       mailbox="alex@example.com", account="sub-alex@example.com")
    await delete_kind(world.credentials.repo, ALEX, "gmail")
    archive = await world.archive()
    [mail] = [b for b in batches(archive) if b["part"] == "mail"]
    assert mail["manifest"]["mail_addresses"] == [] and mail["states"]
    await world.purge()
    await world.reconnect()

    assert (await send(world, mail)).mail.imported == 2
    assert (await send(world, {**mail, "states": []})).mail.skipped.value == "other_account"   # no address left


@pytest.mark.parametrize("arrange, reason", [
    ("other_mailbox", "other_account"),
    ("no_gmail", "no_connection"),
    ("window_open", "window_open"),
])
async def test_a_mailbox_that_is_not_the_archives_or_waits_for_deletion_gets_no_mail(world, arrange, reason):
    archive, _ = await purged(world, **({"address": CLARA_MAIL} if arrange == "other_mailbox" else {}))
    if arrange == "no_gmail":
        await delete_kind(world.credentials.repo, ALEX, "gmail")
    if arrange == "window_open":
        await world.mail.open_purge_window(ALEX, GMAIL_INDEX_PROVIDER, PurgeCause.ACCESS_LOST, T_IMPORT,
                                           mailbox="alex@example.com", account="sub-alex@example.com")
    state_before = world.state_doc()

    totals = await world.run(archive)

    assert totals["mail"]["skipped"] == totals["mail_state"]["skipped"] == reason
    assert world.mail_docs() == {} and world.state_doc() == state_before


async def test_another_drive_identity_gets_no_transcripts(world):
    archive, _ = await purged(world, drive_identity=OTHER_DRIVE)
    totals = await world.run(archive)
    assert totals["transcripts"]["imported"] == 0
    assert totals["transcripts"]["skipped_counts"] == {"no_drive": 1, "other_account": 2}
    assert [d["result"] for d in totals["drives"]] == ["other_account"]
    assert await world.drive_index.get_transcript(ALEX, SHORT_KEY) is None
    assert totals["mail"]["imported"] == 2


async def test_no_drive_connected_gets_no_transcripts(world):
    archive = await world.archive()
    await world.purge()
    await world.connect_gmail("alex@example.com")
    totals = await world.run(archive)
    assert totals["transcripts"]["skipped_counts"] == {"no_connection": 2, "no_drive": 1}
    assert [d["result"] for d in totals["drives"]] == ["no_connection"]


async def test_a_drive_in_its_deletion_window_gets_no_transcripts(world):
    archive, _ = await purged(world, state=ConnectionState.NEEDS_RECONNECT)
    stored = world.connections.connections[(ALEX, "conn-2")]
    world.connections.connections[(ALEX, "conn-2")] = stored.with_window(T_IMPORT)
    totals = await world.run(archive)
    assert totals["transcripts"]["skipped_counts"] == {"no_drive": 1, "window_open": 2}
    assert await world.drive_index.get_transcript(ALEX, SHORT_KEY) is None


@pytest.mark.parametrize("mapping, counts", [
    ({}, {"no_drive": 3}),                                           # the browser sent no mapping
    ({SHORT_KEY: ["conn-9"], LONG_KEY: ["conn-9"]}, {"no_drive": 3}),  # a connection the manifest does not list
    ({SHORT_KEY: ["conn-9", "conn-1"]}, {"no_drive": 2}),            # one listed, matched connection is enough
])
async def test_the_server_checks_every_connection_a_mapping_names(world, mapping, counts):
    archive, _ = await purged(world)
    [body] = [b for b in batches(archive) if b["part"] == "transcripts"]
    answer = await send(world, {**body, "mapping": mapping})
    assert answer.transcripts.skipped_counts == counts
    assert answer.transcripts.imported == 3 - sum(counts.values())


async def test_without_a_drive_store_the_transcripts_answer_no_connection(world):
    archive, _ = await purged(world)
    totals = await world.run(archive, service=world.build(drive_connections=None, drive_index=None))
    assert totals["transcripts"]["skipped"] == "no_connection" and totals["mail"]["imported"] == 2


@pytest.mark.parametrize("edit, reason", [
    (lambda m: {**m, "user_id": "usr-2"}, ImportRefusal.WRONG_USER),
    (lambda m: {**m, "account_id": "acc-2"}, ImportRefusal.WRONG_ACCOUNT),
    (lambda m: {**m, "format": "other-export"}, ImportRefusal.BAD_FORMAT),
    (lambda m: {**m, "version": 2}, ImportRefusal.BAD_FORMAT),
])
@pytest.mark.parametrize("part", ["mail", "mail_state", "transcripts"])
async def test_every_batch_of_another_user_account_or_format_is_refused_whole(world, edit, reason, part):
    archive, _ = await purged(world)
    [body] = [b for b in batches(archive) if b["part"] == part]
    before = world.snapshot()
    with pytest.raises(ImportRefused) as refused:
        await send(world, {**body, "manifest": edit(body["manifest"])})
    assert refused.value.reason is reason and world.snapshot() == before


@pytest.mark.parametrize("change, reason", [
    ({"lines": ["not json"]}, ImportRefusal.BAD_FORMAT),
    ({"lines": ["[1, 2]"]}, ImportRefusal.BAD_FORMAT),
    ({"lines": [{"id": "x"}]}, ImportRefusal.BAD_FORMAT),
    ({"lines": ['{"id": "x", "data": {}}'] * (IMPORT_BATCH_MAX_LINES + 1)}, ImportRefusal.TOO_LARGE),
    ({"part": "facts"}, ImportRefusal.BAD_FORMAT),
    ({"manifest": None}, ImportRefusal.BAD_FORMAT),
    ({"states": 7}, ImportRefusal.BAD_FORMAT),
    ({"mapping": {"k": "conn-1"}}, ImportRefusal.BAD_FORMAT),
])
async def test_a_malformed_batch_is_refused_and_writes_nothing(world, change, reason):
    archive, _ = await purged(world)
    [body] = [b for b in batches(archive) if b["part"] == "mail"]
    with pytest.raises(ImportRefused) as refused:
        await send(world, {**body, **change})
    assert refused.value.reason is reason and world.mail_docs() == {}


async def test_a_locked_user_is_refused(world):
    archive, _ = await purged(world)
    [body] = [b for b in batches(archive) if b["part"] == "mail"]
    with pytest.raises(ImportRefused) as refused:
        await send(world, body, service=world.build(users=_Locked()))
    assert refused.value.reason is ImportRefusal.INACTIVE and world.mail_docs() == {}


async def test_a_record_of_another_user_or_unreadable_is_counted_invalid(world):
    archive, _ = await purged(world)
    [body] = [b for b in batches(archive) if b["part"] == "mail"]
    first = json.loads(body["lines"][0])
    forged = {"id": "usr-2_e7", "data": {**first["data"], "user_id": "usr-2", "email_id": "e7"}}
    broken = {"id": f"{ALEX}_e8", "data": {"user_id": ALEX, "email_id": "e8"}}

    answer = await send(world, {**body, "lines": body["lines"] + [json.dumps(forged), json.dumps(broken)]})

    assert (answer.mail.imported, answer.mail.invalid) == (2, 2)
    assert sorted(world.mail_docs()) == [f"{ALEX}_e1", f"{ALEX}_e2"]


class _Locked:
    async def get_user(self, user_id):
        return UserProfile(user_id=user_id, account_id=ALEX_ACC, email="alex@example.com", is_active=False)
