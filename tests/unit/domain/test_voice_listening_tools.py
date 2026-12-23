"""The listening text tools of a tutor call (VOICE_CALL_LIVE_TEXT_RFC §4.12): what the relay reads from a close call."""
import json

import pytest

from src.domain.voice_listening_tools import listening_tool_declarations, parse_listening_text


def test_the_close_call_requires_the_text_the_parser_reads_and_the_open_call_takes_nothing():
    close, opening = listening_tool_declarations()
    (field,) = close["parameters"]["required"]

    assert parse_listening_text(json.dumps({field: "El tren sale."})) == "El tren sale."
    assert "numbers, times and prices as words" in close["parameters"]["properties"][field]["description"]
    assert opening["parameters"] == {"type": "object", "properties": {}}


@pytest.mark.parametrize("arguments", [
    None, "", "{not json", "[]", "{}", '{"text": 7}', '{"text": ""}', '{"text": " ... "}',
    '{"text": "Un texto sobre un viaje en tren"}', '{"text": "Un viaje en tren\\n"}', '{"text": "Texto 2.1"}'])
def test_arguments_without_one_sentence_carry_no_text(arguments):
    assert parse_listening_text(arguments) == ""


@pytest.mark.parametrize("text", [
    "Tengo un libro.", "¿Listos?", "«¡Hola!»", "Me llamo Ana. Tengo un libro", "Me llamo Ana\nTengo un libro"])
def test_a_text_is_one_with_a_sentence_in_it_its_last_full_stop_may_be_missing(text):
    assert parse_listening_text(json.dumps({"text": text})) == text
