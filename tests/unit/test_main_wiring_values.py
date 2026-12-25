"""`main()` hands the web layer the values production gives it (P9 T5b, round 2: the wiring mutants no earlier test killed).

The boot test's recorder reports an Optional parameter left `None`; a required argument passed `None` only bites at request
time. This file boots `main()` once per test in the T1 harness (the deploy's environment, fakes at the SDK boundaries) and
adds recorders around the things `main()` builds itself, then asserts:

- no argument of any `src.web` blueprint factory is `None`, and every argument `main.py` writes as an attribute chain of the
  graph (`app.session_service`, `app.container.repository`, ...) is that very object;
- the Firestore client got the deploy's project and named database (and, with the emulator host set, the emulator project and the same database);
- the one voice ticket store has the environment's collection and is the one object all three voice consumers hold;
- the voice call setup, the Cloudflare adapter and the MCP connector got the graph's objects and the deploy's keys;
- with no invoker identity configured, the two gates `main()` builds are closed, because the deploy runs on Cloud Run.
"""
import ast
import inspect
from types import SimpleNamespace
from typing import Any, Dict, List, NamedTuple, Optional

import pytest

import main
from tests.support import prod_env
from tests.unit.test_main_boots_offline import BLUEPRINT_FACTORY, ROOT, Boot, _boot

pytestmark = pytest.mark.slow

# A blueprint argument that is legitimately None in the deployed wiring needs a line here, with the reason. None today.
NONE_IN_PRODUCTION: Dict[str, str] = {}


class Captured(NamedTuple):
    boot: Boot
    env: Dict[str, str]
    app: Any
    db: Any
    firestore_clients: List[dict]
    stores: List[tuple]          # (args, kwargs, instance) of every FirestoreEphemeralStore main() built
    setups: List[tuple]          # VoiceCallSetupService
    sfu: List[tuple]             # CloudflareSfuAdapter
    mcp_builds: List[tuple]      # (kwargs, MCPComponents)
    gates: List[tuple]           # (label, on_cloud_run, gate)


def _recording(cls: type, sink: list) -> type:
    class Recording(cls):  # type: ignore[valid-type, misc]
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            sink.append((args, kwargs, self))
    Recording.__name__ = cls.__name__
    return Recording


async def _instrumented_boot(monkeypatch, caplog, *, without_invoker_identity: bool = False,
                             emulator_host: Optional[str] = None) -> Captured:
    from src.adapters.cloudflare_sfu_adapter import CloudflareSfuAdapter
    from src.services.voice_call_setup_service import VoiceCallSetupService

    seen: Dict[str, Any] = {"firestore_clients": [], "stores": [], "setups": [], "sfu": [], "mcp_builds": [],
                            "gates": []}
    offline_real = prod_env.install_offline_services

    def install(monkeypatch_) -> Any:
        services = offline_real(monkeypatch_)
        seen["db"], seen["env"] = services.db, services.env
        if emulator_host:
            monkeypatch_.setenv("FIRESTORE_EMULATOR_HOST", emulator_host)
        fake_client = __import__("google.cloud.firestore", fromlist=["AsyncClient"]).AsyncClient

        def client(*args: Any, **kwargs: Any) -> Any:
            seen["firestore_clients"].append({"args": args, **kwargs})
            return fake_client(*args, **kwargs)

        monkeypatch_.setattr("google.cloud.firestore.AsyncClient", client)
        return services

    graph_real = main.build_application_graph
    gate_real = main.build_oidc_gate
    mcp_real = main.build_mcp_components
    settings_real = main.load_settings

    def graph(config: dict, db: Any, packs: Any) -> Any:
        seen["app"] = graph_real(config, db, packs)
        return seen["app"]

    def gate(accepted: Any, *args: Any, **kwargs: Any) -> Any:
        built = gate_real(accepted, *args, **kwargs)
        seen["gates"].append((kwargs.get("label"), kwargs.get("on_cloud_run"), built))
        return built

    def mcp(**kwargs: Any) -> Any:
        built = mcp_real(**kwargs)
        seen["mcp_builds"].append((kwargs, built))
        return built

    def settings() -> dict:
        config = settings_real()
        if without_invoker_identity:
            for key in ("SERVICE_ACCOUNT_EMAIL", "VOICE_RELAY_SA_EMAIL"):
                config[key] = None
        return config

    monkeypatch.setattr(prod_env, "install_offline_services", install)
    monkeypatch.setattr(main, "build_application_graph", graph)
    monkeypatch.setattr(main, "build_oidc_gate", gate)
    monkeypatch.setattr(main, "build_mcp_components", mcp)
    monkeypatch.setattr(main, "load_settings", settings)
    monkeypatch.setattr(main, "FirestoreEphemeralStore", _recording(main.FirestoreEphemeralStore, seen["stores"]))
    monkeypatch.setattr("src.services.voice_call_setup_service.VoiceCallSetupService",
                        _recording(VoiceCallSetupService, seen["setups"]))
    monkeypatch.setattr("src.adapters.cloudflare_sfu_adapter.CloudflareSfuAdapter", _recording(CloudflareSfuAdapter, seen["sfu"]))

    boot = await _boot(monkeypatch, caplog)
    if boot.probe_error is not None:
        raise boot.probe_error
    return Captured(boot=boot, **seen)


