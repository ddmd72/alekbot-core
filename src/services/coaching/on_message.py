"""What a message of the client's hands on at a run's start (`kernel_hooks.py`): two collaborators of hook 1, each a coroutine
function bound by composition; one that fails is logged and the run goes on.

Public interface:
    Contact, Heard
    OnMessage(contact, heard)
"""
from dataclasses import dataclass
from datetime import date
from typing import Any, Awaitable, Callable, Optional

from ...domain.coaching.run import CoachingRun

# (user, slug, day, origin, turn id) -> whether it wrote
Contact = Callable[[str, str, date, str, str], Awaitable[Any]]
# (run, whose own message is to be counted on the sitting open on its day)
Heard = Callable[[CoachingRun], Awaitable[None]]


@dataclass(frozen=True)
class OnMessage:
    """`contact`: the contact service's `record`. `heard`: the sitting service's `heard`. None: not done."""

    contact: Optional[Contact] = None
    heard: Optional[Heard] = None
