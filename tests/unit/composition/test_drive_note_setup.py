"""Part C's owner-notes wiring (DRIVE_FILE_NOTES_RFC §3.6, §4.8, §6.4, §7): with the switch off the indexer gets no
lifecycle; the deleted-files source joins the search whatever the switch; the indexer passes the lifecycle to the
tick; the `$drive-notes` command gets the container's service only with the switch on, through both adapter factories
and both main.py sites (review I2: without it the erase codes could never be redeemed). The kill switch's parser and
the store builders are part A's (their tests are A's)."""
import ast
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

import indexer_main
from src.composition.drive_note_setup import (
    build_drive_note_deleted_source, build_drive_note_lifecycle, command_drive_note_service,
)
from src.services.drive_note_deleted_search import DriveNoteDeletedSearch
from src.services.drive_note_lifecycle import DriveNoteLifecycle
from src.services.drive_search_service import DriveSearchService

from tests.unit.composition.test_memory_fact_adapter_factories import _slack, _telegram
from tests.unit.test_indexer_main import wired  # noqa: F401  (the indexer wiring fixture)

_ROOT = Path(__file__).resolve().parents[3]


def test_no_lifecycle_with_the_switch_off_or_no_store():
    assert build_drive_note_lifecycle(enabled=False, notes=MagicMock(), index=MagicMock(), drive=MagicMock()) is None
    assert build_drive_note_lifecycle(enabled=True, notes=None, index=MagicMock(), drive=MagicMock()) is None
    assert isinstance(build_drive_note_lifecycle(enabled=True, notes=MagicMock(), index=MagicMock(),
                                                 drive=MagicMock()), DriveNoteLifecycle)


async def test_the_deleted_source_is_returned_and_names_mounts_through_the_connection_service():
    connections = AsyncMock()
    connections.mount_name_of_tag.return_value = "Acme"
    connections.list_for_user.return_value = []
    source = build_drive_note_deleted_source(AsyncMock(), AsyncMock(), embedding_space="s/8", connections=connections)
    assert isinstance(source, DriveNoteDeletedSearch)
    assert await source._mount_name_of("u1", "b2") == "Acme"
    connections.mount_name_of_tag.assert_awaited_once_with("u1", "b2")


async def test_the_search_service_answers_from_a_source_passed_at_construction():
    calls = []

    def source(label):
        async def run(user_id, concepts, connection):
            calls.append(label)
            return [], []
        return run

    search = DriveSearchService(AsyncMock(), AsyncMock(), AsyncMock(), AsyncMock(), embedding_space="s/8",
                                deleted_sources=[source("first"), source("second")])
    assert (await search.search_deleted("u1", "")).text.startswith("Deleted files (0):")
    assert calls == ["first", "second"]


async def test_the_indexer_passes_the_lifecycle_to_the_tick(wired, monkeypatch):  # noqa: F811
    monkeypatch.delenv("DRIVE_NOTES_ENABLED", raising=False)
    indexer_main.build_app()
    assert isinstance(wired["note_lifecycle"], DriveNoteLifecycle)


