"""The project answer token `OUTPUT_FORMAT_JSON_PROJECT` (decisions/project_turn_note.md): on Claude it is the schema's
only carrier, so its `json_schema` must hold the shared envelope plus exactly the three note keys, and its guidelines
must carry the domain's note text. Structure only; the shared token holds no project clause and no note key."""
import json
import re

from src.domain.turn_note import NOTE_DESCRIPTIONS, NOTE_KEYS
from tests.support import prompt_vocabulary as pv

_LEAD_END = "The owner does not see the note."


def _token(token_id: str) -> str:
    return pv.ser.token_from_file(pv.token_path(token_id).read_text(encoding="utf-8"))["content"]


def _json_schema(content: str) -> dict:
    start = content.index("json_schema:") + len("json_schema:")
    brace = content.index("{", start)
    depth = 0
    for i in range(brace, len(content)):
        depth += {"{": 1, "}": -1}.get(content[i], 0)
        if depth == 0:
            return json.loads(content[brace:i + 1])
    raise AssertionError("json_schema block is not closed")


def _flat(text: str) -> str:
    return " ".join(text.split())


def test_the_project_schema_is_the_shared_one_plus_exactly_the_three_note_keys():
    shared, project = _json_schema(_token("OUTPUT_FORMAT_JSON")), _json_schema(_token("OUTPUT_FORMAT_JSON_PROJECT"))
    assert project["required"] == [*shared["required"], *NOTE_KEYS]
    assert project["properties"] == {**shared["properties"],
                                     **{key: {"type": "string", "minLength": 1} for key in NOTE_KEYS}}
    assert {k: v for k, v in project.items() if k not in ("required", "properties")} == \
        {k: v for k, v in shared.items() if k not in ("required", "properties")}


def test_the_shared_token_names_no_note_key_and_no_project_clause():
    shared = _token("OUTPUT_FORMAT_JSON")
    assert not any(key in shared for key in NOTE_KEYS)
    assert "project { }" not in shared and "project's fold" not in shared


def test_the_project_token_carries_the_lead_once_and_each_parts_own_text():
    token = _flat(_token("OUTPUT_FORMAT_JSON_PROJECT"))
    lead = _flat(NOTE_DESCRIPTIONS[NOTE_KEYS[0]].split(_LEAD_END)[0] + _LEAD_END)
    assert token.count(lead) == 1
    for key in NOTE_KEYS:
        description = NOTE_DESCRIPTIONS[key]
        assert description.startswith(NOTE_DESCRIPTIONS[NOTE_KEYS[0]].split(_LEAD_END)[0])   # one lead for all three
        own = _flat(description.split(_LEAD_END, 1)[1])
        assert own in token, key
        assert re.search(rf"^\s*{key}:", _token("OUTPUT_FORMAT_JSON_PROJECT"), re.MULTILINE)


def test_both_project_profiles_name_the_project_token_and_not_the_shared_one():
    for agent in ("smart_project", "smart_project_pilot"):
        tokens = pv.load_profile(agent)["tokens"]
        assert tokens["OUTPUT_FORMAT_JSON_PROJECT"] == {"order": 100, "non_overridable": True}
        assert "OUTPUT_FORMAT_JSON" not in tokens
