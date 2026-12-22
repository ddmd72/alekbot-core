"""UserRepository kit (P11 · G2): the docstring of `src/ports/user_repository.py` checked against
`FirestoreUserRepository` on the evaluating Firestore fake (H1), with the index refusal ON. Assertions are on the raw
stored documents and on what readers return.

P11-G2-4 (concurrent profile updates lose one) is pinned through two real callers in
`tests/unit/services/test_language_preference_service_store_pins.py`. Not pinned (data audit): a stored value the model
rejects, and the case of a stored email.
"""
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from google.api_core.exceptions import NotFound

import src.adapters.firestore_user_repo as user_module
from src.adapters.firestore_user_repo import FirestoreUserRepository
from src.domain.field_update import UNSET
from src.domain.task_complexity import TaskComplexity
from src.domain.user import PerformanceTier, UserProfile
from tests.support.clock_instants import pin_datetime

INDEXES_FILE = Path(__file__).resolve().parents[3] / "config" / "firestore.indexes.json"
USERS = "eval_users"
T0 = datetime(2026, 10, 27, 8, 0, tzinfo=timezone.utc)


@pytest.fixture
def repo(kit_db):
    db = kit_db(indexes=INDEXES_FILE, groups={USERS: "development_users"})
    return FirestoreUserRepository(db, SimpleNamespace(domain_users_collection=USERS, is_production=False), None)


def docs(repo):
    return repo.db.collection(USERS).docs


def alex(**over) -> UserProfile:
    fields = dict(user_id="u1", account_id="a1", display_name="Alex Doe", email="alex@example.com",
                  created_at=T0, updated_at=T0)
    fields.update(over)
    return UserProfile(**fields)


def clara(**over) -> UserProfile:
    fields = dict(user_id="u2", account_id="a2", display_name="Clara Moreira", email="clara@example.com",
                  created_at=T0, updated_at=T0)
    fields.update(over)
    return UserProfile(**fields)


async def test_get_user_missing_is_none(repo):
    assert await repo.get_user("u9") is None


async def test_round_trip_create_then_get(repo):
    created = await repo.create_user(alex(platform_identities={"slack": "U1"}))
    assert docs(repo)["u1"] == alex(platform_identities={"slack": "U1"}).model_dump()
    assert await repo.get_user("u1") == created


async def test_create_replaces_an_existing_profile(repo):
    await repo.create_user(alex(external_user_id="google|sub-1"))
    await repo.create_user(alex(display_name="Alex"))
    assert docs(repo)["u1"]["external_user_id"] is None and docs(repo)["u1"]["display_name"] == "Alex"


async def test_empty_tier_complexity_overrides_are_dropped_on_read(repo):
    await repo.create_user(alex())
    config = dict(docs(repo)["u1"]["config"])        # a nested edit does not reach the real backend: assign the field
    config["complexity_settings_overrides"] = {
        "small_talk": {"tier": ""}, "deep_reasoning": {"tier": "performance"}, "info_search": "broken"}
    docs(repo)["u1"]["config"] = config
    got = await repo.get_user("u1")
    assert list(got.config.complexity_settings_overrides) == [TaskComplexity.DEEP_REASONING]
    assert got.config.complexity_settings_overrides[TaskComplexity.DEEP_REASONING].tier == PerformanceTier.PERFORMANCE


async def test_unknown_keys_are_ignored_on_read_and_dropped_by_create(repo):
    await repo.create_user(alex())
    docs(repo)["u1"]["nickname"] = "Bo"
    got = await repo.get_user("u1")
    assert got == alex()
    await repo.create_user(got)
    assert "nickname" not in docs(repo)["u1"]


async def test_lookup_by_platform_identity_uses_the_dotted_path(repo):
    await repo.create_user(alex())
    docs(repo)["u1"]["platform_identities"] = {"telegram": "777"}
    await repo.create_user(clara(platform_identities={"slack": "777"}))
    assert (await repo.get_user_by_platform_id("telegram", "777")).user_id == "u1"
    assert (await repo.get_user_by_platform_id("slack", "777")).user_id == "u2"
    assert await repo.get_user_by_platform_id("phone", "777") is None


async def test_lookup_by_email_is_an_exact_match(repo):
    await repo.create_user(alex())
    await repo.create_user(clara())
    assert (await repo.get_user_by_email("clara@example.com")).user_id == "u2"
    assert await repo.get_user_by_email("robin@example.net") is None


