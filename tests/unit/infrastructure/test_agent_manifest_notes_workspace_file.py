"""manage_self_reminders declares workspace_file and its prose shows how to pass it (AGENT_WORKSPACE_RFC §8.3).
The prose-vs-schema rule itself is test_manifest_prose_matches_tool_schema.py."""
from src.agents.base_agent import BaseAgent
from src.domain.agent_note import ABOUT_PROJECT_FIELD
from src.infrastructure.agent_manifest import ABOUT_PROJECT_DESCRIPTION, ALL_DESCRIPTORS, NOTES, Intent
from src.infrastructure.agent_registry import AgentRegistry

# Design v2 T7c: a reminder's working file lives in cases/, a project's own reminder's in its folder; no example.
DESCRIPTION = ('Optional: the workspace path of the file the reminder\'s run keeps and works from, as its instruction '
               'says. A reminder\'s working file is your own work and lives in cases/; a project\'s own reminder, '
               'created in its channel, keeps its file in that project\'s folder, because its runs work only there. '
               'Passed here, the path is kept exactly. "remove" takes it off the reminder.')


def test_the_schema_is_exact():
    # PROJECT_CHANNELS_RFC §5.8 adds about_this_project beside it; its text is pinned in
    # test_agent_manifest_notes_about_this_project.py.
    assert NOTES.context_schemas == {Intent.MANAGE_SELF_REMINDERS: {
        "workspace_file": DESCRIPTION,
        ABOUT_PROJECT_FIELD: {"type": "boolean", "description": ABOUT_PROJECT_DESCRIPTION},
    }}


def test_prose():
    prose = NOTES.capability_descriptions[Intent.MANAGE_SELF_REMINDERS]
    assert "Do not format JSON, do not invent field names" in prose
    assert ('When the reminder\'s run should use a workspace file, pass context={"workspace_file": "<workspace '
            'path>"} and keep the reminder text short, referring to the file.') in prose


def test_the_name_is_unique_across_intents():
    for d in ALL_DESCRIPTORS:
        if d is NOTES:
            continue
        for schema in d.context_schemas.values():
            assert "workspace_file" not in schema


def test_the_model_receives_it():
    registry = AgentRegistry()
    for d in ALL_DESCRIPTORS:
        registry.register(d)
    declaration = BaseAgent._build_delegate_tool_declaration(registry.get_available_intents())
    props = declaration["parameters"]["properties"]["context"]["properties"]
    assert props["workspace_file"] == {"type": "string", "description": DESCRIPTION}
