"""One prefix per project generation, for every Smart run kind (PROJECT_CHANNELS_RFC §5.3;
decisions/project_prefix_frozen_per_generation.md).

The world (`project_prefix_world.py`) is real below the model; every run kind goes the way its producer starts it. What
must hold, compared at the SDK boundary of Claude and of OpenAI (the real adapters over a mock transport):
- every run of one generation sends the same tools, system prompt (static text and session key), model, thinking and
  tool choice, and the history up to the previous own words (`TestEveryRunKind`);
- the next owner turn re-sends exactly what a run sent, up to that run's own words;
- two processes (their own block caches and agents, `secrets` and `uuid` drawing differently) send equal bytes, with
  the stored prefix shared or not (`TestTwoProcesses`); nothing in the prefix module draws a random value;
- a fact, a directive, a skill or a location that changes mid-generation leaves the prefix as it was; the next
  generation picks it up (`TestDrift`);
- the clock (midnight in the user's zone and in UTC, a DST change) never reaches the prefix (`TestClock`).
"""
import ast
import inspect
import secrets
import uuid
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List

import pytest

import src.agents.core.smart_response_agent as smart_module
import src.services.project_session_service as session_module
import tests.unit.agents.core.project_prefix_world as world_module
from src.domain.agent import AgentStatus
from src.domain.llm import LLMRequest
from src.domain.project import HISTORY_SESSION_ID_KEY, HISTORY_WINDOW_FULL, HISTORY_WINDOW_KEY, project_session_id
from src.domain.project_turn_keys import PROJECT_EXECUTION_KEY, REQUEST_FRAME_METADATA_KEY
from src.domain.turn_event import TurnEvent
from src.domain.turn_identity import TURN_ID_CONTEXT_KEY
from src.domain.user import PerformanceTier
from src.services import project_prefix_service
from src.services.project_prefix_service import PREFIX_VERSION, ProjectPrefixService
from tests.support.clock_instants import NEW_YORK, UTC_MIDNIGHT, UTC_MIDNIGHT_LOCAL, pin_datetime, transition
from tests.support.firestore_eval import EvalDb
from tests.support.scripted_llm import ScriptedLLM, tool_results, tools
from tests.support.tool_e2e import smart_message
from tests.unit.adapters.test_cache_keepalive_wire import _claude, _openai
from tests.unit.agents.test_project_keepalive_agent import PROVIDERS as MODELS, Resolver
from tests.unit.agents.core.project_prefix_world import (
    ACCOUNT, ANSWER, CHANNEL, OWN, ROOM, SLUG, USER, PrefixWorld, Process,
)
from tests.unit.test_project_run_kinds import smart_run_kinds

PROVIDERS = ["claude", "openai"]
# What the provider caches on besides the messages, on each wire.
WIRE_FIELDS = {"claude": ("model", "system", "tools", "thinking", "output_config", "tool_choice"),
               "openai": ("model", "instructions", "tools", "reasoning", "text", "tool_choice", "prompt_cache_key")}


def _texts(message) -> List[str]:
    return [p.text for p in message.parts]


def _own(message) -> List[str]:
    return [p.text for p in message.parts if not p.turn_local]


async def _wire(provider: str, request: LLMRequest) -> Dict[str, Any]:
    if provider == "claude":
        [body], _ = await _claude(request, [])
        return body
    return await _openai(request)


async def _assert_same_prefix(provider: str, *requests: LLMRequest) -> None:
    """The fields the cache keys on are equal on the provider's wire, and on the model request."""
    wires = [await _wire(provider, r) for r in requests]
    for field in WIRE_FIELDS[provider]:
        assert all(w.get(field) == wires[0].get(field) for w in wires), field
    first = requests[0]
    for r in requests[1:]:
        assert (r.system_instruction, r.tools, r.response_schema, r.model_name, r.thinking, r.turn_key) == (
            first.system_instruction, first.tools, first.response_schema, first.model_name, first.thinking,
            first.turn_key)


