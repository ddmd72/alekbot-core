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


def test_code_signals_ride_their_own_field_and_read_back():
    event = TurnEvent(header="h", lines=("a line",), signals=("signal word-leech: word W3",))
    assert event.to_context() == {"header": "h", "lines": ["a line"], "signals": ["signal word-leech: word W3"]}
    assert TurnEvent.from_context({TURN_EVENT_KEY: event.to_context()}) == event
    assert "signals" not in TurnEvent(header="h").to_context()                # an event without signals: as before


@pytest.mark.parametrize("signals", ["one line", [1], None])
def test_malformed_signals_make_no_event(signals):
    assert TurnEvent.from_context({TURN_EVENT_KEY: {"header": "h", "lines": [], "signals": signals}}) is None
