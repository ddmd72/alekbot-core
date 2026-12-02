import pytest

from src.infrastructure.project_flags import tool_result_selection_enabled


@pytest.mark.parametrize("value,expected", [
    (None, False), ("", False), ("0", False), ("off", False), ("no", False),
    ("1", True), ("true", True), ("YES", True), (" On ", True),
])
def test_tool_result_selection_is_read_from_the_environment_at_call_time(monkeypatch, value, expected):
    if value is None:
        monkeypatch.delenv("PROJECT_TOOL_RESULT_SELECTION", raising=False)
    else:
        monkeypatch.setenv("PROJECT_TOOL_RESULT_SELECTION", value)
    assert tool_result_selection_enabled() is expected
