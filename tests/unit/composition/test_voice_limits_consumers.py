"""The voice and limits settings have one reader: the resolver behind `ConfigurationService` (CONFIG_OVERRIDE_HIERARCHY_RFC
§4.4, §5 S5). Each consumer runs over the real `ConfigurationService` with a stored SYSTEM level and an ACCOUNT level:
the agent factory's Lelik (voice provider, call-start fact domains), its video agent (duration cap), and the usage
increment's budget alert threshold (an account's own, else the SYSTEM level, else the built-in).

The golden cases: for every shape a live document stores (the S5 dry run: users store the old default voice list or none,
no voice provider or none, a video cap of 15 or none; no account stores a voice value or a cost threshold), plus the
shapes the readers always handled (an empty list, old non-default values, unknown values, a provider no profile has, an
own threshold), the old reading — the retired code verbatim, which read the user's own level alone and the account's
stored threshold — gives what the resolver gives now. Two stored shapes read differently on purpose and none is stored
live: a video cap below 1 and a threshold under one cent now inherit (the registry's minimum)."""
import logging
from types import SimpleNamespace
from typing import Any, Dict, List, Optional
from unittest.mock import AsyncMock, MagicMock, Mock

import pytest

from src.adapters.firestore_account_repo import FirestoreAccountRepository
from src.adapters.firestore_quota_service import FirestoreQuotaService
from src.composition.built_in_config import build_built_in_config
from src.composition.drive_model_setup import build_drive_models
from src.composition.user_agent_factory import UserAgentFactory, _UserContext, _voice_profile_for
from src.domain.billing import DEFAULT_DAILY_COST_LIMIT, AccountUsageStats, BillingAccount, UsageIncrement
from src.domain.config_resolution import SystemEntry
from src.domain.fact_domains import Domain, config_key, voice_open_default
from src.domain.user import DEFAULT_VOICE_FACT_DOMAINS, LEGACY_DEFAULT_VOICE_FACT_DOMAINS, UserBotConfig, UserProfile
from src.domain.voice_provider_profile import DEFAULT_VOICE_PROVIDER, VOICE_PROVIDER_PROFILES, resolve_voice_profile
from src.ports.alert_sink import AlertSinkPort
from src.ports.video_duration_port import VideoDurationPort
from src.services.configuration_service import ConfigurationService
from src.services.provider_registry import ProviderRegistry
from tests.support.agent_services_kit import user_agent_factory_kwargs
from tests.support.system_config_store import FakeSystemConfigStore
from tests.unit.services.test_lelik_persona_service import ALL_DOMAIN_FACTS, _service
from tests.unit.services.test_user_agent_factory import FakeVideoPort

USER_ID, ACCOUNT_ID = "usr-1", "acc-1"
FLOOR = build_built_in_config()


class Accounts:
    def __init__(self, account: Optional[BillingAccount]) -> None:
        self.account = account

    async def get_account(self, account_id: str) -> Optional[BillingAccount]:
        return self.account if self.account is not None and account_id == self.account.account_id else None


def users_of(config: UserBotConfig) -> Any:
    users = AsyncMock()
    users.get_user = AsyncMock(return_value=UserProfile(user_id=USER_ID, account_id=ACCOUNT_ID, config=config))
    return users


def configuration(*, system: Optional[Dict[str, Any]] = None, account: Optional[BillingAccount] = None,
                  user: Optional[UserBotConfig] = None) -> ConfigurationService:
    """The real resolver over one user of one account and a stored SYSTEM level (values by path)."""
    store = FakeSystemConfigStore({k: SystemEntry(v, None) for k, v in (system or {}).items()})
    return ConfigurationService(user_repo=users_of(user or UserBotConfig()), account_repo=Accounts(account),
                                built_in=FLOOR, system_store=store)


def live_account(**fields: Any) -> BillingAccount:
    """An account as live documents are: an account level that stores none of the group's values."""
    return BillingAccount(account_id=ACCOUNT_ID, account_defaults=UserBotConfig(semantic_search_limit=30), **fields)


# ------------------------------------------------------------------------------------- the old readings, verbatim

def old_voice_keys(stored: List[str]):
    """`UserBotConfig.voice_domain_keys()` before S5 (its `self.voice_fact_domains` is `stored`)."""
    stored = list(stored)
    if sorted(stored) == sorted(LEGACY_DEFAULT_VOICE_FACT_DOMAINS):
        return voice_open_default(), ()
    keys: List[str] = []
    unknown: List[str] = []
    for value in stored:
        mapped = config_key(value)
        if not mapped:
            unknown.append(value)
        keys.extend(key for key in mapped if key not in keys)
    return tuple(keys), tuple(unknown)