def _assert_resends(before: LLMRequest, after: LLMRequest) -> None:
    """`after` re-sends `before` up to and including `before`'s own words, byte for byte."""
    cut = len(before.messages) - 1
    assert [(m.role, _texts(m), m.created_at) for m in after.messages[:cut]] == [
        (m.role, _texts(m), m.created_at) for m in before.messages[:cut]]
    assert after.messages[cut].role == "user" and _texts(after.messages[cut]) == _own(before.messages[cut])
    assert not any(p.turn_local for m in after.messages[:cut + 1] for p in m.parts)


class TestEveryRunKind:
    """Owner turn, then the run kind, then the next owner turn, for each Smart run kind of the registry."""

    @pytest.mark.parametrize("provider", PROVIDERS)
    @pytest.mark.parametrize("kind", smart_run_kinds())
    async def test_a_run_sends_the_generations_prefix_and_the_next_turn_resends_it(self, provider, kind):
        world = await PrefixWorld(provider).create()
        first = await world.owner_turn(OWN[0])
        run = await world.run(kind)
        nxt = await world.owner_turn(OWN[2])

        await _assert_same_prefix(provider, first, run, nxt)
        _assert_resends(first, run)
        _assert_resends(run, nxt)
        assert world.requests[-1] is nxt and len(world.requests) == 3

    def test_every_smart_run_kind_of_the_registry_has_a_builder(self):
        assert set(smart_run_kinds()) == {"owner_turn", "late_answer", *world_module._NOTIFY}

    async def test_a_runs_extra_inputs_come_after_the_own_words_and_are_never_stored(self):
        """The draft event's report, the daily review's emails and an alert's live form ride the run's message as
        turn-local parts; the stored background turn keeps the message as sent (`sent_text`) and the bare alert."""
        world = await PrefixWorld().create()
        await world.owner_turn(OWN[0])
        for kind in ("draft_event", "daily_email_review", "external_task_delivery"):
            await world.run(kind)
        draft, email, task = world.requests[-3:]
        for request, marker in ((draft, "rules.md: the roof comes first"), (email, "Garden plan 2026/27"),
                                (task, "tell Alex the felt price")):
            last = request.messages[-1]
            assert marker not in "".join(_own(last)) and marker not in (request.system_instruction or "")
            assert any(marker in p.text for p in last.parts if p.turn_local)
        session = await world.sessions.load_session(USER, SLUG)
        task_turn = session.turns[-1]
        assert task_turn.text == world_module.TASK_HISTORY
        assert task_turn.sent_text == "[System: " + world_module.TASK_HISTORY + world_module._FRAMING + "]"
        assert all("Garden plan" not in t.sent_text + t.text for t in session.turns)


class TestTwoProcesses:
    """Two graphs with the same digest key: their own prompt services (block caches) and agents, `secrets` and `uuid`
    drawing differently in each."""

    @staticmethod
    def _seed(monkeypatch, tag: str) -> None:
        counter = iter(range(10_000))
        monkeypatch.setattr(secrets, "token_hex", lambda n=16: f"{tag}{next(counter):0{2 * n - 1}x}"[:2 * n])
        monkeypatch.setattr(uuid, "uuid4", lambda: uuid.UUID(int=hash((tag, next(counter))) & ((1 << 128) - 1)))

    @pytest.mark.parametrize("provider", PROVIDERS)
    async def test_two_processes_on_one_store_send_equal_bytes(self, monkeypatch, provider):
        world = await PrefixWorld(provider).create()
        other = Process(world)
        self._seed(monkeypatch, "a")
        first = await world.owner_turn(OWN[0])
        self._seed(monkeypatch, "b")
        second = await world.run("project_reminder", process=other)
        third = await world.owner_turn(OWN[2], process=other)

        await _assert_same_prefix(provider, first, second, third)
        _assert_resends(first, second)
        _assert_resends(second, third)

    async def test_two_processes_with_their_own_stores_build_equal_prefixes(self, monkeypatch):
        """Nothing shared but the digest key and the project (its record, read by both: the same creation instant):
        each builds its prefix itself, and the bytes are equal."""
        pin_datetime(monkeypatch, session_module, UTC_MIDNIGHT)       # the one project's creation instant
        requests = []
        for tag in ("a", "b"):
            self._seed(monkeypatch, tag)
            world = await PrefixWorld(db=EvalDb()).create()
            requests.append(await world.owner_turn(OWN[0]))
        await _assert_same_prefix("claude", *requests)

    def test_the_prefix_module_draws_nothing_random(self):
        tree = ast.parse(Path(inspect.getfile(project_prefix_service)).read_text(encoding="utf-8"))
        names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
        names |= {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
        imported = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))
                    for a in n.names} | {n.module.split(".")[0] for n in ast.walk(tree)
                                         if isinstance(n, ast.ImportFrom) and n.module}
        assert not ({"secrets", "random", "uuid"} & imported) and not ({"uuid4", "token_hex", "randint"} & names)