async def test_lookup_by_external_id(repo):
    await repo.create_user(alex(external_user_id="google|sub-1"))
    assert (await repo.get_user_by_external_id("google|sub-1")).user_id == "u1"
    assert await repo.get_user_by_external_id("google|sub-2") is None


async def test_link_writes_the_identity_and_updated_at(repo, monkeypatch):
    await repo.create_user(alex(platform_identities={"slack": "U1"}))
    later = datetime(2026, 10, 27, 9, 0, tzinfo=timezone.utc)
    pin_datetime(monkeypatch, user_module, later)
    user = await repo.link_platform_identity("u1", "telegram", "777")
    assert docs(repo)["u1"]["platform_identities"] == {"slack": "U1", "telegram": "777"}
    assert docs(repo)["u1"]["updated_at"] == later and user == await repo.get_user("u1")


async def test_link_refuses_an_identity_held_by_another_user_and_writes_nothing(repo):
    await repo.create_user(alex())
    await repo.create_user(clara(platform_identities={"telegram": "777"}))
    before = {k: dict(v) for k, v in docs(repo).items()}
    raised = None
    try:
        await repo.link_platform_identity("u1", "telegram", "777")
    except ValueError as exc:
        raised = exc
    assert raised is not None and docs(repo) == before


async def test_relinking_the_same_identity_to_the_same_user_succeeds(repo):
    await repo.create_user(alex(platform_identities={"telegram": "777"}))
    user = await repo.link_platform_identity("u1", "telegram", "777")
    assert user.platform_identities == {"telegram": "777"} == docs(repo)["u1"]["platform_identities"]


async def test_link_and_unlink_of_a_missing_user_raise_value_error(repo):
    raised = []
    for call in (repo.link_platform_identity("u9", "telegram", "777"), repo.remove_platform_id("u9", "slack")):
        try:
            await call
        except ValueError as exc:
            raised.append(exc)
    assert len(raised) == 2 and docs(repo) == {}


@pytest.mark.h1_only("reads the fake's write log (versions)")
async def test_unlink_removes_only_that_platform_and_absent_is_a_no_op(repo, monkeypatch):
    await repo.create_user(alex(platform_identities={"slack": "U1", "telegram": "777"}))
    later = datetime(2026, 10, 27, 9, 0, tzinfo=timezone.utc)
    pin_datetime(monkeypatch, user_module, later)
    user = await repo.unlink_platform_identity("u1", "slack")
    assert docs(repo)["u1"]["platform_identities"] == {"telegram": "777"} == user.platform_identities
    assert docs(repo)["u1"]["updated_at"] == later
    version = repo.db.collection(USERS).versions["u1"]
    assert (await repo.unlink_platform_identity("u1", "slack")).platform_identities == {"telegram": "777"}
    assert repo.db.collection(USERS).versions["u1"] == version          # nothing written


async def test_field_updates_from_two_stale_reads_keep_both_changes(repo, monkeypatch):
    await repo.create_user(alex())
    first, second = await repo.get_user("u1"), await repo.get_user("u1")   # both read before either writes
    later = datetime(2026, 10, 27, 9, 30, tzinfo=timezone.utc)
    pin_datetime(monkeypatch, user_module, later)
    first.config.timezone, first.display_name = "Europe/Berlin", "not written"
    await repo.update_user_fields(first, ("config.timezone",))
    second.auth_metadata = {"locale": "pt-PT"}
    returned = await repo.update_user_fields(second, ("auth_metadata",))
    stored = docs(repo)["u1"]
    assert (stored["config"]["timezone"], stored["auth_metadata"], stored["display_name"]) == \
        ("Europe/Berlin", {"locale": "pt-PT"}, "Alex Doe")
    assert stored["updated_at"] == later == returned.updated_at
    assert stored["config"]["location"] == alex().config.location          # the rest of config is untouched


async def test_field_update_of_an_unknown_path_raises_and_writes_nothing(repo):
    await repo.create_user(alex())
    before = dict(docs(repo)["u1"])
    with pytest.raises(ValueError, match="config.no_such_field"):
        await repo.update_user_fields(alex(), ("config.no_such_field",))
    assert docs(repo)["u1"] == before


async def test_field_update_of_a_missing_user_raises_not_found(repo):
    with pytest.raises(NotFound):
        await repo.update_user_fields(alex(), ("display_name",))
    assert "u1" not in docs(repo)


# ------------------------------------------------------------------------------- moved from the mock-SDK tests

async def test_lookup_by_external_id_returns_the_whole_stored_profile(repo):
    await repo.create_user(alex(external_user_id="google|sub-1"))
    assert await repo.get_user_by_external_id("google|sub-1") == alex(external_user_id="google|sub-1")