@pytest.fixture
async def booted(monkeypatch, caplog) -> Captured:
    return await _instrumented_boot(monkeypatch, caplog)


@pytest.fixture
async def booted_on_the_emulator(monkeypatch, caplog) -> Captured:
    return await _instrumented_boot(monkeypatch, caplog, emulator_host="127.0.0.1:8085")


@pytest.fixture
async def booted_without_identity(monkeypatch, caplog) -> Captured:
    return await _instrumented_boot(monkeypatch, caplog, without_invoker_identity=True)


def _calls(captured: Captured, name: str) -> List[tuple]:
    return [call for call in captured.boot.calls if call[0] == name]


def _only_call(captured: Captured, name: str) -> dict:
    [(_, original, args, kwargs)] = _calls(captured, name)
    return dict(inspect.signature(original).bind(*args, **kwargs).arguments)


def _attribute_chain(node: ast.AST) -> Optional[List[str]]:
    names = []
    while isinstance(node, ast.Attribute):
        names.append(node.attr)
        node = node.value
    return list(reversed(names)) if isinstance(node, ast.Name) and node.id == "app" else None


def _graph_expressions() -> Dict[str, Dict[str, List[str]]]:
    """Per blueprint factory `main.py` calls: parameter (keyword, or `#<index>`) -> the `app.<chain>` written there."""
    found: Dict[str, Dict[str, List[str]]] = {}
    for node in ast.walk(ast.parse((ROOT / "main.py").read_text())):
        if not isinstance(node, ast.Call):
            continue
        name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
        if not BLUEPRINT_FACTORY.match(name):
            continue
        slots = {f"#{i}": arg for i, arg in enumerate(node.args)}
        slots.update({kw.arg: kw.value for kw in node.keywords if kw.arg})
        found[name] = {slot: chain for slot, value in slots.items() if (chain := _attribute_chain(value))}
    return found


def _resolve(app: Any, chain: List[str]) -> Any:
    value = app
    for attribute in chain:
        value = getattr(value, attribute)
    return value


# ----------------------------------------------------------------------------- every blueprint argument

async def test_no_web_blueprint_factory_is_called_with_a_none_argument(booted):
    problems = []
    for name, original, args, kwargs in booted.boot.calls:
        if not original.__module__.startswith("src.web"):
            continue
        bound = inspect.signature(original).bind(*args, **kwargs)
        bound.apply_defaults()
        for parameter, value in bound.arguments.items():
            if value is None and f"{name}.{parameter}" not in NONE_IN_PRODUCTION:
                problems.append(f"{name}.{parameter} is None in the deployed wiring")
    assert not problems, "\n".join(problems)


