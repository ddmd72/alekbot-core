"""What `SlackResponseChannel` makes of underscores and asterisks: Markdown's bold and italic become Slack's, and a gap
to fill in (three underscores or more) reaches the reader as it was written."""
import pytest
from unittest.mock import AsyncMock

from src.adapters.slack.response_channel import SlackResponseChannel
from src.domain.language import LanguageCode


@pytest.mark.parametrize("written, sent", [
    ("Una **palabra** toy", "Una *palabra* toy"),
    ("Una *palabra* toy", "Una *palabra* toy"),
    ("Una __palabra__ toy", "Una _palabra_ toy"),
    ("Una _palabra_ toy", "Una _palabra_ toy"),
    ("**una** y __dos__\n- _tres_", "*una* y _dos_\n• _tres_"),
    ("toy_name_here", "toy_name_here"),
    ("Yo ___ aquí", "Yo ___ aquí"),
    ("Yo ____ aquí", "Yo ____ aquí"),
    ("___\n______", "___\n______"),
    ("**Yo** ___ __aquí__, tú ___.", "*Yo* ___ _aquí_, tú ___."),
])
def test_emphasis_is_slacks_and_a_gap_keeps_its_strokes(written, sent):
    channel = SlackResponseChannel(AsyncMock(), "C1", "token", language=LanguageCode.EN)
    assert channel._format_for_platform(written) == sent
