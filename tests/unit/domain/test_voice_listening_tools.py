"""The listening text tools of a tutor call (VOICE_CALL_LIVE_TEXT_RFC §4.12): what the relay reads from a close call."""
import json

import pytest

from src.domain.voice_listening_tools import listening_tool_declarations, parse_listening_text


def test_the_close_call_requires_the_text_the_parser_reads_and_the_open_call_takes_nothing():
    close, opening = listening_tool_declarations()
    (field,) = close["parameters"]["required"]

    assert parse_listening_text(json.dumps({field: "El tren sale."})) == "El tren sale."
    assert opening["parameters"] == {"type": "object", "properties": {}}


@pytest.mark.parametrize("arguments", [None, "", "{not json", "[]", "{}", '{"text": 7}'])
def test_arguments_with_no_text_read_as_an_empty_text(arguments):
    assert parse_listening_text(arguments) == ""
