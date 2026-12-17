"""EnvelopeBoxItemType, the money transaction box's type (decisions/inbox_secretary.md): over the real
`OwnerInboxService`, `OwnerInboxCabinet`, `OwnerInboxChat`, owner inbox store and `SkillService` (evaluating), with the
secretary session recorded. Replaces the money box's former store-only type: its records are prepared to `pending` and
listed as new; a run hands them to the secretary (at most the box's cap per run) and they become `done` under the batch's
name; the originals stay in the media bucket; the box's default skill is seeded once; `$inbox` never offers the box.

Alex Doe is `u1` / `usr-1`; the record is the hardware shop's invoice `FA-0137`."""
from datetime import datetime, time, timedelta, timezone
from types import SimpleNamespace
from typing import Any, Dict, List, Sequence

from src.adapters.firestore_inbox_key_store import FirestoreInboxKeyStore
from src.adapters.filesystem_skill_loader import SYSTEM_SKILLS_ROOT, load_system_skills
from src.adapters.firestore_skill_repository import FirestoreSkillRepository
from src.adapters.security.composite_adapter import CompositeAdapter
from src.adapters.security.regex_adapter import RegexSecurityAdapter
from src.config.environment import EnvironmentConfig
from src.domain.inbox_envelope import envelope_card, envelope_payload, read_envelope
from src.domain.inbox_key import INBOX_KEY_CLIENT_ID, InboxKey, key_source_name
from src.domain.inbox_secretary import SecretaryBox
from src.domain.money_inbox_skill_texts import MONEY_INBOX_SKILL_NAME, default_money_inbox_skill
from src.domain.money_transaction import (
    MONEY_TRANSACTION_INTAKE, MONEY_TRANSACTION_POLICY, MONEY_TRANSACTION_TYPE_ID,
)
from src.domain.owner_inbox import HandOutcome, InboxRunContext, OwnerInboxItem, OwnerInboxState, item_id_for
from src.domain.owner_inbox_cabinet_view import CabinetProcessResult, CabinetStatus
from src.domain.owner_inbox_cabinet_view import InboxCard, SenderKind
from src.domain.owner_inbox_policy import InboxSchedule
from src.services.envelope_box_item_type import EnvelopeBoxItemType
from src.services.owner_inbox_cabinet import OwnerInboxCabinet
from src.services.owner_inbox_service import OwnerInboxService
from src.services.owner_inbox_skill_seed import OwnerInboxSkillSeed
from src.services.owner_timezone_resolver import OwnerTimezoneResolver
from src.services.skill_service import SkillService
from tests.support.firestore_eval import EvalDb
from tests.support.owner_inbox_chat_world import MEMORY, OWNER, OWNER_ACCOUNT, VOICE, ChatWorld
from tests.support.owner_inbox_test_type import CodeType
from tests.support.task_file_fakes import InMemoryMediaStorage
from tests.unit.services.test_owner_inbox_service import (
    DAILY, NOON, VOICE as VOICE_TYPE, Accounts, ScriptedType, Settings, Users, World)

MONEY = MONEY_TRANSACTION_TYPE_ID
SHOP = "Ferretería El Tornillo Feliz"
BOX = SecretaryBox(profile="inbox_secretary_money_transaction", skill=default_money_inbox_skill)
_ENVELOPE = read_envelope({"text": f"{SHOP}, invoice FA-0137: lock cylinder and two key copies, 249,00 EUR, "
                                     "card **** 0000"}, MONEY_TRANSACTION_INTAKE.accepted)
RECORD = SimpleNamespace(payload=envelope_payload(_ENVELOPE, [], "cli-1", "test-client"),
                         occurred_at=NOON - timedelta(hours=3), body_hash=_ENVELOPE.body_hash)


class Secretary:
    """The secretary session, recorded: every letter it is given is written into the batch `2026-12-01-1200`."""

    def __init__(self) -> None:
        self.sessions: List[Dict[str, Any]] = []

    async def session(self, items: Sequence[OwnerInboxItem], context: InboxRunContext, box: SecretaryBox, *,
                      title: str, keep: timedelta) -> HandOutcome:
        self.sessions.append({"items": [i.item_id for i in items], "box": box, "title": title, "keep": keep,
                              "user": context.user_id})
        return HandOutcome.handed({i.item_id: "2026-12-01-1200" for i in items})


