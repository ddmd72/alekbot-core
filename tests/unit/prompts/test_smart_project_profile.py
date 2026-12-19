"""Smart's prompt profile in a project channel (`smart_project`): the main chat's `smart` profile without the two
protocols that cannot apply in a project channel (Lelik's commissions and the memory-review markers reach the main chat
only) and without the closing rule the lead role contradicts, plus `PROTOCOL_PROJECT_LEAD`, which reconciles the voice's
brevity with explaining the method. The output format is the project's own `OUTPUT_FORMAT_JSON_PROJECT` in the main
chat's `OUTPUT_FORMAT_JSON` slot (the turn note's keys, the project summary wording). Every other slot is the main
chat's, so a user's overrides land the same way."""
import re

from tests.support import prompt_vocabulary as pv
from tests.support.prompt_render import render_static, rendered_token_ids

PROJECT = "smart_project"
LEFT_OUT = {"PROTOCOL_VOICE_PARTNER", "PROTOCOL_MEMORY_REVIEW_MARKERS", "POLICY_NO_OPEN_LOOPS"}
ADDED = {"PROTOCOL_PROJECT_LEAD"}
SWAPPED = {"OUTPUT_FORMAT_JSON": "OUTPUT_FORMAT_JSON_PROJECT"}   # main chat's token -> the project's, same slot


def _body(token_id: str) -> str:
    return pv.ser.token_from_file(pv.token_path(token_id).read_text(encoding="utf-8"))["content"]


def _mark(token_id: str) -> str:
    """The token's longest line, stripped: a line no other token of the profile carries."""
    return max((line.strip() for line in _body(token_id).splitlines()), key=len)


def test_the_project_profile_is_the_main_chats_without_three_slots_and_with_the_lead_protocol():
    smart, project = pv.load_profile("smart"), pv.load_profile(PROJECT)
    assert project["blueprint_id"] == smart["blueprint_id"]
    assert set(project["tokens"]) == (set(smart["tokens"]) - LEFT_OUT - set(SWAPPED)) | ADDED | set(SWAPPED.values())
    for token_id in set(project["tokens"]) - ADDED - set(SWAPPED.values()):
        assert project["tokens"][token_id] == smart["tokens"][token_id], token_id
    for main_id, project_id in SWAPPED.items():
        assert project["tokens"][project_id] == smart["tokens"][main_id], project_id


def test_the_project_prompt_carries_the_lead_protocol_and_none_of_the_left_out_tokens():
    assert set(rendered_token_ids(PROJECT)) == (
        (set(rendered_token_ids("smart")) - LEFT_OUT - set(SWAPPED)) | ADDED | set(SWAPPED.values()))
    prompt = render_static(PROJECT)
    assert _mark("PROTOCOL_PROJECT_LEAD") in prompt
    for token_id in LEFT_OUT:
        assert _mark(token_id) not in prompt, token_id


def test_the_main_chat_prompt_keeps_the_left_out_tokens_and_has_no_lead_protocol():
    prompt = render_static("smart")
    for token_id in LEFT_OUT:
        assert _mark(token_id) in prompt, token_id
    assert _mark("PROTOCOL_PROJECT_LEAD") not in prompt


def test_the_lead_protocol_is_english_and_locked_and_the_voice_slot_stays_overridable():
    assert re.search("[Ѐ-ӿ]", pv.token_path("PROTOCOL_PROJECT_LEAD").read_text(encoding="utf-8")) is None
    slots = pv.load_profile(PROJECT)["tokens"]
    assert slots["PROTOCOL_PROJECT_LEAD"].get("non_overridable") is True
    assert not slots["VOICE_APHORISTIC"].get("non_overridable") and slots["LANG_MIRROR"]["non_overridable"] is False
