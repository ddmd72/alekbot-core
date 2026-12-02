from src.domain.companion_config import CompanionTextMode


def test_companion_text_mode_string_values():
    assert CompanionTextMode.SUMMARY.value == "summary"
    assert CompanionTextMode.FULL.value == "full"
