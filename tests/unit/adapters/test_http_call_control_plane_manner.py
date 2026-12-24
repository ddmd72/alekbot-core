"""HttpCallControlPlaneAdapter.next_manner on the wire: the talk with each reply's manner, and the answer read back."""
import json

import httpx
import pytest

from src.adapters.http_call_control_plane_adapter import HttpCallControlPlaneAdapter
from src.composition.lelik_manner_setup import _MANNER_TIMEOUT_S
from src.domain.voice_manner import DEFAULT_MANNER, Manner, MannerSlots, MannerTexts, MannerTurn

SERIOUS = Manner("serious", DEFAULT_MANNER.role)
SLOTS = MannerSlots("identity {}", "## Voice")


def _adapter(answer: httpx.Response, seen: list) -> HttpCallControlPlaneAdapter:
    def serve(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return answer
    return HttpCallControlPlaneAdapter("https://main.example.com/", lambda: "tok",
                                       http_client=httpx.AsyncClient(transport=httpx.MockTransport(serve)))


async def _ask(adapter: HttpCallControlPlaneAdapter):
    return await adapter.next_manner("ticket-1", "user-1", "account-1", [
        MannerTurn("", "Hello there.", DEFAULT_MANNER), MannerTurn("A riddle?", "What has keys?", SERIOUS)], SERIOUS, SLOTS)


async def test_the_talk_goes_out_and_the_manner_with_its_texts_comes_back():
    seen: list = []
    answer = {"tone": DEFAULT_MANNER.tone, "role": DEFAULT_MANNER.role, "identity": "identity { x }", "voice": None}

    assert await _ask(_adapter(httpx.Response(200, json=answer), seen)) == (
        DEFAULT_MANNER, MannerTexts("identity { x }", None))

    (request,) = seen
    assert (request.method, str(request.url)) == ("POST", "https://main.example.com/voice/manner")
    assert request.headers["Authorization"] == "Bearer tok"
    assert json.loads(request.content) == {
        "ticket": "ticket-1", "user_id": "user-1", "account_id": "account-1",
        "tone": SERIOUS.tone, "role": SERIOUS.role, "slots": SLOTS.to_dict(),
        "turns": [{"caller": "", "reply": "Hello there.", "tone": DEFAULT_MANNER.tone, "role": DEFAULT_MANNER.role},
                  {"caller": "A riddle?", "reply": "What has keys?", "tone": SERIOUS.tone, "role": SERIOUS.role}]}
    # The main side gives up first, so its answer (or its 502) is what the relay hears.
    assert request.extensions["timeout"]["read"] > _MANNER_TIMEOUT_S


@pytest.mark.parametrize("answer", [
    httpx.Response(502, json={"error": "manner ranking failed"}),
    httpx.Response(200, json={"tone": "a tone this relay does not know", "role": DEFAULT_MANNER.role,
                              "identity": None, "voice": None}),
])
async def test_a_failure_or_an_unknown_manner_raises(answer):
    with pytest.raises((httpx.HTTPStatusError, ValueError)):
        await _ask(_adapter(answer, []))
