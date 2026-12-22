"""Smart's workspace tool: the declaration (AGENT_WORKSPACE_RFC §7.1–7.2) and the per-execution handler (§7.6):
lock first, shielded mutations that record and log themselves, one session per execution (§10 rows 2, 3, 11)."""
import asyncio
import json
import logging
from pathlib import Path

import pytest

from src.domain.llm import ToolCall
from src.domain.workspace import COMMANDS, WorkspaceReferences
from src.infrastructure.workspace_tools import (
    WorkspaceSession,
    build_workspace_tool_declaration,
    make_workspace_handler,
)
from src.services.workspace_service import WorkspaceService
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

USER = "u1"
P = "cases/a.md"
Q = "cases/b.md"
F = "reminder:1729401234567@2026-10-20T06:00:00+00:00"


def _call(**args):
    return ToolCall(name="workspace", args=args)


def _handler(store, session=None, origin="chat", fire=None):
    return make_workspace_handler(WorkspaceService(store), USER, origin, fire, WorkspaceReferences(), session=session)


async def _until(condition):
    for _ in range(500):
        if condition():
            return
        await asyncio.sleep(0)
    raise AssertionError("condition never became true")


class TestDeclaration:
    def test_shape(self):
        d = build_workspace_tool_declaration()
        assert d["name"] == "workspace"
        params = d["parameters"]
        assert params["required"] == ["command"]
        assert params["properties"]["command"]["enum"] == list(COMMANDS)
        assert set(params["properties"]) == {
            "command", "path", "offset", "limit", "depth", "pattern", "context", "ignore_case", "files_only", "regex",
            "generation", "content", "old_str", "new_str", "insert_line", "insert_text", "new_path", "source",
        }
        assert params["properties"]["depth"]["type"] == params["properties"]["context"]["type"] == "integer"
        for flag in ("ignore_case", "files_only", "regex"):
            assert params["properties"][flag]["type"] == "boolean"
        assert params["properties"]["pattern"]["type"] == "string"
        assert all(p.get("description") for p in params["properties"].values())
        assert params["properties"]["offset"]["type"] == params["properties"]["limit"]["type"] == "integer"
        assert params["properties"]["generation"]["type"] == "string"

    def test_no_null_unions_or_advertised_constraints(self):
        decl = build_workspace_tool_declaration()
        raw = json.dumps(decl)
        for banned in ("anyOf", "null", "maxItems", "maxLength", "minimum", "additionalProperties"):
            assert banned not in raw
        # `pattern` is a parameter name now (grep); the banned thing is the JSON-Schema keyword, which sits inside a
        # property's schema, never as a property name. Check every property schema (and the parameters object) for it.
        for name, schema in decl["parameters"]["properties"].items():
            assert "pattern" not in schema, f"{name} advertises a JSON-Schema pattern constraint"
        assert "pattern" not in decl["parameters"]

    def test_description_is_the_rfc_text(self):
        """Byte-identical to AGENT_WORKSPACE_RFC §7.1: the first blockquote after "**Description", lines joined with
        single spaces. Read from the RFC so the two cannot drift apart."""
        rfc = (Path(__file__).resolve().parents[3] / "docs/10_rfcs/AGENT_WORKSPACE_RFC.md").read_text(encoding="utf-8")
        lines = rfc[rfc.index("**Description (draft, exact text):**"):].splitlines()[1:]
        quote = []
        for line in lines:
            if line.startswith("> "):
                quote.append(line[2:])
            elif quote:
                break
        assert len(quote) > 5
        assert build_workspace_tool_declaration()["description"] == " ".join(quote)