async def test_every_graph_object_main_hands_to_a_blueprint_is_that_object(booted):
    problems = []
    for name, slots in _graph_expressions().items():
        [(_, original, args, kwargs)] = _calls(booted, name)
        for slot, chain in slots.items():
            got = args[int(slot[1:])] if slot.startswith("#") else kwargs[slot]
            expected = _resolve(booted.app, chain)
            same = got == expected if inspect.ismethod(expected) else got is expected   # a bound method is a new object per access
            if not same:
                problems.append(f"{name}.{slot}: app.{'.'.join(chain)} is {expected!r}, the blueprint got {got!r}")
    assert not problems, "\n".join(problems)


# ----------------------------------------------------------------------------- the Firestore client and the voice store

async def test_the_firestore_client_gets_the_deploys_project_and_named_database(booted):
    assert booted.firestore_clients == [{"args": (), "project": booted.env["GOOGLE_CLOUD_PROJECT"],
                                         "database": booted.env["FIRESTORE_DATABASE"]}]


async def test_with_the_emulator_host_set_the_firestore_client_gets_the_emulator_project_and_the_named_database(booted_on_the_emulator):
    assert booted_on_the_emulator.firestore_clients == [
        {"args": (), "project": "emulator-project", "database": booted_on_the_emulator.env["FIRESTORE_DATABASE"]}]


async def test_one_voice_ticket_store_with_the_environments_collection_serves_all_three_voice_consumers(booted):
    [(args, kwargs, store)] = booted.stores
    env_config = booted.app.agent_factory.config["ENVIRONMENT_CONFIG"]   # the settings main() built the graph with
    assert args == (booted.db,)
    assert kwargs == {"collection": env_config.voice_tickets_collection}
    assert env_config.voice_tickets_collection

    control = _only_call(booted, "create_voice_control_plane_blueprint")
    webhook = _only_call(booted, "create_voice_webhook_blueprint")
    web_call = _only_call(booted, "create_voice_web_call_blueprint")
    [(setup_args, _, setup)] = booted.setups
    assert control["ephemeral_store"] is store
    assert webhook["ephemeral_store"] is store
    assert web_call["ephemeral_store"] is store
    assert setup_args[0] is store


# ----------------------------------------------------------------------------- the voice web call and the webhook strings

async def test_the_voice_web_call_gets_its_setup_its_sfu_adapter_and_the_relay_origin(booted):
    env, app = booted.env, booted.app
    web_call = _only_call(booted, "create_voice_web_call_blueprint")
    [(setup_args, _, setup)] = booted.setups
    [(sfu_args, _, sfu)] = booted.sfu

    assert web_call["call_setup"] is setup
    assert web_call["media_room"] is sfu
    assert setup_args == (booted.stores[0][2], app.alert_sink, app.agent_factory.get_lelik)
    assert all(setup_args)
    assert sfu_args == (env["CLOUDFLARE_SFU_APP_ID"], env["CLOUDFLARE_SFU_APP_SECRET"])
    assert web_call["relay_base_url"] == env["VOICE_RELAY_STREAM_URL"]


async def test_the_voice_webhook_gets_the_service_url_and_the_relay_stream_url(booted):
    webhook = _only_call(booted, "create_voice_webhook_blueprint")

    assert webhook["answer_url"] == f"{booted.env['CLOUD_RUN_SERVICE_URL']}/voice/answer"
    assert webhook["relay_stream_url"] == booted.env["VOICE_RELAY_STREAM_URL"]


# ----------------------------------------------------------------------------- the MCP connector

async def test_the_mcp_connector_gets_the_graphs_memory_search_and_stores(booted):
    app = booted.app

    [(build_kwargs, components)] = booted.mcp_builds
    # a bound method is a new object per access: the same method of the graph's own factory
    assert build_kwargs["memory_search"] == app.agent_factory.get_memory_search
    assert build_kwargs["memory_search"].__self__ is app.agent_factory
    assert build_kwargs["db_client"] is booted.db
    assert build_kwargs["auth_config"] is app.auth_config
    consent = _only_call(booted, "build_mcp_consent_blueprint")
    assert consent["mcp_service"] is components.authorization_service


# ----------------------------------------------------------------------------- the gates on Cloud Run

