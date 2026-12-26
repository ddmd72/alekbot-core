"""The interpreter and tutor profiles are lelik_xai with exactly two token swaps, minus the plain call's MCP tokens and
the provenance rule. The lesson profile is the tutor profile with the lesson role in the persona slot, the lesson's
copy of the call manners in the manners slot and the lesson's copy of the delegation protocol in the delegation slot."""
import re

import pytest

from src.domain.coaching_types.learning.call_measure import Measure
from src.domain.coaching_types.learning.tutor_call_block import render_course_block
from src.domain.voice_language_pair import LANGUAGE_NAMES
from src.domain.voice_provider_profile import VOICE_PROVIDER_PROFILES
from tests.support import prompt_vocabulary as pv

BASE = pv.load_profile("lelik_xai")
USER_TOKENS = pv.SNAPSHOT / "tokens" / "user"
# Tokens that serve only the plain call's MCP tools; the modes get no MCP (LELIK_VOICE_MCP_RFC O7).
PLAIN_CALL_ONLY = ("VOICE_TOOL_DATA_LELIK",)
# The provenance rule reads the keyed call-opening note, which only a LELIK-mode call carries
# (decisions/lelik_call_opening.md).
LELIK_MODE_ONLY = ("POLICY_SYSTEM_PROVENANCE",)


@pytest.mark.parametrize("name,persona", [("lelik_xai_interpreter", "VOICE_PERSONA_INTERPRETER"),
                                          ("lelik_xai_tutor", "VOICE_PERSONA_TUTOR_ES")])
def test_profile_is_lelik_xai_with_the_persona_and_language_swaps(name, persona):
    profile = pv.load_profile(name)
    expected = {k: v for k, v in BASE["tokens"].items()
                if k not in ("VOICE_PERSONA_LELIK", "LANG_MIRROR", *PLAIN_CALL_ONLY, *LELIK_MODE_ONLY)}
    expected[persona] = {"order": 20, "non_overridable": True}
    expected["LANG_ROLE_FIRST"] = {"order": 300, "non_overridable": True}

    assert profile["tokens"] == expected
    assert profile["agent_id"] == name
    assert profile["source_file"] == f"firestore_utils/uploads/{name}.json"
    assert profile["blueprint_id"] == BASE["blueprint_id"]


@pytest.mark.parametrize("token", ["VOICE_PERSONA_INTERPRETER", "VOICE_PERSONA_TUTOR_ES", "LANG_ROLE_FIRST"])
def test_every_swapped_in_token_has_a_file(token):
    assert (pv.SNAPSHOT / "tokens" / "user" / f"{token}.groovy").exists()


def test_the_lesson_profile_is_the_tutor_profile_with_the_lesson_role_manners_and_delegation_swapped_in():
    tutor, lesson = pv.load_profile("lelik_xai_tutor"), pv.load_profile("lelik_xai_lesson")
    swaps = {"VOICE_PERSONA_TUTOR_ES": "VOICE_PERSONA_LESSON", "VOICE_CALL_MANNERS": "VOICE_CALL_MANNERS_LESSON",
             "PROTOCOL_LELIK_DELEGATION_BARE": "PROTOCOL_LELIK_DELEGATION_LESSON"}
    expected = {k: v for k, v in tutor["tokens"].items() if k not in swaps}
    for tutor_token, lesson_token in swaps.items():
        expected[lesson_token] = tutor["tokens"][tutor_token]

    assert lesson["tokens"] == expected
    assert lesson["agent_id"] == "lelik_xai_lesson" and lesson["blueprint_id"] == tutor["blueprint_id"]
    assert lesson["source_file"] == "firestore_utils/uploads/lelik_xai_lesson.json"
    # The profile the bound tutor call asks for is this file.
    assert VOICE_PROVIDER_PROFILES["xai"].lesson_profile == lesson["agent_id"]


def test_the_lesson_role_reads_the_blocks_fields_and_leaves_what_is_listened_for_to_the_learner():
    doc = pv.ser.token_from_file((pv.SNAPSHOT / "tokens" / "user" / "VOICE_PERSONA_LESSON.groovy")
                                 .read_text(encoding="utf-8"))
    role, block = doc["content"], render_course_block({}, "", "Toy task", measure=Measure.INTAKE)

    # The role and the block are one contract with the call's model: every field the role reads, the block carries.
    for name in ("language", "how_to_talk", "mode", "talk", "task", "measure"):
        assert re.search(rf"\b{name}\b", role) and f"    {name}: " in block
    for gone in ("must_say_today", "practise_today", "new_phrases", "topics"):
        assert gone not in role and gone not in block
    # The first try is the learner's: what is listened for is never said before it, and is given whole only after one.
    assert "until they have tried, what is listened for never leaves your mouth" in role
    assert "Only when it still does not come do you give it: the whole phrase, once and clearly." in role
    assert "A bare code in the sheet is a record's id: you never say it." in role
    assert doc["token_id"] == "VOICE_PERSONA_LESSON" and role.startswith("## Role & Persona\n")
    assert not re.search("[Ѐ-ӿ]", role)          # model text in English; Cyrillic only ever as data


