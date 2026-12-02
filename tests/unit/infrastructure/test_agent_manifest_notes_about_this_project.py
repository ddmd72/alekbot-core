"""manage_self_reminders declares `about_this_project` (PROJECT_CHANNELS_RFC §5.8): a boolean the model sends, read by
code in NotesAgent. The texts are a contract with the model, pinned once here."""
from src.agents.base_agent import BaseAgent
from src.domain.agent_note import ABOUT_PROJECT_FIELD
from src.infrastructure.agent_manifest import (
    ABOUT_PROJECT_DESCRIPTION, ABOUT_PROJECT_PROSE, ALL_DESCRIPTORS, NOTES, Intent,
)
from src.infrastructure.agent_registry import AgentRegistry

T1 = (
    "Where the reminders this commission creates will fire. A reminder fires as a message in a chat channel, and its "
    "run continues that channel's conversation, which everyone in the channel reads. When your instructions carry a "
    "project block, this conversation is that project's workroom: true makes the new reminders the project's own, so "
    "they fire here and their run continues the project's conversation on the project's model. A reminder about "
    "anything else (the owner's personal matters, other work) stays out of the workroom: leave this out and it fires in "
    "the owner's main channel, where only the owner reads it. The flag applies to every reminder the commission "
    "creates, so a reminder about anything else, asked for together with project reminders, goes in a commission of "
    "its own, without the flag. Without a project block it changes nothing. It is read when a reminder is created, "
    "never on an update."
)
T2 = (
    " In a project's workroom, a reminder about that project's work goes with context={\"about_this_project\": true}, "
    "so it fires in the workroom and continues the project's conversation; any other reminder fires in the owner's main "
    "channel. The flag covers every reminder the commission creates, so any other reminder goes in a separate "
    "commission without it."
)


def test_the_schema_entry_is_a_boolean_with_its_text():
    assert ABOUT_PROJECT_FIELD == "about_this_project" and ABOUT_PROJECT_DESCRIPTION == T1
    assert NOTES.context_schemas[Intent.MANAGE_SELF_REMINDERS][ABOUT_PROJECT_FIELD] == {
        "type": "boolean", "description": T1}


def test_the_name_is_unique_across_intents():
    for d in ALL_DESCRIPTORS:
        for intent, schema in d.context_schemas.items():
            if d is NOTES and intent == Intent.MANAGE_SELF_REMINDERS:
                continue
            assert ABOUT_PROJECT_FIELD not in schema, (d.agent_id, intent)


def test_the_model_receives_it_verbatim():
    registry = AgentRegistry()
    for d in ALL_DESCRIPTORS:
        registry.register(d)
    declaration = BaseAgent._build_delegate_tool_declaration(registry.get_available_intents())
    props = declaration["parameters"]["properties"]["context"]["properties"]
    assert props[ABOUT_PROJECT_FIELD] == {"type": "boolean", "description": T1}


def test_the_prose_ends_with_the_sentence():
    assert ABOUT_PROJECT_PROSE == T2
    assert NOTES.capability_descriptions[Intent.MANAGE_SELF_REMINDERS].endswith(T2)