async def test_the_two_oidc_gates_main_builds_refuse_everyone_when_no_invoker_identity_is_configured(booted_without_identity):
    gates = {label: (on_cloud_run, gate) for label, on_cloud_run, gate in booted_without_identity.gates}

    assert sorted(gates) == ["Voice control plane", "Worker"]
    for label, (on_cloud_run, gate) in gates.items():
        assert on_cloud_run is True, label
        assert await gate(None) is False, label
        assert await gate(f"Bearer {prod_env.VALID_TOKEN}") is False, label


# --- main() forwards the graph's objects to the voice-resume, MCP and drive-connector builders (mutation survivors) ---
# A `None` for any of these is silent at boot.

@pytest.fixture
async def _wiring_a_builds(monkeypatch, caplog) -> Dict[str, Any]:
    resume: List[Dict[str, Any]] = []
    links: List[Any] = []
    drive: List[Dict[str, Any]] = []
    resume_real = main.build_voice_resume_service
    links_real = main.build_drive_link_service
    drive_real = main.build_drive_connector_tools_from_container

    def resume_rec(**kwargs: Any) -> Any:
        resume.append(kwargs)
        return resume_real(**kwargs)

    def links_rec(**kwargs: Any) -> Any:
        built = links_real(**kwargs)
        links.append(built)
        return built

    async def drive_rec(container: Any, **kwargs: Any) -> Any:
        drive.append({"container": container, **kwargs})
        return await drive_real(container, **kwargs)

    monkeypatch.setattr(main, "build_voice_resume_service", resume_rec)
    monkeypatch.setattr(main, "build_drive_link_service", links_rec)
    monkeypatch.setattr(main, "build_drive_connector_tools_from_container", drive_rec)
    booted: Captured = await _instrumented_boot(monkeypatch, caplog)
    return {"booted": booted, "resume": resume, "links": links, "drive": drive}


async def test_the_voice_resume_service_gets_the_one_voice_ticket_store(_wiring_a_builds):
    [(_, _, store)] = _wiring_a_builds["booted"].stores
    [kwargs] = _wiring_a_builds["resume"]

    assert store is not None
    assert kwargs["store"] is store


async def test_the_mcp_components_get_the_graphs_user_and_whitelist_repositories(_wiring_a_builds):
    booted = _wiring_a_builds["booted"]
    [(build_kwargs, _components)] = booted.mcp_builds

    assert booted.app.user_repo is not None
    assert booted.app.whitelist_repo is not None
    assert build_kwargs["user_repo"] is booted.app.user_repo
    assert build_kwargs["whitelist_repo"] is booted.app.whitelist_repo


async def test_the_drive_connector_tools_get_the_graphs_alert_sink(_wiring_a_builds):
    booted = _wiring_a_builds["booted"]
    [kwargs] = _wiring_a_builds["drive"]

    assert booted.app.alert_sink is not None
    assert kwargs["alert_sink"] is booted.app.alert_sink


async def test_the_drive_connector_tools_get_the_built_drive_link_service(_wiring_a_builds):
    [drive_links] = _wiring_a_builds["links"]
    [kwargs] = _wiring_a_builds["drive"]

    assert drive_links is not None
    assert kwargs["links"] is drive_links



# --- main() hands the drive connector and the shared ASGI app the real objects (mutation survivors, MCP block) ---