class TestDrift:
    """The account changes between two runs of one generation (owner decision 2026-12-04)."""

    @pytest.mark.parametrize("change", ["fact", "directive", "skill", "location"])
    async def test_a_change_mid_generation_leaves_the_prefix_and_the_next_generation_takes_it(self, change):
        world = await PrefixWorld().create()
        first = await world.owner_turn(OWN[0])
        marker = {"fact": "Alex ordered the roofing felt", "directive": "Always name the cost",
                  "skill": "roof-felt", "location": "Shelbyville"}[change]
        account = world.account
        if change == "fact":
            account.facts.append(marker)
        elif change == "directive":
            account.directives.append(marker)
        elif change == "skill":
            account.skills.append((marker, "When roofing felt is ordered"))
        else:
            account.location = marker
        same = [await world.run("project_reminder"), await world.owner_turn(OWN[1])]
        await _assert_same_prefix("claude", first, *same)
        assert all(marker not in (r.system_instruction or "") for r in same)

        await world.cut()                                                   # the fold starts the next generation
        nxt = await world.owner_turn(OWN[2])
        assert marker in nxt.system_instruction and nxt.system_instruction != first.system_instruction

    async def test_a_failed_skills_read_keeps_the_declared_use_skill_and_answers_the_name_as_unknown(self, monkeypatch):
        """The prefix was stored while the account had `shed-check`, so it declares `use_skill`. A deleted skill would
        change the tools and rebuild the prefix; a failed skills read instead sends the stored one (degraded). The
        declared tools stay as they were and the model's call of the name is answered as unknown, not dropped."""
        world = await PrefixWorld().create()
        first = await world.owner_turn(OWN[0])
        assert "use_skill" in [t["name"] for t in first.tools]

        async def down(self, user_id):
            raise RuntimeError("skills store down")
        monkeypatch.setattr(world_module._Skills, "list_skills", down)

        llm = ScriptedLLM([tools(("use_skill", {"name": "shed-check"})),
                           tools(("deliver_response", {"response": ANSWER}))])
        message = smart_message(
            OWN[1], user_id=USER, account_id=ACCOUNT, session_id=CHANNEL, origin_platform="slack",
            origin_channel_id=ROOM, metadata={"channel_type": "channel"},
            **{HISTORY_SESSION_ID_KEY: project_session_id(USER, SLUG), HISTORY_WINDOW_KEY: HISTORY_WINDOW_FULL,
               PROJECT_EXECUTION_KEY: world.setting.model_dump(mode="json"), TURN_ID_CONTEXT_KEY: f"{ROOM}:99"})
        response = await world.process.smart(llm).execute(message)

        assert response.status == AgentStatus.SUCCESS
        assert llm.requests[0].tools == first.tools
        [(name, result)] = tool_results(llm)
        assert name == "use_skill" and "No skill named 'shed-check'" in str(result)
        assert llm.unanswered == 0 and llm.pending() == 0

    async def test_a_token_upload_rebuilds_the_prefix_and_a_fact_alone_does_not(self):
        """The prompt tokens' text is in the key (an upload reaches an open project at its next request); the account's
        facts are not (they stay frozen). The rebuilt prefix takes the account as it is then."""
        world = await PrefixWorld().create()
        first = await world.owner_turn(OWN[0])
        world.account.facts.append("Alex ordered the roofing felt")
        await _assert_same_prefix("claude", first, await world.owner_turn(OWN[1]))
        world.account.tokens = "SYSTEM v2"
        rebuilt = await world.owner_turn(OWN[2])
        assert rebuilt.system_instruction.startswith("SYSTEM v2\n") and "Alex ordered the roofing felt" in rebuilt.system_instruction
        stored = await world.store.get_prefix_frame(USER, SLUG)
        assert stored is not None and stored.system_prompt == rebuilt.system_instruction
        await _assert_same_prefix("claude", rebuilt, await world.run("project_reminder"))

    async def test_a_failed_account_read_sends_the_stored_prefix_and_stores_nothing(self, monkeypatch):
        """A request whose facts could not be read would build a prefix without them: it sends the stored one instead
        (same generation, stamp, model and version), and the stored one stays."""
        world = await PrefixWorld().create()
        first = await world.owner_turn(OWN[0])
        stored = await world.store.get_prefix_frame(USER, SLUG)

        async def down(owner_id):
            raise RuntimeError("cache unreadable")
        monkeypatch.setattr(world_module._Facts, "get_biographical_context_cached",
                            lambda self, owner_id, limit=100: down(owner_id))
        world.account.tokens = "SYSTEM v2"                              # even a token change waits for a full read
        degraded = await world.owner_turn(OWN[1])
        await _assert_same_prefix("claude", first, degraded)
        assert await world.store.get_prefix_frame(USER, SLUG) == stored

    async def test_a_store_that_fails_costs_the_cache_never_the_turn(self, monkeypatch, caplog):
        world = await PrefixWorld().create()

        async def down(*args, **kwargs):
            raise RuntimeError("store down")
        monkeypatch.setattr(world.store, "claim_prefix_frame", down)
        request = await world.owner_turn(OWN[0])
        assert request.system_instruction and "prefix of garden-shed not stored" in caplog.text
        assert await world.store.get_prefix_frame(USER, SLUG) is None