def old_voice_list(doc: Dict[str, Any]) -> List[str]:
    """What the old model loaded for a stored config: the stored list, else its dense default."""
    return doc["voice_fact_domains"] if "voice_fact_domains" in doc else list(DEFAULT_VOICE_FACT_DOMAINS)


def old_video_cap(doc: Dict[str, Any]) -> int:
    """`get_max_video_duration(user_config=...)` as the factory called it: the user's level alone."""
    value = doc.get("max_video_duration_s")
    return value if value is not None else 10


def old_threshold(data: Dict[str, Any]) -> float:
    """The usage increment's read before S5."""
    return data.get("daily_cost_limit", DEFAULT_DAILY_COST_LIMIT)


VOICE_LISTS = {
    "absent (live)": {},
    "old default (live)": {"voice_fact_domains": ["biographical", "preference"]},
    "old default reordered": {"voice_fact_domains": ["preference", "biographical"]},
    "current default stored": {"voice_fact_domains": list(DEFAULT_VOICE_FACT_DOMAINS)},
    "empty": {"voice_fact_domains": []},
    "registry keys": {"voice_fact_domains": [Domain.WORK, Domain.FOOD]},
    "old non-default values": {"voice_fact_domains": ["medical_records", "finance"]},
    "keys and old values mixed": {"voice_fact_domains": [Domain.HEALTH, "medical_records", Domain.WORK]},
    "unknown values": {"voice_fact_domains": ["sportt", Domain.SPORT, "biografical"]},
}


# ------------------------------------------------------------------------------------------- golden: voice list

@pytest.mark.parametrize("doc", VOICE_LISTS.values(), ids=VOICE_LISTS.keys())
async def test_every_stored_voice_list_reads_as_before(doc):
    effective = await configuration(account=live_account(), user=UserBotConfig(**doc)).effective_for(USER_ID)
    assert effective.voice_domain_keys() == old_voice_keys(old_voice_list(doc))


@pytest.mark.parametrize("doc", VOICE_LISTS.values(), ids=VOICE_LISTS.keys())
async def test_lelik_carries_the_same_facts_and_warns_on_the_same_unknown_values(doc, caplog):
    config = UserBotConfig(timezone="Europe/Madrid", **doc)
    settings = await configuration(account=live_account(), user=config).effective_for(USER_ID)
    service, *_ = _service(config=config)
    service._settings = settings          # the resolved configuration the factory passes
    with caplog.at_level(logging.WARNING):
        context = await service.assemble(user_id=USER_ID, account_id=ACCOUNT_ID)
    keys, unknown = old_voice_keys(old_voice_list(doc))
    assert [f["primary_domain"] for f in context.biographical_facts] == [
        f["primary_domain"] for f in ALL_DOMAIN_FACTS if f["primary_domain"] in set(keys)]
    warned = [r.getMessage() for r in caplog.records if "Ignoring unknown voice_fact_domains" in r.getMessage()]
    assert bool(warned) is bool(unknown) and all(v in warned[0] for v in unknown)


# ---------------------------------------------------------------------------------------- golden: voice provider

@pytest.mark.parametrize("stored", [None, "", "xai", "openai", "no-such-provider"])
async def test_every_stored_voice_provider_picks_the_profile_it_picked_before(stored, caplog):
    effective = await configuration(account=live_account(), user=UserBotConfig(voice_provider=stored)).effective_for(USER_ID)
    with caplog.at_level(logging.ERROR):
        profile = _voice_profile_for(USER_ID, effective)
    assert profile is resolve_voice_profile(stored)
    assert ("Unknown voice_provider" in caplog.text) is (stored == "no-such-provider")


# ------------------------------------------------------------------------------------------- golden: video cap

@pytest.mark.parametrize("doc", [{}, {"max_video_duration_s": None}, {"max_video_duration_s": 15},
                                 {"max_video_duration_s": 1}], ids=["absent", "none", "15 (live)", "1"])
async def test_every_stored_video_cap_reads_as_before(doc):
    effective = await configuration(account=live_account(), user=UserBotConfig(**doc)).effective_for(USER_ID)
    assert effective.max_video_duration_s == old_video_cap(doc)


# -------------------------------------------------------------------------------------- golden: cost threshold

@pytest.mark.parametrize("data", [{}, {"daily_cost_limit": 25.0}, {"daily_cost_limit": 25}, {"daily_cost_limit": 5.0},
                                  {"daily_cost_limit": 0.01}], ids=["absent (live)", "own", "own int", "5", "a cent"])