@pytest.fixture
async def _wiring_b_drive_builds(monkeypatch, caplog) -> tuple:
    tool_calls: List[Dict[str, Any]] = []
    tools_built: List[Any] = []
    mcp_calls: List[tuple] = []
    mcp_built: List[Any] = []
    asgi_calls: List[Dict[str, Any]] = []
    voice_built: List[Any] = []
    tools_real = main.build_drive_connector_tools_from_container
    mcp_real = main.build_drive_mcp_or_none
    asgi_real = main.build_shared_asgi
    voice_real = main.build_voice_mcp_tokens

    async def tools(container: Any, **kwargs: Any) -> Any:
        tool_calls.append(kwargs)
        built = await tools_real(container, **kwargs)
        tools_built.append(built)
        return built

    def drive_mcp(*args: Any, **kwargs: Any) -> Any:
        mcp_calls.append((args, kwargs))
        built = mcp_real(*args, **kwargs)
        mcp_built.append(built)
        return built

    def asgi(*args: Any, **kwargs: Any) -> Any:
        asgi_calls.append(kwargs)
        return asgi_real(*args, **kwargs)

    def voice(**kwargs: Any) -> Any:
        built = voice_real(**kwargs)
        voice_built.append(built)
        return built

    monkeypatch.setattr(main, "build_drive_connector_tools_from_container", tools)
    monkeypatch.setattr(main, "build_drive_mcp_or_none", drive_mcp)
    monkeypatch.setattr(main, "build_shared_asgi", asgi)
    monkeypatch.setattr(main, "build_voice_mcp_tokens", voice)
    booted: Captured = await _instrumented_boot(monkeypatch, caplog)
    return booted, tool_calls, tools_built, mcp_calls, mcp_built, asgi_calls, voice_built


async def test_the_drive_tools_get_the_graphs_quota_service(_wiring_b_drive_builds):
    booted, tool_calls, *_ = _wiring_b_drive_builds
    [kwargs] = tool_calls

    assert booted.app.quota_service is not None
    assert kwargs["quota"] is booted.app.quota_service


async def test_the_drive_app_gets_the_authorization_service_tools_and_voice_tokens(_wiring_b_drive_builds):
    booted, _, tools_built, mcp_calls, _, _, voice_built = _wiring_b_drive_builds
    [(args, kwargs)] = mcp_calls
    [(mcp_kwargs, components)] = booted.mcp_builds

    assert components.authorization_service is not None
    assert args[0] is components.authorization_service
    assert tools_built[0] is not None
    assert kwargs["tools"] is tools_built[0]
    assert voice_built[0] is not None
    assert kwargs["voice_tokens"] is voice_built[0]


async def test_the_shared_asgi_app_gets_the_drive_app(_wiring_b_drive_builds):
    _, _, _, _, mcp_built, asgi_calls, _ = _wiring_b_drive_builds
    [kwargs] = asgi_calls

    assert mcp_built[0] is not None
    assert kwargs["drive_mcp"] is mcp_built[0]


# --- main() hands the companion call's summary consumer the graph's real objects (mutation survivors) ---

@pytest.fixture
async def _summary_consumer_build(monkeypatch, caplog) -> tuple:
    import src.composition.voice_call_summary as voice_call_summary

    builds: List[Dict[str, Any]] = []
    real = voice_call_summary.build_voice_summary_consumer

    def recording(**kwargs: Any) -> Any:
        builds.append(kwargs)
        return real(**kwargs)

    monkeypatch.setattr(voice_call_summary, "build_voice_summary_consumer", recording)
    booted: Captured = await _instrumented_boot(monkeypatch, caplog)
    return booted, builds


@pytest.mark.parametrize("kwarg, graph_attr", [
    ("extractor", "companion_extractor_runner"),
    ("user_repo", "user_repo"),
    ("digest_key", "digest_key"),
    ("notification_service", "notification_service"),
])
async def test_the_voice_summary_consumer_gets_that_graph_object(_summary_consumer_build, kwarg, graph_attr):
    booted, builds = _summary_consumer_build
    [kwargs] = builds
    expected = getattr(booted.app, graph_attr)

    assert expected is not None
    assert kwargs[kwarg] is expected


async def test_the_voice_summary_consumer_gets_the_one_voice_ticket_store(_summary_consumer_build):
    booted, builds = _summary_consumer_build
    [kwargs] = builds
    [(_, _, store)] = booted.stores

    assert store is not None
    assert kwargs["ephemeral_store"] is store

# --- main() hands the voice summary consumer, the tutor handoff and the call setup the graph's objects (mutation survivors) ---