async def test_a_refused_link_says_already_linked_and_names_the_holder(repo):
    """The cabinet routes answer 409 when the message contains "already linked" (`user_cabinet_app.py`)."""
    await repo.create_user(alex())
    await repo.create_user(clara(platform_identities={"telegram": "777"}))
    with pytest.raises(ValueError, match="already linked to user u2"):
        await repo.link_platform_identity("u1", "telegram", "777")


@pytest.mark.h1_only("interfere_on_txn_read: a commit between the transaction's read and its write exists only on the fake")
async def test_link_reads_the_user_inside_its_transaction(repo):
    """A commit to the user after the link's read aborts the link, whose re-run keeps that commit's change."""
    await repo.create_user(alex(platform_identities={"slack": "U1"}))
    repo.db.interfere_on_txn_read(USERS, "u1", {"display_name": "Alex"}, after_read=True)
    user = await repo.link_platform_identity("u1", "telegram", "777")
    assert docs(repo)["u1"]["display_name"] == "Alex" == user.display_name
    assert docs(repo)["u1"]["platform_identities"] == {"slack": "U1", "telegram": "777"}


@pytest.mark.h1_only("interfere_on_txn_query: a commit after a transactional query exists only on the fake")
async def test_link_runs_its_conflict_query_inside_its_transaction(repo):
    """A commit to a user the conflict query returned aborts the link, whose re-run keeps that commit's change."""
    await repo.create_user(alex(platform_identities={"telegram": "777"}))
    repo.db.interfere_on_txn_query(USERS, "u1", {"display_name": "Alex"})
    user = await repo.link_platform_identity("u1", "telegram", "777")
    assert docs(repo)["u1"]["display_name"] == "Alex" == user.display_name


class TestCompareAndSetFields:
    """`compare_and_set_fields` and the two listings (CONFIG_OVERRIDE_HIERARCHY_RFC §4.3: a write touches one document
    and only the changed keys, compared with what the preview saw)."""

    async def test_matching_expectations_write_only_the_named_paths(self, repo):
        await repo.create_user(alex(config={"intent_access": {"tutor_chat": False}}))
        before = docs(repo)["u1"]

        assert await repo.compare_and_set_fields("u1", {
            "config.intent_access.generate_image": (None, False),
            "config.intent_access.tutor_chat": (False, UNSET),
            "config.external_tasks_enabled": (None, True)})

        after = docs(repo)["u1"]
        assert after["config"]["intent_access"] == {"generate_image": False}
        assert after["config"]["external_tasks_enabled"] is True
        assert {k for k in after if after[k] != before[k]} == {"config", "updated_at"}
        assert {k for k in after["config"] if after["config"][k] != before["config"][k]} == {
            "intent_access", "external_tasks_enabled"}

    async def test_one_differing_expectation_writes_nothing(self, repo):
        await repo.create_user(alex(config={"intent_access": {"tutor_chat": False}}))
        before = docs(repo)["u1"]

        assert not await repo.compare_and_set_fields("u1", {
            "config.intent_access.generate_image": (None, False),
            "config.intent_access.tutor_chat": (True, UNSET)})

        assert docs(repo)["u1"] == before

    async def test_a_missing_user_is_false_and_nothing_is_created(self, repo):
        assert not await repo.compare_and_set_fields("u9", {"is_active": (True, False)})
        assert "u9" not in docs(repo)

    async def test_an_absent_field_and_a_null_one_both_read_as_none(self, repo):
        await repo.create_user(alex())
        assert docs(repo)["u1"]["inactive_reason"] is None and "intent_access" in docs(repo)["u1"]["config"]
        assert await repo.compare_and_set_fields("u1", {"inactive_reason": (None, "operator"),
                                                        "config.no_such.path": (None, UNSET)})
        assert docs(repo)["u1"]["inactive_reason"] == "operator"

    async def test_the_listings_return_every_user_and_the_members_of_one_account(self, repo):
        await repo.create_user(alex())
        await repo.create_user(clara())
        await repo.create_user(clara(user_id="u3", account_id="a1", is_active=False))

        assert sorted(u.user_id for u in await repo.list_users()) == ["u1", "u2", "u3"]
        assert sorted(u.user_id for u in await repo.list_users_of_account("a1")) == ["u1", "u3"]
        assert await repo.list_users_of_account("a9") == []


