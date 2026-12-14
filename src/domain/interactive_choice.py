"""The owner's pick on an interactive message, as a platform reports it."""
from datetime import datetime
from typing import Any, Dict, Final, Optional, Tuple

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from .interactive_binding import InteractiveBinding
from .messaging import MessageRef

# The worker task type that carries a choice (`to_payload()` is its body).
INTERACTIVE_CHOICE_TASK: Final[str] = "interactive_choice"


class InteractiveChoice(BaseModel):
    """Who picked which option on which message. `platform_user_id` is the platform's own id of the clicker (not yet a
    user of ours); `message_ref` is the message the control sat on, on the same platform as the choice.

    It travels in a task payload as `to_payload()` (plain JSON types) and comes back with `from_payload()`, which gives None
    for a payload that is not a choice: the one codec, shared by the Slack interactivity route that queues it and the
    worker that runs it."""

    model_config = ConfigDict(frozen=True)

    binding: InteractiveBinding
    option_id: str = Field(min_length=1)
    platform: str = Field(min_length=1)
    platform_user_id: str = Field(min_length=1)
    message_ref: MessageRef
    at: datetime
    # The values of the checkboxes ticked on the message at the press (a picker's rows); () where it has none.
    selected: Tuple[str, ...] = ()

    @model_validator(mode="after")
    def _ref_is_on_the_choices_platform(self) -> "InteractiveChoice":
        if self.message_ref.platform != self.platform:
            raise ValueError("the message reference must be on the choice's platform")
        return self

    def to_payload(self) -> Dict[str, Any]:
        return self.model_dump(mode="json")

    @classmethod
    def from_payload(cls, data: Any) -> Optional["InteractiveChoice"]:
        try:
            return cls.model_validate(data)
        except ValidationError:
            return None