def test_every_stored_threshold_reads_as_before_without_a_system_level(data):
    assert FirestoreAccountRepository._daily_cost_limit(data, DEFAULT_DAILY_COST_LIMIT) == old_threshold(data)


@pytest.mark.parametrize("stored", [0, 0.0, -1.0, 0.005])
def test_a_threshold_under_one_cent_is_no_setting_and_inherits(stored):
    # Read as a threshold before (0 never alerted); none is stored live (S5 dry run).
    assert FirestoreAccountRepository._daily_cost_limit({"daily_cost_limit": stored}, 7.0) == 7.0


async def test_a_video_cap_below_one_is_no_setting_and_inherits():
    effective = await configuration(system={"max_video_duration_s": 12},
                                    user=UserBotConfig(max_video_duration_s=0)).effective_for(USER_ID)
    assert effective.max_video_duration_s == 12


# ------------------------------------------------------------------------------- the consumers read the resolver

def _lelik(settings, config: UserBotConfig):
    ctx = _UserContext(user_profile=SimpleNamespace(config=config), prompt_builder=MagicMock(), model_settings=settings)
    fake = SimpleNamespace(_telephony=MagicMock(), config={"TWILIO_PHONE_NUMBER": "+15550101"},
                           deploy_topology=SimpleNamespace(service_url="https://main.example.com"),
                           notification_service=MagicMock(), repository=MagicMock(), session_store=MagicMock())
    return UserAgentFactory._build_lelik(fake, USER_ID, ctx)


@pytest.mark.parametrize("system, account, user, expected", [
    ({"voice_provider": "openai"}, None, None, "openai"),
    ({"voice_provider": "openai"}, "xai", None, "xai"),
    ({"voice_provider": "xai"}, "openai", "xai", "xai"),
    ({}, None, None, DEFAULT_VOICE_PROVIDER),
], ids=["system", "account over system", "user over account", "built-in"])
async def test_lelik_runs_on_the_resolved_voice_provider(system, account, user, expected):
    defaults = UserBotConfig(voice_provider=account) if account else None
    config = UserBotConfig(voice_provider=user)
    service = configuration(system=system, account=BillingAccount(account_id=ACCOUNT_ID, account_defaults=defaults),
                            user=config)
    agent = _lelik(await service.effective_for(USER_ID), config)
    assert agent._voice_profile is VOICE_PROVIDER_PROFILES[expected]


async def test_lelik_starts_with_the_account_list_over_the_system_list():
    config = UserBotConfig(timezone="Europe/Madrid")
    service = configuration(system={"voice_fact_domains": [Domain.WORK]},
                            account=BillingAccount(account_id=ACCOUNT_ID,
                                                   account_defaults=UserBotConfig(voice_fact_domains=[Domain.FOOD])),
                            user=config)
    agent = _lelik(await service.effective_for(USER_ID), config)
    agent._persona._facts.get_biographical_context_cached = AsyncMock(return_value=ALL_DOMAIN_FACTS)
    agent._persona._notifications.resolve_channel = AsyncMock(return_value=None)
    context = await agent._persona.assemble(user_id=USER_ID, account_id=ACCOUNT_ID)
    assert {f["primary_domain"] for f in context.biographical_facts} == {Domain.FOOD}


@pytest.mark.parametrize("system, account, user, expected", [
    ({"max_video_duration_s": 20}, None, None, 20),
    ({"max_video_duration_s": 20}, 15, None, 15),
    ({"max_video_duration_s": 20}, 15, 25, 25),
    ({}, None, None, 10),
], ids=["system", "account over system", "user over account", "built-in"])
async def test_the_video_agent_takes_the_resolved_cap(system, account, user, expected):
    defaults = UserBotConfig(max_video_duration_s=account) if account else None
    config = UserBotConfig(max_video_duration_s=user)
    service = configuration(system=system, account=BillingAccount(account_id=ACCOUNT_ID, account_defaults=defaults),
                            user=config)
    context_builder = Mock()
    context_builder.resolve_video_generation_context = Mock(return_value=(FakeVideoPort(), "grok"))
    registry = ProviderRegistry()
    registry.register("grok", FakeVideoPort())
    factory = UserAgentFactory(**user_agent_factory_kwargs(
        config={"GEMINI_API_KEY": "k"}, deploy_topology=Mock(), coordinator=Mock(), user_repo=AsyncMock(),
        session_store=Mock(), embedding_service=Mock(), fact_search=Mock(), repository=AsyncMock(),
        config_service=Mock(spec=[]), biographical_context_service=Mock(), context_builder=context_builder,
        assembly_service=None, email_search_service=Mock(), file_conversion_service=Mock(),
        video_registry=registry, video_duration=AsyncMock(spec=VideoDurationPort)))
    ctx = _UserContext(user_profile=SimpleNamespace(config=config), prompt_builder=Mock(),
                       model_settings=await service.effective_for(USER_ID))
    agent = factory._build_video_generation(USER_ID, ctx)
    assert agent._max_duration_s == expected


