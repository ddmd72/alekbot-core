"""The event of a code-started turn in its run context (`src/domain/turn_event.py`): what `notify` writes is read back
whole; anything else under the key is no event."""
import pytest

from src.domain.turn_event import TURN_EVENT_KEY, TurnEvent


def test_what_to_context_writes_is_read_back():
    event = TurnEvent(header="The owner pressed Save.", lines=("Module catalogue is attached.", "Reply: Done."))
    assert TurnEvent.from_context({TURN_EVENT_KEY: event.to_context()}) == event
    assert TurnEvent.from_context({TURN_EVENT_KEY: TurnEvent(header="Only a header.").to_context()}) == TurnEvent(
        header="Only a header.")


@pytest.mark.parametrize("value", [
    None, "The owner pressed Save.", {"header": "", "lines": []}, {"header": "  ", "lines": []},
    {"header": 7, "lines": []}, {"header": "h"}, {"header": "h", "lines": "one line"}, {"header": "h", "lines": [1]},
])
def test_anything_else_under_the_key_is_no_event(value):
    assert TurnEvent.from_context({TURN_EVENT_KEY: value}) is None
    assert TurnEvent.from_context({}) is None


def test_an_event_of_outside_text_says_so_in_the_context_and_no_other_does():
    event = TurnEvent(header="Only a header.", outside=True)
    assert TurnEvent.from_context({TURN_EVENT_KEY: event.to_context()}) == event
    assert "outside" not in TurnEvent(header="Only a header.").to_context()