class MoneyWorld(World):
    """The service world of `test_owner_inbox_service` with the money box registered beside the voice note."""

    def __init__(self) -> None:
        super().__init__()
        self.secretary = Secretary()
        self.media = InMemoryMediaStorage()
        self.skills = SkillService(
            FirestoreSkillRepository(EvalDb(), EnvironmentConfig()),
            CompositeAdapter(adapters=[RegexSecurityAdapter()], strategy="worst_case"),
            system_skills=load_system_skills(SYSTEM_SKILLS_ROOT))
        self.money = EnvelopeBoxItemType(
            type_id=MONEY, policy=MONEY_TRANSACTION_POLICY, title=MONEY_TRANSACTION_INTAKE.box.title, box=BOX,
            secretary=self.secretary,  # type: ignore[arg-type]
            seed=OwnerInboxSkillSeed(skills=self.skills, schedules=self.inbox.repo, clock=lambda: self.now))
        types = {VOICE_TYPE: ScriptedType(VOICE_TYPE, DAILY), MONEY: self.money}
        self.settings = Settings(types)
        self.svc = OwnerInboxService(store=self.inbox.repo, types=types, task_queue=self.queue,
                                     settings=self.settings, owner_zones=OwnerTimezoneResolver(Accounts(), Users()),
                                     clock=lambda: self.now)
        self.cabinet = OwnerInboxCabinet(self.inbox.repo, types, self.svc, self.settings)

    async def pending_money(self, source: str = "g1:FA-0137") -> OwnerInboxItem:
        await self.svc.receive(MONEY, "u1", "a1", source, dict(RECORD.payload), RECORD.occurred_at,
                               f"{RECORD.body_hash}-{source}")
        prepared = await self.svc.prepare(item_id_for("u1", MONEY, source))
        assert prepared is not None and prepared.state is OwnerInboxState.PENDING
        return prepared


async def test_a_money_record_is_prepared_to_pending_and_listed_as_new_on_the_daily_seven_oclock_run():
    world = MoneyWorld()
    await world.pending_money()
    [entry] = await world.cabinet.notes("u1")
    assert (entry.type_id, entry.status, entry.schedule) == (MONEY, CabinetStatus.NEW, InboxSchedule.DAILY.value)
    assert entry.card == envelope_card(RECORD.payload) and entry.card.title.startswith(SHOP)
    assert MONEY_TRANSACTION_POLICY.settings.run_times == (time(7, 0),)
    # reviewer addition, inbox secretary: what the retired store-only listing test pinned (test_owner_inbox_store_only.py,
    # its next_run_at: on no clock then; now, once the tick has scheduled the box, the next 07:00 in the owner's zone;
    # and the exact card: the text, its first line as the title, and its sender)
    assert entry.card == InboxCard(title=f"{SHOP}, invoice FA-0137: lock cylinder and two key…",
                                   text=(RECORD.payload["text"],), sender="test-client", sender_kind=SenderKind.APP)
    await world.svc.tick(world.now)
    [entry] = await world.cabinet.notes("u1")
    assert entry.next_run_at == datetime(2026, 12, 2, 6, 0, tzinfo=timezone.utc)


async def test_a_run_hands_the_letters_to_the_secretary_and_they_are_done_under_the_batchs_name():
    world = MoneyWorld()
    item = await world.pending_money()
    attachment = f"owner-inbox/u1/{MONEY}/{item.item_id}/1-0123456789abcdef.pdf"
    await world.media.store(b"%PDF-1.7", attachment, "application/pdf")
    result = await world.svc.run("u1", [MONEY])
    assert [i.item_id for i in result.handed] == [item.item_id] and result.errors == ()
    [session] = world.secretary.sessions
    assert session["items"] == [item.item_id] and session["box"] == BOX and session["user"] == "u1"
    assert session["title"] == "Money transactions" and session["keep"] == timedelta(days=60)
    done = await world.item("g1:FA-0137", MONEY)
    assert done.state is OwnerInboxState.DONE and done.effect_ref == "2026-12-01-1200"
    assert attachment in world.media.objects               # the original keeps opening until the bucket's rule


async def test_process_now_queues_the_money_run():
    world = MoneyWorld()
    await world.pending_money()
    before = len(world.worker_tasks("owner_inbox_process"))
    assert await world.cabinet.process_now("u1", MONEY) is CabinetProcessResult.STARTED
    assert len(world.worker_tasks("owner_inbox_process")) == before + 1


async def test_a_run_hands_at_most_the_boxs_cap_and_the_rest_wait_for_the_next():
    world = MoneyWorld()
    for n in range(MONEY_TRANSACTION_POLICY.invariants.run_max_items + 3):
        await world.pending_money(f"g{n}:FA-0137")
    await world.svc.run("u1", [MONEY])
    assert len(world.secretary.sessions[0]["items"]) == 20
    pending = await world.inbox.repo.list_items("u1", {OwnerInboxState.PENDING}, MONEY)
    assert len(pending) == 3