# --------------------------------------------------------------------------------------------- the budget alert

class RecordingSink(AlertSinkPort):
    def __init__(self) -> None:
        self.posts: List[str] = []

    async def post(self, text: str) -> None:
        self.posts.append(text)


class Increments:
    """The account store's increment as the port promises it: the account's own threshold, else the inherited one."""

    def __init__(self, before: float, own: Optional[float] = None) -> None:
        self.before, self.own = before, own
        self.inherited: Any = None

    async def increment_account_usage(self, account_id: str, tokens: int, cost: float, *,
                                      inherited_daily_cost_limit: float) -> UsageIncrement:
        self.inherited = inherited_daily_cost_limit
        data = {} if self.own is None else {"daily_cost_limit": self.own}
        return UsageIncrement(daily_cost_before=self.before, daily_cost_after=self.before + cost,
                              daily_cost_limit=FirestoreAccountRepository._daily_cost_limit(data, inherited_daily_cost_limit))


async def test_the_alert_fires_on_the_system_threshold_for_an_account_without_its_own():
    sink, store = RecordingSink(), Increments(before=1.5)
    system = configuration(system={"daily_cost_limit": 2.0}).effective_for_system
    await FirestoreQuotaService(store, sink, system_config=system).record_usage(ACCOUNT_ID, "m", 10, 1.0)
    assert store.inherited == 2.0
    assert len(sink.posts) == 1 and "limit $2.00" in sink.posts[0]


async def test_an_accounts_own_threshold_wins_over_the_system_level():
    sink, store = RecordingSink(), Increments(before=1.5, own=9.0)
    system = configuration(system={"daily_cost_limit": 2.0}).effective_for_system
    await FirestoreQuotaService(store, sink, system_config=system).record_usage(ACCOUNT_ID, "m", 10, 1.0)
    assert store.inherited == 2.0 and sink.posts == []


async def test_without_a_system_level_or_when_it_fails_the_built_in_applies():
    store = Increments(before=0.0)
    await FirestoreQuotaService(store, RecordingSink()).record_usage(ACCOUNT_ID, "m", 10, 1.0)
    assert store.inherited == DEFAULT_DAILY_COST_LIMIT
    failing = AsyncMock(side_effect=RuntimeError("system document down"))
    await FirestoreQuotaService(store, RecordingSink(), system_config=failing).record_usage(ACCOUNT_ID, "m", 10, 1.0)
    assert store.inherited == DEFAULT_DAILY_COST_LIMIT


async def test_the_resolver_reads_the_threshold_on_the_account_entity():
    service = configuration(system={"daily_cost_limit": 2.0}, account=live_account(daily_cost_limit=8.0))
    assert (await service.effective_for_account(ACCOUNT_ID)).daily_cost_limit == 8.0
    assert (await service.effective_for(USER_ID)).daily_cost_limit == 8.0
    assert (await configuration(system={"daily_cost_limit": 2.0}, account=live_account()).effective_for_account(
        ACCOUNT_ID)).daily_cost_limit == 2.0


def test_the_indexers_quota_service_takes_the_system_level_it_is_given():
    system = AsyncMock()
    models = build_drive_models(parser=MagicMock(), users=MagicMock(), account_repo=MagicMock(), assembly_service=None,
                                keys={}, effective_config=AsyncMock(), system_config=system)
    assert models.quota._system_config is system


async def test_the_research_jobs_quota_service_reads_the_stored_system_level(monkeypatch):
    import job_main
    from src.domain.billing import BillingAccount as Account
    from tests.support.firestore_eval import EvalDb

    db = EvalDb()
    repo = FirestoreAccountRepository(db, "accounts")
    await repo.create_account(Account(account_id="a1", usage=AccountUsageStats()))
    from src.adapters.firestore_system_config_store import FirestoreSystemConfigStore
    from src.config.environment import EnvironmentConfig
    store = FirestoreSystemConfigStore(db, EnvironmentConfig().system_config_collection)
    assert await store.compare_and_set({"daily_cost_limit": (None, SystemEntry(4.0, DEFAULT_DAILY_COST_LIMIT))})
    effective = await job_main._system_config(repo)()
    assert effective.daily_cost_limit == 4.0