def test_the_lesson_profile_manners_token_differs_from_the_shared_one_only_by_the_repeat_sentence():
    shared = pv.ser.token_from_file(pv.token_path("VOICE_CALL_MANNERS").read_text(encoding="utf-8"))
    lesson = pv.ser.token_from_file(pv.token_path("VOICE_CALL_MANNERS_LESSON").read_text(encoding="utf-8"))

    assert lesson["content"] == shared["content"].replace("same phrase or opener", "same opener")
    assert lesson["content"].rstrip().endswith("Do not repeat the same opener twice in a call.\n}")
    for key in ("category", "class"):
        assert lesson[key] == shared[key]
    assert lesson["metadata"]["override_by"] == shared["metadata"]["override_by"]
    assert lesson["token_id"] == "VOICE_CALL_MANNERS_LESSON"


def test_every_other_lelik_profile_keeps_the_shared_manners_token():
    for name in ("lelik_xai", "lelik_xai_interpreter", "lelik_xai_tutor"):
        tokens = pv.load_profile(name)["tokens"]
        assert tokens["VOICE_CALL_MANNERS"] == {"order": 60, "non_overridable": True}
        assert "VOICE_CALL_MANNERS_LESSON" not in tokens
    lesson = pv.load_profile("lelik_xai_lesson")["tokens"]
    assert "VOICE_CALL_MANNERS" not in lesson
    assert lesson["VOICE_CALL_MANNERS_LESSON"] == {"order": 60, "non_overridable": True}


def test_the_lesson_role_names_how_to_talk_the_measure_and_the_send_tool():
    doc = pv.ser.token_from_file((pv.SNAPSHOT / "tokens" / "user" / "VOICE_PERSONA_LESSON.groovy")
                                 .read_text(encoding="utf-8"))
    role = " ".join(doc["content"].split())

    # how_to_talk outranks the role's own defaults, and a request made in the call holds to its end.
    assert "it outranks every default in this text about language, pace and the length of your turns" in role
    assert "that request holds from then to the end of the call" in role
    # A call that measures gives no help, and that goes before the rest of the role.
    assert "When the block carries measure, the call measures" in role
    assert "no nudge, no phrase given, no correction, nothing taught, no second run, and no word on what was right" in role
    # Whether the lesson counted is never his to say, and a call with no task is a talk and no made-up lesson.
    assert "whether it counted is the review's to say, never yours" in role
    assert "or the block gives no task, the call is a conversation" in role
    # The learner may ask during the call; the tool is named.
    assert "call send_call_to_project" in role


def test_the_lesson_delegation_token_is_the_bare_one_without_the_send_to_chat_block():
    bare = pv.ser.token_from_file(pv.token_path("PROTOCOL_LELIK_DELEGATION_BARE").read_text(encoding="utf-8"))
    lesson = pv.ser.token_from_file(pv.token_path("PROTOCOL_LELIK_DELEGATION_LESSON").read_text(encoding="utf-8"))

    without_send = re.sub(r"\n\n    send_to_chat \{.*?\n    \}\n", "\n", bare["content"], flags=re.S)
    assert "send_to_chat" in bare["content"] and "send_to_chat" not in lesson["content"]
    assert lesson["content"] == without_send
    for key in ("category", "class"):
        assert lesson[key] == bare[key]
    assert lesson["metadata"]["override_by"] == bare["metadata"]["override_by"]
    assert lesson["token_id"] == "PROTOCOL_LELIK_DELEGATION_LESSON"
    # Only the lesson profile swaps it in; the others keep the bare token.
    for name in ("lelik_xai", "lelik_xai_interpreter", "lelik_xai_tutor"):
        tokens = pv.load_profile(name)["tokens"]
        assert tokens["PROTOCOL_LELIK_DELEGATION_BARE"] == {"order": 200, "non_overridable": True}
        assert "PROTOCOL_LELIK_DELEGATION_LESSON" not in tokens
    lesson_tokens = pv.load_profile("lelik_xai_lesson")["tokens"]
    assert "PROTOCOL_LELIK_DELEGATION_BARE" not in lesson_tokens
    assert lesson_tokens["PROTOCOL_LELIK_DELEGATION_LESSON"] == {"order": 200, "non_overridable": True}


def test_the_lesson_role_names_no_language_and_takes_it_from_the_block():
    doc = pv.ser.token_from_file((USER_TOKENS / "VOICE_PERSONA_LESSON.groovy").read_text(encoding="utf-8"))
    role, block = doc["content"], render_course_block({"language": "Dutch"}, "")

    assert pv.load_profile("lelik_xai_lesson")["tokens"]["VOICE_PERSONA_LESSON"] == {"order": 20, "non_overridable": True}
    assert not [name for name in LANGUAGE_NAMES.values() if re.search(rf"\b{name}\b", role)]
    assert "learning the language that language in the block names" in role and 'language: "Dutch"' in block
    # The Spanish text it came from stays, so going back is the profile's one line.
    assert (USER_TOKENS / "VOICE_PERSONA_LESSON_ES.groovy").exists()
