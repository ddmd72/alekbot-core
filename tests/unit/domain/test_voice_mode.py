"""Voice modes: which prompt profile each provider serves per mode, and which modes end with a summary."""
from dataclasses import replace

import pytest

from src.domain.voice_mode import (VOICE_MODES_WITH_CALL_SUMMARY, VOICE_MODES_WITH_LOCATION_AT_START,
                                   UnsupportedVoiceMode, VoiceMode)
from src.domain.voice_provider_profile import VOICE_PROVIDER_PROFILES


def test_only_the_companion_call_gets_a_summary():
    assert VOICE_MODES_WITH_CALL_SUMMARY == frozenset({VoiceMode.LELIK})


@pytest.mark.parametrize("provider", sorted(VOICE_PROVIDER_PROFILES))
def test_lelik_mode_is_the_providers_own_profile(provider):
    profile = VOICE_PROVIDER_PROFILES[provider]
    assert profile.prompt_profile_for(VoiceMode.LELIK) == profile.prompt_profile


def test_xai_serves_a_profile_per_mode():
    profile = VOICE_PROVIDER_PROFILES["xai"]
    assert profile.prompt_profile_for(VoiceMode.INTERPRETER) == "lelik_xai_interpreter"
    assert profile.prompt_profile_for(VoiceMode.TUTOR) == "lelik_xai_tutor"


@pytest.mark.parametrize("mode", [VoiceMode.INTERPRETER, VoiceMode.TUTOR])
def test_openai_has_no_mode_profiles(mode):
    with pytest.raises(UnsupportedVoiceMode):
        VOICE_PROVIDER_PROFILES["openai"].prompt_profile_for(mode)


def test_unsupported_mode_is_a_value_error():
    assert issubclass(UnsupportedVoiceMode, ValueError)


def test_only_a_plain_lelik_call_and_an_interpreter_call_start_with_a_position():
    assert VOICE_MODES_WITH_LOCATION_AT_START == frozenset({VoiceMode.LELIK, VoiceMode.INTERPRETER})


def test_a_lesson_is_a_tutor_call_on_the_lesson_profile_and_nothing_else_changes():
    xai = VOICE_PROVIDER_PROFILES["xai"]
    assert xai.prompt_profile_for(VoiceMode.TUTOR, lesson=True) == "lelik_xai_lesson"
    assert xai.prompt_profile_for(VoiceMode.TUTOR, lesson=False) == "lelik_xai_tutor"     # an unbound tutor call
    assert xai.prompt_profile_for(VoiceMode.INTERPRETER, lesson=True) == "lelik_xai_interpreter"
    assert xai.prompt_profile_for(VoiceMode.LELIK, lesson=True) == "lelik_xai"


def test_a_provider_with_a_tutor_but_no_lesson_profile_keeps_its_tutor_profile():
    profile = replace(VOICE_PROVIDER_PROFILES["xai"], lesson_profile=None)
    assert profile.prompt_profile_for(VoiceMode.TUTOR, lesson=True) == "lelik_xai_tutor"


def test_a_provider_without_the_tutor_mode_refuses_a_lesson_too():
    with pytest.raises(UnsupportedVoiceMode):
        VOICE_PROVIDER_PROFILES["openai"].prompt_profile_for(VoiceMode.TUTOR, lesson=True)
