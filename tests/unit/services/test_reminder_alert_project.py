"""Where a project's reminder is read, it names its project (PROJECT_CHANNELS_RFC §5.8, D2): the fired alert, the
reminder dict the Router hands Smart, and Smart's active_reminders line. Each is rendered only when the slug is set, so
an ordinary reminder renders as before."""
from dataclasses import replace
from datetime import datetime, timezone

from src.agents.core.router_agent import RouterAgent
from src.domain.agent_note import AgentNote
from src.domain.reminder_alert import build_reminder_alert
from tests.unit.services.test_prompt_assembly_service import TEMPLATE, _make_service

UTC = timezone.utc
NOTE = AgentNote(note_id="1729401234567", user_id="u1", text="Topic alpha", instruction="Check the venue.",
                 created_at=datetime(2026, 11, 2, tzinfo=UTC), due=datetime(2026, 11, 3, 9, tzinfo=UTC),
                 workspace_file="projects/demo-project/state.md")
PROJECT_LINE = ("Project: this reminder belongs to project demo-project; its files are under "
                "workspace:projects/demo-project/. Without a project block in your instructions, the project has no "
                "workroom now and this run is in the owner's main channel.\n")


def test_the_alert_names_the_project_after_the_workspace_line():
    plain = build_reminder_alert(NOTE)
    project = build_reminder_alert(replace(NOTE, project_slug="demo-project"))

    anchor = "Workspace file: workspace:projects/demo-project/state.md\n"
    assert project == plain.replace(anchor, anchor + PROJECT_LINE)
    assert "Project:" not in plain


def test_the_router_hands_smart_the_project():
    assert RouterAgent._note_context(replace(NOTE, project_slug="demo-project"))["project_slug"] == "demo-project"
    assert RouterAgent._note_context(NOTE)["project_slug"] is None


async def _render(notes):
    return await _make_service()._inject_runtime_context(
        prompt=TEMPLATE, biographical_facts=[], conversation_history=[], user_id="test_user", agent_notes=notes,
    )


async def test_the_active_reminders_line_names_the_project_after_the_workspace_file():
    result = await _render([{"note_id": "1", "text": "Topic alpha", "workspace_file": "projects/demo-project/state.md",
                             "project_slug": "demo-project"}])
    assert ("    - Topic alpha, workspace file: workspace:projects/demo-project/state.md, fires in project "
            "demo-project [id: 1]") in result


async def test_an_unset_project_adds_nothing():
    result = await _render([{"note_id": "1", "text": "Plain", "project_slug": None}])
    assert "    - Plain [id: 1]" in result