# The user's midnight in New York on the UTC-midnight day of the P16 table (EDT: UTC midnight is 20:00 there).
_NY_MIDNIGHT = UTC_MIDNIGHT.utc + (UTC_MIDNIGHT_LOCAL[NEW_YORK].replace(hour=0) + timedelta(days=1)
                                   - UTC_MIDNIGHT_LOCAL[NEW_YORK])
_MINUTE = timedelta(minutes=1)


class TestClock:
    """The same generation across 23:59 → 00:01 in the user's zone and in UTC, and across a DST change: the prefix
    bytes are equal, from the stored prefix and from a process that builds its own. The clock is pinned where a
    request reads it: the prompt assembly's date (a turn part), Smart's frame stamp, the store's turn instants."""

    @pytest.mark.parametrize("before, after", [
        (UTC_MIDNIGHT.utc - _MINUTE, UTC_MIDNIGHT.utc + _MINUTE),
        (_NY_MIDNIGHT - _MINUTE, _NY_MIDNIGHT + _MINUTE),
        (transition(NEW_YORK, "spring", "T-1m").utc, transition(NEW_YORK, "spring", "T+1m").utc),
        (transition(NEW_YORK, "fall", "T-1m").utc, transition(NEW_YORK, "fall", "T+30m").utc),
    ], ids=["utc-midnight", "user-midnight", "dst-spring", "dst-fall"])
    async def test_the_prefix_is_the_same_on_both_sides(self, monkeypatch, before, after):
        world = await PrefixWorld(zone=NEW_YORK).create()
        built = []
        for instant in (before, after):
            for module in (world_module, smart_module, session_module):
                pin_datetime(monkeypatch, module, instant)
            built.append(await world.owner_turn(OWN[0]))
            # A process that builds its own prefix (it sees none stored), at the same instant.
            built.append(await world.owner_turn(OWN[0], process=Process(world, sees_stored_prefix=False)))
        await _assert_same_prefix("claude", *built)
        # The date did move: it is a turn part, after the own words.
        dates = {p.text for r in built for p in r.messages[-1].parts if "current_datetime" in (p.text or "")}
        assert len(dates) == 2


