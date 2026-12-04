"""A session held in the wire format of the model that serves it (NATIVE_PROJECT_HISTORY_RFC §3.1-§3.3).

The domain does not read a native session: the head and the items are opaque JSON values that only the adapter whose
codec built them interprets. The domain carries them between a store and the adapter and appends what a call returned.
"""
from typing import Any, Dict, List, Sequence

from pydantic import BaseModel, Field


class NativeSession(BaseModel):
    """The head (everything before the first message) and the stored items of one session, tagged with its codec.

    `codec` names the adapter codec and its version (`ProviderCapabilities.native_codec`); an adapter refuses a
    session of another codec. `head` is what the adapter built from the session's first request: the wire system
    value, the wire tool list, the model and its thinking setting; it is sent as stored on every request of the
    session. `items` are the canonical wire items every call of the session sent and received, in order: plain JSON
    dicts, byte-identical to what the SDK sends, never carrying a cache breakpoint (the adapter places breakpoints at
    send, on a copy). `build_digest` is one digest of the codec version, the tools and the response format as code
    built them: a head whose digest differs from what code builds now belongs to another build.

    Never mutated in place: a call's items are added by `extended`, which returns a new session.
    """

    codec: str
    head: Dict[str, Any] = Field(repr=False)
    items: List[Dict[str, Any]] = Field(default_factory=list, repr=False)
    build_digest: str

    def extended(self, items: Sequence[Dict[str, Any]]) -> "NativeSession":
        """A new session whose items are this session's followed by `items` (the head and the items are shared)."""
        return self.model_copy(update={"items": [*self.items, *items]})