class TestSession:
    async def test_view_then_create_overwrites_in_one_execution(self):
        store = InMemoryWorkspaceStore()
        store.seed(USER, P, "old")
        handle = _handler(store)
        await handle(_call(command="view", path=P))
        r = await handle(_call(command="create", path=P, content="new"))
        assert not r.failed and store.live_text(USER, P) == "new"

    async def test_create_over_an_existing_file_without_a_view_is_refused(self):
        store = InMemoryWorkspaceStore()
        store.seed(USER, P, "old")
        r = await _handler(store)(_call(command="create", path=P, content="new"))
        assert r.failed and "exists. View it first" in r.result_str

    async def test_a_fresh_handler_has_a_fresh_session(self):
        """Provider rotation builds a new handler: the failed attempt's views do not count (§10 row 11)."""
        store = InMemoryWorkspaceStore()
        store.seed(USER, P, "old")
        await _handler(store)(_call(command="view", path=P))
        r = await _handler(store)(_call(command="create", path=P, content="new"))
        assert r.failed and store.live_text(USER, P) == "old"

    async def test_origin_and_fire_are_stamped(self):
        store = InMemoryWorkspaceStore()
        await _handler(store, origin="background:execute_reminder", fire=F)(
            _call(command="create", path=P, content="x"))
        [e] = store.versions_of(USER, P)
        assert (e.origin, e.fire) == ("background:execute_reminder", F)

    async def test_no_history_context(self):
        store = InMemoryWorkspaceStore()
        store.seed(USER, P, "x")
        r = await _handler(store)(_call(command="view", path=P))
        assert r.history_context is None and r.delivery_items == [] and r.name == "workspace"


class TestBatchOrder:
    async def test_batch_applies_in_emission_order(self):
        store = InMemoryWorkspaceStore()
        store.seed(USER, P, "A: 1\nB: 2")
        store.calls.clear()
        handle = _handler(store)
        results = await asyncio.gather(
            handle(_call(command="view", path=P)),
            handle(_call(command="str_replace", path=P, old_str="A: 1", new_str="A: 2")),
            handle(_call(command="str_replace", path=P, old_str="B: 2", new_str="B: 3")),
        )
        assert [r.failed for r in results] == [False, False, False]
        assert store.live_text(USER, P) == "A: 2\nB: 3"
        # view reads; each str_replace runs the read-only guard (list), then reads and puts
        assert store.calls == [("read", P), ("list", P), ("read", P), ("put", P), ("list", P), ("read", P), ("put", P)]

    async def test_view_and_create_in_one_batch(self):
        store = InMemoryWorkspaceStore()
        store.seed(USER, P, "old")
        handle = _handler(store)
        _, created = await asyncio.gather(
            handle(_call(command="view", path=P)), handle(_call(command="create", path=P, content="new")),
        )
        assert not created.failed and store.live_text(USER, P) == "new"


class TestRefusalsAndLogs:
    async def test_unknown_command_is_refused_and_releases_the_lock(self, caplog):
        store = InMemoryWorkspaceStore()
        store.seed(USER, P, "x")
        handle = _handler(store)
        with caplog.at_level(logging.INFO):
            r = await handle(_call(command="teleport", path=P))
        assert r.failed and r.result_str.startswith("Tool note: unknown workspace command 'teleport'; use one of: view,")
        assert "result=refused:command" in caplog.text
        assert not (await handle(_call(command="view", path=P))).failed

    async def test_truncated_arguments_are_refused_and_write_nothing(self, caplog):
        store = InMemoryWorkspaceStore()
        handle = _handler(store)
        with caplog.at_level(logging.INFO):
            r = await handle(ToolCall(name="workspace",
                                      args={"_parse_error": "truncated_json", "_raw_prefix": '{"command": "create'}))
        assert r.failed and r.result_str == (
            "Tool note: your arguments were cut off at the output limit; nothing was written. Create the file with the "
            "first part, then add the rest with insert at insert_line -1.")
        assert store.calls == [] and "result=refused:truncated" in caplog.text
        assert not (await handle(_call(command="view", path=P))).failed  # lock released

    async def test_failed_mutation_logs_a_warning(self, caplog):
        store = InMemoryWorkspaceStore()
        store.seed(USER, P, "x")
        with caplog.at_level(logging.INFO):
            await _handler(store)(_call(command="create", path=P, content="y"))
        assert any(rec.levelno == logging.WARNING and "op=create" in rec.getMessage()
                   and "result=refused:exists" in rec.getMessage() for rec in caplog.records)