async def test_the_prefix_version_is_stamped_on_what_is_stored():
    world = await PrefixWorld().create()
    await world.owner_turn(OWN[0])
    stored = await world.store.get_prefix_frame(USER, SLUG)
    assert stored is not None and stored.prefix_version == PREFIX_VERSION and stored.block_stamp
    assert isinstance(world.process.prompts._prefixes, ProjectPrefixService)


class _RunsOnEither(Process):
    """A process whose Smart resolves a setting of another provider than the project's to that provider's model, over
    the same script; it keeps the metadata of each response."""

    def __init__(self, world) -> None:
        super().__init__(world)
        self.llm: Any = None

    def smart(self, llm):
        agent = super().smart(llm)
        resolvers = {name: Resolver(llm, name, *MODELS[name]) for name in PROVIDERS}

        def resolve_for_task(agent_type, config, settings, **options):
            return resolvers[settings.provider_override].context_builder.resolve_for_task(
                agent_type, config, settings, **options)

        agent.resolver.context_builder = SimpleNamespace(
            resolve_for_task=resolve_for_task, type_model=agent.resolver.context_builder.type_model)
        return agent


async def _review(world, process, setting):
    """A course's call review as `notify` starts it, on `setting`: the request it sent and the response's metadata."""
    metadata: Dict[str, Any] = {}

    async def route_message(message):
        response = await world.route_message(message, process)
        metadata.update(response.metadata)
        return response

    world.notifier._coordinator = SimpleNamespace(route_message=route_message)
    try:
        call = dict(world_module._NOTIFY["tutor_call"])
        call["turn_event"] = TurnEvent(call["turn_event"].header, call["turn_event"].lines, outside=True)
        result = await world.notifier.notify(USER, ACCOUNT, agent_id_override=f"smart_response_agent_{USER}",
                                             run_execution=setting, **call)
    finally:
        world.notifier._coordinator = world
    assert result.delivered is True, result
    return world.requests[-1], metadata


class TestARunOnASettingOfItsOwn:
    """decisions/course_call_review_on_openai.md: one run in the project's channel goes on another setting."""

    async def test_it_leaves_the_generations_prefix_and_the_next_turn_sends_it_again(self):
        world = await PrefixWorld("claude").create()
        process = _RunsOnEither(world)
        first = await world.owner_turn(OWN[0], process=process)
        stored = await world.store.get_prefix_frame(USER, SLUG)
        world.account.facts.append("Alex ordered the roofing felt")
        setting = world.setting.model_copy(update={"provider": "openai", "tier": PerformanceTier.PERFORMANCE})

        review, metadata = await _review(world, process, setting)

        assert review.model_name == MODELS["openai"][0] and review.model_name != first.model_name
        assert "Alex ordered the roofing felt" in review.system_instruction      # its own assembly, not the stored one
        assert REQUEST_FRAME_METADATA_KEY not in metadata
        assert await world.store.get_prefix_frame(USER, SLUG) == stored

        third = await world.owner_turn(OWN[2], process=process)

        await _assert_same_prefix("claude", first, third)
        _assert_resends(first, third)
        history = [text for message in third.messages[:-1] for text in _texts(message)]
        assert any("call-2026-11-02-090000.md" in text for text in history)       # the review's turn is kept

    async def test_a_setting_equal_to_the_projects_sends_the_stored_prefix(self):
        world = await PrefixWorld("claude").create()
        process = _RunsOnEither(world)
        first = await world.owner_turn(OWN[0], process=process)
        world.account.facts.append("Alex ordered the roofing felt")

        review, metadata = await _review(world, process, world.setting)

        await _assert_same_prefix("claude", first, review)
        assert REQUEST_FRAME_METADATA_KEY in metadata
