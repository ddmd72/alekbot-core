"""The summarizer's prompt and its response schema are one contract: the OUTPUT_FORMAT token is rendered (the blueprint's
`class_order` names its class, else it is read and never rendered), its field names are the schema's, and the
COGNITIVE_PROCESS no longer says the output is plain text."""
import re
from pathlib import Path

from firestore_utils.snapshot_serializer import token_from_file
from src.agents.lelik_summarizer_agent import _RESPONSE_SCHEMA
from tests.support.prompt_render import render_static, rendered_token_ids

_TOKENS = Path(__file__).resolve().parents[3] / "prompts_snapshot" / "tokens" / "system"
_CYRILLIC = re.compile("[Ѐ-ӿ]")


def _doc(token_id: str) -> dict:
    return token_from_file((_TOKENS / f"{token_id}.groovy").read_text(encoding="utf-8"))


def test_the_output_format_token_is_rendered():
    """The companion profile renders its own format (decisions/lelik_call_summary_keep.md); the file modes the shared one."""
    assert "OUTPUT_FORMAT_LELIK_SUMMARIZER_COMPANION" in rendered_token_ids("lelik_summarizer")
    prompt = render_static("lelik_summarizer")
    assert "Code reads your output, so it is one JSON object and nothing else" in prompt
    assert "All three fields are always present" in prompt
    for file_profile in ("lelik_summarizer_interpreter", "lelik_summarizer_tutor"):
        assert "OUTPUT_FORMAT_LELIK_SUMMARIZER" in rendered_token_ids(file_profile)
        prompt = render_static(file_profile)
        assert "Code reads your output, so it is one JSON object and nothing else" in prompt
        assert "Both fields are always present" in prompt


def test_the_token_names_exactly_the_schema_fields():
    content = _doc("OUTPUT_FORMAT_LELIK_SUMMARIZER")["content"]
    quoted = set(re.findall(r'\\"(\w+)\\"\s*:', content))
    assert quoted == set(_RESPONSE_SCHEMA["properties"])


def test_the_new_token_has_no_cyrillic():
    assert _CYRILLIC.search(_TOKENS.joinpath("OUTPUT_FORMAT_LELIK_SUMMARIZER.groovy").read_text(encoding="utf-8")) is None


def test_the_cognitive_process_no_longer_forbids_json_output():
    text = _TOKENS.joinpath("COGNITIVE_PROCESS_LELIK_SUMMARIZER.groovy").read_text(encoding="utf-8")
    assert "no JSON" not in text
    assert "first word of your output" not in text
    assert "plain-text note" not in text
    # The opening rule binds the summary field: the note opens with a word, and the output format says summary IS
    # the note, both in the one rendered prompt (the whole output opens with "{").
    assert "It opens with a word, never an emoji." in text
    prompt = render_static("lelik_summarizer")
    assert "It opens with a word, never an emoji." in prompt
    assert "summary is the note itself, exactly as the rules above describe it" in prompt


# The companion call's own output format (decisions/lelik_call_summary_keep.md): the file modes keep the shared token.

_COMPANION_FORMAT = "OUTPUT_FORMAT_LELIK_SUMMARIZER_COMPANION"


def test_the_companion_profile_renders_its_own_output_format_and_not_the_shared_one():
    rendered = rendered_token_ids("lelik_summarizer")
    assert _COMPANION_FORMAT in rendered and "OUTPUT_FORMAT_LELIK_SUMMARIZER" not in rendered
    for file_profile in ("lelik_summarizer_interpreter", "lelik_summarizer_tutor"):
        assert "OUTPUT_FORMAT_LELIK_SUMMARIZER" in rendered_token_ids(file_profile)
        assert _COMPANION_FORMAT not in rendered_token_ids(file_profile)


def test_the_companion_token_names_exactly_the_companion_schema_fields():
    from src.agents.lelik_summarizer_agent import _COMPANION_RESPONSE_SCHEMA
    content = _doc(_COMPANION_FORMAT)["content"]
    quoted = set(re.findall(r'\\"(\w+)\\"\s*:', content))
    assert quoted == set(_COMPANION_RESPONSE_SCHEMA["properties"]) == {"keep", "title", "summary"}
    assert _CYRILLIC.search(content) is None


def test_the_companion_text_decides_keep_and_keeps_in_doubt():
    """The owner's rule (2026-12-12): a call leaves a note only for what the caller brought into it; in doubt, keep.
    The old instruction to write a line for a call with nothing in it is gone, and the text carries no examples."""
    doc = _doc("COGNITIVE_PROCESS_LELIK_SUMMARIZER")
    text = doc["content"]
    assert "When you are in doubt whether something the caller brought is worth keeping, keep it." in text
    assert "failure_protocol" not in text and "examples:" not in text
    assert "write one short line" not in text and "summary is never empty" not in text
    prompt = render_static("lelik_summarizer")
    assert "When you are in doubt whether something the caller brought is worth keeping, keep it." in prompt
    assert "When keep is true, summary is never empty." in prompt
