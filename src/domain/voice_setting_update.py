"""One setting of a realtime session changed in mid-call and answered: which of the provider's events is the answer."""
import time
from typing import Any, Callable, Dict, Final, Generic, Mapping, Optional, Tuple, TypeVar

S = TypeVar("S")


class SettingUpdate(Generic[S]):
    """The one update of its setting a session may have out: sent under its own `event_id`, answered by the provider with
    a `session.updated` that names the asked value, or with an error. `values`: what each choice is on the wire; `path`:
    where `session.updated` names it, inside `session`."""

    # An error that names no event is taken for this update's only so soon after it: a later one ends the call as ever.
    _UNNAMED_ERROR_S: Final[float] = 3.0

    def __init__(self, event_id: str, values: Mapping[S, float], path: Tuple[str, ...],
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.event_id = event_id
        self._values, self._path, self._clock = values, path, clock
        self._asked: Optional[S] = None
        self._asked_at = 0.0

    def ask(self, choice: S) -> None:
        self._asked, self._asked_at = choice, self._clock()

    def confirmed_by(self, updated: Dict[str, Any]) -> Optional[S]:
        """The asked choice when this `session.updated` names its value. Another update's answer (tools, instructions)
        still names the old one and is not ours."""
        named: Any = updated.get("session")
        for key in self._path:
            named = named.get(key) if isinstance(named, dict) else None
        if self._asked is None or not isinstance(named, (int, float)) or abs(named - self._values[self._asked]) > 0.01:
            return None
        choice, self._asked = self._asked, None
        return choice

    def refused_by(self, error: Any) -> bool:
        """Whether this error answers an update of ours: it names one (also when none is out any more: an answer can come
        after the wish behind it was given up and asked again, and no change of the voice may end the call), or names no
        event at all right after the update went out (a provider need not say which event it means)."""
        named = error.get("event_id") if isinstance(error, dict) else None
        if named != self.event_id and (named not in (None, "") or self._asked is None
                                       or self._clock() - self._asked_at > self._UNNAMED_ERROR_S):
            return False
        self._asked = None
        return True


class InstructionsUpdate(SettingUpdate[str]):
    """The same for new instructions, answered by a `session.updated` that repeats them; one that names none counts too,
    unless it is the answer to another setting. Probed on xAI with the persona texts: confirmed within 0.2 s."""

    def __init__(self) -> None:
        super().__init__("set_instructions", {}, ("instructions",))

    def confirmed(self, updated: Dict[str, Any], answers_another: bool) -> bool:
        if self._asked is None:
            return False
        named = (updated.get("session") or {}).get("instructions")
        if named.strip() != self._asked.strip() if isinstance(named, str) else answers_another:
            return False
        self._asked = None
        return True