async def test_the_indexer_has_no_lifecycle_with_the_switch_off(wired, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DRIVE_NOTES_ENABLED", "off")
    indexer_main.build_app()
    assert wired["note_lifecycle"] is None


def test_the_command_gets_the_service_only_with_the_switch_on():
    service = MagicMock(name="drive_note_service")
    assert command_drive_note_service(service, True) is service
    assert command_drive_note_service(service, False) is None
    assert command_drive_note_service(None, True) is None


@pytest.mark.parametrize("build", [_slack, _telegram])
def test_both_factories_forward_the_service(build):
    sentinel = MagicMock(name="drive_note_service")
    assert build(drive_note_service=sentinel)["commands"].drive_notes is sentinel


@pytest.mark.parametrize("build", [_slack, _telegram])
def test_both_factories_default_to_none(build):
    assert build()["commands"].drive_notes is None


_GRAPH = "src/composition/application_graph.py"


def _trees(paths):
    return {str(p.relative_to(_ROOT)): ast.parse(p.read_text()) for p in paths}


def _sites(trees, match):
    return sorted(path for path, tree in trees.items() for n in ast.walk(tree) if match(n))


def test_both_main_sites_pass_the_gated_service():
    """The application graph builds the Slack and the Telegram adapter (main.py did until `build_application_graph`):
    each gets the container's service through the switch, from the one `ChatServices` both factories take. The
    uniqueness checks scan every composition module and main.py, so a second site in a `*_setup.py` bundle is seen."""
    composition = sorted((_ROOT / "src" / "composition").glob("*.py"))
    trees = _trees([*composition, _ROOT / "main.py"])
    tree = trees[_GRAPH]
    [built] = [n for n in ast.walk(tree) if isinstance(n, ast.Assign) and isinstance(n.value, ast.Call)
               and ast.unparse(n.value.func) == "ChatServices"]
    keywords = {k.arg: ast.unparse(k.value) for k in built.value.keywords}
    # The gated service is built once in the graph and has two consumers (decision confirm_command_button.md): the
    # `ChatServices` keyword is a parameter of its builder function, which the graph passes the one gated name, and the
    # confirm registry receives that same name and hands it to `command_confirmations` as its drive notes.
    [builder_fn] = [f for f in tree.body if isinstance(f, ast.FunctionDef) and any(n is built for n in ast.walk(f))]
    param = keywords["drive_note_service"]
    assert param in {a.arg for a in builder_fn.args.args + builder_fn.args.kwonlyargs}, param
    [builder_call] = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and ast.unparse(n.func) == builder_fn.name]
    gated = {k.arg: ast.unparse(k.value) for k in builder_call.keywords}[param]
    bindings = [n for n in ast.walk(tree) if isinstance(n, (ast.Assign, ast.AnnAssign, ast.AugAssign, ast.NamedExpr))
                and gated in [ast.unparse(t) for t in (n.targets if isinstance(n, ast.Assign) else [n.target])]]
    assert [ast.unparse(n.value) for n in bindings] == [
        "command_drive_note_service(container.drive_note_service, container.drive_notes_enabled)"]
    [graph_fn] = [f for f in tree.body if isinstance(f, ast.FunctionDef) and any(n is bindings[0] for n in ast.walk(f))]
    assert any(n is builder_call for n in ast.walk(graph_fn))
    [registry_call] = [n for n in ast.walk(graph_fn) if isinstance(n, ast.Call)
                       and ast.unparse(n.func) == "build_command_confirmations"]
    [registry_fn] = [f for f in trees["src/composition/confirm_command_setup.py"].body
                     if isinstance(f, ast.FunctionDef) and f.name == "build_command_confirmations"]
    registry_params = [a.arg for a in registry_fn.args.args]
    received = ({registry_params[i]: ast.unparse(a) for i, a in enumerate(registry_call.args)}
                | {k.arg: ast.unparse(k.value) for k in registry_call.keywords})
    [registry_param] = [p for p, value in received.items() if value == gated]
    [handed] = [{k.arg: ast.unparse(k.value) for k in n.keywords} for n in ast.walk(registry_fn)
                if isinstance(n, ast.Call) and ast.unparse(n.func) == "command_confirmations"]
    assert handed["drive_notes"] == registry_param
    assert keywords["memory_fact_service"] == "container.memory_fact_service"
    [name] = [ast.unparse(t) for t in built.targets]
    factories = {ast.unparse(n.func): {k.arg: ast.unparse(k.value) for k in n.keywords} for n in ast.walk(tree)
                 if isinstance(n, ast.Call) and ast.unparse(n.func).endswith("AdapterFactory.create_adapter")}
    assert set(factories) == {"SlackAdapterFactory.create_adapter", "TelegramAdapterFactory.create_adapter"}
    assert all(kw.get("chat") == name for kw in factories.values()), factories

    def called(n, suffix):
        return isinstance(n, ast.Call) and ast.unparse(n.func).endswith(suffix)

    # no other site builds the command's service, gated or not, nor a second chat channel or adapter that could carry it
    assert _sites(trees, lambda n: called(n, "command_drive_note_service")) == [_GRAPH]
    assert _sites(trees, lambda n: called(n, "ChatServices")) == [_GRAPH]
    assert _sites(trees, lambda n: called(n, "AdapterFactory.create_adapter")) == [_GRAPH, _GRAPH]
    # the builder (the graph and its `*_setup.py` bundles) reads the container's service once, at the gate; the MCP
    # connector tools and the Cabinet (drive_connector_tools.py, main.py) hand it to other surfaces, not to the command
    builder = {path: t for path, t in trees.items() if path == _GRAPH or path.endswith("_setup.py")}
    assert _sites(builder, lambda n: isinstance(n, ast.Attribute)
                  and ast.unparse(n).endswith("container.drive_note_service")) == [_GRAPH]