class TestShield:
    """A cancelled caller never loses a mutation: both rename steps land, the session map and the log line are
    written by the shielded call itself (§7.6, §10 row 3)."""

    @staticmethod
    def _setup():
        store = InMemoryWorkspaceStore()
        store.seed(USER, P, "state")
        store.delete_gate = asyncio.Event()
        session = WorkspaceSession()
        return store, session, _handler(store, session=session)

    @staticmethod
    def _landed(store, session):
        assert store.live_text(USER, Q) == "state" and store.live_text(USER, P) is None
        assert session.generations == {Q: store.versions_of(USER, Q)[-1].generation}

    async def test_cancelled_caller(self, caplog):
        store, session, handle = self._setup()
        task = asyncio.ensure_future(handle(_call(command="rename", path=P, new_path=Q)))
        await _until(lambda: ("delete", P) in store.calls)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        with caplog.at_level(logging.INFO):
            store.delete_gate.set()
            await asyncio.gather(*list(session.pending))
        self._landed(store, session)
        assert any("op=rename" in r.getMessage() and "result=ok" in r.getMessage() for r in caplog.records)

    async def test_turn_budget_cut(self):
        """DelegationEngine wraps the whole batch in asyncio.wait_for (delegation_engine.py ~414-426)."""
        store, session, handle = self._setup()
        with pytest.raises(asyncio.TimeoutError):
            await asyncio.wait_for(asyncio.gather(handle(_call(command="rename", path=P, new_path=Q))), timeout=0.05)
        store.delete_gate.set()
        await asyncio.gather(*list(session.pending))
        self._landed(store, session)

    async def test_message_timeout(self):
        """BaseAgent wraps execute in asyncio.wait_for on the message timeout (base_agent.py ~682-695)."""
        store, session, handle = self._setup()
        with pytest.raises(asyncio.TimeoutError):
            await asyncio.wait_for(handle(_call(command="rename", path=P, new_path=Q)), timeout=0.05)
        store.delete_gate.set()
        await asyncio.gather(*list(session.pending))
        self._landed(store, session)

    async def test_the_lock_is_held_until_the_mutation_lands(self):
        store, session, handle = self._setup()
        task = asyncio.ensure_future(handle(_call(command="rename", path=P, new_path=Q)))
        await _until(lambda: ("delete", P) in store.calls)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        view = asyncio.ensure_future(handle(_call(command="view", path=P)))
        for _ in range(20):
            await asyncio.sleep(0)
        assert not view.done()
        store.delete_gate.set()
        r = await view
        assert f"It was renamed to {Q}" in r.result_str


# --- a type's tool bound to the run's session (`serialized`, COACHING_PLATFORM_RFC §5.3.1 "Order")


async def test_a_serialized_handler_runs_under_the_sessions_lock_in_the_order_called():
    from src.infrastructure.delegation_engine import ToolResult
    from src.infrastructure.workspace_tools import serialized

    session, seen = WorkspaceSession(), []

    def handler(name, pause):
        async def handle(call):
            seen.append(f"{name} start")
            await asyncio.sleep(pause)
            seen.append(f"{name} end")
            return ToolResult(name=call.name, result_str=f"Tool note: {name}.")
        return handle

    bind = serialized(session)
    first, second = bind(handler("first", 0.01)), bind(handler("second", 0))
    results = await asyncio.gather(first(ToolCall(name="coaching", args={})), second(ToolCall(name="coaching", args={})))
    assert seen == ["first start", "first end", "second start", "second end"]
    assert [r.result_str for r in results] == ["Tool note: first.", "Tool note: second."]
    assert not session.lock.locked() and not session.pending


async def test_a_serialized_handler_that_raises_answers_a_tool_error_and_frees_the_lock():
    from src.infrastructure.workspace_tools import serialized

    async def broken(call):
        raise RuntimeError("down")

    session = WorkspaceSession()
    result = await serialized(session)(broken)(ToolCall(name="coaching", args={}))
    assert result.failed and result.result_str == "Tool error: coaching failed." and not session.lock.locked()
