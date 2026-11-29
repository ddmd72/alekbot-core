"""Whether a run is the owner's own request in a voice call with Lelik (DRIVE_FILE_NOTES_RFC §4.2, D18).

The Alek gateway stamps a voice `run_origin` (`voice:ask_alek`, `voice:send_to_chat`) on every run it routes, and the
gateway is reachable without Lelik: the coordinator and the delegation engine enforce no allowlist of intents, so a
Smart of any run (a background run reading outside content included) that names `ask_alek` reaches a nested Smart whose
run carries a voice origin. The origin alone is therefore not evidence of a call. The call chain is: only
`LelikAgent.delegate_outcome` seeds a chain that starts with Lelik (Lelik is never a delegation target), and the
coordinator only appends to it, so a chain that starts with `VOICE_CALL_CHAIN` (Lelik, then the gateway) came from a
call. A prefix, not an exact match: the agent asking (the drive specialist) sits further down that chain, after Smart's
own delegation and maybe more hops. The external task queue's gates compare the chain exactly instead, because their
place in it is fixed (decision record `external_task_voice_entry.md`).

Public interface:
    is_voice_call(context) -> bool
"""
from __future__ import annotations

from typing import Any, Mapping

from ..domain.voice_errand import VOICE_RUN_ORIGINS
from .agent_coordinator import AgentCoordinator
from .agent_manifest import VOICE_CALL_CHAIN


def is_voice_call(context: Mapping[str, Any]) -> bool:
    """True when the run's `run_origin` is exactly one of VOICE_RUN_ORIGINS and its call chain
    (`AgentCoordinator.CALL_CHAIN_KEY`) starts with `VOICE_CALL_CHAIN`; a missing or malformed chain is not a call."""
    origin = context.get("run_origin")
    if not (isinstance(origin, str) and origin in VOICE_RUN_ORIGINS):
        return False
    chain = context.get(AgentCoordinator.CALL_CHAIN_KEY)
    if not isinstance(chain, (list, tuple)):
        return False
    return tuple(chain[:len(VOICE_CALL_CHAIN)]) == VOICE_CALL_CHAIN


__all__ = ["is_voice_call"]
