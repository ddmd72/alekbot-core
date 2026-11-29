"""Whether a run is the owner's own request in a call with Lelik (DRIVE_FILE_NOTES_RFC §4.2, D18): a voice `run_origin`
and a call chain that starts with `VOICE_CALL_CHAIN` (Lelik, then the Alek gateway). The gateway stamps the origin on any
run it routes, so a gateway reached from a background or chat Smart (chain `[alek_agent, …]`) is not a call."""
import pytest

from src.infrastructure.agent_coordinator import AgentCoordinator
from src.infrastructure.agent_manifest import ALEK, DRIVE_SPECIALIST as DRIVE, LELIK, VOICE_CALL_CHAIN
from src.infrastructure.voice_call import is_voice_call

KEY = AgentCoordinator.CALL_CHAIN_KEY
CALL = [LELIK.agent_id, ALEK.agent_id]


@pytest.mark.parametrize("context,expected", [
    ({"run_origin": "voice:ask_alek", KEY: CALL}, True),
    ({"run_origin": "voice:send_to_chat", KEY: CALL}, True),
    ({"run_origin": "voice:ask_alek", KEY: [*CALL, DRIVE.agent_id]}, True),              # the specialist further down
    ({"run_origin": "voice:ask_alek", KEY: (*CALL, DRIVE.agent_id)}, True),
    ({"run_origin": "voice:ask_alek", KEY: [ALEK.agent_id, DRIVE.agent_id]}, False),     # the gateway from a Smart
    ({"run_origin": "voice:send_to_chat", KEY: [ALEK.agent_id]}, False),
    ({"run_origin": "voice:ask_alek", KEY: [DRIVE.agent_id, *CALL]}, False),             # inside, not at the start
    ({"run_origin": "voice:ask_alek", KEY: [LELIK.agent_id]}, False),                    # Lelik's own lookup
    ({"run_origin": "voice:ask_alek", KEY: []}, False),
    ({"run_origin": "voice:ask_alek"}, False),
    ({"run_origin": "voice:ask_alek", KEY: None}, False),
    ({"run_origin": "voice:ask_alek", KEY: "lelik_agent,alek_agent"}, False),
    ({"run_origin": "voice:unknown", KEY: CALL}, False),                                 # an exact origin, never a prefix
    ({"run_origin": "background:daily_email_review", KEY: CALL}, False),
    ({"interactive_delivery": True, KEY: CALL}, False),                                  # a chat turn is not a call
    ({KEY: CALL}, False),
], ids=["ask_alek", "send_to_chat", "longer_chain", "tuple_chain", "gateway_from_smart", "gateway_alone",
        "not_a_prefix", "lelik_alone", "empty_chain", "no_chain", "none_chain", "string_chain", "unknown_voice_origin",
        "background_origin", "chat", "no_origin"])
def test_a_call_is_a_voice_origin_with_a_chain_that_starts_with_lelik_and_the_gateway(context, expected):
    assert VOICE_CALL_CHAIN == tuple(CALL)
    assert is_voice_call(context) is expected
