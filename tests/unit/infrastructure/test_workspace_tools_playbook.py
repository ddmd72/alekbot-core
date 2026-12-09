"""The workspace tool under the project pilot: the declaration names the read-only `playbook/` root only when asked
(`playbook=True`), and the handler's `playbook` flag decides whether a `playbook/` path is served."""
from pathlib import Path

from src.adapters.filesystem_playbook_loader import load_playbook
from src.domain.llm import ToolCall
from src.domain.playbook import WORKSPACE_PLAYBOOK_SENTENCE
from src.domain.workspace import WorkspaceReferences
from src.infrastructure.workspace_tools import build_workspace_tool_declaration, make_workspace_handler
from src.services.workspace_service import WorkspaceService
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

STUB = Path(__file__).resolve().parents[3] / "scripts" / "validation" / "playbook_pilot" / "stub_playbook"
SERVICE = WorkspaceService(InMemoryWorkspaceStore()).with_playbook(load_playbook(STUB))
VIEW = ToolCall(name="workspace", args={"command": "view", "path": "playbook/goal/stub-goal.md"})


def test_the_declaration_names_the_playbook_root_only_for_the_pilot():
    plain, pilot = build_workspace_tool_declaration(), build_workspace_tool_declaration(playbook=True)
    assert WORKSPACE_PLAYBOOK_SENTENCE not in plain["description"]
    assert pilot["description"].endswith(WORKSPACE_PLAYBOOK_SENTENCE)
    assert "playbook/" in pilot["parameters"]["properties"]["path"]["description"]
    assert "playbook/" not in plain["parameters"]["properties"]["path"]["description"]
    assert pilot["parameters"]["properties"].keys() == plain["parameters"]["properties"].keys()


async def test_a_pilot_handler_serves_the_playbook():
    handler = make_workspace_handler(SERVICE, "usr-1", "chat", None, WorkspaceReferences(), playbook=True)
    result = await handler(VIEW)
    assert result.result_str.startswith("<stub-goal>") and not result.failed


async def test_a_handler_without_the_flag_refuses_the_playbook():
    handler = make_workspace_handler(SERVICE, "usr-1", "chat", None, WorkspaceReferences())
    result = await handler(VIEW)
    assert result.failed and "<stub-goal>" not in result.result_str


async def test_a_handler_passes_its_playbook_tree_to_the_service():
    from datetime import datetime, timezone

    from src.domain.playbook import Playbook, PlaybookFile
    from src.domain.skill import sha256_text
    text = "When: when a step is reported.\n\nRead the report against the plan.\n"
    path = "playbook/moments/step-reported.md"
    tree = Playbook(files={path: PlaybookFile(path, text, sha256_text(text))},
                    updated=datetime(2026, 12, 1, tzinfo=timezone.utc))
    handler = make_workspace_handler(SERVICE, "usr-1", "chat", None, WorkspaceReferences(), playbook=True,
                                     playbook_tree=tree)
    own = await handler(ToolCall(name="workspace", args={"command": "view", "path": path}))
    other = await handler(VIEW)
    assert own.result_str.startswith("<step-reported>") and not own.failed
    assert other.failed
