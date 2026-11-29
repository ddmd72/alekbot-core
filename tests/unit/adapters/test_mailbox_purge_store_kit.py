"""FirestoreMailboxPurge kit (decisions/disconnect_purge_24h.md): the docstring of `src/ports/mailbox_purge_port.py`
checked on the evaluating Firestore fake: the four Gmail stores of one user go, another user's and the memory stay."""
from types import SimpleNamespace

from src.adapters.firestore_mailbox_purge import FirestoreMailboxPurge
from src.ports.mailbox_purge_port import MailboxPurgePort

MAIL, JOBS, PAGES, STATE, MEMORY = "eval_mail", "eval_jobs", "eval_pages", "eval_state", "eval_facts"
ENV = SimpleNamespace(domain_email_facts_collection=MAIL, email_indexing_jobs_collection=JOBS,
                      email_reader_pages_collection=PAGES, email_indexing_state_collection=STATE)


async def seed(db, user: str, mails: int) -> None:
    for n in range(mails):
        await db.collection(MAIL).document(f"{user}_m{n}").set({"user_id": user, "card_state": "carded"})
    await db.collection(JOBS).document(f"auto-{user}-gmail-2026-12-01").set({"user_id": user, "status": "completed"})
    await db.collection(PAGES).document(user).set({"user_id": user, "day": "2026-12-01", "pages": 3})
    await db.collection(STATE).document(f"{user}_gmail").set({"user_id": user, "provider": "gmail"})
    await db.collection(MEMORY).document(f"f-{user}").set({"user_id": user, "text": "kept"})


def left(db, name: str, user: str):
    return sorted(k for k, v in db.collection(name).docs.items() if v.get("user_id") == user)


def test_it_implements_the_port():
    assert issubclass(FirestoreMailboxPurge, MailboxPurgePort)


async def test_the_user_s_four_stores_go_in_pages_and_nothing_else(kit_db):
    db = kit_db()
    await seed(db, "usr-1", 905)          # more than two delete pages
    await seed(db, "usr-2", 2)
    counts = await FirestoreMailboxPurge(db, ENV).purge_user("usr-1", "gmail")
    assert counts == {"mail": 905, "jobs": 1, "reader_pages": 1, "state": 1}
    assert [left(db, c, "usr-1") for c in (MAIL, JOBS, PAGES, STATE)] == [[], [], [], []]
    assert left(db, MEMORY, "usr-1") == ["f-usr-1"]
    assert [len(left(db, c, "usr-2")) for c in (MAIL, JOBS, PAGES, STATE, MEMORY)] == [2, 1, 1, 1, 1]


async def test_a_second_purge_finds_nothing(kit_db):
    db = kit_db()
    await seed(db, "usr-1", 1)
    purge = FirestoreMailboxPurge(db, ENV)
    await purge.purge_user("usr-1", "gmail")
    assert await purge.purge_user("usr-1", "gmail") == {"mail": 0, "jobs": 0, "reader_pages": 0, "state": 0}


async def test_an_empty_user_id_is_refused(kit_db):
    import pytest
    with pytest.raises(ValueError):
        await FirestoreMailboxPurge(kit_db(), ENV).purge_user("", "gmail")


async def test_a_conditional_purge_deletes_nothing_once_the_window_is_gone_or_later(kit_db):
    from datetime import datetime, timedelta, timezone
    db = kit_db()
    await seed(db, "usr-1", 2)
    due = datetime(2026, 12, 2, 14, 0, tzinfo=timezone.utc)
    purge = FirestoreMailboxPurge(db, ENV)
    assert await purge.purge_user("usr-1", "gmail", due_at=due) == {"aborted": 1}    # no window: a reconnect closed it
    await db.collection(STATE).document("usr-1_gmail").update({"deletion_after": due + timedelta(hours=1)})
    assert await purge.purge_user("usr-1", "gmail", due_at=due) == {"aborted": 1}    # a later window: not due yet
    assert len(left(db, MAIL, "usr-1")) == 2
    await db.collection(STATE).document("usr-1_gmail").update({"deletion_after": due})
    assert await purge.purge_user("usr-1", "gmail", due_at=due) == {"mail": 2, "jobs": 1, "reader_pages": 1,
                                                                    "state": 1}
