"""Where a call bound to a project is sent, as the host's call file service sees it (COACHING_PLATFORM_RFC §6.2
row 21). Pure: stdlib and domain.

`CallTextFileService` keeps a web call's text for the chat or the drive itself; a `project` request (the call verbatim,
built from its reported turns) it hands to the project's type, which knows where the call goes and what its file
holds. Learning's `TutorCallService` is the one implementation: it sends the call to the project its opening names.

Public interface:
    CallFileSource     .send_call(user_id, account_id, text, name, title, opening=None) -> CallTextFileOutcome
                       .send_call_again(user_id, name, opening=None) -> bool
"""
from typing import Optional, Protocol

from .call_opening import CallOpening
from .call_text_file import CallTextFileOutcome


class CallFileSource(Protocol):
    """The type's side of a `project` call file."""

    async def send_call(self, user_id: str, account_id: str, text: str, name: str, title: str,
                        opening: Optional[CallOpening] = None) -> CallTextFileOutcome:
        """Send the call's file (`text`, under `name`, titled `title`) to the project `opening` names. Never raises:
        a call that cannot be sent answers `saved` False with its reason (`no_project` without an opening)."""
        ...

    async def send_call_again(self, user_id: str, name: str, opening: Optional[CallOpening] = None) -> bool:
        """The owner sent a call again that already went, as `name`: the type starts anew what failed of its work on it, if
        anything did, and posts nothing twice. False when that was due and could not be started. Never raises."""
        ...