@pytest.fixture
async def _wiring_g2_voice_builds(monkeypatch, caplog) -> tuple:
    summary_kwargs: List[Dict[str, Any]] = []
    handoffs: List[tuple] = []
    summary_real = __import__("src.composition.voice_call_summary", fromlist=["x"]).build_voice_summary_consumer
    handoff_real = __import__("src.composition.tutor_call_setup", fromlist=["x"]).build_tutor_call_handoff

    def summary(**kwargs: Any) -> Any:
        summary_kwargs.append(kwargs)
        return summary_real(**kwargs)

    def handoff(**kwargs: Any) -> Any:
        built = handoff_real(**kwargs)
        handoffs.append((kwargs, built))
        return built

    monkeypatch.setattr("src.composition.voice_call_summary.build_voice_summary_consumer", summary)
    monkeypatch.setattr("src.composition.tutor_call_setup.build_tutor_call_handoff", handoff)
    booted: Captured = await _instrumented_boot(monkeypatch, caplog)
    return booted, summary_kwargs, handoffs


async def test_the_voice_summary_consumer_gets_the_memory_inbox_service(_wiring_g2_voice_builds):
    booted, summary_kwargs, _ = _wiring_g2_voice_builds
    [kwargs] = summary_kwargs

    assert booted.app.memory_inbox is not None
    assert kwargs["memory_inbox"] is booted.app.memory_inbox.service


async def test_the_tutor_handoff_gets_the_ticket_store_digest_key_and_call_text_files(_wiring_g2_voice_builds):
    booted, _, handoffs = _wiring_g2_voice_builds
    [(kwargs, built)] = handoffs

    assert booted.app.digest_key and booted.app.call_text_files is not None
    assert kwargs["store"] is not None
    assert any(instance is built._store for _, _, instance in booted.stores)
    assert built._digest_key is booted.app.digest_key
    # reviewer edit, lesson calls in the owner inbox: the handoff holds the inbox service, and the call text files are
    # reached through it, by the lesson call type its single send hands on
    assert built._inbox is booted.app.owner_inbox.service
    assert built._inbox._types["lesson_call"]._files is booted.app.call_text_files


async def test_the_tutor_handoff_keeps_lesson_calls_in_the_graphs_owner_inbox(_wiring_g2_voice_builds):
    # decisions/lesson_calls_in_owner_inbox.md: a bound tutor call is an owner inbox item; the handoff receives it and
    # sends it through that inbox's service, never a service of its own.
    booted, _, handoffs = _wiring_g2_voice_builds
    [(kwargs, built)] = handoffs

    assert booted.app.owner_inbox is not None
    assert kwargs["inbox"] is booted.app.owner_inbox.service and built._inbox is booted.app.owner_inbox.service
    assert built._digest_key is booted.app.digest_key
    assert any(instance is built._store for _, _, instance in booted.stores)


async def test_the_lesson_call_type_sends_through_the_graphs_call_text_files(booted):
    assert booted.app.owner_inbox is not None and booted.app.call_text_files is not None
    assert booted.app.owner_inbox.types["lesson_call"]._files is booted.app.call_text_files


async def test_the_voice_call_setup_gets_the_tutor_call_service(booted):
    [(_, kwargs, setup)] = booted.setups

    assert booted.app.tutor_calls is not None
    assert setup._feed is booted.app.call_feed       # hook 6: Learning's feed over the graph's tutor call service (P8)


async def test_the_voice_call_setups_feed_is_learnings_over_the_graphs_tutor_call_service(booted, monkeypatch):
    # Hook 6 (P8): the call setup's feed asks the graph's one TutorCallService for a tutor call's context, and only for a
    # tutor call. The no-op default (`no_feed`, also what `learning_feed(None)` gives) asks nothing, so it fails here.
    [(_, _, setup)] = booted.setups
    tutor_calls = booted.app.tutor_calls
    assert tutor_calls is not None
    asked = []

    async def call_context(project):
        asked.append(project.user_id)
        return None
    monkeypatch.setattr(tutor_calls, "call_context", call_context)
    bound = SimpleNamespace(user_id="u-feed", slug="vokabeln", template="learning")   # the host's read (P8)

    assert await setup._feed(bound, "lelik") is None and asked == []
    assert await setup._feed(bound, "tutor") is None and asked == ["u-feed"]