async def test_a_sparse_complexity_entry_loads_and_a_tier_naming_no_tier_is_dropped(repo):
    """An entry a level writes field by field (CONFIG_OVERRIDE_HIERARCHY_RFC §5 S4) has no tier, or a null one."""
    await repo.create_user(alex())
    config = dict(docs(repo)["u1"]["config"])
    config["complexity_settings_overrides"] = {
        "small_talk": {"thinking_effort": "medium"}, "deep_reasoning": {"tier": None, "provider_override": "claude"},
        "info_search": {"tier": "warp"}}
    docs(repo)["u1"]["config"] = config
    got = (await repo.get_user("u1")).config.complexity_settings_overrides
    assert sorted(got) == [TaskComplexity.DEEP_REASONING, TaskComplexity.SMALL_TALK]
    assert (got[TaskComplexity.SMALL_TALK].tier, got[TaskComplexity.SMALL_TALK].thinking_effort) == (None, "medium")
    assert got[TaskComplexity.DEEP_REASONING].provider_override == "claude"


# Keys of the fields retired in CONFIG_OVERRIDE_HIERARCHY_RFC §5 S6, as a document stored before then carries them.
RETIRED_CONFIG_KEYS = {
    "temperature": 0.9, "tools_enabled": ["search_memory"], "is_paranoid_mode": True, "memory_search_limit": 12,
    "prompt_preferences": {"language": "en", "vibe": "witty"}, "bio_keywords_query1": ["identity"],
    "bio_keywords_query2": ["health"], "bio_keywords_query3": ["assets"], "provider_preference": "claude",
}


async def test_a_stored_config_with_the_retired_keys_loads_and_a_field_write_leaves_them_stored(repo):
    await repo.create_user(alex())
    config = dict(docs(repo)["u1"]["config"])
    config.update(RETIRED_CONFIG_KEYS, timezone="Europe/Lisbon")
    config["complexity_settings_overrides"] = {"deep_reasoning": {"tier": "performance", "intent_remap": {"a": "b"}}}
    docs(repo)["u1"]["config"] = config

    got = await repo.get_user("u1")

    assert got.config.timezone == "Europe/Lisbon"
    assert got.config.complexity_settings_overrides[TaskComplexity.DEEP_REASONING].tier == PerformanceTier.PERFORMANCE
    assert not any(key in got.config.model_dump() for key in RETIRED_CONFIG_KEYS)
    assert "intent_remap" not in got.config.complexity_settings_overrides[TaskComplexity.DEEP_REASONING].model_dump()

    got.config.location = "Springfield"
    await repo.update_user_fields(got, ("config.location",))

    stored = docs(repo)["u1"]["config"]
    assert stored["location"] == "Springfield"
    assert {key: stored[key] for key in RETIRED_CONFIG_KEYS} == RETIRED_CONFIG_KEYS



# --- the tutor binding (one learning project per user drives the voice tutor) ----------------------------------------

async def test_binding_the_tutor_elsewhere_replaces_it_and_names_the_project_that_lost_it(repo):
    from src.domain.coaching_types.learning.tutor_binding import TutorBinding
    await repo.create_user(UserProfile(user_id="u1", account_id="a1", display_name="Learner", email="learner@example.com",
                                       created_at=T0, updated_at=T0))
    assert await repo.bind_tutor_project("u1", "vocabulario") == TutorBinding(bound=True, previous=None)
    assert docs(repo)["u1"]["tutor_project"] == "vocabulario"
    assert await repo.bind_tutor_project("u1", "vocabulario") == TutorBinding(bound=True, previous="vocabulario")
    assert await repo.bind_tutor_project("u1", "palavras") == TutorBinding(bound=True, previous="vocabulario")
    assert (await repo.get_user("u1")).tutor_project == "palavras"
    assert await repo.bind_tutor_project("u9", "palavras") == TutorBinding(bound=False)
    assert "u9" not in docs(repo)


async def test_the_binding_is_cleared_only_by_the_project_it_names(repo):
    await repo.create_user(UserProfile(user_id="u1", account_id="a1", display_name="Learner", email="learner@example.com",
                                       created_at=T0, updated_at=T0))
    await repo.bind_tutor_project("u1", "palavras")
    assert await repo.clear_tutor_project("u1", "vocabulario") is False
    assert docs(repo)["u1"]["tutor_project"] == "palavras"
    assert await repo.clear_tutor_project("u1", "palavras") is True
    assert "tutor_project" not in docs(repo)["u1"]
    assert (await repo.get_user("u1")).tutor_project is None
    assert await repo.clear_tutor_project("u1", "palavras") is False
    assert await repo.clear_tutor_project("u9", "palavras") is False