async def test_the_first_letter_seeds_the_money_skill_once_and_a_deleted_skill_is_not_restored():
    world = MoneyWorld()
    await world.pending_money("g1:FA-0137")
    seeded = await world.skills._repo.get_current("u1", MONEY_INBOX_SKILL_NAME)
    default = default_money_inbox_skill()
    assert seeded is not None and (seeded.description, seeded.body) == (default.description, default.body)
    assert await world.skills.delete("u1", MONEY_INBOX_SKILL_NAME)
    await world.pending_money("g2:FA-0137")
    assert await world.skills._repo.get_current("u1", MONEY_INBOX_SKILL_NAME) is None


async def test_the_inbox_picker_never_offers_a_type_that_does_not_wake_the_bot():
    quiet = CodeType(MEMORY)
    quiet._policy = MONEY_TRANSACTION_POLICY            # the money box's policy: wakes_bot False
    world = ChatWorld(memory=quiet)
    await world.pending("a record from outside", "m1", MEMORY)
    assert await world.chat.picker(OWNER, OWNER_ACCOUNT, "slack", "D001") == "Nothing is waiting in your inbox."
    await world.pending("call dad", "n1")
    assert await world.chat.picker(OWNER, OWNER_ACCOUNT, "slack", "D001") is None
    assert [r.id for r in world.poster.posted[0][1].rows] == [VOICE]


async def test_the_money_skill_names_its_folder_and_no_mechanism():
    skill = default_money_inbox_skill()
    assert skill.name == MONEY_INBOX_SKILL_NAME and "references/inbox/money_transaction/" in skill.body
    assert "$memory" not in skill.body and "$memory" not in skill.description


# ------------------------------------------------------------------------------------------------ the Cabinet's card

async def test_the_cabinet_lists_each_letter_as_its_card_with_a_keys_label_and_a_handed_letters_read_note():
    world = MoneyWorld()
    keys = FirestoreInboxKeyStore(EvalDb(), EnvironmentConfig())
    await keys.create(InboxKey(key_digest="k" * 64, connection_id="c0ffee12", user_id="u1", account_id="a1",
                               box=MONEY, label="bank-sync", created_at=NOON))
    sent = {"kept": "c0ffee12", "deleted": "dead0001"}
    for source, connection in sent.items():
        payload = {**RECORD.payload, "client_id": INBOX_KEY_CLIENT_ID, "client_name": key_source_name(connection)}
        await world.svc.receive(MONEY, "u1", "a1", source, payload, RECORD.occurred_at - timedelta(minutes=len(source)),
                                f"h-{source}")
        await world.svc.prepare(item_id_for("u1", MONEY, source))
    app = await world.pending_money()

    async def noting(items, context, box, *, title, keep):
        return HandOutcome.handed({app.item_id: "2026-12-01-1200"}, {app.item_id: "encrypted"})

    world.secretary.session = noting                                      # type: ignore[method-assign]
    await world.svc.run("u1", [MONEY])
    cabinet = OwnerInboxCabinet(world.inbox.repo, {MONEY: world.money}, world.svc, world.settings, keys=keys)
    entries = {e.item_id: e for e in await cabinet.notes("u1")}

    handed = entries[app.item_id]
    assert (handed.status, handed.read_note) == (CabinetStatus.HANDED, "encrypted")
    assert handed.card is not None and handed.card.title == f"{SHOP}, invoice FA-0137: lock cylinder and two key…"
    assert handed.card.text == (RECORD.payload["text"],)
    assert (handed.card.sender, handed.card.sender_kind) == ("test-client", SenderKind.APP)
    kept, deleted = (entries[item_id_for("u1", MONEY, s)] for s in ("kept", "deleted"))
    assert (kept.card.sender, kept.card.sender_kind, kept.read_note) == ("bank-sync", SenderKind.KEY, None)
    assert (deleted.card.sender, deleted.card.sender_kind) == (None, SenderKind.KEY)


async def test_an_unreadable_key_store_lists_a_key_letter_unnamed_and_is_logged(caplog):
    class KeysDown:
        async def list_keys(self, user_id: str):
            raise RuntimeError("Firestore unavailable")

    world = MoneyWorld()
    payload = {**RECORD.payload, "client_id": INBOX_KEY_CLIENT_ID, "client_name": key_source_name("c0ffee12")}
    await world.svc.receive(MONEY, "u1", "a1", "k1", payload, RECORD.occurred_at, "h-k1")
    await world.svc.prepare(item_id_for("u1", MONEY, "k1"))
    cabinet = OwnerInboxCabinet(world.inbox.repo, {MONEY: world.money}, world.svc, world.settings,
                                keys=KeysDown())                    # type: ignore[arg-type]
    [entry] = await cabinet.notes("u1")
    assert entry.card is not None and (entry.card.sender, entry.card.sender_kind) == (None, SenderKind.KEY)
    assert "could not read the inbox keys of user u1: RuntimeError" in caplog.text
