"""Smart's prompt profile where a project type has a room of its own (`smart_course`, decisions/course_own_room.md): the
project pilot's profile without what serves the main chat's or a led project's work, each slot kept as it was, so a
user's language, voice and humour overrides land the same way; and its one output format, `OUTPUT_FORMAT_JSON_COURSE`,
which names every key of a course's answer, the type's own among them: no other block of the prompt tells the model of
that key, so its text here must be the code's."""
import re

from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
from src.agents.core.smart_response_agent import SmartResponseAgent
from src.composition.coaching_setup import build_coaching_kernel
from src.domain.coaching.sitting_state import state_field
from src.domain.turn_note import NOTE_KEYS
from tests.support import prompt_vocabulary as pv
from tests.support.prompt_render import render_static, rendered_token_ids

COURSE, PILOT = "smart_course", "smart_project_pilot"
LEFT_OUT = {"COGNITIVE_PROCESS_SMART", "FEW_SHOT_EXAMPLES_RANEVSKAYA_ZHVANETSKY", "POLICY_ALIGN_WITH_ANCHORS",
            "PROTOCOL_AGENT_SELECTION", "PROTOCOL_VIDEO_GEN_PREP", "PROTOCOL_PROJECT_STANDING_RULES"}
SWAPPED = {"OUTPUT_FORMAT_JSON_PROJECT": "OUTPUT_FORMAT_JSON_COURSE"}       # the pilot's token -> the course's


def _token() -> str:
    return pv.ser.token_from_file(pv.token_path("OUTPUT_FORMAT_JSON_COURSE").read_text(encoding="utf-8"))["content"]


def _keys() -> dict:
    """{key: its text} of the token's `keys` block."""
    block = _token().split("    keys {\n", 1)[1].split("\n    }\n", 1)[0]
    return {name: said.strip('"') for name, said in re.findall(r'^        (\w+): ("+.*"+)$', block, re.MULTILINE)}


def _course_fields() -> tuple:
    """The keys the kernel asks of a course, in the words its descriptor gives a sitting (`KernelRunHooks`)."""
    registry = build_coaching_kernel(load_project_packages(PROJECT_PACKAGES_ROOT))
    return (state_field([b.plan.word for b in registry.entry("learning").descriptor.boxes if b.plan is not None]),)


def test_the_profile_is_the_pilots_without_six_tokens_and_every_slot_kept():
    course, pilot = pv.load_profile(COURSE), pv.load_profile(PILOT)
    assert course["blueprint_id"] == pilot["blueprint_id"]
    kept = set(pilot["tokens"]) - LEFT_OUT - set(SWAPPED)
    assert set(course["tokens"]) == kept | set(SWAPPED.values())
    assert all(course["tokens"][t] == pilot["tokens"][t] for t in kept)
    assert all(course["tokens"][ours] == pilot["tokens"][theirs] for theirs, ours in SWAPPED.items())
    assert course["tokens"]["LANG_MIRROR"]["non_overridable"] is False
    assert course["tokens"]["PROTOCOL_LONG_TURNS"]["non_overridable"] is True


def test_the_prompt_is_built_from_the_profiles_tokens_and_nothing_in_it_is_left_of_the_others():
    assert set(rendered_token_ids(COURSE)) == set(pv.load_profile(COURSE)["tokens"])
    prompt = render_static(COURSE)
    assert prompt.count("output_format {") == 1
    for gone in ("cognitive_process {", "few_shot_examples {", "delegation_rules", "output_schema", "agents_registry"):
        assert gone not in prompt, gone


def test_the_format_names_the_keys_the_answer_owes_and_no_other_in_the_schemas_order():
    schema = SmartResponseAgent._response_schema_for(project_full=True, answer_fields=_course_fields())
    assert list(_keys()) == schema["required"]
    assert "All eight keys below" in _token() and len(_keys()) == 8
    assert set(NOTE_KEYS) < set(_keys())


def test_the_types_key_reads_as_code_declares_it():
    [field] = _course_fields()
    assert _keys()[field.name] == f"string, never empty. {field.description}"
